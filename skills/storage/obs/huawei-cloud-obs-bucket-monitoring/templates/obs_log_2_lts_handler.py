# -*- coding: utf-8 -*-
"""FunctionGraph handler: OBS log object -> LTS log stream (F7 pipeline target).

This file is packaged by scripts/obs_lts_pipeline.py (create-function /
provision) as index.py inside a zip and uploaded to FunctionGraph.

Flow:
  1. EventGrid delivers an OBS application event (OBS:DWR:ObjectCreated:PUT/POST)
     to this handler.
  2. The handler extracts bucket + object key from the event, downloads the log
     object from OBS.
  3. Each line of the object is uploaded to the LTS log stream configured via
     user_data (log_group_id / log_stream_id / region).

Runtime dependencies (FunctionGraph dependency packages, see
references/lts-pipeline-setup.md):
  - huaweicloudsdkcore
  - huaweicloudsdkobs   (OBS download)
  - huaweicloudsdklts   (LTS log upload via CreateLogs API)

The function runs under the IAM agency OBS_LTS_2_FG_Agency (xrole), which must
hold lts:logs:upload + obs:object:GetObject permissions.

NOTE: huaweicloudsdklts (v2) does not expose the log-upload API as a client
method in the pinned SDK version, so the handler calls the LTS log upload REST
API directly with an AK/SK-signed request:
  POST /v2/{project_id}/lts/groups/{gid}/streams/{sid}/tenant/contents
See the LTS docs "上报日志接口参考" (lts_04_0216). If the region only accepts
token auth for this endpoint, obtain a project token via the agency
(KeystoneCreateAgencyToken) and post with X-Auth-Token instead.
"""
import base64
import gzip
import io
import json
import os
import time
import urllib.request

import urllib3

from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkcore.http.http_config import HttpConfig
from huaweicloudsdkobs.v1 import ObsClient  # from huaweicloudsdkobs dependency pkg

# LTS log upload endpoint (API doc: lts_04_0216 上报日志).
# AK/SK-signed variant of the tenant log ingest API:
#   POST /v2/{project_id}/lts/groups/{gid}/streams/{sid}/tenant/contents
LTS_UPLOAD_FMT = ("https://lts.{region}.myhuaweicloud.com/v2/{project_id}/lts/"
                  "groups/{group_id}/streams/{stream_id}/tenant/contents")

CHUNK_LINES = 500  # lines per LTS upload batch


def _get_env():
    """Read user_data (JSON) + real env vars."""
    user_data = {}
    raw = os.environ.get("__user_data__") or ""
    if raw:
        try:
            user_data = json.loads(raw)
        except Exception:
            user_data = {}
    return {
        "region": user_data.get("region") or os.environ.get("HW_REGION", ""),
        "project_id": user_data.get("project_id") or os.environ.get("HW_PROJECT_ID", ""),
        "log_group_id": user_data.get("log_group_id") or os.environ.get("LOG_GROUP_ID", ""),
        "log_stream_id": user_data.get("log_stream_id") or os.environ.get("LOG_STREAM_ID", ""),
    }


def _download_object(region, bucket, key, context):
    """Download (and gunzip if needed) an OBS object using the function agency."""
    ak = context.getAccessKey()
    sk = context.getSecretKey()
    security_token = context.getSecurityKey()
    server = f"https://obs.{region}.myhuaweicloud.com"
    client = ObsClient(access_key_id=ak, secret_access_key=sk,
                       server=server, security_token=security_token)
    try:
        resp = client.getObject(bucket, key, loadStreamInMemory=True)
        if resp.status < 300:
            body = resp.body.buffer
            # OBS access logs are commonly gzip-compressed
            if key.endswith(".gz"):
                body = gzip.GzipFile(fileobj=io.BytesIO(body)).read()
            return body.decode("utf-8", errors="replace")
        raise RuntimeError(f"OBS getObject failed: status={resp.status} reason={resp.reason}")
    finally:
        client.close()


def _upload_lines(cfg, lines, context, labels=None):
    """Upload a batch of log lines to the LTS stream via the log upload API.

    Signs the LTS tenant/contents request with the function agency's AK/SK
    (huaweicloudsdkcore Signer) and posts it. The huaweicloudsdkcore package
    must be present in the FunctionGraph runtime (dependency package).
    """
    if not lines:
        return 0
    from huaweicloudsdkcore.signer.signer import Signer
    from huaweicloudsdkcore.sdk_request import SdkRequest

    url = LTS_UPLOAD_FMT.format(region=cfg["region"], project_id=cfg["project_id"],
                                group_id=cfg["log_group_id"], stream_id=cfg["log_stream_id"])
    payload = {
        "logs": [{"content": line, "line_num": str(i)} for i, line in enumerate(lines)],
        "labels": labels or {},
    }
    body = json.dumps(payload).encode("utf-8")

    creds = BasicCredentials(ak=context.getAccessKey(),
                             sk=context.getSecretKey(),
                             project_id=cfg["project_id"])
    token = context.getSecurityKey()  # security token of the agency credentials
    if token:
        creds.security_token = token

    host = url.split("://", 1)[1].split("/")[0]
    resource = "/" + "/".join(url.split("://", 1)[1].split("/")[1:])
    req = SdkRequest(method="POST", schema="https", host=host,
                     resource_path=resource,
                     header_params={"content-type": "application/json"},
                     body=body)
    Signer(creds).sign(req)
    http_req = urllib.request.Request(url, data=body, method="POST")
    for k, v in req.header_params.items():
        http_req.add_header(k, v)
    with urllib.request.urlopen(http_req, timeout=30) as resp:
        if resp.status >= 300:
            raise RuntimeError(f"LTS upload failed: status={resp.status}")
        return len(lines)


def handler(event, context):
    """Entry point: EG OBS event -> download object -> upload lines to LTS."""
    cfg = _get_env()
    missing = [k for k, v in cfg.items() if not v]
    if missing:
        raise ValueError(f"missing config in user_data/env: {missing}")

    # EventGrid OBS application event: {"events": [{"data": {...}}]} or a bare
    # CloudEvent. Extract bucket/object_key defensively.
    try:
        payload = json.loads(event if isinstance(event, str) else json.dumps(event))
        events = payload.get("events") or [payload]
        results = []
        for ev in events:
            data = ev.get("data") or {}
            bucket = data.get("bucket") or data.get("bucket_name")
            obj = data.get("object") or data.get("object_key") or data.get("key")
            if not bucket or not obj:
                results.append({"skipped": ev.get("id")})
                continue
            text = _download_object(cfg["region"], bucket, obj, context)
            lines = [ln for ln in text.splitlines() if ln.strip()]
            for i in range(0, len(lines), CHUNK_LINES):
                _upload_lines(cfg, lines[i:i + CHUNK_LINES], context,
                              labels={"source_bucket": bucket, "source_object": obj})
            results.append({"bucket": bucket, "object": obj, "lines": len(lines)})
        return {"status": "ok", "processed": results}
    except Exception as e:
        raise RuntimeError(f"obs_log_2_lts handler failed: {e}") from e
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OBS bucket configuration manager (esdk-obs-python based).

Supported config types (set/get/delete as applicable):
  storage-policy, quota, tagging, logging, encryption,
  cors, notification, custom-domain, replication, inventory,
  versioning (set only),
  direct-cold-access (archive direct read), dis-policy (DIS notification),
  compress-policy (online decompression)
Read-only queries: acl, policy

Explicitly NOT supported (script refuses and exits non-zero):
  - setBucketAcl / setBucketPolicy (permission mutation)
  - setBucketLifecycle / getBucketLifecycle / deleteBucketLifecycle (lifecycle
    is owned by the dedicated lifecycle skill)
  - request payment (Requester Pays) and Block Public Access (BPA):
    public-cloud OBS returns 405 MethodNotAllowed for these sub-resources
    in most/all regions

Credentials are read ONLY from environment variables or a JSON config file
(--config). AK/SK are never hardcoded and never passed as CLI arguments.
"""

import argparse
import json
import os
import sys

try:
    from obs import (ObsClient, CorsRule, Tag, TagInfo, Logging, Grant, Grantee,
                     Group, Permission, ACL,
                     Notification, TopicConfiguration, FunctionGraphConfiguration,
                     Replication, ReplicationRule,
                     InventoryConfiguration, InventoryDestination, InventoryFilter,
                     InventoryFormat, InventoryFrequency, InventoryIncludedObjectVersions,
                     InventoryOptionalFields, StorageClass,
                     DirectColdAccessConfiguration, DisPolicy, DisPolicyRule,
                     ObsCompressPolicyRule)
except ImportError:
    print("[C01] esdk-obs-python is not installed. Run: pip install esdk-obs-python",
          file=sys.stderr)
    sys.exit(2)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_FORBIDDEN = 3

# Operations this script must never execute (hard guard).
FORBIDDEN_OPERATIONS = {
    "set-acl", "set-policy",
    "set-lifecycle", "get-lifecycle", "delete-lifecycle",
}

# Mutating operations that require explicit user confirmation (--yes).
MUTATING_OPERATIONS = {
    "set-storage-policy", "set-quota", "set-tagging", "delete-tagging",
    "set-logging", "set-encryption", "delete-encryption",
    "set-cors", "delete-cors",
    "set-notification", "set-custom-domain", "delete-custom-domain",
    "set-replication", "delete-replication",
    "set-inventory", "delete-inventory",
    "set-versioning",
    "set-direct-cold-access", "delete-direct-cold-access",
    "set-dis-policy", "delete-dis-policy",
    "set-compress-policy", "delete-compress-policy",
}


def load_credentials(args):
    """Resolve AK/SK/endpoint from --config JSON file or environment variables.

    Env var priority (first hit wins per field) — see SKILL.md Authentication:
      access key candidates (first hit wins) are the OBS_ACCESS_KEY_ID,
      OBS_AK, HW_ACCESS_KEY, HUAWEICLOUD_SDK_AK and ACCESS_KEY_ID variables;
      secret key candidates are OBS_SECRET_ACCESS_KEY, OBS_SK, HW_SECRET_KEY,
      HUAWEICLOUD_SDK_SK and SECRET_ACCESS_KEY; endpoint candidates are
      OBS_ENDPOINT, SERVER and HUAWEICLOUD_SDK_ENDPOINT.
    """
    ak = None
    sk = None
    endpoint = None
    if args.config:
        try:
            with open(args.config, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            ak = cfg.get("access_key") or cfg.get("ak")
            sk = cfg.get("secret_key") or cfg.get("sk")
            endpoint = cfg.get("endpoint") or cfg.get("server")
        except (OSError, ValueError) as e:
            print("[C02] failed to read config file: %s" % e, file=sys.stderr)
            sys.exit(EXIT_ERROR)

    if not ak:
        for var in ("OBS_ACCESS_KEY_ID", "OBS_AK", "HW_ACCESS_KEY", "HUAWEICLOUD_SDK_AK", "ACCESS_KEY_ID"):
            if os.environ.get(var):
                ak = os.environ[var]
                break
    if not sk:
        for var in ("OBS_SECRET_ACCESS_KEY", "OBS_SK", "HW_SECRET_KEY", "HUAWEICLOUD_SDK_SK", "SECRET_ACCESS_KEY"):
            if os.environ.get(var):
                sk = os.environ[var]
                break
    if not endpoint:
        for var in ("OBS_ENDPOINT", "SERVER", "HUAWEICLOUD_SDK_ENDPOINT"):
            if os.environ.get(var):
                endpoint = os.environ[var]
                break
    if args.endpoint:
        endpoint = args.endpoint

    if not ak or not sk:
        print("[C01] missing credentials. Set OBS_ACCESS_KEY_ID/OBS_SECRET_ACCESS_KEY "
              "(or OBS_AK/OBS_SK, HW_ACCESS_KEY/HW_SECRET_KEY, HUAWEICLOUD_SDK_AK/SK) or pass --config file.",
              file=sys.stderr)
        sys.exit(EXIT_ERROR)
    if not endpoint:
        print("[C01] missing endpoint. Set OBS_ENDPOINT (or SERVER) or pass --endpoint.",
              file=sys.stderr)
        sys.exit(EXIT_ERROR)
    return ak, sk, endpoint


def build_client(ak, sk, endpoint):
    return ObsClient(access_key_id=ak, secret_access_key=sk, server=endpoint)


def check_response(resp, action):
    """Return parsed body on success; print error and exit on failure."""
    if resp is None:
        print("[N02] %s: no response from server" % action, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    if resp.status >= 300:
        print("[S%s] %s failed: status=%s code=%s message=%s requestId=%s" % (
            resp.status, action, resp.status, resp.errorCode, resp.errorMessage, resp.requestId),
            file=sys.stderr)
        sys.exit(EXIT_ERROR)
    return resp.body


# --------------------------------------
# Read-only query handlers
# --------------------------------------

def op_get_storage_policy(client, args):
    print(json.dumps({"bucket": args.bucket, "storageClass": fetch_storage_policy(client, args.bucket)},
                     ensure_ascii=False))


def op_get_quota(client, args):
    print(json.dumps({"bucket": args.bucket, "quota": fetch_quota(client, args.bucket)},
                     ensure_ascii=False))


def op_get_acl(client, args):
    body = check_response(client.getBucketAcl(args.bucket), "get-acl")
    owner = body.owner if body is not None else None
    grants = []
    if body is not None and body.grants:
        for g in body.grants:
            grantee = g.grantee if g.grantee is not None else {}
            grants.append({
                "granteeId": getattr(grantee, "grantee_id", None),
                "granteeName": getattr(grantee, "grantee_name", None),
                "group": getattr(grantee, "group", None),
                "permission": g.permission,
                "delivered": g.delivered,
            })
    print(json.dumps({
        "bucket": args.bucket,
        "owner": {"id": getattr(owner, "owner_id", None), "name": getattr(owner, "owner_name", None)},
        "grants": grants,
    }, ensure_ascii=False))


def op_get_policy(client, args):
    resp = client.getBucketPolicy(args.bucket)
    if resp.status == 404 or (resp.status >= 300 and resp.errorCode == "NoSuchBucketPolicy"):
        # No bucket policy configured - report null instead of failing.
        print(json.dumps({"bucket": args.bucket, "policy": None,
                          "note": "no bucket policy configured"}, ensure_ascii=False))
        return
    body = check_response(resp, "get-policy")
    policy_json = getattr(body, "policyJSON", None)
    if not policy_json:
        print(json.dumps({"bucket": args.bucket, "policy": None, "note": "no bucket policy configured"}))
        return
    try:
        print(json.dumps({"bucket": args.bucket, "policy": json.loads(policy_json)}, ensure_ascii=False))
    except ValueError:
        print(json.dumps({"bucket": args.bucket, "policy": policy_json}, ensure_ascii=False))


def op_get_versioning(client, args):
    # The SDK returns the raw status string ('Enabled'/'Suspended') or None
    # when the bucket has never been configured; fetch_versioning normalises
    # it to 'Unversioned'.
    print(json.dumps({"bucket": args.bucket, "status": fetch_versioning(client, args.bucket)},
                     ensure_ascii=False))


def op_get_tagging(client, args):
    tags = fetch_tagging(client, args.bucket)
    print(json.dumps({"bucket": args.bucket, "tags": tags if tags is not None else []},
                     ensure_ascii=False))


def op_get_logging(client, args):
    logging_cfg = fetch_logging(client, args.bucket)
    print(json.dumps({
        "bucket": args.bucket,
        "targetBucket": logging_cfg.get("targetBucket"),
        "targetPrefix": logging_cfg.get("targetPrefix"),
        "agency": logging_cfg.get("agency"),
    }, ensure_ascii=False))


def op_get_encryption(client, args):
    enc = fetch_encryption(client, args.bucket)
    print(json.dumps({
        "bucket": args.bucket,
        "encryption": enc.get("algorithm") if enc else None,
        "kmsKeyId": enc.get("kmsKeyId") if enc else None,
    }, ensure_ascii=False))


def op_get_cors(client, args):
    rules = fetch_cors(client, args.bucket)
    print(json.dumps({"bucket": args.bucket, "corsRules": rules if rules is not None else []},
                     ensure_ascii=False))


def op_get_notification(client, args):
    notification = fetch_notification(client, args.bucket)
    print(json.dumps({"bucket": args.bucket, "topicConfigurations": notification["topicConfigurations"],
                      "functionGraphConfigurations": notification["functionGraphConfigurations"]},
                     ensure_ascii=False))


def op_get_custom_domain(client, args):
    print(json.dumps({"bucket": args.bucket, "domains": fetch_custom_domain(client, args.bucket)},
                     ensure_ascii=False))


def op_get_replication(client, args):
    repl = fetch_replication(client, args.bucket)
    print(json.dumps({"bucket": args.bucket,
                      "agency": repl.get("agency") if repl else None,
                      "rules": repl.get("rules") if repl else []},
                     ensure_ascii=False))


def op_get_inventory(client, args):
    if not args.inventory_id:
        print("[U01] --inventory-id is required for get-inventory", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    inv = fetch_inventory(client, args.bucket, args.inventory_id)
    if inv is None:
        print(json.dumps({"bucket": args.bucket, "inventoryId": args.inventory_id,
                          "inventory": None,
                          "note": "no such inventory configuration"}, ensure_ascii=False))
        return
    print(json.dumps({"bucket": args.bucket, "inventory": inv},
                     ensure_ascii=False, default=str))


def _inventory_to_dict(cfg):
    if cfg is None:
        return None
    dest = cfg.destination
    return {
        "inventoryId": cfg.inventoryId,
        "isEnabled": cfg.isEnabled,
        "objectVersion": cfg.objectVersion,
        "frequency": cfg.frequency,
        "filterPrefix": getattr(getattr(cfg, "filter", None), "prefix", None),
        "destination": {
            "bucket": getattr(dest, "bucket", None),
            "prefix": getattr(dest, "prefix", None),
            "format": getattr(dest, "format", None),
        } if dest is not None else None,
        "optionalFields": cfg.optionalFields,
    }


def op_list_inventory(client, args):
    resp = client.listBucketInventory(args.bucket)
    body = check_response(resp, "list-inventory")
    configs = [_inventory_to_dict(c) for c in (body.configurations or [])] if body is not None else []
    print(json.dumps({"bucket": args.bucket, "inventories": configs},
                     ensure_ascii=False, default=str))


def op_get_direct_cold_access(client, args):
    status = fetch_direct_cold_access(client, args.bucket)
    print(json.dumps({"bucket": args.bucket, "directColdAccess": status},
                     ensure_ascii=False))


def op_get_dis_policy(client, args):
    policy = fetch_dis_policy(client, args.bucket)
    print(json.dumps({"bucket": args.bucket, "disPolicy": policy}, ensure_ascii=False))


def op_get_compress_policy(client, args):
    policy = fetch_compress_policy(client, args.bucket)
    print(json.dumps({"bucket": args.bucket, "compressPolicy": policy}, ensure_ascii=False))


# --------------------------------------
# Fetch helpers: query + normalise the current configuration.
# Shared by get-* handlers (stdout output) and by mutating handlers
# (pre-change "old" snapshot for the change-summary audit line).
# Return value: dict/list/str with the normalised current config, or
# None when the bucket has no such configuration (404 / NoSuch*).
# A real failure (network / permission, i.e. any non-404 error) is
# reported via check_response and exits with EXIT_ERROR.
# --------------------------------------

def fetch_storage_policy(client, bucket):
    body = check_response(client.getBucketStoragePolicy(bucket), "get-storage-policy")
    return getattr(body, "storageClass", None)


def fetch_quota(client, bucket):
    body = check_response(client.getBucketQuota(bucket), "get-quota")
    return getattr(body, "quota", None)


def fetch_tagging(client, bucket):
    resp = client.getBucketTagging(bucket)
    if resp.status == 404 or (resp.status >= 300 and resp.errorCode == "NoSuchTagSet"):
        # No tagging configured on the bucket yet.
        return None
    body = check_response(resp, "get-tagging")
    tags = []
    if body is not None and body.tagSet:
        for t in body.tagSet:
            tags.append({"key": t.key, "value": t.value})
    return tags


def fetch_logging(client, bucket):
    body = check_response(client.getBucketLogging(bucket), "get-logging")
    return {
        "targetBucket": getattr(body, "targetBucket", None),
        "targetPrefix": getattr(body, "targetPrefix", None),
        "agency": getattr(body, "agency", None),
    }


def fetch_encryption(client, bucket):
    resp = client.getBucketEncryption(bucket)
    if resp.status == 404 or (resp.status >= 300 and resp.errorCode in
                              ("NoSuchEncryptionConfiguration", "NoSuchConfiguration")):
        # No default encryption configured on the bucket yet.
        return None
    body = check_response(resp, "get-encryption")
    return {"algorithm": getattr(body, "encryption", None),
            "kmsKeyId": getattr(body, "key", None)}


def fetch_versioning(client, bucket):
    """Return the bucket's versioning status: 'Enabled'/'Suspended', or
    'Unversioned' when the bucket has never been configured."""
    body = check_response(client.getBucketVersioningConfiguration(bucket), "get-versioning")
    status = body if isinstance(body, str) else None
    return status or "Unversioned"


def fetch_cors(client, bucket):
    resp = client.getBucketCors(bucket)
    if resp.status == 404 or (resp.status >= 300 and resp.errorCode == "NoSuchCORSConfiguration"):
        # No CORS rules configured on the bucket yet.
        return None
    body = check_response(resp, "get-cors")
    # getBucketCors returns the rule list directly in resp.body (a plain list).
    rule_list = body if isinstance(body, list) else getattr(body, "corsRuleList", None)
    cors_rule_dicts = []
    for r in (rule_list or []):
        cors_rule_dicts.append({
            "id": getattr(r, "id", None),
            "allowedMethod": getattr(r, "allowedMethod", None),
            "allowedOrigin": getattr(r, "allowedOrigin", None),
            "allowedHeader": getattr(r, "allowedHeader", None),
            "maxAgeSecond": getattr(r, "maxAgeSecond", None),
            "exposeHeader": getattr(r, "exposeHeader", None),
        })
    return cors_rule_dicts


def fetch_notification(client, bucket):
    body = check_response(client.getBucketNotification(bucket), "get-notification")
    topics, funcs = [], []
    if body is not None:
        if body.topicConfigurations:
            for t in body.topicConfigurations:
                topics.append({"id": t.id, "topic": t.topic, "events": t.events,
                               "filterRules": t.filterRules})
        if body.functionGraphConfigurations:
            for f in body.functionGraphConfigurations:
                funcs.append({"id": f.id, "functionGraph": f.functionGraph, "events": f.events,
                              "filterRules": f.filterRules})
    return {"topicConfigurations": topics, "functionGraphConfigurations": funcs}


def fetch_custom_domain(client, bucket):
    body = check_response(client.getBucketCustomDomain(bucket), "get-custom-domain")
    domains = []
    if body is not None and body.domains:
        for d in body.domains:
            domains.append({
                "domainName": getattr(d, "domainName", None),
                "createTime": str(getattr(d, "createTime", "")) or None,
                "certificateId": getattr(d, "certificateId", None),
            })
    return domains


def fetch_replication(client, bucket):
    resp = client.getBucketReplication(bucket)
    if resp.status == 404 or (resp.status >= 300 and
                              "ReplicationConfigurationNotFound" in (resp.errorCode or "")):
        # No replication configuration on the bucket yet.
        return None
    body = check_response(resp, "get-replication")
    rules = []
    if body is not None and body.replicationRules:
        for r in body.replicationRules:
            rules.append({
                "id": r.id, "prefix": r.prefix, "status": r.status,
                "destinationBucket": r.bucket, "storageClass": r.storageClass,
                "deleteData": r.deleteData,
                "historicalObjectReplication": r.historicalObjectReplication,
            })
    return {"agency": getattr(body, "agency", None), "rules": rules}


def fetch_inventory(client, bucket, inventory_id):
    resp = client.getBucketInventory(bucket, inventory_id)
    if resp.status == 404 or (resp.status >= 300 and
                              resp.errorCode == "NoSuchInventoryConfiguration"):
        # The named inventory configuration does not exist on the bucket.
        return None
    body = check_response(resp, "get-inventory")
    return _inventory_to_dict(body)


def fetch_direct_cold_access(client, bucket):
    """Return the bucket's archive direct-read status ('Enabled'/'Disabled')
    as a string, or None when not configured (404 / NoSuch* error codes)."""
    resp = client.getBucketDirectColdAccess(bucket)
    if resp.status == 404 or (resp.status >= 300 and resp.errorCode in
                              ("NoSuchDirectColdAccessConfiguration", "NoSuchConfiguration")):
        # No direct cold access configuration on the bucket yet.
        return None
    body = check_response(resp, "get-direct-cold-access")
    return getattr(body, "status", None)


def fetch_dis_policy(client, bucket):
    """Return the bucket's DIS notification policy as {"rules": [...]}, or
    None when not configured (404 / NoSuch* error codes). The SDK puts the
    raw JSON rules array directly into resp.body.rules (list of dict)."""
    resp = client.getBucketDisPolicy(bucket)
    if resp.status == 404 or (resp.status >= 300 and resp.errorCode in
                              ("NoSuchDisPolicy", "NoSuchConfiguration")):
        # No DIS notification policy on the bucket yet.
        return None
    body = check_response(resp, "get-dis-policy")
    rules = getattr(body, "rules", None)
    return {"rules": rules if rules is not None else []}


def fetch_compress_policy(client, bucket):
    """Return the bucket's online decompression policy as {"rules": [...]},
    or None when not configured (404 / NoSuch* error codes). The SDK puts
    the raw JSON rules array directly into resp.body.rules (list of dict)."""
    resp = client.getObsCompressPolicy(bucket)
    if resp.status == 404 or (resp.status >= 300 and resp.errorCode in
                              ("NoSuchCompressPolicy", "NoSuchConfiguration")):
        # No compress policy on the bucket yet.
        return None
    body = check_response(resp, "get-compress-policy")
    rules = getattr(body, "rules", None)
    return {"rules": rules if rules is not None else []}


def print_change_summary(bucket, operation, old, new):
    """Print the pre-change snapshot (old -> new) as one JSON line on stdout.

    Printed BEFORE the mutating SDK call so an audit trail of what the
    configuration looked like prior to the change always exists, even when
    the change itself later fails.
    """
    print(json.dumps({"bucket": bucket, "operation": operation,
                      "change": {"old": old, "new": new}},
                     ensure_ascii=False, default=str))


# --------------------------------------
# Mutating handlers (require --yes)
# --------------------------------------

def op_set_storage_policy(client, args):
    sc = args.storage_class
    if sc not in (StorageClass.STANDARD, StorageClass.WARM, StorageClass.COLD):
        print("[U02] --storage-class must be one of STANDARD/WARM/COLD", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_storage_policy(client, args.bucket)
    print_change_summary(args.bucket, "set-storage-policy", old, sc)
    check_response(client.setBucketStoragePolicy(args.bucket, sc), "set-storage-policy")
    print(json.dumps({"bucket": args.bucket, "storageClass": sc, "result": "OK"}))


def op_set_quota(client, args):
    if args.quota is None or args.quota < 0:
        print("[U02] --quota must be a non-negative integer (bytes, 0 = unlimited)",
              file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_quota(client, args.bucket)
    print_change_summary(args.bucket, "set-quota", old, args.quota)
    check_response(client.setBucketQuota(args.bucket, args.quota), "set-quota")
    print(json.dumps({"bucket": args.bucket, "quota": args.quota, "result": "OK"}))


def op_set_tagging(client, args):
    if not args.tags:
        print("[U01] --tags is required, format: key1=value1,key2=value2", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    tag_list = []
    for pair in args.tags.split(","):
        if "=" not in pair:
            print("[U02] invalid tag pair (expected key=value): %s" % pair, file=sys.stderr)
            sys.exit(EXIT_ERROR)
        k, v = pair.split("=", 1)
        tag_list.append(Tag(key=k.strip(), value=v.strip()))
    new_tags = [{"key": t.key, "value": t.value} for t in tag_list]
    old = fetch_tagging(client, args.bucket)
    print_change_summary(args.bucket, "set-tagging", old, new_tags)
    check_response(client.setBucketTagging(args.bucket, TagInfo(tagSet=tag_list)),
                   "set-tagging")
    print(json.dumps({"bucket": args.bucket, "tags": args.tags, "result": "OK"}))


def op_delete_tagging(client, args):
    old = fetch_tagging(client, args.bucket)
    print_change_summary(args.bucket, "delete-tagging", old, None)
    check_response(client.deleteBucketTagging(args.bucket), "delete-tagging")
    print(json.dumps({"bucket": args.bucket, "result": "OK"}))


def op_set_logging(client, args):
    if not args.target_bucket:
        print("[U01] --target-bucket is required for set-logging", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    # Audit snapshot FIRST: show old -> new before any part of the change
    # (including the LogDelivery ACL grant on the target bucket below).
    old = fetch_logging(client, args.bucket)
    new_prefix = args.target_prefix or "%s-logs/" % args.bucket
    print_change_summary(args.bucket, "set-logging", old,
                         {"targetBucket": args.target_bucket, "targetPrefix": new_prefix})
    # Enable logging: the target bucket must grant the LogDelivery group
    # WRITE + READ_ACP so OBS can write log objects (required by the service).
    # Read the target bucket's current ACL first so the Owner block in the
    # resulting ACL XML is well-formed (an ACL without a valid Owner is
    # rejected with MalformedACLError). Existing grants are PRESERVED and the
    # LogDelivery grants are APPENDED; otherwise the bucket owner could lose
    # FULL_CONTROL and be locked out of the bucket.
    acl_body = check_response(client.getBucketAcl(args.target_bucket), "set-logging")
    owner = acl_body.owner if acl_body is not None else None
    grants = list(acl_body.grants) if (acl_body is not None and acl_body.grants) else []
    grants.extend([
        Grant(grantee=Grantee(group=Group.LOG_DELIVERY), permission=Permission.WRITE),
        Grant(grantee=Grantee(group=Group.LOG_DELIVERY), permission=Permission.READ_ACP),
    ])
    acl_resp = client.setBucketAcl(args.target_bucket, acl=ACL(owner=owner, grants=grants))
    if acl_resp.status >= 300:
        print("[S%s] grant LogDelivery WRITE/READ_ACP on target bucket failed: %s %s" % (
            acl_resp.status, acl_resp.errorCode, acl_resp.errorMessage), file=sys.stderr)
        sys.exit(EXIT_ERROR)
    check_response(
        client.setBucketLogging(args.bucket, Logging(
            targetBucket=args.target_bucket,
            targetPrefix=args.target_prefix or "%s-logs/" % args.bucket)),
        "set-logging")
    print(json.dumps({"bucket": args.bucket, "targetBucket": args.target_bucket,
                      "targetPrefix": args.target_prefix or ("%s-logs/" % args.bucket),
                      "logDeliveryGrant": "WRITE+READ_ACP on target bucket",
                      "result": "OK"}))


def op_set_encryption(client, args):
    alg = (args.algorithm or "").lower()
    if alg not in ("kms", "aes256"):
        print("[U02] --algorithm must be kms or aes256", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_encryption(client, args.bucket)
    # SDK/service contract (esdk-obs-python Convertor.trans_encryption):
    #   - OBS signature ('obs') passes the algorithm value through as-is;
    #   - only the exact lower-case string 'kms' triggers the KMS branch;
    #   - SSE-OBS is 'AES256' (upper case), SSE-KMS is 'kms' (lower case).
    # Upper-casing 'kms' to 'KMS' is rejected with 400 InvalidArgument.
    sse_alg = "AES256" if alg == "aes256" else "kms"
    print_change_summary(args.bucket, "set-encryption", old,
                         {"algorithm": sse_alg, "kmsKeyId": args.kms_key_id})
    check_response(client.setBucketEncryption(args.bucket, sse_alg, key=args.kms_key_id),
                   "set-encryption")
    print(json.dumps({"bucket": args.bucket, "algorithm": sse_alg,
                      "kmsKeyId": args.kms_key_id, "result": "OK"}))


def op_delete_encryption(client, args):
    old = fetch_encryption(client, args.bucket)
    print_change_summary(args.bucket, "delete-encryption", old, None)
    check_response(client.deleteBucketEncryption(args.bucket), "delete-encryption")
    print(json.dumps({"bucket": args.bucket, "result": "OK"}))


def op_set_cors(client, args):
    if not args.cors_rules:
        print("[U01] --cors-rules is required (JSON array of rules)", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    try:
        raw = json.loads(args.cors_rules)
    except ValueError as e:
        print("[U02] invalid JSON in --cors-rules: %s" % e, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    rules = []
    for r in raw:
        rules.append(CorsRule(
            id=r.get("id"),
            allowedMethod=r.get("allowedMethod") or r.get("allowedMethods"),
            allowedOrigin=r.get("allowedOrigin") or r.get("allowedOrigins"),
            allowedHeader=r.get("allowedHeader") or r.get("allowedHeaders"),
            # Accept both maxAgeSecond (SDK/REST) and maxAgeSeconds (common
            # console/JSON convention) — silently ignoring either one caused
            # MaxAge to be dropped (see pitfall memory).
            maxAgeSecond=r.get("maxAgeSecond", r.get("maxAgeSeconds")),
            exposeHeader=r.get("exposeHeader") or r.get("exposeHeaders"),
        ))
    new_rules = [{
        "id": r.id,
        "allowedMethod": r.allowedMethod,
        "allowedOrigin": r.allowedOrigin,
        "allowedHeader": r.allowedHeader,
        "maxAgeSecond": r.maxAgeSecond,
        "exposeHeader": r.exposeHeader,
    } for r in rules]
    old = fetch_cors(client, args.bucket)
    print_change_summary(args.bucket, "set-cors", old, new_rules)
    check_response(client.setBucketCors(args.bucket, rules), "set-cors")
    print(json.dumps({"bucket": args.bucket, "ruleCount": len(rules), "result": "OK"}))


def op_delete_cors(client, args):
    old = fetch_cors(client, args.bucket)
    print_change_summary(args.bucket, "delete-cors", old, None)
    check_response(client.deleteBucketCors(args.bucket), "delete-cors")
    print(json.dumps({"bucket": args.bucket, "result": "OK"}))


def op_set_notification(client, args):
    if not args.notification_config:
        print("[U01] --notification-config is required (JSON)", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    try:
        raw = json.loads(args.notification_config)
    except ValueError as e:
        print("[U02] invalid JSON in --notification-config: %s" % e, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    topics = [TopicConfiguration(id=t.get("id"), topic=t.get("topic"),
                                 events=t.get("events"), filterRules=t.get("filterRules"))
              for t in raw.get("topicConfigurations", [])]
    funcs = [FunctionGraphConfiguration(id=f.get("id"), functionGraph=f.get("functionGraph"),
                                        events=f.get("events"), filterRules=f.get("filterRules"))
             for f in raw.get("functionGraphConfigurations", [])]
    if not topics and not funcs:
        print("[U02] notification-config must contain topicConfigurations or "
              "functionGraphConfigurations", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    new_cfg = {"topicConfigurations": topics, "functionGraphConfigurations": funcs}
    old = fetch_notification(client, args.bucket)
    print_change_summary(args.bucket, "set-notification", old, new_cfg)
    check_response(client.setBucketNotification(
        args.bucket, Notification(topicConfigurations=topics,
                                  functionGraphConfigurations=funcs)), "set-notification")
    print(json.dumps({"bucket": args.bucket, "topics": len(topics),
                      "functionGraphs": len(funcs), "result": "OK"}))


def op_set_custom_domain(client, args):
    if not args.domain:
        print("[U01] --domain is required for set-custom-domain", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_custom_domain(client, args.bucket)
    print_change_summary(args.bucket, "set-custom-domain", old, args.domain)
    check_response(client.setBucketCustomDomain(args.bucket, args.domain),
                   "set-custom-domain")
    print(json.dumps({"bucket": args.bucket, "domain": args.domain, "result": "OK"}))


def op_delete_custom_domain(client, args):
    if not args.domain:
        print("[U01] --domain is required for delete-custom-domain", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_custom_domain(client, args.bucket)
    print_change_summary(args.bucket, "delete-custom-domain", old, None)
    check_response(client.deleteBucketCustomDomain(args.bucket, args.domain),
                   "delete-custom-domain")
    print(json.dumps({"bucket": args.bucket, "domain": args.domain, "result": "OK"}))


def op_set_replication(client, args):
    if not args.replication_config:
        print("[U01] --replication-config is required (JSON)", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    try:
        raw = json.loads(args.replication_config)
    except ValueError as e:
        print("[U02] invalid JSON in --replication-config: %s" % e, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    rules = []
    for r in raw.get("rules", []):
        rules.append(ReplicationRule(
            id=r.get("id"), prefix=r.get("prefix"),
            status=r.get("status", "Enabled"),
            bucket=r.get("bucket"), storageClass=r.get("storageClass"),
            deleteData=r.get("deleteData"),
            historicalObjectReplication=r.get("historicalObjectReplication")))
    if not rules:
        print("[U02] replication-config must contain at least one rule", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    new_rules = [{
        "id": r.id, "prefix": r.prefix, "status": r.status,
        "destinationBucket": r.bucket, "storageClass": r.storageClass,
        "deleteData": r.deleteData,
        "historicalObjectReplication": r.historicalObjectReplication,
    } for r in rules]
    old = fetch_replication(client, args.bucket)
    print_change_summary(args.bucket, "set-replication", old, new_rules)
    check_response(client.setBucketReplication(
        args.bucket, Replication(replicationRules=rules, agency=raw.get("agency"))),
        "set-replication")
    print(json.dumps({"bucket": args.bucket, "ruleCount": len(rules), "result": "OK"}))


def op_delete_replication(client, args):
    old = fetch_replication(client, args.bucket)
    print_change_summary(args.bucket, "delete-replication", old, None)
    check_response(client.deleteBucketReplication(args.bucket), "delete-replication")
    print(json.dumps({"bucket": args.bucket, "result": "OK"}))


def op_set_inventory(client, args):
    if not args.inventory_id:
        print("[U01] --inventory-id is required for set-inventory", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    if not args.inventory_config:
        print("[U01] --inventory-config is required (JSON)", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    try:
        raw = json.loads(args.inventory_config)
    except ValueError as e:
        print("[U02] invalid JSON in --inventory-config: %s" % e, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    # Accept both the documented flat format (destinationBucket/prefix/format,
    # includedObjectVersions — see SKILL.md example) and the nested SDK-style
    # format (destination:{bucket,prefix,format}, objectVersion).
    dest_raw = raw.get("destination") or {}
    dest_bucket = dest_raw.get("bucket") or raw.get("destinationBucket")
    dest_prefix = dest_raw.get("prefix")
    if dest_prefix is None:
        dest_prefix = raw.get("prefix") or ""
    dest_format = dest_raw.get("format") or raw.get("format", InventoryFormat.CSV)
    object_version = raw.get("objectVersion") or raw.get("includedObjectVersions") \
        or InventoryIncludedObjectVersions.Current
    # Normalize optional field aliases: SKILL.md documents "LastModified" but
    # the OBS API/SDK enum is "LastModifiedDate".
    optional_fields = raw.get("optionalFields")
    if optional_fields:
        optional_fields = ["LastModifiedDate" if f == "LastModified" else f
                           for f in optional_fields]
    cfg = InventoryConfiguration(
        inventoryId=args.inventory_id,
        isEnabled=raw.get("isEnabled", True),
        objectVersion=object_version,
        filter=InventoryFilter(prefix=raw.get("filterPrefix")) if raw.get("filterPrefix") else None,
        frequency=raw.get("frequency", InventoryFrequency.Daily),
        destination=InventoryDestination(
            bucket=dest_bucket,
            prefix=dest_prefix,
            format=dest_format),
        optionalFields=optional_fields,
    )
    old = fetch_inventory(client, args.bucket, args.inventory_id)
    print_change_summary(args.bucket, "set-inventory", old, raw)
    check_response(client.putBucketInventory(args.bucket, args.inventory_id, cfg),
                   "set-inventory")
    print(json.dumps({"bucket": args.bucket, "inventoryId": args.inventory_id, "result": "OK"}))


def op_delete_inventory(client, args):
    if not args.inventory_id:
        print("[U01] --inventory-id is required for delete-inventory", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_inventory(client, args.bucket, args.inventory_id)
    print_change_summary(args.bucket, "delete-inventory", old, None)
    check_response(client.deleteBucketInventory(args.bucket, args.inventory_id),
                   "delete-inventory")
    print(json.dumps({"bucket": args.bucket, "inventoryId": args.inventory_id, "result": "OK"}))


def op_set_versioning(client, args):
    status = args.versioning_status
    if status not in ("Enabled", "Suspended"):
        print("[U02] --versioning-status must be Enabled or Suspended", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_versioning(client, args.bucket)
    print_change_summary(args.bucket, "set-versioning", old, status)
    check_response(client.setBucketVersioning(args.bucket, status), "set-versioning")
    print(json.dumps({"bucket": args.bucket, "status": status, "result": "OK"}))


def op_set_direct_cold_access(client, args):
    status = args.direct_cold_status
    if status not in ("Enabled", "Disabled"):
        print("[U02] --direct-cold-status must be Enabled or Disabled", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    old = fetch_direct_cold_access(client, args.bucket)
    print_change_summary(args.bucket, "set-direct-cold-access", old, status)
    check_response(
        client.setBucketDirectColdAccess(
            args.bucket, DirectColdAccessConfiguration(status=status)),
        "set-direct-cold-access")
    print(json.dumps({"bucket": args.bucket, "directColdAccess": status, "result": "OK"}))


def op_delete_direct_cold_access(client, args):
    old = fetch_direct_cold_access(client, args.bucket)
    print_change_summary(args.bucket, "delete-direct-cold-access", old, None)
    check_response(client.deleteBucketDirectColdAccess(args.bucket),
                   "delete-direct-cold-access")
    print(json.dumps({"bucket": args.bucket, "result": "OK"}))


DIS_RULE_REQUIRED_KEYS = ("id", "stream", "project", "events", "agency")


def op_set_dis_policy(client, args):
    if not args.dis_policy:
        print("[U01] --dis-policy is required (JSON object {\"rules\": [...]})",
              file=sys.stderr)
        sys.exit(EXIT_ERROR)
    try:
        raw = json.loads(args.dis_policy)
    except ValueError as e:
        print("[U02] invalid JSON in --dis-policy: %s" % e, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    if not isinstance(raw, dict):
        print("[U02] --dis-policy must be a JSON object", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    rules_raw = raw.get("rules")
    if not isinstance(rules_raw, list) or not rules_raw:
        print("[U02] --dis-policy 'rules' must be a non-empty array", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    if len(rules_raw) > 10:
        print("[U02] --dis-policy 'rules' must contain at most 10 rules", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    rules = []
    for r in rules_raw:
        if not isinstance(r, dict):
            print("[U02] each dis-policy rule must be a JSON object", file=sys.stderr)
            sys.exit(EXIT_ERROR)
        missing = [k for k in DIS_RULE_REQUIRED_KEYS if not r.get(k)]
        if missing:
            print("[U02] dis-policy rule missing required key(s): %s" % ", ".join(missing),
                  file=sys.stderr)
            sys.exit(EXIT_ERROR)
        events = r.get("events")
        if not isinstance(events, list) or not events:
            print("[U02] dis-policy rule 'events' must be a non-empty array", file=sys.stderr)
            sys.exit(EXIT_ERROR)
        rules.append(DisPolicyRule(
            id=r.get("id"), stream=r.get("stream"), project=r.get("project"),
            events=events, prefix=r.get("prefix"), suffix=r.get("suffix"),
            agency=r.get("agency")))
    new_policy = {"rules": rules_raw}
    old = fetch_dis_policy(client, args.bucket)
    print_change_summary(args.bucket, "set-dis-policy", old, new_policy)
    check_response(client.setBucketDisPolicy(args.bucket, DisPolicy(rules=rules)),
                   "set-dis-policy")
    print(json.dumps({"bucket": args.bucket, "disPolicy": new_policy, "result": "OK"},
                     ensure_ascii=False))


def op_delete_dis_policy(client, args):
    old = fetch_dis_policy(client, args.bucket)
    print_change_summary(args.bucket, "delete-dis-policy", old, None)
    check_response(client.deleteBucketDisPolicy(args.bucket), "delete-dis-policy")
    print(json.dumps({"bucket": args.bucket, "result": "OK"}))


COMPRESS_RULE_REQUIRED_KEYS = ("id", "project", "agency", "events",
                               "suffix", "overwrite", "policytype")


def op_set_compress_policy(client, args):
    if not args.compress_rules:
        print("[U01] --compress-rules is required (JSON array of rules)", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    try:
        rules_raw = json.loads(args.compress_rules)
    except ValueError as e:
        print("[U02] invalid JSON in --compress-rules: %s" % e, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    if not isinstance(rules_raw, list) or not rules_raw:
        print("[U02] --compress-rules must be a non-empty array", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    if not (1 <= len(rules_raw) <= 10):
        print("[U02] --compress-rules must contain 1 to 10 rules", file=sys.stderr)
        sys.exit(EXIT_ERROR)
    rules = []
    for r in rules_raw:
        if not isinstance(r, dict):
            print("[U02] each compress rule must be a JSON object", file=sys.stderr)
            sys.exit(EXIT_ERROR)
        missing = [k for k in COMPRESS_RULE_REQUIRED_KEYS if not r.get(k) and r.get(k) != 0]
        if missing:
            print("[U02] compress rule missing required key(s): %s" % ", ".join(missing),
                  file=sys.stderr)
            sys.exit(EXIT_ERROR)
        events = r.get("events")
        if not isinstance(events, list) or not events:
            print("[U02] compress rule 'events' must be a non-empty array", file=sys.stderr)
            sys.exit(EXIT_ERROR)
        if r.get("suffix") != ".zip":
            print("[U02] compress rule 'suffix' only supports .zip", file=sys.stderr)
            sys.exit(EXIT_ERROR)
        overwrite = r.get("overwrite")
        if overwrite not in (0, 1, 2):
            print("[U02] compress rule 'overwrite' must be 0, 1 or 2", file=sys.stderr)
            sys.exit(EXIT_ERROR)
        if r.get("policytype") != "decompress":
            print("[U02] compress rule 'policytype' only supports decompress", file=sys.stderr)
            sys.exit(EXIT_ERROR)
        decompresspath = r.get("decompresspath")
        if decompresspath is not None:
            if decompresspath.startswith("/") or not decompresspath.endswith("/"):
                print("[U02] compress rule 'decompresspath' must NOT start with '/' and "
                      "must end with '/' (e.g. decompressed/)", file=sys.stderr)
                sys.exit(EXIT_ERROR)
        rules.append(ObsCompressPolicyRule(
            id=r.get("id"), project=r.get("project"), agency=r.get("agency"),
            events=events, prefix=r.get("prefix"), suffix=r.get("suffix"),
            overwrite=overwrite, decompresspath=decompresspath,
            policytype=r.get("policytype")))
    new_policy = {"rules": rules_raw}
    old = fetch_compress_policy(client, args.bucket)
    print_change_summary(args.bucket, "set-compress-policy", old, new_policy)
    check_response(client.setObsCompressPolicy(args.bucket, rules), "set-compress-policy")
    print(json.dumps({"bucket": args.bucket, "compressPolicy": new_policy, "result": "OK"},
                     ensure_ascii=False))


def op_delete_compress_policy(client, args):
    old = fetch_compress_policy(client, args.bucket)
    print_change_summary(args.bucket, "delete-compress-policy", old, None)
    check_response(client.deleteObsCompressPolicy(args.bucket), "delete-compress-policy")
    print(json.dumps({"bucket": args.bucket, "result": "OK"}))


# --------------------------------------
# Forbidden-operation guard
# --------------------------------------

def refuse_forbidden(operation):
    """Hard-refuse permission-mutation and lifecycle operations."""
    guidance = {
        "set-acl": ("setBucketAcl (bucket ACL mutation) is NOT supported by this skill. "
                    "Use the OBS console or hcloud OBS commands for ACL changes."),
        "set-policy": ("setBucketPolicy (bucket policy mutation) is NOT supported by this skill. "
                       "Use the OBS console or hcloud OBS commands for policy changes."),
        "set-lifecycle": ("setBucketLifecycle is NOT supported by this skill. Lifecycle management "
                          "is owned by the dedicated lifecycle skill."),
        "get-lifecycle": ("getBucketLifecycle is NOT supported by this skill. Lifecycle management "
                          "is owned by the dedicated lifecycle skill."),
        "delete-lifecycle": ("deleteBucketLifecycle is NOT supported by this skill. Lifecycle "
                             "management is owned by the dedicated lifecycle skill."),
    }
    print("[F01] REFUSED: %s" % guidance.get(operation, "operation not supported"),
          file=sys.stderr)
    sys.exit(EXIT_FORBIDDEN)


# --------------------------------------
# CLI
# --------------------------------------

HANDLERS = {
    # read-only
    "get-storage-policy": op_get_storage_policy,
    "get-quota": op_get_quota,
    "get-acl": op_get_acl,
    "get-policy": op_get_policy,
    "get-versioning": op_get_versioning,
    "get-tagging": op_get_tagging,
    "get-logging": op_get_logging,
    "get-encryption": op_get_encryption,
    "get-cors": op_get_cors,
    "get-notification": op_get_notification,
    "get-custom-domain": op_get_custom_domain,
    "get-replication": op_get_replication,
    "get-inventory": op_get_inventory,
    "list-inventory": op_list_inventory,
    "get-direct-cold-access": op_get_direct_cold_access,
    "get-dis-policy": op_get_dis_policy,
    "get-compress-policy": op_get_compress_policy,
    # mutating (require --yes)
    "set-storage-policy": op_set_storage_policy,
    "set-quota": op_set_quota,
    "set-tagging": op_set_tagging,
    "delete-tagging": op_delete_tagging,
    "set-logging": op_set_logging,
    "set-encryption": op_set_encryption,
    "delete-encryption": op_delete_encryption,
    "set-cors": op_set_cors,
    "delete-cors": op_delete_cors,
    "set-notification": op_set_notification,
    "set-custom-domain": op_set_custom_domain,
    "delete-custom-domain": op_delete_custom_domain,
    "set-replication": op_set_replication,
    "delete-replication": op_delete_replication,
    "set-inventory": op_set_inventory,
    "delete-inventory": op_delete_inventory,
    "set-versioning": op_set_versioning,
    "set-direct-cold-access": op_set_direct_cold_access,
    "delete-direct-cold-access": op_delete_direct_cold_access,
    "set-dis-policy": op_set_dis_policy,
    "delete-dis-policy": op_delete_dis_policy,
    "set-compress-policy": op_set_compress_policy,
    "delete-compress-policy": op_delete_compress_policy,
    # forbidden (guarded)
    "set-acl": None,
    "set-policy": None,
    "set-lifecycle": None,
    "get-lifecycle": None,
    "delete-lifecycle": None,
}


def build_parser():
    p = argparse.ArgumentParser(
        prog="obs_bucket_config.py",
        description="Manage OBS bucket configuration via esdk-obs-python. "
                    "Refuses ACL/policy mutation and lifecycle operations.")
    p.add_argument("operation", choices=sorted(HANDLERS.keys()),
                    help="operation to execute (see SKILL.md for details)")
    p.add_argument("--bucket", required=True, help="target bucket name")
    p.add_argument("--endpoint", help="OBS endpoint override (e.g. obs.cn-north-4.myhuaweicloud.com)")
    p.add_argument("--config", help="JSON config file with access_key/secret_key/endpoint")
    p.add_argument("--yes", action="store_true",
                   help="confirm a mutating operation (required for set-/delete-*)")
    # operation-specific params
    p.add_argument("--storage-class", help="set-storage-policy: STANDARD/WARM/COLD")
    p.add_argument("--quota", type=int, help="set-quota: bytes (0 = unlimited)")
    p.add_argument("--tags", help="set-tagging: key1=value1,key2=value2")
    p.add_argument("--target-bucket", help="set-logging: target bucket for logs")
    p.add_argument("--target-prefix", help="set-logging: target prefix for logs")
    p.add_argument("--algorithm", help="set-encryption: kms or aes256")
    p.add_argument("--kms-key-id", help="set-encryption: OPTIONAL KMS key ID (kms only); "
                                        "omit to use the account default KMS key")
    p.add_argument("--cors-rules", help="set-cors: JSON array of CORS rules")
    p.add_argument("--notification-config", help="set-notification: JSON config")
    p.add_argument("--domain", help="custom domain name (set/delete-custom-domain)")
    p.add_argument("--replication-config", help="set-replication: JSON config")
    p.add_argument("--inventory-id", help="inventory configuration ID")
    p.add_argument("--inventory-config", help="set-inventory: JSON config")
    p.add_argument("--versioning-status",
                   help="set-versioning: Enabled or Suspended")
    p.add_argument("--direct-cold-status",
                   help="set-direct-cold-access: Enabled or Disabled")
    p.add_argument("--dis-policy",
                   help='set-dis-policy: JSON object {"rules": [...]} (1-10 rules; '
                        'each rule requires id/stream/project/events/agency, '
                        'optional prefix/suffix)')
    p.add_argument("--compress-rules",
                   help="set-compress-policy: JSON array of rules (1-10 rules; each rule "
                        "requires id/project/agency/events/suffix/overwrite/policytype, "
                        "optional prefix/decompresspath; suffix must be .zip, "
                        "overwrite in {0,1,2}, policytype must be decompress)")
    return p


def main():
    args = build_parser().parse_args()

    if args.operation in FORBIDDEN_OPERATIONS:
        refuse_forbidden(args.operation)

    if args.operation in MUTATING_OPERATIONS and not args.yes:
        print("[F02] '%s' is a mutating operation and was NOT executed.\n"
              "SAFETY RULE: --yes represents the END USER's approval, not the agent's. "
              "Do NOT simply re-run with --yes on your own. Instead: present the intended "
              "change (bucket, item, old value -> new value) to the user, wait for their "
              "explicit confirmation, and only then re-run with --yes." % args.operation,
              file=sys.stderr)
        sys.exit(EXIT_FORBIDDEN)

    ak, sk, endpoint = load_credentials(args)
    client = build_client(ak, sk, endpoint)
    try:
        HANDLERS[args.operation](client, args)
    finally:
        try:
            client.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
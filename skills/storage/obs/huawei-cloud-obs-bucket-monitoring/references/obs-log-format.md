# OBS Bucket Log Format & Parsing Rules (F6)

Source: OBS best practice obs_05_2400 (LTS parsing of bucket logs) and user
manual obs_03_0329 (bucket logging). The log line is Nginx-like:

```text
$BucketOwner $BucketName [$time_local] $RemoteIP $Requester $RequestID $Operation $Key "$Request-URI" $HTTPStatus $ErrorCode $BytesSent $ObjectSize $TotalTime $Turn-AroundTime "$Referer" "$User-Agent" $VersionID $STSLogUrn $StorageClass $TargetStorageClass "$DentryName" $IAMUserID $AccessKeyID
```

## Field semantics

| Field | Meaning |
|-------|---------|
| `$RemoteIP` | Client IP of the request — the key field for F6 anomaly analysis |
| `$Operation` | OBS operation (e.g. GET.OBJECT, PUT.OBJECT, GET.BUCKET_LIST) |
| `$HTTPStatus` | HTTP status code (4xx/5xx counts indicate probing or failures) |
| `$ErrorCode` | OBS error code when the request failed |
| `$Requester` | IAM user / account that made the request (`Anonymous` for unauthenticated) |
| `$BytesSent` / `$ObjectSize` | Traffic volume and object size in bytes |
| `$TotalTime` / `$Turn-AroundTime` | Latency in ms (performance analysis) |
| `$User-Agent` | Client identity — scripted abuse often shows curl/python UA |
| `$IAMUserID` / `$AccessKeyID` | Identity of the requester (audit correlation with CTS F4) |

## Log file naming & location

Log objects are delivered to `targetBucket` under `targetPrefix` (configured in
F3), named like `{targetPrefix}{sourceBucketName}/yyyy/mm/dd/hh/data(n).txt`
(delivery has minutes-level latency; see obs_03_0329).

## Parsing rules (implemented in scripts/obs_bucket_log_analyzer.py)

1. Each line is matched against a regex derived from the format above.
2. Lines that do not match are counted as `unparsable_lines` and skipped —
   the script never crashes on a malformed line.
3. **Reliability rule**: if `unparsable_lines / records` exceeds ~20%, treat
   the whole analysis as unreliable — the log format likely changed. Verify
   against a raw log object manually before reporting conclusions.
4. Status filtering: `--status-filter 4xx,5xx` keeps only error responses;
   exact codes (`403,404`) are also accepted.

## Anomaly heuristics (Remote-IP distribution)

| Signal | Interpretation |
|--------|---------------|
| `error_rate_pct >= 50` with `requests >= 10` | Probing / credential stuffing / broken client |
| Single IP share > 50% of all requests | Potential scraping or hotlinking |
| Public IP with high 5xx rate | May indicate service abuse or client misconfiguration |
| `Requester = Anonymous` + 4xx spikes | Unauthenticated scanning (consider anti-hotlinking / BPA) |

Suggested response for confirmed malicious access (out of scope for this
skill's automation, documented for the agent): enable Referer anti-hotlinking,
bucket policy Deny by IP, or Block Public Access — see the OBS security-audit
skill for those configurations.

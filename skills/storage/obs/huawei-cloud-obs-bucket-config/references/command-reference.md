# OBS Bucket Config — Command Reference

Per-operation command examples for `scripts/obs_bucket_config.py`. All placeholders (`{bucket}` etc.) must be replaced with real values. Mutating operations (set-*/delete-*) require `--yes` after explicit user approval.

### Storage Class

```bash
# Query bucket storage class
python3 scripts/obs_bucket_config.py get-storage-policy --bucket {bucket}

# Set bucket storage class (STANDARD / WARM / COLD) — requires --yes
python3 scripts/obs_bucket_config.py set-storage-policy --bucket {bucket} --storage-class WARM --yes
```

### Quota

```bash
# Query bucket quota (bytes; 0 = unlimited)
python3 scripts/obs_bucket_config.py get-quota --bucket {bucket}

# Set bucket quota to 10 GiB — requires --yes
python3 scripts/obs_bucket_config.py set-quota --bucket {bucket} --quota 10737418240 --yes
```

### Tagging

```bash
# Query bucket tags
python3 scripts/obs_bucket_config.py get-tagging --bucket {bucket}

# Set bucket tags (key=value pairs, comma separated) — requires --yes
python3 scripts/obs_bucket_config.py set-tagging --bucket {bucket} --tags env=test,owner=ops --yes

# Delete all bucket tags — requires --yes
python3 scripts/obs_bucket_config.py delete-tagging --bucket {bucket} --yes
```

### Logging

```bash
# Query bucket logging configuration
python3 scripts/obs_bucket_config.py get-logging --bucket {bucket}

# Enable access logging to a target bucket — requires --yes
# (the script grants the LogDelivery group WRITE + READ_ACP on the target
#  bucket automatically before enabling, as required by OBS)
python3 scripts/obs_bucket_config.py set-logging --bucket {bucket} --target-bucket {log-bucket} --target-prefix access-log/ --yes

# Disable bucket logging (set with empty target) — requires --yes
python3 scripts/obs_bucket_config.py set-logging --bucket {bucket} --yes
```

### Encryption

**ask_user guidance for encryption (HARD REQUIREMENT):** when asking the user to choose an encryption method, always provide **three separate options** — never attach an `input_prompt` to the SSE-KMS option itself, because an option with `input_prompt` forces a non-empty text input and the user cannot submit it blank:

- Option 1: `SSE-OBS (AES256)` — no input needed
- Option 2: `SSE-KMS（默认密钥）` — uses the account default KMS key, no input needed, no `input_prompt`
- Option 3: `SSE-KMS（自定义密钥）` — attach `input_prompt: 请输入 KMS key ID` to THIS option only

Do NOT use a single SSE-KMS option with an input_prompt saying "留空使用默认密钥" — an empty input cannot be submitted, so the user is forced to type a key ID.

```bash
# Query bucket default encryption
python3 scripts/obs_bucket_config.py get-encryption --bucket {bucket}

# Enable SSE-KMS default encryption using the account DEFAULT KMS key
# (no --kms-key-id needed; the service falls back to the default master key)
python3 scripts/obs_bucket_config.py set-encryption --bucket {bucket} --algorithm kms --yes

# Enable SSE-KMS with an explicit KMS key — requires --yes
python3 scripts/obs_bucket_config.py set-encryption --bucket {bucket} --algorithm kms --kms-key-id {kms-key-id} --yes

# Enable SSE-OBS (AES256) default encryption — requires --yes
python3 scripts/obs_bucket_config.py set-encryption --bucket {bucket} --algorithm aes256 --yes

# Disable bucket default encryption — requires --yes
python3 scripts/obs_bucket_config.py delete-encryption --bucket {bucket} --yes
```

### CORS

```bash
# Query CORS rules
python3 scripts/obs_bucket_config.py get-cors --bucket {bucket}

# Set CORS rules (JSON array) — requires --yes
# ExposeHeader below is the full open-access list recommended by the official
# BrowserJS SDK guide (obs_24_0201) so browser clients can read all common
# OBS response headers (ETag, versioning, storage-class, restore, etc.).
python3 scripts/obs_bucket_config.py set-cors --bucket {bucket} --cors-rules '[{"allowedOrigin":["*"],"allowedMethod":["GET","PUT","POST","DELETE","HEAD"],"allowedHeader":["*"],"maxAgeSeconds":3600,"exposeHeader":["ETag","x-obs-request-id","x-obs-api","Content-Type","Content-Length","Cache-Control","Content-Disposition","Content-Encoding","Content-Language","Expires","x-obs-id-2","x-reserved-indicator","x-obs-version-id","x-obs-copy-source-version-id","x-obs-storage-class","x-obs-delete-marker","x-obs-expiration","x-obs-website-redirect-location","x-obs-restore","x-obs-version","x-obs-object-type","x-obs-next-append-position"]}]' --yes

# Delete all CORS rules — requires --yes
python3 scripts/obs_bucket_config.py delete-cors --bucket {bucket} --yes
```

### Event Notifications

```bash
# Query notification configuration
python3 scripts/obs_bucket_config.py get-notification --bucket {bucket}

# Set SMN topic notification — requires --yes
python3 scripts/obs_bucket_config.py set-notification --bucket {bucket} --notification-config '{"topicConfigurations":[{"topic":"smn:cn-north-4:project-id:smn_topic_name","events":["ObjectCreated:*"]}],"functionGraphConfigurations":[]}' --yes
```

### Custom Domain

```bash
# Query bound custom domains
python3 scripts/obs_bucket_config.py get-custom-domain --bucket {bucket}

# Bind a custom domain — requires --yes
python3 scripts/obs_bucket_config.py set-custom-domain --bucket {bucket} --domain www.example.com --yes

# Unbind a custom domain — requires --yes
python3 scripts/obs_bucket_config.py delete-custom-domain --bucket {bucket} --domain www.example.com --yes
```

### Cross-Region Replication

```bash
# Query replication configuration
python3 scripts/obs_bucket_config.py get-replication --bucket {bucket}

# Set replication rule — requires --yes
# MANDATORY: "agency" is required by the server (400 "The agency must be valid and created by source bucket owner" if missing).
# Collect the agency name from the user in Phase A (first parameter-confirmation round), NOT after a failed attempt.
python3 scripts/obs_bucket_config.py set-replication --bucket {bucket} --replication-config '{"rules":[{"prefix":"","targetBucket":"target-bucket-name","targetDomain":"target-domain-id"}],"agency":"your-replication-agency"}' --yes

# Delete replication configuration — requires --yes
python3 scripts/obs_bucket_config.py delete-replication --bucket {bucket} --yes
```

**Replication ask_user guidance (HARD REQUIREMENT)**: When configuring cross-region replication, the Phase A parameter-collection questionnaire MUST include the agency name (an IAM delegation created by the source bucket owner that grants OBS read/write access to the target bucket). Do NOT attempt set-replication without an agency and only ask after the server rejects the request — the agency is a mandatory parameter, collect it upfront together with target bucket / target domain / prefix.

### Bucket Inventory

```bash
# List inventory configurations
python3 scripts/obs_bucket_config.py list-inventory --bucket {bucket}

# Query one inventory configuration by id
python3 scripts/obs_bucket_config.py get-inventory --bucket {bucket} --inventory-id {id}

# Set an inventory configuration — requires --yes
python3 scripts/obs_bucket_config.py set-inventory --bucket {bucket} --inventory-id test-inv --inventory-config '{"frequency":"Daily","destinationBucket":"dest-bucket","prefix":"","includedObjectVersions":"All","optionalFields":["Size","LastModified"]}' --yes

# Delete an inventory configuration — requires --yes
python3 scripts/obs_bucket_config.py delete-inventory --bucket {bucket} --inventory-id test-inv --yes
```

### Versioning

```bash
# Query versioning status (read-only)
python3 scripts/obs_bucket_config.py get-versioning --bucket {bucket}

# Enable / suspend versioning — requires --yes
python3 scripts/obs_bucket_config.py set-versioning --bucket {bucket} --versioning-status Enabled --yes
python3 scripts/obs_bucket_config.py set-versioning --bucket {bucket} --versioning-status Suspended --yes
```

### Archive Direct Read (归档直读)

```bash
# Query archive direct read status (read-only)
python3 scripts/obs_bucket_config.py get-direct-cold-access --bucket {bucket}

# Enable archive direct read — requires --yes
# NOTE: once enabled, ARCHIVE objects can be read WITHOUT restore, but reading
# unrestored archive objects incurs EXTRA billing — always warn the user.
python3 scripts/obs_bucket_config.py set-direct-cold-access --bucket {bucket} --direct-cold-status Enabled --yes

# Disable archive direct read — requires --yes
python3 scripts/obs_bucket_config.py set-direct-cold-access --bucket {bucket} --direct-cold-status Disabled --yes

# Delete archive direct read configuration — requires --yes
python3 scripts/obs_bucket_config.py delete-direct-cold-access --bucket {bucket} --yes
```

### DIS Notification Policy

```bash
# Query DIS notification policy (read-only)
python3 scripts/obs_bucket_config.py get-dis-policy --bucket {bucket}

# Set DIS notification policy — requires --yes
# rules: 1-10 rules; each rule requires id/stream/project/events/agency (prefix/suffix optional).
# Requires Tenant Administrator permission; new rules take effect within ~5 minutes.
python3 scripts/obs_bucket_config.py set-dis-policy --bucket {bucket} --dis-policy '{"rules": [{"id": "rule-1", "stream": "your-dis-stream", "project": "your-project-id", "events": ["ObjectCreated:*"], "agency": "your-agency", "prefix": "test/", "suffix": ".txt"}]}' --yes

# Delete DIS notification policy — requires --yes
python3 scripts/obs_bucket_config.py delete-dis-policy --bucket {bucket} --yes
```

### Online Decompression Policy (在线解压, ZIP)

```bash
# Query online decompression policy (read-only)
python3 scripts/obs_bucket_config.py get-compress-policy --bucket {bucket}

# Set online decompression policy — requires --yes
# rules: 1-10 rules; suffix only supports .zip; overwrite: 0=skip, 1=rename by CRC32, 2=overwrite;
# policytype only supports decompress; decompresspath must end with '/' and not start with '/'.
python3 scripts/obs_bucket_config.py set-compress-policy --bucket {bucket} --compress-rules '[{"id": "rule-1", "project": "your-project-id", "agency": "your-agency", "events": ["ObjectCreated:*"], "prefix": "zip/", "suffix": ".zip", "overwrite": 0, "decompresspath": "decompressed/", "policytype": "decompress"}]' --yes

# Delete online decompression policy — requires --yes
python3 scripts/obs_bucket_config.py delete-compress-policy --bucket {bucket} --yes
```


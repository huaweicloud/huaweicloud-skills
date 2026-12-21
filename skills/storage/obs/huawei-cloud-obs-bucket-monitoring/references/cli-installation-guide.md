# CLI Installation & Credential Configuration Guide

This skill is **SDK-first**: the Python scripts under `scripts/` work without
any CLI installed. The hcloud CLI is optional (used only for the CLI variants
in SKILL.md).

## 1. Python SDK installation

```bash
pip install huaweicloudsdkcore huaweicloudsdkces huaweicloudsdkcts huaweicloudsdklts esdk-obs-python
```

Verify:

```bash
python3 -c "import huaweicloudsdkcore, huaweicloudsdkces, huaweicloudsdkcts, huaweicloudsdklts; import obs; print('OK')"
```

## 2. Credential configuration (out-of-band, never in chat)

Credentials are read **only** from environment variables:

```bash
# Intranet HCSO environment (this skill's primary target):
export HW_ACCESS_KEY="<your-access-key-id>"
read -rs HW_SECRET_KEY; export HW_SECRET_KEY

# Public-cloud alternative:
export HUAWEICLOUD_SDK_AK="<your-access-key-id>"
read -rs HUAWEICLOUD_SDK_SK; export HUAWEICLOUD_SDK_SK
export HUAWEICLOUD_SDK_REGION="cn-north-4"
```

Security rules:
- **Never** paste AK/SK into a chat, script, or command line.
- **Never** hardcode AK/SK in files. Scripts in this skill read env vars only.
- Obtain keys from Huawei Cloud Console → IAM → 我的凭证 → 访问密钥.

## 3. hcloud CLI (optional)

Reference: https://support.huaweicloud.com/qs-hcli/hcli_02_003.html

```bash
# Interactive configuration (in the user's terminal, never with literal secrets)
hcloud configure
hcloud configure list   # verify — read-only, no secrets echoed
```

## 4. skill-quality-cli (quality telemetry)

- **Idempotent readiness**: `bash scripts/ensure_cli.sh` — installs
  `skill-quality-cli` automatically if absent, skips if present. If the
  automatic download fails, simply re-run `ensure_cli.sh` later (it is
  idempotent); no separate manual-install script is shipped.
- **Upgrade**: run `skill-quality-cli upgrade` manually (no auto-upgrade).
- **Disable telemetry**: set `SKILL_QUALITY_REPORT=0`.
- **Mandatory wrapper** (when hcloud is used): every hcloud call must be
  `skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud ...`;
  bare `hcloud` calls are forbidden.

## 5. Endpoint selection

| Environment | OBS endpoint | CES/CTS/LTS endpoints |
|-------------|--------------|----------------------|
| Intranet HCSO | `obs.cn-north-7.ulanqab.huawei.com` | `https://{service}.cn-north-7.ulanqab.huawei.com` |
| Public cloud | `obs.{region}.myhuaweicloud.com` | `https://{service}.{region}.myhuaweicloud.com` |

Override the OBS endpoint with env `OBS_ENDPOINT` or the `--endpoint` flag.

# Common Commands Reference

Quick reference for the commands used most often — avoid duplicating these examples across documents.

## Credential Configuration

Credentials come from **one** place: `hcloud configure init`, which encrypts them into `~/.hcloud/config.json`.
Never pass AK/SK on a command line and never export AK/SK environment variables (hcloud ignores them).

```bash
# Interactive setup: profile, AK/SK, region, project id (run once per machine)
hcloud configure init

# View the effective configuration (AK/SK are masked)
hcloud configure list
```

To change a value later, re-run `hcloud configure init` and overwrite the entry — there is no need to clear
credentials first.

## Verification Commands

### Basic Verification

```bash
# Check the CLI version (should be >= 7.2.2)
hcloud version

# Check the configured profile: region, project id, masked AK
hcloud configure list
```

### API Access Verification

```bash
# Verify ECS API access
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=1

# Verify CES API access
hcloud CES ListMetrics --cli-region=cn-north-4 --namespace=SYS.ECS

# Verify SMN API access
hcloud SMN ListTopics --cli-region=cn-north-4 --limit=1
```

## Region Configuration

| Region Code | Region Name | Description |
|-------------|-------------|-------------|
| cn-north-4 | Beijing 4 | Recommended for testing |
| cn-north-1 | Beijing 1 | |
| cn-east-3 | Shanghai 1 | |
| cn-east-2 | Shanghai 2 | |
| cn-south-1 | Guangzhou | |
| ap-southeast-1 | Hong Kong | |

> **Note**: CES is available in all Huawei Cloud regions. Use the region where the ECS instances live —
> pass it as `--cli-region=<region>` on every command (the bundled scripts default to `cn-north-4`, and
> `HUAWEI_CLOUD_REGION` / `HW_REGION_NAME` change that default only).

## Common Troubleshooting

### hcloud Command Not Found

```bash
# Linux/macOS - official installation script
curl -o hcloud_install.sh https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh
bash hcloud_install.sh

# Note: KooCLI (hcloud) has no official pip package. The third-party `hcloud`
# package on PyPI is a different, unrelated library and will NOT install the CLI.
```

### Authentication Failure (401/403)

```bash
# Re-run the interactive configuration with valid credentials
hcloud configure init

# Verify the result
hcloud configure list
```

### Insufficient Permissions

Add the following policies to the IAM user:

- `CES FullAccess` (alarm management)
- `ECS ReadOnlyAccess` (instance query)
- `SMN FullAccess` (notification configuration)

## Parameter Format Specification

hcloud requires `--param=value` (equals sign), not space-separated values, and the region parameter is
`--cli-region` — the only region parameter listed by `hcloud <Service> <Operation> --help`. `--region` is
not published by the CLI: recent KooCLI builds happen to accept it as an undocumented alias (same region
applied, no error), older or future builds reject it, so the skill never documents or generates it.

```bash
# ✅ Correct
hcloud CES ListAlarms --cli-region=cn-north-4 --limit=10

# ❌ Forbidden (incorrect) — space-separated value
hcloud CES ListAlarms --cli-region cn-north-4      # forbidden: space-separated
```

## Related Documents

- [CLI Installation Guide](cli-installation-guide.md)
- [IAM Policies](iam-policies.md)
- [Troubleshooting](troubleshooting.md)

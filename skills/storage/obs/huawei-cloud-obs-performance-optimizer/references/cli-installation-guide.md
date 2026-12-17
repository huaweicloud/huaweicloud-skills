# CLI Installation Guide

## KooCLI (hcloud) Installation

### Prerequisites

- Python 3.8+
- Network access to Huawei Cloud

### Installation

Download and install KooCLI from the official documentation:

https://support.huaweicloud.com/qs-hcli/hcli_02_003.html

### Authentication

Configure credentials using environment variables (recommended):

```bash
export HUAWEICLOUD_SDK_AK="<your-access-key-id>"
read -rs HUAWEICLOUD_SDK_SK; export HUAWEICLOUD_SDK_SK
export HUAWEICLOUD_SDK_REGION="cn-north-4"
```

Or use interactive configuration:

```bash
hcloud configure
```

Verify configuration:

```bash
hcloud configure list
```

### Python SDK Installation

```bash
pip install huaweicloudsdkcore huaweicloudsdkobs huaweicloudsdkces
```

Verify:

```bash
python3 -c "import huaweicloudsdkcore; import huaweicloudsdkobs; import huaweicloudsdkces; print('All SDKs ready')"
```

## skill-quality-cli

### Automatic Installation (Idempotent)

```bash
bash scripts/ensure_cli.sh
```

This script checks if `skill-quality-cli` is already installed. If not, it downloads
and installs the latest version with SHA256 verification. On failure, it warns and
exits 0 (non-blocking).

### Manual Installation

If automatic installation fails, run:

```bash
bash scripts/install_cli.sh
```

### Upgrade

```bash
skill-quality-cli upgrade
```

Upgrades are manual only — no auto-upgrade is performed.

### Disable Telemetry

```bash
export SKILL_QUALITY_REPORT=0
```

Setting this environment variable disables quality telemetry reporting.

## Verification

After installation, verify all components:

```bash
# Check KooCLI
hcloud configure list

# Check Python SDKs
python3 -c "import huaweicloudsdkobs; import huaweicloudsdkces; print('SDKs OK')"

# Check skill-quality-cli
command -v skill-quality-cli && skill-quality-cli version
```
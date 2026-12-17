# Huawei Cloud CLI (KooCLI) Installation Guide

## Prerequisites

- Linux / macOS (Windows via WSL or the official Windows installer)
- `curl`, `bash`
- Internet access to the official KooCLI download host

## Installation Steps

### Step 1: Install KooCLI

KooCLI (`hcloud`) has **no official pip package** — the PyPI `hcloud` project is an unrelated library.
Install it with the official script:

```bash
curl -o hcloud_install.sh https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh
bash hcloud_install.sh
```

### Step 2: Verify the Installation

```bash
hcloud version
```

Expected output:

```
Current KooCLI version: 7.3.12
```

Any version >= 7.2.2 works with this skill. Re-running the install script upgrades in place.

### Step 3: Configure Credentials

```bash
hcloud configure init
```

Follow the prompts:

1. **Profile Name**: `default` (press Enter)
2. **AK (Access Key ID)**: enter your AK
3. **SK (Secret Access Key)**: enter your SK
4. **Region**: `cn-north-4` (or your preferred region)
5. **Project ID**: auto-detected or entered manually

Credentials are encrypted into `~/.hcloud/config.json`. This is the **only** credential source hcloud
reads — do not pass `--cli-access-key` / `--cli-secret-key` on command lines, and do not export AK/SK
environment variables (they are silently ignored).

### Step 4: Verify the Configuration

```bash
hcloud configure list
```

The output shows the profile, region and project id with masked AK/SK.

## Troubleshooting

### Issue 1: `hcloud: command not found`

**Solution**: check whether the install script put the binary on your PATH:

```bash
which hcloud
```

If it is missing, re-run the installation script from Step 1 (it is idempotent).

### Issue 2: 403 Forbidden

**Solution**: check the IAM permissions — the user needs:

- `CES FullAccess`
- `SMN FullAccess`
- `ECS ReadOnlyAccess`

### Issue 3: Invalid AK/SK

**Solution**:

1. Log in to the Huawei Cloud console
2. Go to "My Credentials" → "Access Keys"
3. Verify the AK/SK pair, or create a new one
4. Re-run `hcloud configure init` with the valid pair

## Security Best Practices

- ✅ **Never** hardcode AK/SK in scripts or configuration files
- ✅ Use `hcloud configure init` — credentials are encrypted at rest
- ✅ Rotate AK/SK in IAM when a machine is decommissioned
- ❌ **Do not** pass AK/SK on a command line (shell history, process list)
- ❌ **Do not** export AK/SK environment variables — hcloud ignores them
- ❌ **Do not** share AK/SK in chat, emails, or code repositories

## Related Documents

- [IAM Policies](iam-policies.md)
- [Common Commands](common-commands.md)
- [Troubleshooting](troubleshooting.md)
- [SMN Subscription Guide](smn-subscription-guide.md)
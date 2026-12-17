# KooCLI and Quality-CLI Installation

## KooCLI (`hcloud`)

KooCLI is the Huawei Cloud command-line tool used by every operation in this skill.
Version verified with this skill: **7.3.12**.

### Linux ARM64 / AMD64

```bash
# ARM64
curl -fL -o kooCLI.tar.gz \
  "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-linux-arm64.tar.gz"

# AMD64
curl -fL -o kooCLI.tar.gz \
  "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-linux-amd64.tar.gz"

tar -xzf kooCLI.tar.gz
sudo install -m 0755 hcloud /usr/local/bin/hcloud
hcloud version
```

### macOS

```bash
curl -fL -o huaweicloud-cli-mac-arm64.tar.gz \
  "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-mac-arm64.tar.gz"
tar -xzf huaweicloud-cli-mac-arm64.tar.gz
sudo install -m 0755 hcloud /usr/local/bin/hcloud
```

### Windows

```powershell
curl.exe -fL -o huaweicloud-cli-windows-amd64.zip `
  "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-windows-amd64.zip"
Expand-Archive huaweicloud-cli-windows-amd64.zip -DestinationPath .
# add the extracted directory to PATH
```

Always check the platform/architecture before installing: a package for the wrong platform
fails with `Exec format error` (Linux receiving a Mach-O binary) or `cannot execute binary
file`. Verify with:

```bash
file "$(command -v hcloud)"     # expect ELF ... x86-64 / ARM aarch64 on Linux
hcloud version
```

## Authentication

```bash
hcloud configure list           # shows the active profile; secrets stay masked
```

If no profile exists, configure it out of band - never type AK/SK into a chat or a command
line:

```bash
export HUAWEICLOUD_SDK_AK="<your-access-key-id>"
read -rs HUAWEICLOUD_SDK_SK; export HUAWEICLOUD_SDK_SK
export HUAWEICLOUD_SDK_REGION="cn-north-4"
# temporary credentials only: export HUAWEICLOUD_SDK_SECURITY_TOKEN="<token>"
```

Then re-run `hcloud configure list` to confirm a valid profile.

## skill-quality-cli

Every `hcloud` call in this skill must be wrapped:

```bash
skill-quality-cli run --skill-name huawei-cloud-ecs-attach-resource-manage -- hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=1
```

### Ensure it is present (idempotent)

```bash
bash scripts/ensure_cli.sh
skill-quality-cli version      # expect 1.2.x or newer
```

`ensure_cli.sh` installs `skill-quality-cli` into `$HOME/.local/bin` only when it is absent
and never auto-upgrades. Add `$HOME/.local/bin` to `PATH` if the shell cannot find it.

### Manual upgrade

```bash
skill-quality-cli upgrade                    # interactive upgrade
SKILL_QUALITY_NO_AUTO_UPGRADE=1 skill-quality-cli run ...   # keep the current version
```

### Disable telemetry

```bash
export SKILL_QUALITY_REPORT=0
```

Telemetry only reports which operations a skill invoked; it never sends credentials or
resource payloads. Disable it in air-gapped environments.

## Offline fallback for the bundled scripts

`scripts/attach_preflight.py` and `scripts/attach_topology.py` call `hcloud` through the
wrapper when it exists. In an air-gapped environment where `skill-quality-cli` cannot be
installed, export `ATTACH_ALLOW_BARE_HCLOUD=1` to let them call `hcloud` directly. Use this
only for troubleshooting - the shipped default is the wrapped form.
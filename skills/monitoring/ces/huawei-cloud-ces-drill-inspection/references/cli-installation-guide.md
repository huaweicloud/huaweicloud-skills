# Huawei Cloud KooCLI Installation Guide

## Overview
Huawei Cloud KooCLI (hcloud) is the official Huawei Cloud command-line tool that supports managing 100+ cloud services. This skill uses hcloud to query instance status and CES monitoring metrics across 19 cloud services. This guide provides complete installation, configuration, and verification processes.

## Version Requirements
- **Minimum version**: One major version before the latest major version (e.g., if current is 7.x.x, then not lower than 6.x.x)
- **Latest version**: Refer to https://support.huaweicloud.com/wtsnew-hcli/index.html
- **Verification command**: `hcloud version`
- **Update command**: `hcloud update`

## Quick Installation (All Platforms)

### Official Installer

The official KooCLI installer is published on the KooCLI download page
(https://support.huaweicloud.com/qs-hcli/hcli_02_002.html). Fetch it and run it as two separate steps so
the script can be reviewed before it executes — never pipe a remote script straight into a shell.

```bash
# 1) Fetch the installer (nothing is executed by this step)
curl -LO https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh

# 2) Review it, then run it explicitly
less hcloud_install.sh
bash ./hcloud_install.sh

# Non-interactive run, once the review above is done (accepts the installer defaults)
bash ./hcloud_install.sh -y
```

### Verify Installation
```bash
# Check version
hcloud version
# Expected output: Current KooCLI version: 7.2.2

# Check help
hcloud --help
```

## Installation Methods for Each Platform

### 1. Linux Systems

#### Detect System Architecture
```bash
echo $HOSTTYPE
# x86_64: AMD 64-bit system
# aarch64: ARM 64-bit system
```

#### Step-by-step Installation
```bash
# AMD 64-bit system
curl -LO "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-linux-amd64.tar.gz"
tar -zxvf huaweicloud-cli-linux-amd64.tar.gz
sudo mv hcloud /usr/local/bin/

# ARM 64-bit system
curl -LO "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-linux-arm64.tar.gz"
tar -zxvf huaweicloud-cli-linux-arm64.tar.gz
sudo mv hcloud /usr/local/bin/
```

### 2. macOS Systems

#### Detect System Architecture
```bash
echo $HOSTTYPE
# If empty, use:
uname -a
# x86_64: AMD 64-bit system (Intel chips)
# arm64: ARM 64-bit system (Apple Silicon)
```

#### Step-by-step Installation
```bash
# Intel chips (AMD 64-bit)
curl -LO "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-mac-amd64.tar.gz"
tar -zxvf huaweicloud-cli-mac-amd64.tar.gz
sudo mv hcloud /usr/local/bin/

# Apple Silicon (ARM 64-bit)
curl -LO "https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-mac-arm64.tar.gz"
tar -zxvf huaweicloud-cli-mac-arm64.tar.gz
sudo mv hcloud /usr/local/bin/
```

### 3. Windows Systems

#### Installation Steps
1. Download: https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/huaweicloud-cli-windows-amd64.zip
2. Extract ZIP file to get `hcloud.exe`
3. Add the directory containing `hcloud.exe` to PATH environment variable

#### Verify Installation
```cmd
hcloud version
# Expected output: Current KooCLI version: 7.2.2
```

### 4. Docker Environment

#### Using Official Image
```bash
# Pull and run (--rm=true removes the container on exit)
docker run --rm=true -it swr.cn-north-4.myhuaweicloud.com/huawei-cloud/koocli:latest version
```

#### Custom Image
```dockerfile
FROM swr.cn-north-4.myhuaweicloud.com/huawei-cloud/koocli:latest
WORKDIR /workspace
# The official image already ships hcloud; no remote install script is executed in this build.
ENTRYPOINT ["hcloud"]
```

Build and use:
```bash
# Build image
docker build -t hcloudcli .

# Run command
docker run --rm -it hcloudcli version
```

## Post-installation Configuration

### Auto-completion Configuration
```bash
# Enable auto-completion (idempotent: re-running only rewrites the completion block, no duplicates)
hcloud auto-complete on

# Reload shell configuration
# Bash: source ~/.bashrc
# Zsh: source ~/.zshrc
```

### Multi-environment Configuration

`hcloud configure init` only creates the `default` profile and accepts no profile argument. Additional
profiles are added with `hcloud configure set`; it takes the region and, when needed, the credential
flags (`--cli-access-key` / `--cli-secret-key`) — supply those through your secret-injection wrapper,
never as typed literals on the command line.

```bash
# Add a named profile (one per environment, e.g. dev / test / prod)
hcloud configure set --cli-profile=<profile-name> --cli-region=<region-id>

# View all configurations (secrets masked)
hcloud configure list

# Run a command against a non-default profile
hcloud ECS NovaListServers --cli-profile=<profile-name> --cli-region=cn-north-4

# Or omit the profile to use the default one
hcloud ECS NovaListServers --cli-region=cn-north-4
```

## Troubleshooting

### Common Installation Issues

#### Insufficient Permissions
```bash
# Linux/macOS: run the installer with the privileges needed to write /usr/local/bin
sudo bash ./hcloud_install.sh

# Or install into a user-owned directory (no elevated privileges needed)
bash ./hcloud_install.sh -d ~/.local/bin
```

#### Command Not Found
```bash
# Check PATH
echo $PATH
which hcloud

# Manually add to PATH
export PATH=$PATH:/usr/local/bin
# Or
export PATH=$PATH:$(pwd)
```

#### sha256sum Command Not Found
```bash
# Ubuntu/Debian:
sudo apt-get install coreutils

# CentOS/RHEL:
sudo yum install coreutils

# macOS:
brew install coreutils
```

### Network Issues
```bash
# Test network connection
ping cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com

# Use proxy
export http_proxy=http://proxy:port
export https_proxy=http://proxy:port
```

## Updates and Maintenance

### Update KooCLI
```bash
# Built-in updater (recommended)
hcloud update

# Or download the latest release archive for your platform and replace the binary
# (see "Installation Methods for Each Platform" above)
```

### Uninstall KooCLI

Linux/macOS: delete the `hcloud` binary from the directory you installed it to (e.g. `/usr/local/bin`),
then delete the shared data directory `~/.hcloud/`.

Windows: delete `hcloud.exe`, remove its directory from `PATH`, and delete the shared data directory
`%USERPROFILE%\.hcloud\` — `%USERPROFILE%` resolves to the current user's home directory, so the same
instruction works on any machine.

### Clean Cache

Clear only the cache directory — never its parent `~/.hcloud/`, which also holds your configuration and
credential profiles.

```bash
# Resolve the cache directory first, then delete its contents
CACHE_DIR="$HOME/.hcloud/cache"
find "$CACHE_DIR" -mindepth 1 -delete

# Downloaded installer artifacts are re-downloadable, so they can be deleted as well
rm -f hcloud_install.sh huaweicloud-cli-*.tar.gz huaweicloud-cli-*.zip
```

## Best Practices

### Version Management
- Use fixed versions for production environments
- Use latest versions for test environments
- Record installed version numbers

### Environment Isolation
- Create independent configurations for different environments
- Use environment variables to store sensitive information
- Regularly backup configuration files

### Automated Deployment
```bash
#!/bin/bash
set -e

# Download installation script
curl -sSL https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh -o ./hcloud_install.sh

# Install KooCLI
bash ./hcloud_install.sh -y

# Verify installation
hcloud version
```

### Docker Best Practices
```bash
# Use volume to persist configuration
docker run --rm -it \
  -v ~/.hcloud:/root/.hcloud \
  swr.cn-north-4.myhuaweicloud.com/huawei-cloud/koocli:latest \
  version

# Create alias to simplify usage
alias hcloud-docker='docker run --rm -it -v ~/.hcloud:/root/.hcloud swr.cn-north-4.myhuaweicloud.com/huawei-cloud/koocli:latest'
```

### Version Compatibility
- **KooCLI 7.2.2+**: Supports `--cli-x-project-id` parameter
- **KooCLI 6.2.4+**: Supports `--cli-auth-type` parameter
- **KooCLI 5.3.4+**: Supports SSO configuration parameters

---

**Tip**: This guide provides complete KooCLI installation and configuration processes. Please strictly follow security rules to protect credential security.

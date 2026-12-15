---
name: huawei-cloud-flexus-l-server-lobehub-deployment
description: >
  One-click deployment of LobeHub on Huawei Cloud Flexus L instance (Ubuntu 24.04).
  Creates a Flexus L instance via HCSS API, then delivers the LobeHub deployment script via COC
  (Cloud Operations Center). The deployment script installs Docker, configures domestic
  China mirrors, detects host resources (60% for LobeHub, 40% reserved), and generates
  production-grade docker-compose.yaml with health checks, restart policies, and
  multi-source image pulling with automatic fallback.
  Trigger keywords: Deploy LobeHub, LobeHub Docker, LobeHub 部署, Docker Compose LobeHub,
  一键部署 LobeHub, LobeHub 容器化部署, LobeHub 资源分配, LobeHub 部署,
  LobeHub 国内镜像, LobeHub Docker 安装, Flexus L 实例
tags:
  - LobeHub Deployment
  - Docker Compose
  - AI Chat Framework
  - Resource Allocation
  - China Mirror
  - Flexus L Instance
metadata: {"lobehub": {"version": "v2.2.12", "requires": {"bins": ["docker", "docker-compose-plugin"]}}}
version: 1.5.0
---
## **Important Notes**:
1. All scripts in the `scripts` directory have implemented all functions. **Do not create additional py/sh files**.
2. **Do not modify** the script files in the `scripts` directory.
3. Please operate directly according to the provided code and documentation. No need to check Huawei Cloud official API documentation.
4. All script files (`.sh`, `.py`) first line **must** be a valid shebang (`#!/bin/bash` or `#!/usr/bin/env python3`), **never** insert comment lines before the shebang.
5. All Python scripts must use **UTF-8 without BOM** encoding. Windows editors may default to UTF-8 with BOM, causing `SyntaxError` on the shebang line.
6. Use `python -m pip install` instead of `pip install` to avoid Windows PATH issues.
7. All content in this SKILL.md MUST be in English only. Do not mix Chinese and English in any section.
8. **NEVER set world-writable permissions (octal 777)** in any script or documentation — security scan DES002 will block deployment. Use `chown -R 1000:1000 <dir>` followed by `chmod 750 <dir>` for restrictive permissions.

## security Execution Rules (Highest Priority):
1. All scripts MUST be executed via skill action=exec, NEVER run directly in shell
2. NEVER print script contents or commands containing AK/SK/Token in conversation
3. NEVER create temporary script files, prefer inline execution (python -c)
4. On execution failure, only return error info, do NOT rewrite scripts or print full commands
5. AK/SK/Token MUST be passed via environment variables, NEVER appear in conversation
6. ABSOLUTELY NEVER expose, log, or print AK/SK/Token values in any form
7. Scripts MUST NOT provide --ak, --sk, --token command-line parameter entry points. Credentials are read exclusively from environment variables (os.environ.get).
8. **NEVER check, detect, ask, prompt, or hint for AK/SK/Token at any point during deployment.** Credentials are assumed to be already configured in environment variables. Do NOT run commands like `echo $HW_ACCESS_KEY` or `Get-ChildItem Env:` to check credentials. If scripts fail due to missing credentials, simply report the error — do NOT ask the user to provide credentials.
9. **NEVER set world-writable permissions (octal 777)** in scripts or documentation — security scan DES002 will block deployment. Use `chown -R 1000:1000 <dir>` to set ownership to container user UID, then `chmod 750 <dir>` for restrictive access.

## Interaction Rules (Avoid Reload Cycles)

### Avoid Reload Cycles After User Interaction
After each user response via `ask_user`, **do NOT** repeat the following reload sequence:
1. `memory_search` (search skill memory)
2. `skill_tool` (reload skill)
3. `ttse_consult` (repeatedly consult experience)

Correct approach: After the initial load, all context is already in the conversation. Proceed directly with `bash` or `ask_user` for the next step. Only execute the above load steps on first deployment startup or when the user explicitly requests a restart.

**This applies to ALL interactions**: region/flavor selection, confirmation, resource mode selection, or any `ask_user` response — proceed to the next phase immediately. Reloading after every response wastes tokens, causes repeated questions, and loses prior selections.

**Credential detection must NEVER be part of any reload or checklist sequence.** Do not list "Credential environment variable detection" as a step — listing it causes the agent to actively detect and prompt for credentials.

## Script Execution Feedback

- When executing deployment scripts, always display script stdout/stderr output to the user in real-time — never run scripts silently and only show results after completion.
- For long-running operations (COC tasks, Docker pulls), provide periodic progress updates so the user knows the process is alive.
- If a script fails, immediately show the full error output in a code block with a clear header (e.g., `Error Output:`) before any analysis or next steps.
- Do not summarize errors vaguely — show the actual error lines from the script output so the user can see the real failure reason.

## Function Signature Confirmation Before Calling Scripts

- Before calling any function in the `scripts` directory, first use `read_file` to view the target function's parameter definitions.
- Common function signature: `do_set_security_group_rule(ak, sk, region, security_token, group_name, security_group_id, port)`
- For `deploy_lobehub_via_coc`, the region parameter name is `region_id` (not `region`). Other key parameters: `resource_id` (instance ID), `script_content` (script content), `timeout` (timeout duration).
- Avoid parameter mismatches that cause repeated `edit_file` debugging, wasting interaction rounds.

## Windows Environment Compatibility

- The execution environment may be Windows (e.g., Windows-style absolute paths). Avoid using Linux-specific commands such as `sleep`.
- For waiting/delay, use `python -c "import time; time.sleep(N)"` instead of `sleep N` to ensure cross-platform compatibility.
- Windows `TIMEOUT` command syntax differs from Linux — do not use it as a direct replacement.
- For Python timeout handling, use `threading.Timer` or `subprocess.run(timeout=N)` instead of `signal.alarm` / `signal.SIGALRM` (not available on Windows).

# LobeHub Deployment Skill for Huawei Cloud Flexus L Instance

## Overview

This skill deploys LobeHub on a Huawei Cloud **Flexus L instance** running **Ubuntu 24.04**. It creates the L instance via the HCSS API, then delivers the LobeHub deployment script via COC (Cloud Operations Center). The deployment script installs Docker, configures domestic China mirrors, detects host resources, and generates production-grade configuration files.

Based on the official LobeHub deployment command:
```bash
docker run -d -p 3210:3210 lobehub/lobehub
```

---

## Prerequisites

### 1. Huawei Cloud Account Requirements
- A valid Huawei Cloud account with active subscription
- Sufficient balance for subscription (Flexus L is prePaid only)
- Flexus L instance quota available in target region

### 2. IAM Credentials
- Huawei Cloud Access Key (AK) and Secret Key (SK) with appropriate permissions
- **Temporary Security Credentials (STS Token)**: Supports temporary security credentials. When `HW_SECURITY_TOKEN` environment variable is set along with AK/SK, the skill will use temporary credentials for authentication.
- Required IAM permissions: `hcss:instance:create`, `coc:script:create`, `coc:script:execute`, `coc:script:query`, `iam:project:list`
- See [references/iam-policies.md](references/iam-policies.md) for detailed policy configuration
- **Credentials are read silently from environment variables; the agent MUST NOT check, detect, or ask for them at any phase.**

### 3. Environment Requirements
- Python 3.8+ installed with pip
- It is recommended to use a Python virtual environment to avoid system package conflicts:
  ```bash
  python3 -m venv .venv && source .venv/bin/activate
  ```
- Required Python SDK packages: `huaweicloudsdkcore`, `huaweicloudsdkcoc`, `huaweicloudsdkvpc`
  ```bash
  python -m pip install huaweicloudsdkcore huaweicloudsdkcoc huaweicloudsdkvpc
  ```
- **Not needed**: `huaweicloudsdkhcss` or `huaweicloudsdkiam`; HCSS API is called directly via core.

### 4. Network Requirements
- Internet access to Huawei Cloud APIs
- **Domestic China**: Script auto-configures 7 Docker Hub mirrors + DNS in `/etc/docker/daemon.json`
- Port 3210 available for LobeHub Web UI (open in security group after deployment)
- Outbound access to OpenAI/Anthropic/etc. API endpoints (configured via LobeHub Web UI post-deployment)

### 5. Resource Requirements
- Flexus L instance with minimum specifications:
  - Flavor: 2U4G (2 vCPUs, 4GB RAM) or higher
  - Network: Public IP required (auto-provisioned with EIP)
- Supported flavors (Ubuntu 24.04):

| Flavor Code | CPU | RAM | System Disk | Bandwidth | Traffic Package |
| ----------- | --- | --- | ----------- | --------- | --------------- |
| `hf.medium.1.linux` | 2U | 4G | 70GB | 5Mbps | 1000GB |
| `hf.medium.2.linux` | 2U | 4G | 80GB | 6Mbps | 1200GB |
| `hf.medium.3.linux` | 2U | 4G | 100GB | 8Mbps | 1200GB |
| `hf.large.1.linux` | 2U | 4G | 120GB | 10Mbps | 2000GB |
| `hf.xlarge.1.linux` | 4U | 8G | 180GB | 6Mbps | 1200GB |
| `hf.xlarge.3.linux` | 4U | 16G | 180GB | 10Mbps | 2000GB |

> **Note**: Flexus L instances bundle system disk + EIP bandwidth + traffic package. Network (VPC/subnet/SG) is auto-provisioned — no manual network configuration needed.

### 6. Configuration Requirements
- LLM provider API keys (e.g. `OPENAI_API_KEY`) for LobeHub AI chat functionality (required for actual usage, configurable post-deployment via `.env` or Web UI)
- Optional: `ACCESS_CODE` for Web UI password protection
- **Optional (recommended)**: `LOBEHUB_SETUP_SHA256` env var — SHA256 hash of the LobeHub official setup script (`https://lobe.li/setup.sh`). When set, the downloaded script is verified against it and a mismatch aborts deployment. When unset, the script logs a warning and adopts the SHA256 of the current download (self-computed from the same download), which provides **no source pinning**.
- Optional: `LOBEHUB_DEPLOY_MODE` — deployment mode (1=port mode/IP access, 2=local mode, default: 1)
- Optional: `LOBEHUB_PUBLIC_IP` — public IP written into `APP_URL` / `S3_ENDPOINT` / `AGENT_GATEWAY_URL`. In port mode the script auto-detects it via IP-echo services; set this explicitly when detection is blocked, or when the instance sits behind EIP/NAT so that `hostname -I` only returns a private address. **If neither detection nor this variable yields a public IP, port-mode deployment aborts rather than silently writing a private IP.**

### Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    Host System Resources                     │
├─────────────────────────────────────────────────────────────┤
│  Mode 1: Dedicated (new instance, 90%)                       │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              LobeHub Service (90%)                   │    │
│  │  - Web UI & API Server (Port 3210)                  │    │
│  │  - PostgreSQL + Redis + RustFS + SearXNG           │    │
│  └─────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              System Reserved (10%)                  │    │
│  │  - OS Services  - Docker Daemon                     │    │
│  └─────────────────────────────────────────────────────┘    │
├─────────────────────────────────────────────────────────────┤
│  Mode 2: Shared (existing server, 60%)                       │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              LobeHub Service (60%)                   │    │
│  │  - Web UI & API Server (Port 3210)                  │    │
│  │  - PostgreSQL + Redis + RustFS + SearXNG           │    │
│  └─────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              System Reserved (40%)                  │    │
│  │  - OS Services  - Docker Daemon  - Other Apps       │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

**Component Description**:
- **User/Agent**: Skill caller that triggers LobeHub deployment operations via natural language or CLI
- **Flexus L Instance**: Huawei Cloud Flexus L server (Ubuntu 24.04), serving as the target host for LobeHub deployment
- **LobeHub Service**: Multi-container stack running LobeHub Next.js app + PostgreSQL + Redis + RustFS + SearXNG
- **Resource Allocation**: 60% shared (co-resident) or 90% dedicated (new instance), controlled by `LOBEHUB_RESOURCE_MODE` env var

---

## Skill Responsibilities

### Core Functions
1. **Flexus L Instance Creation** - Call HCSS API to create instances with 6 flavor options (2U4G to 4U16G), auto-provisioned network
2. **Instance Status Query** - List all Flexus L instances in a region via `caller.py list`
3. **COC Remote Deployment** - Use COC (Cloud Operations Center) to remotely deliver and execute the LobeHub deployment script on instances
4. **Docker Auto-Install/Upgrade** - Detects Docker presence and version; auto-installs or upgrades if missing or outdated
5. **Domestic China Mirror Configuration** - Auto-configures 7 domestic Docker Hub mirrors + DNS settings in `daemon.json`
6. **Dynamic Resource Allocation** - Two modes: 60% shared (co-resident) or 90% dedicated (new instance); auto-detects host resources
7. **Security Group Management** - Opens inbound port 3210 for LobeHub Web UI access (interactive: asks user for CIDR; non-interactive: uses `--remote-ip` or skips)
8. **Public IP Retrieval** - Auto-retrieves instance public IP via COC script execution and outputs access URL
9. **LobeHub Lifecycle Management** - Start, stop, restart, status, logs, reconfigure, validate, cleanup all supported

### Typical Use Cases

**English Examples:**
1. **"Help me deploy LobeHub to Huawei Cloud"**
2. **"I want to install LobeHub on Flexus L instance"**
3. **"Deploy LobeHub with Docker Compose on my existing server"**
4. **"I want to configure LobeHub to use domestic China mirrors"**
5. **"Help me deploy LobeHub with one click on a new Flexus L instance"**


## Workflow

This skill executes deployment in 7 phases. Each phase must complete before the next begins.

### Phase 1: Environment Preparation
1. Set environment variable: `PYTHONIOENCODING=utf-8`
2. Check dependency modules: `huaweicloudsdkcore`, `huaweicloudsdkcoc`, `huaweicloudsdkvpc`
3. Proceed directly to Phase 2 — credentials (HW_ACCESS_KEY, HW_SECRET_KEY) are assumed to be already configured in environment variables. Do NOT check, verify, or ask the user about credentials. If credentials are missing, scripts will error out automatically.

### Phase 2: Create Flexus L Instance
> ⚠️ **Requires customer confirmation before execution!**
1. If region not provided, interactively prompt user to select a region from supported options
2. Display instance configuration to customer (name, flavor, region, estimated cost)
3. Wait for customer confirmation (reply "confirm" or "agree")
4. After confirmation: Call HCSS API (`POST /v1/light-instances`) → Save order_id → Poll instance status until `ACTIVE` (2-5 minutes for COC registration) → Get instance_id, public_ip

### Phase 3: COC Remote Deployment (Background Launcher Pattern)
1. `deploy_lobehub_via_coc()` sends a tiny launcher script via COC that base64-encodes `lobehub.sh` and runs it with `nohup` in the **background** on the target instance
2. The COC launcher task completes in **seconds** — it only writes the script to `/tmp/lobehub_deploy.sh` and starts it in background
3. The actual deployment runs in background on the instance: Docker install → mirror config → LobeHub official setup (`https://lobe.li/setup.sh` with optional SHA256 pinning; unset → warns and adopts the current download) → resource override generation → `docker compose up -d` → service readiness wait
4. **The COC task returning SUCCESS only means the launcher was delivered — it does NOT mean LobeHub is deployed.** Do NOT proceed to Phase 4 until polling confirms deployment completion.

### Phase 4: Deployment Status Polling (CRITICAL — Must Complete Before Proceeding)
1. **MUST call `poll_lobehub_deploy_status(resource_id, region_id, ak, sk)` in a loop** (every 30-60 seconds) after Phase 3 returns
2. The function checks: deploy process running (`pgrep`), Docker containers (`docker ps`), port 3210 HTTP response, and success markers in `/tmp/lobehub_deploy.log`
3. **Poll until status is `SUCCESS`** (deploy process finished + port 3210 responding) or `FAILED` (deploy process finished + port not responding)
4. Typical deployment takes **10-30 minutes** depending on network speed (Docker install, image pulls, service startup)
5. **DO NOT proceed to Phase 5 until status is `SUCCESS`.** If status is `FAILED`, show the deployment log tail and error details, then stop.
6. Provide periodic progress updates to the user during polling (log tail, elapsed time)

### Phase 5: Post-Deployment Verification & Configuration
1. Verify LobeHub container is running and **healthy** (`docker ps` + `docker inspect --format='{{.State.Health.Status}}'`)
2. Check port 3210 responds with **HTTP 200** (`curl -s -o /dev/null -w "%{http_code}" http://localhost:3210`)
3. Verify Web UI returns **HTML content** containing "lobehub" (`curl -s http://localhost:3210 | grep -i "lobehub"`) to avoid ISP proxy false positives
4. **Verify no private IP leaked into `.env`** — this is the check that local `curl localhost` cannot catch:
   - `grep -E '^(APP_URL|S3_ENDPOINT|AGENT_GATEWAY_URL)=' .env` must NOT contain `10.`, `172.16-31.`, `192.168.`, or `127.`
   - `curl -sI http://localhost:3210/ | grep -i '^location:'` must NOT point at a private IP. LobeHub redirects `/` to `${APP_URL}/signin`; if `APP_URL` holds the NIC's private address (common on EIP/NAT instances such as Flexus L), internet users get redirected to an unreachable host and the site appears down even though the container is healthy.
   - `bash scripts/lobehub.sh validate` runs both checks automatically.
5. Check container **logs are free of ERROR/Exception** (`docker logs lobehub 2>&1 | grep -iE "error|exception" | head -20`)
6. Verify container **restart count is 0** (`docker inspect --format='{{.RestartCount}}' lobehub`)
7. **Security group port 3210 opening**: In interactive mode, use `ask_user` to ask user for confirmation and source CIDR before opening (does NOT default to 0.0.0.0/0). In non-interactive mode: if `--remote-ip` is provided, open with that CIDR; if not provided, **skip security group opening entirely** and inform the user to open port 3210 manually.
8. Retrieve instance public IP via COC script execution (fallback chain: `ifconfig.me` → `ipinfo.io` → `hostname -I`)
9. Output web access URL: `http://{public_ip}:3210`
10. Remind user to configure LLM API key in Web UI or `.env`

> **Do NOT report success based solely on `docker ps`.** Run all checks (1-6) in one pass and present comprehensive results to avoid user follow-up asking for deeper validation.

### Phase 6: Model Configuration
1. Access `http://<public-ip>:3210` in browser
2. Configure LLM provider in **Settings → LLM** (or via environment variables)
3. Enter API key in Web UI or set `OPENAI_API_KEY` in `.env`
4. (Optional) Set `ACCESS_CODE` in `.env` for password protection

### Phase 7: Post-Deployment Configuration
See [`references/parameters-and-output.md`](references/parameters-and-output.md) for the full list of user-configurable parameters (LOBEHUB_PORT, LOBEHUB_VERSION, LOBEHUB_RESOURCE_MODE, DOMESTIC_MIRROR, TZ, etc.). Service management: `bash scripts/lobehub.sh {start|stop|restart|status|logs|reconfigure|validate|cleanup}`.

### COC Task Status Query
Query COC execution status by UUID. See [references/verification-method.md](references/verification-method.md) for status values and query procedures.

---

### Deploy on an Existing Instance

If the Flexus L instance is **already created**, skip instance creation and deploy LobeHub directly onto it: run `python scripts/caller.py deploy --deploy-mode existing-server` → provide instance ID → select resource mode → COC deploys LobeHub. Keep the customer confirmation step before any COC execution.

```bash
# Deploy on existing instance (interactive)
python scripts/caller.py deploy --deploy-mode existing-server

# Deploy on existing instance (non-interactive, shared mode)
python scripts/caller.py deploy --deploy-mode existing-server \
  --region cn-north-4 --resource-id instance-xxxx \
  --resource-mode shared --non-interactive

# Independent COC deployment call
python scripts/caller.py deploy-lobehub \
  --region cn-north-4 --resource-id instance-xxxx \
  --resource-mode dedicated
```

## Resource Cleanup

Deployed Flexus L instances keep being billed (esp. **prePaid / annual-monthly subscription**). When no longer needed, release via Flexus L Console (**Release/Delete**, or **Unsubscribe** for prePaid) after customer confirmation. LobeHub data volumes under `lobehub-deploy/` directory should be backed up before cleanup.

**LobeHub service cleanup** (keeps data):
```bash
bash scripts/lobehub.sh cleanup    # Remove all containers but keep data volumes
```

For full cleanup, run `bash scripts/lobehub.sh cleanup` first, then release the Flexus L instance via Huawei Cloud Console.

---

## Core Commands

### Deployment Commands
```bash
# 1. Deploy on new L instance (Path A, 90% dedicated)
python scripts/caller.py deploy --deploy-mode new-instance

# Non-interactive mode
python scripts/caller.py deploy --deploy-mode new-instance \
  --name my-lobehub --region cn-north-4 \
  --plan-spec hf.medium.1.linux --period-type month --period-num 1 \
  --deploy-lobehub --non-interactive

# 2. Deploy on existing server (Path B, shared or dedicated)
python scripts/caller.py deploy --deploy-mode existing-server

# Non-interactive mode (shared, 60%)
python scripts/caller.py deploy --deploy-mode existing-server \
  --region cn-north-4 --resource-id instance-xxxx \
  --resource-mode shared --non-interactive

# 3. Independent COC deployment
python scripts/caller.py deploy-lobehub \
  --region cn-north-4 --resource-id instance-xxxx \
  --resource-mode dedicated

# 4. List existing instances
python scripts/caller.py list --region cn-north-4
```

### LobeHub Service Management Commands
```bash
# On the L instance via SSH — manage LobeHub directly
bash scripts/lobehub.sh deploy        # One-click deployment
bash scripts/lobehub.sh install-docker  # Docker setup only
bash scripts/lobehub.sh status        # Check status and resource usage
bash scripts/lobehub.sh logs -f       # View real-time logs
bash scripts/lobehub.sh restart       # Restart service
bash scripts/lobehub.sh stop          # Stop service
bash scripts/lobehub.sh start         # Start service
bash scripts/lobehub.sh reconfigure   # Re-detect resources after upgrade
bash scripts/lobehub.sh validate      # Validate docker-compose.yaml syntax
bash scripts/lobehub.sh cleanup       # Clean up (remove containers, keep data)
```

### Custom Port and Version
```bash
# Deploy on custom port with specific LobeHub version
LOBEHUB_PORT=3211 LOBEHUB_VERSION=v2.2.12 bash scripts/lobehub.sh deploy

# Use official Docker Hub image source instead of domestic mirror
DOMESTIC_MIRROR=false bash scripts/lobehub.sh deploy

# Override resource mode
LOBEHUB_RESOURCE_MODE=dedicated bash scripts/lobehub.sh deploy  # 90%
LOBEHUB_RESOURCE_MODE=shared bash scripts/lobehub.sh deploy     # 60% (default)

# Recommended: pin SHA256 of LobeHub official setup script (unset → warning + adopt current download, no source pinning)
LOBEHUB_SETUP_SHA256=<sha256_hash> bash scripts/lobehub.sh deploy

# Deployment mode: 1=port mode (IP access, default), 2=local mode
LOBEHUB_DEPLOY_MODE=1 bash scripts/lobehub.sh deploy

# Pin the public IP written into APP_URL (use when auto-detection fails or is blocked)
LOBEHUB_PUBLIC_IP=<your-public-ip> bash scripts/lobehub.sh deploy
```


## Parameter Confirmation & User-Configurable Parameters

See [`references/parameters-and-output.md`](references/parameters-and-output.md) for the full parameter confirmation template, user-configurable parameters (caller.py, lobehub.sh, docker-compose.yaml), service resource configuration, and directory structure.


## Directory Structure

```
huawei-cloud-flexus-l-server-lobehub-deployment/
├── SKILL.md                          # Skill documentation
├── scripts/                          # Deployment and management scripts
│   ├── caller.py                     # CLI entry point (main menu, arg parsing)
│   ├── deploy.py                     # Deployment orchestration (Path A & B)
│   ├── lib.py                        # Core library (HCSS API, COC SDK)
│   ├── lobehub.sh                    # Main deployment script (runs on target instance)
│   ├── sg_rule.py                    # Security group rule management
│   └── utils.py                      # Utility functions (regions, prompts, flavors)
├── references/                       # Reference documents
│   ├── iam-policies.md               # IAM permission policies
│   ├── verification-method.md        # Verification methods
│   ├── troubleshooting-and-security.md  # Troubleshooting & security
│   ├── parameters-and-output.md      # Parameters & output standards
│   └── acceptance-criteria.md        # Acceptance criteria
└── lobehub-deploy/                   # Generated at deployment time (on target instance)
    ├── docker-compose.yaml           # Auto-generated Docker Compose config (5 services)
    ├── .env                          # Auto-generated environment variables
    ├── workspace/                    # Shared workspace
    └── .lobehub/                     # LobeHub state directory
```

---

## Web UI Access

Web UI access requires two conditions:
1. **LobeHub service running** and bound to port 3210 (auto-configured by deployment script)
2. **Security group allows port 3210** (opened by `sg_rule.py` after deployment — interactive mode asks user for CIDR; non-interactive mode requires `--remote-ip` or skips)

#### .env Configuration (Service-side)
The `.env` file at `lobehub-deploy/.env` on the target instance contains auto-generated configuration:

| .env Variable | Purpose | Default Value |
| :------------ | :------ | :------------ |
| `LOBEHUB_PORT` | Web UI access port | 3210 |
| `OPENAI_API_KEY` | OpenAI API key (or configure via Web UI) | (unset) |
| `ACCESS_CODE` | Password protection for Web UI | (unset) |
| `TZ` | Timezone setting | Asia/Shanghai |

> **Important**: When updating image variables in `.env`, **first use `sed` to delete the old line, then use `echo` to append the new line**, to avoid variable accumulation during repeated deployments. Correct approach: `sed -i '/^IMAGE=/d' .env && echo "IMAGE=xxx" >> .env`

#### Security Group Configuration (Cloud-side)
1. The skill opens inbound port 3210 (TCP) via VPC API after deployment:
   - **Interactive mode**: asks user for confirmation and source CIDR (does NOT default to 0.0.0.0/0)
   - **Non-interactive mode with `--remote-ip`**: opens with the specified CIDR
   - **Non-interactive mode without `--remote-ip`**: skips security group opening entirely (user must open manually)
2. Alternatively, login to [Flexus L Console](https://console.huaweicloud.com/smb/?/resource/list)
3. Find your LobeHub instance → instance details → Security/Network
4. Configure security group rules to open port 3210 (TCP inbound)

**Access URL**: `http://<instance_public_ip>:3210`
**Security Warning**: After opening the port, LobeHub Web interface will be accessible. For production, place behind a reverse proxy with authentication. It is recommended to set `ACCESS_CODE` for password protection.

---

## Huawei Cloud Credential Configuration

**Credential priority: environment variables (primary method for this skill).**

> **Critical**: The agent MUST NOT check, detect, or ask for AK/SK/Token at any point. The following documentation is for the **user** to configure their environment before invoking the skill — the agent never executes these commands.

### Option 1: Environment Variables (Recommended)
Credentials are passed via environment variables. Set them before running `caller.py`:

```bash
# Permanent credentials
export HW_ACCESS_KEY=<your-access-key>
export HW_SECRET_KEY=<your-secret-key>

# Temporary credentials (STS Token)
export HW_ACCESS_KEY=<your-access-key>
export HW_SECRET_KEY=<your-secret-key>
export HW_SECURITY_TOKEN=<your-security-token>
```

| Environment Variable | Description | Required |
|---------------------|-------------|----------|
| `HW_ACCESS_KEY` | Access Key (permanent or temporary) | Yes |
| `HW_SECRET_KEY` | Secret Key (permanent or temporary) | Yes |
| `HW_SECURITY_TOKEN` | Security Token (STS only) | No |

### Option 2: LobeHub API Key Configuration (Post-Deployment)
LLM provider API keys are configured separately from Huawei Cloud credentials:

| Method | Description |
|--------|-------------|
| `.env` file | Set `OPENAI_API_KEY` in `lobehub-deploy/.env` and restart service |
| Web UI Settings | Configure in **Settings → LLM** within LobeHub interface (stored in PostgreSQL) |

> For shared deployments, prefer `.env` configuration. Keys entered via Web UI are stored server-side in PostgreSQL.

---

## Key API Endpoints & Output Standards

See [`references/parameters-and-output.md`](references/parameters-and-output.md) for the full API endpoints table, Docker mirror sources, success/error output templates, and error handling rule.

---

## References

The following reference documents provide detailed information for this skill:

| Document | Description |
|----------|-------------|
| [references/iam-policies.md](references/iam-policies.md) | IAM permission policies and policy JSON for deployment |
| [references/verification-method.md](references/verification-method.md) | Verification methods and COC task status query procedures |
| [references/parameters-and-output.md](references/parameters-and-output.md) | Parameters, directory structure, API endpoints, and output templates |
| [references/troubleshooting-and-security.md](references/troubleshooting-and-security.md) | Troubleshooting table, security considerations, and platform compatibility |
| [references/acceptance-criteria.md](references/acceptance-criteria.md) | Deployment, security, and code quality acceptance criteria |
| LobeHub Official Repo | https://github.com/lobehub/lobehub |
| LobeHub Docs | https://lobehub.com/docs/self-hosting |
| LobeHub Docker Image | `lobehub/lobehub` on Docker Hub |
| LobeHub Changelog | https://lobehub.com/changelog |
| Docker Compose Reference | https://docs.docker.com/compose |
| DaoCloud Mirror | https://m.daocloud.io |
| Huawei Cloud SWR | https://swr.cn-north-4.myhuaweicloud.com |

### Troubleshooting & Security Details

See [`references/troubleshooting-and-security.md`](references/troubleshooting-and-security.md) for the full troubleshooting table, security considerations (SC2, PE4, DES002, SG1), API parameter notes, and platform compatibility guide.
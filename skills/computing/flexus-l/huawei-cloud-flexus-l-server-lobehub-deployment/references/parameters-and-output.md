# Parameters, Directory Structure & Output Standards

## Parameter Confirmation

### ⚠️ Customer Confirmation Required

**Before executing any cloud resource creation operations, explicit customer consent must be obtained!**

| Operation | Confirmation Required |
|-----------|----------------------|
| Create new Flexus L instance | **Required** |
| Deploy application on existing instance | **Required** |
| Modify cloud resource configuration | **Required** |

**Confirmation Template**:
```
============================================================
⚠️ Cloud Resource Creation Confirmation
============================================================
Operation to be executed: Create new Flexus L instance

Instance Specifications:
  - Name: {instance_name}
  - Flavor: {flavor} (2U4G ~60 CNY/month / 4U8G ~170 CNY/month / 4U16G ~200 CNY/month)
  - Region: {region}
  - Estimated Cost: Calculated based on selected flavor

Resources will be created immediately after confirmation.
Please reply "confirm" or "yes" to continue.
============================================================
```

## User-Configurable Parameters

### caller.py
| Parameter | Description | Default Value |
|-----------|-------------|---------------|
| `deploy` | Deployment subcommand with `--deploy-mode` (new-instance / existing-server) | - |
| `deploy-lobehub` | Independent COC deployment on existing instance | - |
| `list` | List all Flexus L instances in a region | - |
| `--deploy-mode` | `new-instance` (Path A) or `existing-server` (Path B) | (Interactive) |
| `--name` | Instance name (required for non-interactive Path A) | Auto-generated |
| `--region` | Region (e.g. cn-north-4) | (Interactive) |
| `--plan-spec` | Instance flavor code | (Interactive) |
| `--period-type` | Subscription period type: `month` or `year` | month |
| `--period-num` | Subscription period number | 1 |
| `--resource-id` | Existing instance resource ID (for Path B) | Required |
| `--resource-mode` | Resource allocation mode: `dedicated` (90%) or `shared` (60%) | shared |
| `--timeout` | COC execution timeout in seconds (must be < 1800) | 1700 |
| `--non-interactive` | Run in non-interactive mode (all params must be explicit) | false |
| `--remote-ip` | Source CIDR for security group rule (e.g. `203.0.113.0/24`). If omitted in interactive mode, prompts user; if omitted in non-interactive mode, port opening is skipped | None |

### lobehub.sh
| Parameter (Env Var) | Description | Default Value |
|---------------------|-------------|---------------|
| `LOBEHUB_PORT` | Web UI access port | 3210 |
| `LOBEHUB_VERSION` | LobeHub image version | v2.2.12 |
| `LOBEHUB_RESOURCE_MODE` | Resource allocation mode: `dedicated` (90%) or `shared` (60%) | shared |
| `LOBEHUB_DEPLOY_MODE` | Deployment mode: 1=port mode (IP access), 2=local mode | 1 |
| `LOBEHUB_PUBLIC_IP` | Public IP written into `APP_URL`/`S3_ENDPOINT`/`AGENT_GATEWAY_URL`. Auto-detected in port mode; set manually when detection fails (EIP/NAT setups) or to pin a specific IP | (auto-detect) |
| `LOBEHUB_SETUP_SHA256` | SHA256 hash of LobeHub official setup script. When set, the download is verified and a mismatch aborts deployment. When unset, deployment warns and adopts the current download's SHA256 — **no source pinning** | (Optional, recommended) |
| `DOMESTIC_MIRROR` | Use domestic China mirrors (set `false` for overseas) | true |
| `OPENAI_API_KEY` | OpenAI API key for LLM access | (User must set) |
| `ACCESS_CODE` | Password protection for LobeHub Web UI access | (Recommended to set) |
| `TZ` | Timezone setting | Asia/Shanghai |

### Service Resource Configuration (in docker-compose.yaml)

Resources are allocated across 5 services (LobeHub + PostgreSQL + Redis + RustFS + SearXNG). The total allocation is 60% (shared) or 90% (dedicated) of host resources.

| Mode | LobeHub | PostgreSQL | Redis | RustFS | SearXNG | System Reserve | Use Case |
| ---- | ------- | ---------- | ----- | ------ | ------- | -------------- | -------- |
| `shared` (default) | 36% CPU/Mem | 12% CPU/Mem | 5% CPU/Mem | 5% CPU/Mem | 2% CPU/Mem | 40% | Co-resident deployment (existing server) |
| `dedicated` | 54% CPU/Mem | 18% CPU/Mem | 7% CPU/Mem | 7% CPU/Mem | 4% CPU/Mem | 10% | Exclusive deployment (new server) |

**Percentage breakdown within the service stack**: LobeHub 60%, PostgreSQL 20%, Redis 8%, RustFS 8%, SearXNG 4% (of the allocated resource pool).

Memory limit rule: `limits.memory = reservations.memory` (hard limit = soft guarantee, no buffer). Shared: 36% + 12% + 5% + 5% + 2% = 60% (safe). Dedicated: 54% + 18% + 7% + 7% + 4% = 90% (safe).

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

## Key API Endpoints

| Service | Endpoint | Purpose |
|---------|----------|---------|
| HCSS (Flexus L) | `https://hcss.{region}.myhuaweicloud.com/v1/light-instances` | Create/query Flexus L instances (subscription/prePaid only) |
| COC | `https://coc.myhuaweicloud.com/v1/job/scripts/{script_uuid}` | Remote script execution (global service: SDK client uses cn-north-4, target instance region carried in request body) |
| VPC | `https://vpc.{region}.myhuaweicloud.com/v1/{project_id}/security-group-rules` | Security group rule management (open port 3210) |

**Supported Regions**: cn-north-4 (North China - Beijing 4), cn-east-3 (East China - Shanghai 1), cn-south-1 (South China - Guangzhou), cn-southwest-2 (Southwest China - Guiyang 1)

**System Image & Charging Mode**: Only **Ubuntu 24.04 LTS** is supported. Instances are **prePaid (annual/monthly subscription)** only — the HCSS CreateFlexusL API does not support `postPaid` (on-demand). Network (VPC/subnet/SG) is auto-provisioned.

**Docker Mirror Sources** (auto-configured in `daemon.json`):

| Mirror | URL |
| ------ | --- |
| DaoCloud | `https://docker.m.daocloud.io` |
| 1ms.run | `https://docker.1ms.run` |
| Xuanyuan | `https://docker.xuanyuan.me` |
| 1Panel | `https://docker.1panel.live` |
| Rat Dev | `https://hub.rat.dev` |
| 007.one | `https://docker-proxy.007.one` |
| DockerProxy | `https://dockerproxy.com` |

## Output Standards

### Success Output Template
```
============================================================
  LobeHub Deployment - Complete
============================================================

Target Instance:
  Instance ID: {instance_id}
  Region: {region}
  Public IP: {public_ip}

Deployment Result:
  Web Access: http://{public_ip}:3210
  Resource Mode: {dedicated|shared} ({90%|60%})
  LobeHub Version: v2.2.12
  Security Group: Port 3210 (TCP) — opened if --remote-ip provided or interactive confirmation

Verification Results:
  Container Status: healthy
  Port 3210 HTTP: 200 OK
  Health Check: curl -f http://localhost:3210/api/health → OK
  Logs: No ERROR/Exception found
  Restart Count: 0

Service Stack:
  - LobeHub (Web UI + API Server)
  - PostgreSQL (database)
  - Redis (cache)
  - RustFS (S3-compatible object storage)
  - SearXNG (built-in search engine)

NOTE: Configure OPENAI_API_KEY in .env or Web UI Settings
      Set ACCESS_CODE for Web UI password protection
      (API keys are stored in .env, not exposed in logs)

============================================================
[SUCCESS] LobeHub deployment completed!
============================================================
```

### Error Output Template
```
============================================================
[ERROR] Deployment Failed
============================================================

Error Output:
{full_error_output_from_script}

Suggestions:
  1. If error mentions credentials: inform user to set HW_ACCESS_KEY and HW_SECRET_KEY environment variables, then end task. Do NOT check or ask for credentials.
  2. Verify instance status and COC registration (2-5 min delay)
  3. Check COC script execution logs
  4. Verify network connectivity and Docker mirror availability

============================================================
```

**Error Handling Rule**: When any script execution fails, the Agent MUST:
1. Print the full error message to show the user (in a code block with `Error Output:` header)
2. If the error is credential-related, just inform the user about the error and after that end the task — do NOT retry, check credentials, or ask the user for AK/SK
3. For other errors, print the error and automatically retry for three times
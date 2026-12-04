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
| `deploy-openhands` | Independent COC deployment on existing instance | - |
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

### openhands.sh
| Parameter (Env Var) | Description | Default Value |
|---------------------|-------------|---------------|
| `OPENHANDS_PORT` | Web UI access port | 8000 |
| `OPENHANDS_VERSION` | OpenHands agent-canvas image version | 1.35.0 |
| `OPENHANDS_IMAGE` | Custom OpenHands image (overrides auto-detection) | Auto |
| `OPENHANDS_RESOURCE_MODE` | Resource allocation mode: `dedicated` (90%) or `shared` (60%) | shared |
| `DOMESTIC_MIRROR` | Use domestic China mirrors (set `false` for overseas) | true |
| `TZ` | Timezone setting | Asia/Shanghai |
| `LOG_ALL_EVENTS` | Log all events | true |
| `DEBUG` | Debug mode | false |
| `AGENT_MAX_ITERATIONS` | Agent maximum iteration count | 50 |

### Service Resource Configuration (in docker-compose.yaml)

Resources are allocated across 2 components (OpenHands Service + OpenHands Sandbox). The total allocation is 60% (shared) or 90% (dedicated) of host resources.

| Mode | OpenHands Service | OpenHands Sandbox | System Reserve | Use Case |
| ---- | ----------------- | ----------------- | -------------- | -------- |
| `shared` (default) | 20% CPU/Mem | 40% CPU/Mem | 40% | Co-resident deployment (existing server) |
| `dedicated` | 30% CPU/Mem | 60% CPU/Mem | 10% | Exclusive deployment (new server) |

Memory limit rule: `limits.memory = reservations.memory` (hard limit = soft guarantee, no buffer). Shared: 20% + 40% = 60% (safe). Dedicated: 30% + 60% = 90% (safe).

## Directory Structure

```
huawei-cloud-flexus-l-server-openhands-deployment/
├── SKILL.md                          # Skill documentation
├── evolutions.json                   # Evolution records
├── scripts/                          # Deployment and management scripts
│   ├── caller.py                     # CLI entry point (main menu, arg parsing)
│   ├── deploy.py                     # Deployment orchestration (Path A & B)
│   ├── lib.py                        # Core library (HCSS API, COC SDK)
│   ├── openhands.sh                  # Main deployment script (runs on target instance)
│   ├── sg_rule.py                    # Security group rule management
│   └── utils.py                      # Utility functions (regions, prompts, flavors)
├── archive/                          # Archived skill versions
│   ├── changelog.md
│   ├── evolutions.json
│   └── ...
├── references/                       # Reference documents
│   ├── iam-policies.md               # IAM permission policies
│   └── verification-method.md        # Verification methods
└── openhands-deploy/                 # Generated at deployment time (on target instance)
    ├── docker-compose.yaml           # Auto-generated Docker Compose config
    ├── .env                          # Auto-generated environment variables
    ├── workspace/                    # Shared workspace (mounted as /projects)
    └── .openhands/                   # OpenHands state (mounted as /home/openhands/.openhands)
```

## Key API Endpoints

| Service | Endpoint | Purpose |
|---------|----------|---------|
| HCSS (Flexus L) | `https://hcss.{region}.myhuaweicloud.com/v1/light-instances` | Create/query Flexus L instances (subscription/prePaid only) |
| COC | `https://coc.myhuaweicloud.com/v1/job/scripts/{script_uuid}` | Remote script execution (global service: SDK client uses cn-north-4, target instance region carried in request body) |
| VPC | `https://vpc.{region}.myhuaweicloud.com/v1/{project_id}/security-group-rules` | Security group rule management (open port 8000) |

**Supported Regions**: cn-north-4 (North Beijing 4), cn-north-1 (North Beijing 1), cn-east-3 (East Shanghai 1), cn-south-1 (South Guangzhou), cn-southwest-2 (Southwest Guiyang 1)

**System Image & Charging Mode**: Only **Ubuntu 24.04 LTS** is supported. Instances are **prePaid (annual/monthly subscription)** only — the HCSS CreateFlexusL API does not support `postPaid` (on-demand). Network (VPC/subnet/SG) is auto-provisioned.

**Docker Mirror Sources** (auto-configured in `daemon.json`):

| Mirror | URL |
| ------ | --- |
| DaoCloud | `https://docker.m.daocloud.io` |
| 1ms.run | `https://docker.1ms.run` |
| Xuanyuan | `https://docker.xuanyuan.me` |
| 1Panel | `https://docker.1panel.live` |
| DockerProxy | `https://dockerproxy.net` |
| Rat Dev | `https://hub.rat.dev` |
| Unsee | `https://docker-0.unsee.tech` |

## Output Standards

### Success Output Template
```
============================================================
  OpenHands Deployment - Complete
============================================================

Target Instance:
  Instance ID: {instance_id}
  Region: {region}
  Public IP: {public_ip}

Deployment Result:
  Web Access: http://{public_ip}:8000
  Resource Mode: {dedicated|shared} ({90%|60%})
  OpenHands Version: 1.35.0
  Security Group: Port 8000 (TCP) opened automatically

Verification Results:
  Container Status: healthy
  Port 8000 HTTP: 200 OK
  Web UI Content: HTML with "openhands" confirmed
  Logs: No ERROR/Exception found
  Restart Count: 0

Service Stack:
  - OpenHands (Agent Canvas + Web UI + API Server)
  - Sandbox Containers (code execution via Docker socket)

NOTE: Configure LLM API key in Web UI Settings → LLM
      (API keys are never stored in .env)

============================================================
[SUCCESS] OpenHands deployment completed!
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

# Verification Method

## CLI Verification

All 53 CLI operations are verified available in `hcloud` CLI (plus `PatchNodeConfig` for image warm-up). The 5 model warm-up (ckpt) operations are provided by the raw-REST client (`scripts/pool_warmup_api.py`); image warm-up uses native hcloud `PatchNodeConfig`. Verify model warm-up request construction with `--dryrun` (no network/AK/SK needed). Verification was performed using:

```bash
# Check if hcloud is installed
which hcloud

# List all ModelArts operations
hcloud ModelArts --help

# Verify specific operation exists
hcloud ModelArts ListPools --help
hcloud ModelArts CreatePool --help
hcloud ModelArts DeletePool --help
```

## Test Verification Flow

Each test case follows this flow:

1. **CLI Execution** — Try the hcloud command directly
2. **Success** → Record PASS
3. **Failure** → Check if it's a syntax issue
   - Syntax issue → Fix and retry
   - Non-syntax issue → Fallback to SDK
4. **SDK Fallback** — Try Python SDK
   - Success → Record PASS (SDK)
   - Failure → Fallback to API
5. **API Fallback** — Use REST API with user-provided endpoint
   - Success → Record PASS (API)
   - Failure → Record FAIL ⛔

## Read vs Write Operations

- **Read operations** (list, show, query): Execute without confirmation
- **Write operations** (create, delete, update, patch, reboot, etc.): Require explicit user confirmation
- **Destructive operations** (delete pool, delete node pool, batch delete nodes): Show warning + require confirmation

## Model & Image Warm-up Verification

hcloud CLI does **not** expose the 5 ckpt-warm-up-task operations; image warm-up maps to native hcloud `PatchNodeConfig`. Verify the raw-REST client's request construction without network/AK/SK, and confirm hcloud exposes PatchNodeConfig:

```bash
cd scripts
python3 pool_warmup_api.py list-ops                                 # 5 model warm-up (ckpt) ops
python3 pool_warmup_api.py --dryrun --region {region} --project-id PID \
  call create_ckpt_warm_up_task --pool-name POOL --body-json '{...}'  # prints method/path/body, no network
# image warm-up is native hcloud:
hcloud ModelArts PatchNodeConfig --help
```

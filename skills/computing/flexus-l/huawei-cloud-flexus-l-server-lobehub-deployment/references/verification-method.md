# Skill Verification Method

This document describes the verification methods and test steps for the Flexus L instance LobeHub deployment skill.

## Verification Flow

### Phase 1: Environment Preparation Verification

**Verification Items:**
- [ ] Python version >= 3.8
- [ ] Dependencies installed (`pip install -r requirements.txt`)
- [ ] Huawei Cloud AK/SK configured (env vars `HW_ACCESS_KEY`, `HW_SECRET_KEY`, `HW_SECURITY_TOKEN`)
- [ ] Network connectivity is normal

**Verification Commands:**
```bash
# Check Python version
python --version

# Check dependency installation
python -c "from huaweicloudsdkcore.signer.signer import Signer; print('SDK OK')"
```

**Note:** AK/SK must be provided via environment variables (`HW_ACCESS_KEY`, `HW_SECRET_KEY`, and `HW_SECURITY_TOKEN`). Command-line credential arguments are not accepted for security reasons.

### Phase 2: Flexus L Instance Deployment Verification

**Verification Items:**
- [ ] Flexus L instance created successfully
- [ ] Instance status is normal (running)
- [ ] Instance specifications meet expectations (Ubuntu 24.04)

**Verification Commands:**
```bash
# Deploy a Flexus L instance (Ubuntu 24.04)
python scripts/caller.py deploy --deploy-mode new-instance --name test-lobehub \
    --region cn-north-4 --plan-spec hf.medium.1.linux --period-type month --period-num 1 \
    --deploy-lobehub --non-interactive

# Verify instance status (via Huawei Cloud console or list command)
python scripts/caller.py list --region cn-north-4
```

**Expected Results:**
- Instance created successfully, status is "running".
- Instance image is Ubuntu 24.04.
- Instance spec matches the selected `plan_spec` (e.g. `hf.medium.1.linux` = 2U4G, 70GB disk).

### Phase 3: LobeHub COC Deployment Verification

**Verification Items:**
- [ ] COC launcher script created and executed successfully (returns in seconds)
- [ ] Background deployment polled via `poll_lobehub_deploy_status()` until SUCCESS
- [ ] LobeHub service is running and accessible on port 3210

**Verification Commands:**
```bash
# Deploy LobeHub via COC on the L instance
python scripts/caller.py deploy --deploy-mode existing-server \
    --region cn-north-4 --resource-id <instance_id> \
    --resource-mode shared --non-interactive
```

**Expected Results:**
- COC launcher task status is "SUCCESS" (means script was delivered, NOT that LobeHub is ready).
- **MUST poll `poll_lobehub_deploy_status()` in a loop** (every 30-60s) until status is SUCCESS or FAILED.
- Typical deployment takes 10-30 minutes in background (Docker install, image pull, service start).
- Only after polling returns SUCCESS: LobeHub service is running on port 3210.
- Accessing `http://<public_ip>:3210` shows the LobeHub Web UI.

**Note:** The COC deployment uses a background launcher pattern — the COC task completes in seconds, but the actual deployment runs in background via `nohup`. You MUST poll `poll_lobehub_deploy_status()` to confirm deployment completion before proceeding.

### Phase 4: Post-Deployment Verification

**Verification Items:**
- [ ] LobeHub Web UI accessible on port 3210
- [ ] Security group allows port 3210 inbound

**Verification Commands:**
```bash
# Check if LobeHub is responding
curl http://<public_ip>:3210/api/health

# If port 3210 is not accessible, open it in the security group
# via the Huawei Cloud console or the sg_rule.py script
```

## Troubleshooting

### Problem 1: AK/SK Verification Failed

**Symptoms:**
```
Error: Huawei Cloud credentials not configured
```

**Troubleshooting Steps:**
1. Confirm `HW_ACCESS_KEY`, `HW_SECRET_KEY`, `HW_SECURITY_TOKEN` env vars are set.
2. Confirm AK/SK have not expired.
3. Confirm AK/SK have sufficient permissions (see `iam-policies.md`).

### Problem 2: L Instance Creation Failed

**Symptoms:**
```
Error: Create Flexus L instance failed (HTTP 400)
```

**Troubleshooting Steps:**
1. Check if the account has sufficient balance for subscription.
2. Verify the `plan_spec` is valid for the selected region.
3. Check if the region supports Flexus L instances.
4. Verify IAM permissions include `hcss:instance:create`.

### Problem 3: COC Script Execution Failed

**Symptoms:**
```
Error: Script execution failed, status: ABNORMAL
```

**Troubleshooting Steps:**
1. Ensure UniAgent is installed and online on the L instance.
2. Check COC permissions (`coc:script:create`, `coc:script:execute`).
3. Increase the timeout parameter (`--timeout 1700`).
4. Check the instance's network connectivity (needs outbound access for Docker image pulls).

### Problem 4: LobeHub Not Accessible

**Symptoms:**
```
curl: Failed to connect to <public_ip>:3210
```

**Troubleshooting Steps:**
1. Open port 3210 in the L instance's security group.
2. Verify the LobeHub container is running: `docker compose ps` on the instance.
3. Check LobeHub logs: `bash scripts/lobehub.sh logs` on the instance.
4. Ensure the EIP is bound and the instance has a public IP.

## Verification Matrix

| Verification Item | Success Criteria | Failure Handling |
|--------|----------|----------|
| Environment Preparation | Python >= 3.8, dependencies installed | Check Python version, reinstall dependencies |
| Credential Configuration | AK/SK provided via environment variables | Check if credentials are correctly set in environment |
| L Instance Deployment | Instance created, status running | Check permissions, balance, and plan_spec validity |
| COC LobeHub Deployment | Script execution status SUCCESS, LobeHub on port 3210 | Check UniAgent, COC permissions, network |
| LobeHub Accessibility | Web UI responds on port 3210 | Open security group port, check container status |

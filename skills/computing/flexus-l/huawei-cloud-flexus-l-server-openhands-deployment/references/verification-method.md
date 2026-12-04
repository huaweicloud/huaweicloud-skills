# Skill Verification Method

This document describes the verification methods and test steps for the OpenHands deployment skill.

## Verification Flow

### Phase 1: Environment Preparation Verification

**Verification Items:**
- [ ] Python version >= 3.8
- [ ] Dependencies installed (`pip install -r requirements.txt`)
- [ ] Huawei Cloud AK/SK configured via environment variables
- [ ] Network connectivity is normal

**Verification Commands:**
```bash
# Check Python version
python --version

# Check dependency installation
python -c "from huaweicloudsdkcore.signer.signer import Signer; print('SDK OK')"
```

**Note: AK/SK must be provided via environment variables (`HUAWEICLOUD_SDK_AK`, `HUAWEICLOUD_SDK_SK`, and `HUAWEICLOUD_SDK_SECURITY_TOKEN`) or entered in interactive mode. Command-line credential arguments are not accepted for security reasons.**

### Phase 2: Deployment Function Verification

**Verification Items:**
- [ ] Instance created successfully
- [ ] Instance status is normal
- [ ] Instance specifications meet expectations
- [ ] OpenHands Web UI accessible on port 8000

**Verification Commands:**
```bash
# Set credentials via environment variables
export HUAWEICLOUD_SDK_AK="<your-ak>"
export HUAWEICLOUD_SDK_SK="<your-sk>"
export HUAWEICLOUD_SDK_SECURITY_TOKEN="<your-token>"  # only for temporary credentials

# Deploy instance (using a smaller spec for testing is recommended)
python scripts/caller.py deploy --name test-openhands --region cn-north-4 --non-interactive

# Verify instance status (via Huawei Cloud console or API)
```

**Expected Results:**
- Instance created successfully, status is "running".
- Instance spec is `hf.xlarge.1.linux` (Beijing/Shanghai/Guangzhou) or `ahf.xlarge.1.linux` (Guiyang).
- Disk configuration is 50GB EVS.
- OpenHands Web UI responds on http://<public-ip>:8000.


## Troubleshooting

### Problem 1: AK/SK Verification Failed

**Symptoms:**
```
Error: AK/SK verification failed, please check if the credentials are correct
```

**Troubleshooting Steps:**
1. Confirm AK/SK environment variables are correctly set.
2. Confirm AK/SK have not expired.
3. Confirm AK/SK have sufficient permissions.

### Problem 2: COC Script Execution Failed

**Symptoms:**
```
Error: Script execution failed, status: FAILED
```

**Troubleshooting Steps:**
1. Wait for the instance to fully start (usually takes 5-10 minutes for COC agent registration).
2. Check COC script execution logs for detailed error messages.
3. Verify that the target instance's COC agent is online and healthy.
4. Retry the deployment if the failure is transient.

### Problem 3: OpenHands Web UI Not Accessible

**Symptoms:**
```
Connection refused or timeout when accessing http://<public-ip>:8000
```

**Troubleshooting Steps:**
1. Confirm the security group ingress rule for port 8000 (TCP) has been created.
2. Verify the OpenHands Docker containers are running on the instance.
3. Check if the instance has a public EIP assigned.
4. Review the COC deployment script output for Docker startup errors.

## Automated Test Script

You can create the following test script to automate the verification flow:

```bash
#!/bin/bash
echo "=== OpenHands Deployment Verification ==="

echo ""
echo "1. Checking Python version..."
python --version

echo ""
echo "2. Checking SDK installation..."
python -c "from huaweicloudsdkcore.signer.signer import Signer; print('SDK OK')"

echo ""
echo "=== Verification completed ==="
```

## Verification Matrix

| Verification Item | Success Criteria | Failure Handling |
|--------|----------|----------|
| Environment Preparation | Python >= 3.8, dependencies installed successfully | Check Python version, reinstall dependencies |
| Credential Configuration | AK/SK provided via environment variables or interactive input | Check if credentials are correctly set |
| Instance Deployment | Instance created successfully, status running | Check permissions and network |
| COC Script Execution | Script executed successfully, OpenHands containers running | Check COC agent status and script logs |
| Web UI Accessibility | HTTP 200 on port 8000 with OpenHands UI content | Check security group rules and Docker status |

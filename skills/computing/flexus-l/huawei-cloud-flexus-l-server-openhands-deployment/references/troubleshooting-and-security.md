# Troubleshooting & Security Considerations

## Troubleshooting

| Issue | Cause | Solution |
| ------ | ------- | -------- |
| `401 Unauthorized` | Invalid AK/SK | Verify AK/SK correctness |
| `403 Forbidden` | Missing IAM policy | Add required IAM policy for user |
| `APIGW.0101` | Service not enabled, wrong API endpoint, or outdated SDK | Check Huawei Cloud SDK version is latest; confirm region matches API endpoint; if query persists, skip instance list query and use known instance ID directly |
| `instance_ids` empty | HCSS async creation not complete | Wait 1-2 minutes, then use Path B |
| COC execution timeout | Network slow or Docker install slow | Use `--timeout 1700` (must be < 1800); continue polling COC API after local timeout |
| Image pull failure | All mirror sources unreachable | Check network; set `DOMESTIC_MIRROR=false` |
| DNS resolution failed | Container can't resolve ghcr.io | Script auto-configures DNS in daemon.json |
| Port 8000 in use | Port occupied | Change `OPENHANDS_PORT` in .env |
| OOM (container killed) | Insufficient resources | Ensure instance flavor >= 4U8G for dedicated mode |
| Permission denied in .openhands | Directory owned by root | Use `chown -R 1000:1000 .openhands workspace && chmod -R 750 .openhands workspace` (NEVER use chmod 777) |
| `ImportError: huaweicloudsdkcore`* | SDK not installed | Run `python -m pip install huaweicloudsdkcore` |
| Security group rule creation failed | VPC permission missing or SG not found | Warn user; deployment succeeded, manually open port 8000 in console |
| `SyntaxError` at line 1/2 | Python script saved as UTF-8 with BOM | Re-save as UTF-8 without BOM; run BOM detection and cleanup |
| HTTP 200 but page is ISP warning | ISP proxy hijack returns 200 but content is not OpenHands | Check response body: `curl -s <url> \| grep -i "openhands"`; if no match, proxy hijack suspected |
| COC registration delay | New Flexus L instance takes 2-5 min to register with COC | Poll COC API at 60s intervals until instance is discoverable |
| STS credential auth failure | `security_token` not passed to `create_ingress_rule` | Always pass `HW_SECURITY_TOKEN` to VPC API calls when using STS credentials |
| .env config accumulation | Repeated `echo >> .env` without cleanup | Use `sed -i '/^OPENHANDS_IMAGE=/d' .env && echo "OPENHANDS_IMAGE=xxx" >> .env` |
| Non-interactive missing --name | `caller.py` calls `input()` waiting for name | Always pass `--name` in `--non-interactive` mode |
| COC deploy `region` param error | `deploy_openhands_via_coc` uses `region_id` not `region` | Use `region_id` parameter name; read `lib.py` function signature before calling |
| Python script empty output on Windows | `signal.alarm()` / `signal.SIGALRM` not available on Windows | Use `threading.Timer` or `subprocess.run(timeout=N)` instead of `signal.alarm` |
| `sleep` command not found on Windows | Linux-specific `sleep` used in cross-platform context | Use `python -c "import time; time.sleep(N)"` instead of `sleep N` |
| `chmod 777` blocked by security scan | DES002 security scan rejects overly permissive permissions | Use `chown -R 1000:1000 <dir>` + `chmod 750 <dir>` instead |

## Security Considerations

### SC2: External Script Fetching (Docker Installation)

The deployment script installs Docker using the **apt-based installation path only** for the fixed target OS (Ubuntu 24.04). Since the target OS is fixed to Ubuntu 24.04, `apt-get` is always available and `VERSION_CODENAME` is always "noble".

**The `curl -fsSL https://get.docker.com | sudo sh` fallback branch has been removed entirely.** This branch was dead code on Ubuntu 24.04 (apt always available) but introduced an SC2 security risk (unverified remote script execution as root). If apt-based installation fails, the script exits with a clear error instead of falling back to unverified remote execution.

### PE4: Docker Socket Access (Sandbox Architecture)

**Resolved**: The OpenHands container does NOT mount `/var/run/docker.sock` directly. A `docker-socket-proxy` service is deployed in the same docker-compose network, which:
- Mounts the real docker.sock **read-only** (`:ro`)
- Exposes only whitelisted Docker API endpoints: `CONTAINERS=1`, `EXEC=1`, `IMAGES=1`, `POST=1`
- Blocks all other endpoints: `NETWORKS=0`, `VOLUMES=0`, `ALLOW_RESTARTS=0`, `BUILD=0`, `COMMIT=0`, `SWARM=0`, `SECRETS=0`, etc.
- OpenHands connects via `DOCKER_HOST=tcp://docker-proxy:2375` instead of direct socket mount

This prevents the container from gaining host-root-equivalent access through the full Docker API, while still allowing sandbox container management.

### DES002: Overly Permissive File Permissions

**NEVER use `chmod 777`** in any script or documentation. Security scan DES002 will block deployment if it detects world-writable permissions.

**Correct approach**: Use `chown -R 1000:1000 <dir>` to set ownership to the container user UID, then `chmod 750 <dir>` for restrictive access. This applies to workspace and `.openhands` directories in both `openhands.sh` and SKILL.md troubleshooting tables.

### SG1: Security Group Source CIDR & Web UI Authentication

**Resolved**: The deployment no longer defaults to `0.0.0.0/0` for security group rules. Before opening port 8000, the script asks the user to confirm and provide a source CIDR. In non-interactive mode, `--remote-ip` must be specified explicitly or the port is not opened.

For `LOCAL_BACKEND_API_KEY`: if not set by the user, the deployment script auto-generates a strong random key and writes it to `.env`, ensuring the Web UI is always authenticated by default. The generated key is printed to the deployment log.

**Additional Recommendations**:
1. **Restrict source CIDR**: Use a narrow CIDR (e.g., `203.0.113.0/24`) instead of `0.0.0.0/0`.
2. **Use a reverse proxy**: Place OpenHands behind a reverse proxy (nginx/caddy) with TLS and additional authentication for production.

## API Parameter Notes

### COC Deployment API Parameter Name Notes
When calling the `deploy_openhands_via_coc` function, the region parameter name is `region_id` (not `region`). Other key parameters:
- `resource_id`: Instance ID
- `script_content`: Script content
- `timeout`: Timeout duration

Before calling, it is recommended to first `read_file` to check the function signature in `lib.py` to confirm parameter names, avoiding runtime errors and extra debugging rounds due to parameter name mismatches.

## Platform Compatibility

### Windows signal Module Incompatibility Causing Silent Script Crash

**Symptom**: When executing Python deployment scripts on Windows, the bash tool returns empty content with no error message and no normal output.

**Root Cause**: The script uses `signal.alarm()` to set a timeout, but `signal.SIGALRM` does not exist on Windows, causing an `AttributeError` to be raised before any `print` statement, completely swallowing all output.

**Solution**:
- Use `threading.Timer` instead of `signal.alarm` for cross-platform timeout support
- Or use `subprocess.run(..., timeout=N)` for outer-level control
- Example:
  ```python
  import threading, platform
  def _timeout_handler():
      raise TimeoutError("API call timed out")
  if platform.system() != 'Windows':
      signal.signal(signal.SIGALRM, handler)
      signal.alarm(timeout)
  else:
      timer = threading.Timer(timeout, _timeout_handler)
      timer.start()
  ```

### Windows Command Compatibility

The execution environment may be Windows (e.g., `D:\Tools\` path). Avoid Linux-specific commands:
- Replace `sleep N` with `python -c "import time; time.sleep(N)"` for cross-platform waiting
- Do not use Windows `TIMEOUT` command as a direct replacement — syntax differs from Linux
- Use `python -m pip install` instead of `pip install` to avoid PATH issues

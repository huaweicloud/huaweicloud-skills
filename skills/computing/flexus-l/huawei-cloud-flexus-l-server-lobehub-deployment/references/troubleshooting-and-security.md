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
| DNS resolution failed | Container can't resolve Docker Hub | Script auto-configures DNS in daemon.json |
| Port 3210 in use | Port occupied | Change `LOBEHUB_PORT` in .env |
| OOM (container killed) | Insufficient resources for 5-service stack | Ensure instance flavor >= 4U8G; use `shared` resource mode for co-resident deployment |
| Permission denied in .lobehub | Directory owned by root | Use `chown -R 1000:1000 .lobehub workspace` then `chmod -R 750 .lobehub workspace` (NEVER set world-writable permissions) |
| `ImportError: huaweicloudsdkcore`* | SDK not installed | Run `python -m pip install huaweicloudsdkcore` |
| Security group rule creation failed | VPC permission missing or SG not found | Warn user; deployment succeeded, manually open port 3210 in console |
| `SyntaxError` at line 1/2 | Python script saved as UTF-8 with BOM | Re-save as UTF-8 without BOM; run BOM detection and cleanup |
| HTTP 200 but page is ISP warning | ISP proxy hijack returns 200 but content is not LobeHub | Check response body: `curl -s <url> \| grep -i "lobehub"`; if no match, proxy hijack suspected |
| COC registration delay | New Flexus L instance takes 2-5 min to register with COC | Poll COC API at 60s intervals until instance is discoverable |
| STS credential auth failure | `security_token` not passed to `create_ingress_rule` | Always pass `HW_SECURITY_TOKEN` to VPC API calls when using STS credentials |
| .env config accumulation | Repeated `echo >> .env` without cleanup | Use `sed -i '/^LOBEHUB_IMAGE=/d' .env && echo "LOBEHUB_IMAGE=xxx" >> .env` |
| Non-interactive missing --name | `caller.py` calls `input()` waiting for name | Always pass `--name` in `--non-interactive` mode |
| COC deploy `region` param error | `deploy_lobehub_via_coc` uses `region_id` not `region` | Use `region_id` parameter name; read `lib.py` function signature before calling |
| Python script empty output on Windows | `signal.alarm()` / `signal.SIGALRM` not available on Windows | Use `threading.Timer` or `subprocess.run(timeout=N)` instead of `signal.alarm` |
| `sleep` command not found on Windows | Linux-specific `sleep` used in cross-platform context | Use `python -c "import time; time.sleep(N)"` instead of `sleep N` |
| World-writable permissions blocked by security scan | DES002 security scan rejects overly permissive permissions | Use `chown -R 1000:1000 <dir>` then `chmod 750 <dir>` instead |
| PostgreSQL startup failure | Insufficient memory or disk space | Ensure instance flavor >= 2U4G; check `docker compose logs postgresql` |
| Redis connection refused | Redis service not ready | Wait 10-15s after startup; check `docker compose logs redis` |
| SearXNG search not working | SearXNG service unhealthy | Check `docker compose logs searxng`; verify network connectivity |
| RustFS storage error | RustFS volume permission issue | Use `chown -R 1000:1000` on RustFS data directory |
| Background deployment not completing | `deploy_lobehub_via_coc` returns immediately; actual deployment runs in background via `nohup` | **MUST poll `poll_lobehub_deploy_status()`** every 30-60s until SUCCESS or FAILED; typical 10-30 min |
| `LOBEHUB_SETUP_SHA256` not set | No source pinning: the script warns and adopts the SHA256 of the current download (self-computed, not checked against a known value) | Set `LOBEHUB_SETUP_SHA256` to the expected SHA256 of `https://lobe.li/setup.sh` to pin the script; a mismatched value aborts deployment |
| **Public IP unreachable: page 302-redirects to a private IP** | `.env` `APP_URL` was generated from `hostname -I`, which returns the **private** NIC address on EIP/NAT instances (e.g. Flexus L: `192.168.x.x`). LobeHub redirects `/` to `${APP_URL}/signin`, so browsers on the internet follow a dead private address and time out. | Fixed in v1.5.0: port mode now answers the setup script's host prompt with a **detected public IP** instead of an empty line, and `verify_env_no_private_ip()` aborts deployment if any URL still contains a private IP. For an already-deployed instance, run: `sed -i 's#^APP_URL=.*#APP_URL=http://<public-ip>:3210#' .env`, same for `S3_ENDPOINT` and `AGENT_GATEWAY_URL`, then `docker compose up -d` |
| Public IP detection fails during deploy | Outbound access to IP-echo services (ifconfig.me / api.ipify.org / ip.sb / icanhazip.com) blocked | Set `LOBEHUB_PUBLIC_IP=<public-ip>` explicitly, or switch to local mode with `LOBEHUB_DEPLOY_MODE=2` |
| `curl localhost:3210` returns 200 but the site is unreachable from the internet | Local health checks bypass `APP_URL` entirely, so they cannot detect a misconfigured host | Run `bash scripts/lobehub.sh validate` — it inspects the `Location` header of `/` and flags private-IP redirect targets |

## Security Considerations

### SC2: External Script Fetching (Docker Installation)

The deployment script installs Docker using the **apt-based installation path only** for the fixed target OS (Ubuntu 24.04). Since the target OS is fixed to Ubuntu 24.04, `apt-get` is always available and `VERSION_CODENAME` is always "noble".

**The remote script piping fallback branch (fetching and executing Docker install script from the internet as root) has been removed entirely.** This branch was dead code on Ubuntu 24.04 (apt always available) but introduced an SC2 security risk (unverified remote script execution as root). If apt-based installation fails, the script exits with a clear error instead of falling back to unverified remote execution.

### PE4: No Docker Socket Access Required

**Resolved**: LobeHub does NOT require Docker socket access. Unlike sandbox-based architectures, LobeHub runs as a self-contained 5-service Docker Compose stack (LobeHub + PostgreSQL + Redis + RustFS + SearXNG) with no need to spawn additional containers at runtime.

- No Docker socket file mount in any service
- No `docker-socket-proxy` service needed
- No `DOCKER_HOST` environment variable configured
- All services communicate via the internal Docker Compose network

This eliminates the entire class of Docker API privilege escalation risks associated with socket mounting.

### DES002: Overly Permissive File Permissions

**NEVER set world-writable permissions (octal 777)** in any script or documentation. Security scan DES002 will block deployment if it detects world-writable permissions.

**Correct approach**: Use `chown -R 1000:1000 <dir>` to set ownership to the container user UID, then `chmod 750 <dir>` for restrictive access. This applies to workspace and `.lobehub` directories in both `lobehub.sh` and SKILL.md troubleshooting tables.

### SG1: Security Group Source CIDR & Web UI Authentication

**Resolved**: The deployment no longer defaults to `0.0.0.0/0` for security group rules. Before opening port 3210, the script asks the user to confirm and provide a source CIDR. In non-interactive mode, `--remote-ip` must be specified explicitly or the port is not opened.

For `ACCESS_CODE`: if not set by the user, the LobeHub Web UI is accessible without password protection. It is **strongly recommended** to set `ACCESS_CODE` in `.env` to enable password-based access control for the Web UI.

**Additional Recommendations**:
1. **Restrict source CIDR**: Use a narrow CIDR (e.g., `203.0.113.0/24`) instead of `0.0.0.0/0`.
2. **Set ACCESS_CODE**: Always configure `ACCESS_CODE` to prevent unauthorized access to the LobeHub Web UI.
3. **Use a reverse proxy**: Place LobeHub behind a reverse proxy (nginx/caddy) with TLS and additional authentication for production.
4. **Configure OPENAI_API_KEY securely**: Store API keys in `.env` or inject via environment variables; never hardcode in scripts.

## API Parameter Notes

### COC Deployment API Parameter Name Notes
When calling the `deploy_lobehub_via_coc` function, the region parameter name is `region_id` (not `region`). Other key parameters:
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

The execution environment may be Windows (e.g., Windows-style absolute paths). Avoid Linux-specific commands:
- Replace `sleep N` with `python -c "import time; time.sleep(N)"` for cross-platform waiting
- Do not use Windows `TIMEOUT` command as a direct replacement — syntax differs from Linux
- Use `python -m pip install` instead of `pip install` to avoid PATH issues
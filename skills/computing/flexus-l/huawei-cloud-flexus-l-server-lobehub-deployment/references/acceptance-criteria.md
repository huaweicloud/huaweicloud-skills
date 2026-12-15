# Acceptance Criteria

## Deployment

- [ ] Instance created via HCSS API (Ubuntu 24.04, prePaid)
- [ ] COC script executed successfully on target instance
- [ ] Docker installed via apt (no remote script piping)
- [ ] LobeHub 5-service stack running (LobeHub + PostgreSQL + Redis + RustFS + SearXNG)
- [ ] LobeHub service running and accessible at `http://<ip>:3210`
- [ ] Health check endpoint responds: `curl -f http://localhost:3210/api/health`
- [ ] Security group port 3210 opened
- [ ] **Deployment Polling**: `poll_lobehub_deploy_status()` called in loop until SUCCESS before proceeding to post-deployment steps
- [ ] **LOBEHUB_SETUP_SHA256 校验**: When set, the downloaded setup script's SHA256 matches the expected value; a mismatch aborts deployment
- [ ] **未设置时的来源校验口径**: When `LOBEHUB_SETUP_SHA256` is unset, deployment only warns and adopts the current download's SHA256 (self-computed, same download) — this provides **no source pinning**; pin the value explicitly when a fixed version is required

## Security

- [ ] **SC2**: No external script fetching for Docker install — Docker installed via apt only, remote script piping fallback removed. LobeHub official installer (lobe.li/setup.sh) is downloaded with size+keyword validation and optional sha256 pinning (set `LOBEHUB_SETUP_SHA256`); when unset, the download's SHA256 is adopted with no source pinning — this is a controlled exception, not Docker system installation
- [ ] **PE4**: No Docker socket mount — LobeHub does not require Docker socket file access; no `docker-socket-proxy` needed (self-contained 5-service stack)
- [ ] **DES002**: No world-writable permissions — use `chown 1000:1000` then `chmod 750` instead
- [ ] **SG1**: Security group CIDR documented; `ACCESS_CODE` recommended for Web UI password protection (user responsibility)
- [ ] **AK/SK**: Never prompted/checked/asked during deployment — environment variables only
- [ ] **Error Handling**: Errors printed to user; credential errors end task; other errors retry 3 times

## Code Quality

- [ ] `sg_rule.py` header text correct ("LobeHub Deployment")
- [ ] SKILL.md ≤ 500 lines
- [ ] `references/troubleshooting-and-security.md` exists and linked from SKILL.md
- [ ] `references/parameters-and-output.md` exists and linked from SKILL.md
- [ ] `references/acceptance-criteria.md` exists
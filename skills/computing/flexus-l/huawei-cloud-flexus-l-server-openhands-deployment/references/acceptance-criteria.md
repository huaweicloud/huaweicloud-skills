# Acceptance Criteria

## Deployment

- [ ] Instance created via HCSS API (Ubuntu 24.04, prePaid)
- [ ] COC script executed successfully on target instance
- [ ] Docker installed via apt (no `curl | sudo sh`)
- [ ] docker-socket-proxy service running (docker.sock mounted `:ro` only)
- [ ] OpenHands container running and accessible at `http://<ip>:8000`
- [ ] Security group port 8000 opened

## Security

- [ ] **SC2**: No external script fetching — Docker installed via apt only, `curl | sudo sh` fallback removed
- [ ] **PE4**: No direct docker.sock mount — docker-socket-proxy deployed with whitelisted API endpoints
- [ ] **DES002**: No `chmod 777` — use `chown 1000:1000` + `chmod 750` instead
- [ ] **SG1**: Security group CIDR and `LOCAL_BACKEND_API_KEY` documented (user responsibility)
- [ ] **AK/SK**: Never prompted/checked/asked during deployment — environment variables only
- [ ] **Error Handling**: Errors printed to user; credential errors end task; other errors retry 3 times

## Code Quality

- [ ] `sg_rule.py` header text correct ("OpenHands Deployment")
- [ ] SKILL.md ≤ 500 lines
- [ ] `references/troubleshooting-and-security.md` exists and linked from SKILL.md
- [ ] `references/acceptance-criteria.md` exists

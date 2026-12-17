# Verification Method

## 1. Environment verification

> Commands below carry **no inline `#` comment**: a trailing comment would swallow any flag appended by a
> test harness, so every example must be a self-contained command line.

```bash
# must show a valid AKSK profile with mode AKSK
hcloud configure list
# smoke query: returns the user list; requires iam:users:listUsers
hcloud IAM ListUsersV5 --cli-region=cn-north-4 --limit=1
```

## 2. Feature verification

Each `huawei_*` action should be verified against a non-production account or a sandbox project:

| Action class | Verification steps |
| ------------ | ----------------- |
| Query (R3) | Run each `list_*` command; assert the JSON/table output matches the console (总用户数/组数/策略数>0 or expected empty). |
| Analyze (R3) | Run `huawei_analyze_iam_least_privilege` / `huawei_analyze_iam_password_compliance`; assert risk tables are produced and consistent with raw `list_*` + `ListAttached*` data. |
| Create (R2) | (1) Pre-check list shows no such resource → (2) create → (3) read-back query shows the new resource. |
| Attach/Detach (R2) | Attach a policy to a test user → `ListAttachedUserPoliciesV5` shows it → detach → not listed. |
| Create AK/SK (R2) | Create → response contains AK + SK (SK shown once, not stored) → `ListPermanentAccessKeys` shows the AK. |
| Config login (R2) | Create/update login profile with a throwaway password → `ShowLoginProfileV5` reflects it; enable login protect → `ShowUserLoginProtect` reflects it; disable again. |
| Delete (R1) | Create a throwaway user/group/agency/AK-SK/policy → confirm impact list → delete → read-back shows absence → cleanup done. |

## 3. Compliance checks (local, offline)

| Check | Command |
| ----- | ------- |
| SKILL.md exists and ≤ 500 lines | `wc -l SKILL.md` |
| Frontmatter name/description/tags | `grep -E '^(name\|description\|tags):' SKILL.md` |
| No hardcoded credentials | `grep -rEn '(AK[A-Z]* *[:=] *[A-Z0-9]{16,}\|secret ?key *[:=])' .` |
| No `version:` in frontmatter | `grep -n '^version:' SKILL.md` |
| File count ≤ 30, ext allowlist | `find . -type f \| wc -l` |
| Final PR scope = one skill dir | `git diff origin/master..HEAD --stat` |

## 4. Acceptance gate

Run 22 action smoke tests (20 hcloud actions through KooCLI; 2 Provision actions through the Python SDK
with confirm) against a sandbox account.
All Query R3 = automatic pass; all Manage R2/R1 = pass only after confirmation flow verified and
resources cleaned up. Record per-action pass/fail in the test report.

## 5. Provision (Python SDK) verification

### 5.1 Offline (no cloud credentials)

```bash
cd skills/security/iam/huawei-cloud-iam-manage
# unit tests are maintained in the development pipeline and are not shipped in the skill directory
# dry-run works without credentials and without building a client
skill action=exec: python3 skill://scripts/iam_user_provision.py provision \
  --user-name alice --group-name ops --dry-run --json
# write without --confirm exits 2
skill action=exec: python3 skill://scripts/iam_user_provision.py create-user --name alice; echo "exit=$?"
```

### 5.1.1 Venv bootstrap (first run, no SDK installed)

```bash
cd skills/security/iam/huawei-cloud-iam-manage
# first run: creates the cache venv, re-execs with its python3
python3 scripts/ensure_env.py
# interpreter at the venv root, not bin/bin/
ls ~/.cache/huawei-cloud-iam-manage/venv/bin/python3
# auto re-exec, exit 0
python3 scripts/iam_user_provision.py create-user --name alice --dry-run --json
```

Expected: `creating virtual environment: ~/.cache/huawei-cloud-iam-manage/venv` then
`re-executing with .../venv/bin/python3`; no `FileNotFoundError` and no `.../venv/bin/bin/python3` path.
The skill directory must stay free of a `.venv` (file-count check). Without credentials the script
exits 1 after the `[1/5]` check — that is the expected non-bootstrap result.
The venv layout is confirmed by the first-run steps above (venv root at `~/.cache/huawei-cloud-iam-manage/venv`,
interpreter at `<venv>/bin/python3`, `re-executing with .../venv/bin/python3`); `HW_VENV_DIR` overrides the location.

### 5.2 Environment and live end-to-end

```bash
export HW_ACCESS_KEY=<AK>
export HW_SECRET_KEY=<SK>
# temporary credentials only:
export HW_SECURITY_TOKEN=<security token>
# TLS verification stays on by default; set HW_INSECURE_TLS=1 only behind a private-CA proxy
skill action=exec: python3 skill://scripts/ensure_env.py    # validates via read-only ListUsersV5

# preview, then execute, then run again to prove idempotency
skill action=exec: python3 skill://scripts/iam_user_provision.py provision \
  --user-name iam-demo-user --group-name iam-demo-group --dry-run --json
skill action=exec: python3 skill://scripts/iam_user_provision.py provision \
  --user-name iam-demo-user --group-name iam-demo-group --confirm --json
skill action=exec: python3 skill://scripts/iam_user_provision.py provision \
  --user-name iam-demo-user --group-name iam-demo-group --confirm --json
```

| Run | Expected |
| --- | -------- |
| first | `user.created = true`, `group.created = true`, `membership.status = "added"` |
| second | `user.reused = true`, `group.reused = true`, `membership.status = "already_member"` |

### 5.3 Security check

```bash
skill action=exec: python3 skill://scripts/iam_user_provision.py list-users --json > /tmp/out.json
# Compare against env values inside Python so no credential ever appears on the command line or in
# terminal history, and print only the verdict.
python3 - <<'PY'
import os
path = "/tmp/out.json"
text = open(path, encoding="utf-8").read()
names = ("HW_ACCESS_KEY", "HW_SECRET_KEY", "HW_SECURITY_TOKEN",
         "HUAWEICLOUD_SDK_AK", "HUAWEICLOUD_SDK_SK", "HUAWEICLOUD_SDK_SECURITY_TOKEN")
leaked = [name for name in names if os.environ.get(name) and os.environ[name] in text]
print("leaked variables: " + ", ".join(leaked) if leaked else "no credential value leaked")
PY
rm -f /tmp/out.json     # never leave command output containing credentials on disk
```

Expected: `no credential value leaked`. If any variable name is printed, treat it as a security defect
and do not paste the file contents anywhere.

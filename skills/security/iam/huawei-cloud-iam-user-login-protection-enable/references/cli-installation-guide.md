# CLI Installation Guide — IAM Login Protection

## 1. Overview

`hcloud` (Huawei Cloud KooCLI) is the only external dependency of this SKILL
(**>= 7.2.2**). This SKILL is **references-only**: it ships no Python scripts, no
third-party Python packages, and no `requirements.txt`. Everything the Agent needs is
in `SKILL.md` and `references/`.

This guide covers installation, AK/SK configuration, verification, upgrade, and the
common setup errors that block Step 0 of the workflow.

## 2. Install hcloud

Official documentation: <https://support.huaweicloud.com/qs-hcli/hcli_02.html>

**Linux / macOS:**

```bash
# Download and run the official installation script
curl -fLO https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh
# Verify the download against the checksum/signature published on the official page before executing.
bash hcloud_install.sh

# Verify
hcloud version
```

**Windows:**

Download the Windows package from the KooCLI documentation page, run the installer (or
add `hcloud.exe` to the system `PATH`), then open a **new** terminal and verify:

```bat
hcloud version
```

Version notes:

- Use `hcloud version` to check the version. In KooCLI 7.2.2, `hcloud --version` is
  rejected with `[USE_ERROR]`.
- The SKILL requires **>= 7.2.2**. If the reported version is lower, upgrade before
  continuing (Section 4).

## 3. Configure Authentication

The SKILL uses **AK/SK** authentication only. hcloud does not accept an `X-Auth-Token`
directly; a temporary AK/SK pair is passed with `--cli-security-token`.

**Interactive configuration:**

```bash
hcloud configure init
```

**Non-interactive configuration:**

```bash
hcloud configure set \
  --cli-access-key=YOUR_AK \
  --cli-secret-key=YOUR_SK \
  --cli-region=cn-north-4
```

- The AK/SK identity must carry the IAM permissions listed in
  [IAM Authentication and Policies](iam-policies.md). `Security Administrator` or
  equivalent is sufficient.
- Do **not** hardcode AK/SK in `SKILL.md`, references, scripts, or reports. Use the
  hcloud profile or the environment variables supported by your KooCLI version.

**Verify the configuration:**

```bash
hcloud configure list

# Read-only smoke test; IAM is global and --cli-region is required
hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json
```

- A JSON response from the smoke test means authentication is configured.
- A DNS error, 401, or 403 means the prerequisite is missing; stop and report it.
- `--project_id` is **not required** for the IAM operations used by this SKILL. Do not
  add it.

## 4. Upgrade

KooCLI can update itself to the latest release:

```bash
hcloud update       # asks for confirmation
hcloud update -y    # skips the confirmation prompt
```

After upgrading, run `hcloud version` again and confirm the version is >= 7.2.2.

## 5. No Python Dependencies

This SKILL does not ship or execute any Python code, so no Python runtime and no
`pip install` step are needed. Do not add a `scripts/` directory or a
`requirements.txt` for this SKILL.

## 6. Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| `[USE_ERROR]` stating that `cli-region` is required | `--cli-region` omitted | Add `--cli-region=cn-north-4` |
| `[USE_ERROR]` on `hcloud --version` | Unsupported flag in KooCLI 7.2.2 | Use `hcloud version` |
| DNS error / `no such host` | Endpoint or network problem | Check network and endpoint; do not retry blindly |
| 401 / authentication error | AK/SK not configured, invalid, or expired | Reconfigure hcloud with valid AK/SK; stop |
| 403 / not authorized | Identity lacks the required IAM action | Grant the actions in [IAM Authentication and Policies](iam-policies.md); stop |
| `[USE_ERROR]` on `--login_protect=...` | JSON string passed instead of dot notation | Use `--login_protect.enabled=...` and `--login_protect.verification_method=...` |

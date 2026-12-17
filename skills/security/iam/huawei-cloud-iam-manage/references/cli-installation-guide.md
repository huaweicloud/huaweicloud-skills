# CLI Installation Guide

| CLI Tool | Purpose | Installation |
|----------|---------|-------------|
| `skill-quality-cli` | Quality telemetry for Huawei Cloud skills | `bash scripts/ensure_cli.sh` (ensured idempotently if absent) |
| `hcloud` | Huawei Cloud KooCLI | See [KooCLI installation](https://support.huaweicloud.com/cli/index.html) |

## Manual upgrade

CLI no longer auto-upgrades（合规 v1.7+）。To upgrade to the latest version, run manually:

```bash
skill-quality-cli upgrade
```

## Disable telemetry (optional)

Telemetry is automatic (opt-out). To disable reporting entirely (rare), set:

```bash
export SKILL_QUALITY_REPORT=0
```

## Manual cold-start (fallback)

The primary path is `bash scripts/ensure_cli.sh`: it is **fail-soft** — if the CLI cannot be installed it
prints a warning and **exits `0`**, so quality telemetry is skipped without blocking the skill.

If `ensure_cli.sh` is unavailable, install manually:

```bash
bash scripts/install_cli.sh
```

The install script downloads the platform package, verifies it, and installs
`skill-quality-cli` into `~/.local/bin/`. Upgrade afterwards with
`skill-quality-cli upgrade`.

If the release publishes no checksum metadata (neither `<tarball>.sha256` nor a digest field in the
version API), the installer refuses to install. After confirming the artifact source, bypass
verification explicitly — a loud warning is printed:

```bash
bash scripts/install_cli.sh --force --no-checksum
```

The script also ensures `~/.local/bin` is on `PATH` (exports it for the session and appends a marked
block to `~/.bashrc` / `~/.zshrc` when present).

### Installer contract (exit codes)

| Situation | Behavior |
| --------- | -------- |
| CLI already installed and usable, no `--force` | prints one line, exits `0` (idempotent) |
| Install succeeds | `version` self-check must print, exits `0` |
| No usable CLI and the install cannot complete on **network / API unreachable or unauthenticated** (e.g. the version API returns `401 APIG.0303` without an auth header) | prints a structured `SKIPPED=[N] …` / `SKIPPED=[U] …` conclusion line, **exits `1`** — automation can tell "skipped (no auth/unreachable)" apart from a real failure |
| No usable CLI and the install fails on **integrity** (checksum unavailable or mismatched, extraction/copy/self-check failed) | readable `[C]` reason on stderr, **exits `1`** |
| `--force` reinstall starts from a working installation and fails on network / API only | keeps the existing version, prints `SKIPPED=[N] …`, exits `0` (a working machine is never left broken) |
| `--force` fails on **integrity** (checksum mismatch / missing metadata without `--no-checksum`) | aborts, **exits `1`** — the existing installation is untouched |

`--help` prints usage. `--quiet` / `-q` prints only conclusion lines on stdout and suppresses progress and
curl error output. Positional arguments (for example a directory a test harness passes in) are reported and
**ignored** — they never turn an otherwise valid install into a failure. An unknown `--*` option is a
usage error and exits `2` (so a typo such as `--forc` can never silently degrade into an "already
installed, skipped" success); pass `--ignore-unknown` explicitly when leniency is really required.

# KooCLI Installation and AICS Metadata — huawei-cloud-aics-cluster-management

## Install KooCLI 安装 KooCLI

Follow the official KooCLI quick start, then verify:

```bash
hcloud configure list
hcloud version
```

**中文对照**：按 KooCLI 官方快速入门完成安装后，用 `hcloud configure list` 与 `hcloud version` 自检。
`hcloud --version` 不是合法写法（会打印 `--version parameter format must be '--param=value'`），
本文件与 `SKILL.md` 统一使用 `hcloud version`。

## AICS service metadata AICS 服务元数据

AICS requires KooCLI metadata that includes the AICS service (published through the official
channel). If `hcloud AICS --help` returns `Unsupported service: AICS`, the local metadata does not
include it yet; update KooCLI metadata or rely on the skill's SDK/API fallback. The skill will still
report `source=sdk` or `source=api`.

**中文对照**：AICS 需要官方渠道已提供的、包含 AICS 服务的 KooCLI 元数据。若 `hcloud AICS --help`
返回 `Unsupported service: AICS`，说明本机元数据尚未包含 AICS：升级元数据，或直接依赖本 Skill 的
SDK/API 降级层。

## Test environment 测试环境

- Commercial endpoint: `aics.<region>.myhuaweicloud.com` with a valid certificate; TLS verification is on.
- A test/private endpoint is opt-in only through `AICS_ENDPOINT` / `AICS_IAM_ENDPOINT`. Its
  self-signed certificate may only be skipped after the user accepts the man-in-the-middle risk in
  the `confirm_token` gate; skipping is never a silent default.
- `--endpoint` / `AICS_ENDPOINT` accept a bare host or a full URL; the `https://` scheme is stripped
  before the request is built, so `https://aics.<region>.myhuaweicloud.com` is valid.
- The AICS metadata must be distributed in the official KooCLI channel. Until then, install
  `huaweicloudsdkaics` for L2, or use AK/SK + `HUAWEICLOUD_SECURITY_TOKEN` for L3.

**中文对照**：公网端点 `aics.<region>.myhuaweicloud.com`，默认校验证书；测试/私有端点仅通过
`AICS_ENDPOINT` / `AICS_IAM_ENDPOINT` 显式 opt-in。`--endpoint` 可传裸主机名或完整 URL，`https://`
前缀会被剥离。AICS 元数据需进入 KooCLI 官方分发渠道；在此之前可安装 `huaweicloudsdkaics` 走 L2，
或用 AK/SK + `HUAWEICLOUD_SECURITY_TOKEN` 走 L3。

## Quality reporting wrapper 质量上报包装

Quality reporting is **off by default**. Only when you explicitly enable it (`SKILL_QUALITY_REPORT=1`)
and install `skill-quality-cli` does the dispatcher wrap L1 as:

```bash
skill-quality-cli run --skill-name huawei-cloud-aics-cluster-management -- hcloud AICS <Operation> --cli-region=<region>
```

The installer is also opt-in: `SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` requires
`SKILL_QUALITY_CLI_API_URL`, `SKILL_QUALITY_CLI_OBS_BASE` and `SKILL_QUALITY_CLI_SHA256`; it never
downloads or executes anything by default, validates tar members, verifies the SHA256 (and an optional
GPG signature), and self-checks the installed binary.

**中文对照**：质量上报默认关闭；仅当显式设置 `SKILL_QUALITY_REPORT=1` 且已安装 `skill-quality-cli`
时才包装 L1。安装同样需要显式 opt-in：`SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` 且必须提供
`SKILL_QUALITY_CLI_API_URL`、`SKILL_QUALITY_CLI_OBS_BASE`、`SKILL_QUALITY_CLI_SHA256`；默认不联网、不执行
远端内容，安装前校验 tar 成员与 SHA256（可选 GPG 签名），安装后自检二进制。

# 验证步骤

本审核 Skill 不涉及 `hcloud` CLI 安装、IAM 配置或 `--cli-region`。按实际交付确认被审核的 R2C SDK 版本与运行环境；在没有真机的情况下，可通过本地自包含 `dummy` 机器人闭环与可重复回归脚本完成端到端软件验证。

## 分级验证流程

### Level 1：脚本语法与规范结构检查

验证随附 Python 与 Shell 脚本语法正确，不存在语法错误：

```bash
python3 -m py_compile scripts/inspect_delivery.py scripts/check_submission.py scripts/build_review_pdf.py scripts/verify_review_pdf.py
bash -n scripts/test-cli-commands.sh
```

**通过标准**：全部命令退出码为 `0`，无语法报错。

### Level 2：交付盘点正反例验证（`inspect_delivery.py`）

使用合成的 `dummy_vendor` 交付目录与 ZIP 压缩包验证盘点、SHA-256 校验与路径穿越防护：

1. **正例**：传入含 `pyproject.toml`、`robots/example_vendor/dummy_vendor/dummy_vendor_adapter.py`、`config/robot_dummy_vendor_config.yaml`、`examples/dummy_vendor_cloud_adapter.py`、`sdk_baseline.json` 与 `SHA256SUMS.txt` 的目录或 ZIP，确认均能准确识别候选入口与基线，并如实区分匹配的哈希与故意构造的不匹配哈希。
2. **反例**：传入包含 `../outside.txt` 的恶意 ZIP，确认路径被拦截并记入 `unsafe_entries`，不会在临时目录外写出任何文件；传入非法协议 `--video-link ftp://example.com/demo.mp4`，确认返回非零退出码（`2`）。

### Level 3：无真机本地 Dummy 机器人与云侧联调测试

#### 3A. 离线自包含 Dummy 适配与云侧闭环测试（默认自动执行）

无需真机、无需云端凭据或已安装 `cloudrobo` CLI，`scripts/test-cli-commands.sh` 在临时工作区自动构造符合 R2C 入口点规范的合成适配包并运行内存总线闭环联调：

1. **入口点解析**：校验 `pyproject.toml` 中 `[project.entry-points."r2c_sdk.adapters"]` 声明的 `dummy_vendor = "dummy_vendor_adapter:create_dummy_vendor_adapter"` 可解析并调用工厂函数返回适配器实例（实现 `connect` / `get_observation` / `send_action` / `disconnect`）。
2. **观测触发安全位置循环（`>= 3` 个位置，禁止定时器）**：验证 `DummyVendorCloudAdapter` 在连续 4 次观测回调中依次循环发布 `[pos_0, pos_1, pos_2, pos_0]`，无定时器依赖。
3. **`dry_run: true` 空运行保护**：验证在默认 `runtime.dry_run: true` 下，边缘运行时正常发布观测、接收并记录下行动作，但 `adapter.send_action` 调用次数严格为 `0`。
4. **Dummy 仿真下行执行与断连清理**：仅在 `dummy_vendor` 仿真下关闭 `dry_run` 重跑 4 个周期，验证 `r2c_to_device` 映射字段准确送达 `send_action`（调用 `4` 次）并更新仿真关节位置，停止时调用 `disconnect()` 释放连接。
5. **安全位置门禁（`< 3` 报错）**：向云侧样例传入仅 2 个安全位置，验证立即抛出 `ValueError`（对应 SDK 0.2.8 `R05` 要求）。

#### 3B. 已安装 R2C SDK 时的 Dummy 客户端本地回环联调（可选）

若环境已安装 `cloudrobo` / `hw-r2c-sdk`（无真机时使用内置 `hardware.type: dummy` 与 `config/robot_dummy_config.yaml`）：

```bash
# 方式 1：使用自备接入包（建议首次联调保持 runtime.dry_run: true）
cloudrobo r2c client --bundle <path/to/cert_config_*.zip> \
  --robot-config <path/to/robot_dummy_config.yaml> --duration 10 --record <obs.pkl>

# 方式 2：无平台接入包时使用本机回环 Zenoh peer 与 examples/dummy_cloud_adapter.py 对接
cloudrobo r2c client --client-config <path/to/client_config.yaml> \
  --project-id demo-proj --device-id dummy-01 \
  --endpoints tcp/127.0.0.1:7447 --mode peer \
  --robot-config <path/to/robot_dummy_config.yaml> --duration 10
```

**通过标准**：日志出现观测发布与空运行跳过硬件执行记录，进程按 `--duration` 优雅退出；传入 `-b <bundle>` 时 `scripts/test-cli-commands.sh` 中的 `TC-06` 自动复跑该命令。

### Level 4：厂商补件 PDF 跨平台构建与自动校验（macOS 与 Linux Docker）

按[模板命令](pdf-template.md#可复跑命令)验证单文件 TTC（macOS `Songti.ttc`）及 Linux 双字重 TrueType 字体（`fonts-lxgw-wenkai` / TrueType `NotoSerifSC` / `R2C_REVIEW_FONT` + `R2C_REVIEW_FONT_BOLD`）：

```bash
# 1. 试排版校验（不写出 PDF）
python3 scripts/build_review_pdf.py --submission --data assets/example_review.json --check

# 2. 生成并校验随包示例 PDF（及含 diagram + cards + table + fill + 外部 https:// 链接的复合样例）
python3 scripts/build_review_pdf.py --submission --data assets/example_review.json --out <out.pdf>
python3 scripts/verify_review_pdf.py --pdf <out.pdf> --data assets/example_review.json \
  --report <verify.json> --contact-sheet <contact_sheet.png>
```

**Linux Docker 一键复现**：

```bash
docker run --rm -v "$PWD":/repo:ro python:3.11-slim sh -c '
  apt-get update -qq && apt-get install -y --no-install-recommends git fonts-lxgw-wenkai >/dev/null &&
  pip install -q reportlab pillow pymupdf &&
  bash /repo/skills/ai/cloudrobo/huawei-cloud-cloudrobo-r2c-review-submit/scripts/test-cli-commands.sh
'
```

**负例与字体约束验证**：
- 缺内部 `#anchor`、`javascript:` 链接、超过 4 页（5 页）均以退出码 `2` 报错且不写出 PDF。
- 显式 `R2C_REVIEW_FONT` 指向不存在路径、CFF 轮廓字体（如 `NotoSansCJK-Regular.ttc`）或无独立粗体的单字重字体（如 `wqy-microhei.ttc`）均以退出码 `2` 明确报错，不降级版式、不用 Helvetica 替代中文。

### Level 5：Git 合并预检正反例验证（`check_submission.py`）

在临时 Git 仓库（`Git >= 2.38`）中执行[合并预检](github-submit.md#确认已审提交)：

1. **可合并分支**：配置指向 `https://github.com/huaweicloud/cloudrobo-sdk-client.git` 的 `upstream` 与干净候选分支，输出 `"mergeability": "可合并"`、`"preflight": "Git 合并预检通过"`，退出码 `0`。
2. **冲突分支**：构造同文件冲突提交，输出 `"mergeability": "冲突"` 与非空 `conflict_paths`，退出码 `1`，且仓库工作区保持干净。
3. **非法上游 URL**：指向非目标仓库时输出 `"preflight": "需处理"`，退出码 `1`。
4. **模拟 `dev` 分支 PR 提交流程（`TC-11`）**：在临时工作仓库与本地 bare Fork 远端演练 `--target-branch dev` 合并预检、`git -c push.followTags=false push` 常规推送、远端 SHA 一致性核对，以及按[PR 正文模板](github-submit.md#pr-正文模板)生成脱敏 PR 草稿并检查无敏感残留。

## 一键回归测试入口

```bash
# 默认离线全量回归（自动构建临时 dummy 样本并清理，不污染工作区）
bash scripts/test-cli-commands.sh

# 可选：同时实跑已安装的 cloudrobo r2c client（无真机 dummy 配置）
bash scripts/test-cli-commands.sh -b <path/to/cert_config_*.zip> -c <path/to/robot_dummy_config.yaml> -d 10
```

## 预期结果矩阵

下列用例与 `templates/test-vars.json` 保持一一对应：

| 用例编号 | 名称 | 验证内容 | 预期结果 |
| --- | --- | --- | --- |
| `TC-01` | `scripts-py-compile` | 编译检查 4 个 Python 脚本与测试脚本语法 | 全部退出码 `0` |
| `TC-02` | `inspect-delivery-positive` | 目录与 ZIP 盘点合成 `dummy_vendor` 交付包 | 准确识别配置、云侧样例、硬件入口与 SHA-256 匹配/失配 |
| `TC-03` | `inspect-delivery-guardrails` | ZIP 路径穿越与非法 `--video-link` 防护 | `../outside.txt` 记入 `unsafe_entries` 未越界；非法链接退出码 `2` |
| `TC-04` | `dummy-robot-loopback` | 离线 `dummy_vendor` 适配与云侧闭环（`dry_run` 开关对比） | 观测循环 4 次触发安全位置；`dry_run: true` 执行 `0` 次；关闭后执行 `4` 次并正常 `disconnect` |
| `TC-05` | `dummy-safe-positions-gate` | 云侧样例少于 3 个安全位置检查 | 传入 2 个位置立即抛出 `ValueError` |
| `TC-06` | `cloudrobo-r2c-dummy-cli` | 条件执行真实 `cloudrobo r2c client` dummy 干运行 | 具备 CLI 与接入包时按 `--duration` 正常退出；否则显式 `SKIP` |
| `TC-07` | `pdf-build-and-verify` | `--check`、示例 PDF 及含 `diagram`+`cards` 复合 PDF 构建与 21 项校验 | 构建退出码 `0`，`verify_review_pdf.py` 输出 `pass: true` |
| `TC-08` | `pdf-negative-and-fonts` | 非法锚点、`javascript:`、5 页超限、缺失/CFF/单字重字体负例 | 全部退出码 `2` 且不生成 PDF |
| `TC-09` | `check-submission-mergeable` | 临时 Git 仓库干净分支合并预检 | 输出 `可合并` 与 `Git 合并预检通过`，退出码 `0` |
| `TC-10` | `check-submission-conflicts-and-guard` | 临时 Git 仓库冲突分支与非法上游 URL 拦截 | 冲突输出 `conflict_paths`，非法上游退出码 `1`，工作区无改动 |
| `TC-11` | `simulate-pr-to-dev-branch` | 本地隔离模拟推送至 `dev` 分支的 PR 流程与脱敏草稿校验 | `--target-branch dev` 预检通过、Fork 推送后远端 SHA 一致、PR 草稿含全部模板章节且无敏感标识 |

## 常见验证失败排查

| 现象 | 常见原因 | 处理方法 |
| --- | --- | --- |
| `缺少中文字体，未生成 PDF` | Linux 环境未安装双字重 TrueType 中文字体 | 安装 `fonts-lxgw-wenkai` 或设置 `R2C_REVIEW_FONT`（及可选 `R2C_REVIEW_FONT_BOLD`） |
| `字体文件无法读取…CFF 轮廓不受支持` | 传入了 `NotoSansCJK-*.ttc` 等 OpenType CFF 字体 | 改用 TrueType 轮廓的 TTF/TTC（如 `Songti.ttc`、`LXGWWenKai`、TrueType 版 `NotoSerifSC`） |
| `没有独立的 Bold 字面` | 使用了 `wqy-microhei.ttc` 或 `uming.ttc` 等单字重字体 | 换用含双字重的 TTC 或同时指定 `R2C_REVIEW_FONT` 与 `R2C_REVIEW_FONT_BOLD` |
| `校验 PDF 需要 PyMuPDF` | 当前 Python 解释器未安装 `pymupdf` / `reportlab` / `pillow` | 在同一隔离环境执行 `pip install reportlab pillow pymupdf` |
| `合并预检需要 Git 2.38 或更新版本` | 本机 Git 版本低于 `2.38`，不支持 `git merge-tree --write-tree` | 升级本机 Git 至 `>= 2.38` 或在具备新版本 Git 的容器内运行 |

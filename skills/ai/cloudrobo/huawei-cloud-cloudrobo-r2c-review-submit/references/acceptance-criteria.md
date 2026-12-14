# 验收标准

## 功能验收标准

### 交付盘点与安全边界

| 编号 | 标准 | 验证方式 |
| --- | --- | --- |
| AC-01 | 能从目录与 ZIP 准确盘点机器人配置、云侧样例、硬件适配入口、基线与视频线索 | 对合成 `dummy_vendor` 目录与 ZIP 运行 `inspect_delivery.py`，两类输入均定位完整 |
| AC-02 | 能准确校验 `SHA256SUMS.txt` 并区分匹配与失配文件 | 构造 1 条匹配与 1 条失配哈希，输出 `checked=2, matched=1` 且列出失配路径 |
| AC-03 | 拒绝 ZIP 路径穿越与非法视频链接协议 | 含 `../outside.txt` 的 ZIP 仅将其记入 `unsafe_entries`；`ftp://` 链接返回退出码 `2` |

### 无真机 Dummy 机器人与云侧联调

| 编号 | 标准 | 验证方式 |
| --- | --- | --- |
| AC-04 | 符合规范的适配包可通过 `r2c_sdk.adapters` 入口点发现并实例化适配器 | 从合成 `pyproject.toml` 解析工厂函数并成功执行 `connect` / `get_observation` / `disconnect` |
| AC-05 | 配置、适配入口、样例、型号 README 与候选代码一致，能复现声明能力 | 云侧样例由观测回调触发循环发布 `>=3` 个安全位置，禁止定时器驱动 |
| AC-06 | 默认空运行（`dry_run: true`）上报观测并记录动作，同时保持硬件动作禁用 | 闭环 4 轮测试中观测全部发出、动作全部记录，`adapter.send_action` 调用为 `0` |
| AC-07 | 仅在 Dummy 仿真关闭 `dry_run` 时，`r2c_to_device` 映射动作可达 `send_action` | 关闭 `dry_run` 重跑 4 轮后 `send_action` 收到 4 条目标位置并调用 `disconnect()` |
| AC-08 | 云侧样例安全位置数量少于 3 个时强制报错（SDK 0.2.8 `R05`） | 传入 2 个位置初始化云侧样例，抛出 `ValueError` |

### 厂商评审 PDF 跨平台生成与校验

| 编号 | 标准 | 验证方式 |
| --- | --- | --- |
| AC-09 | 支持 macOS 单文件 TTC（`Songti.ttc`）与 Linux 双字重 TrueType 字体（含分文件对） | 在 macOS 或 Linux Docker（`fonts-lxgw-wenkai` / 显式双字重环境）下 `--submission` 生成通过 |
| AC-10 | 示范数据使用通用占位名称，正式报告仅包含获准披露的信息 | 检查 `assets/example_review.json` 与生成 PDF，无真实厂商/型号、真实 IP 与本机路径 |
| AC-11 | 生成的 PDF（含目录树、链接、架构图、双栏卡片与表格）通过全部自动校验并生成拼图 | `verify_review_pdf.py` 退出码 `0`、`pass: true`，全部嵌入双字重字体且无乱码或越界 |
| AC-12 | 非法输入与不合格字体（缺锚点、`javascript:`、超 4 页、缺失/CFF/单字重字体）严格报错 | 各类负例均以退出码 `2` 终止且不写出 PDF 文件 |

### Git 合并预检与工具边界

| 编号 | 标准 | 验证方式 |
| --- | --- | --- |
| AC-13 | 可提交候选具备明确目标分支与候选 SHA，通过合并预检并保留工作区原状 | 临时 Git 仓库运行 `check_submission.py` 返回退出码 `0`、`可合并` 且工作树无变更 |
| AC-14 | 冲突提交或非法上游 URL 被准确拦截并说明原因 | 冲突场景退出码 `1` 并列出 `conflict_paths`；非目标上游 URL 退出码 `1` |
| AC-15 | 本 Skill 不涉及 `hcloud` CLI 安装、IAM 配置或 `--cli-region` | `references/iam-policies.md` 与 `references/verification-method.md` 明确声明不适用并记录理由 |
| AC-16 | 能完成针对 `dev` 分支的离线模拟推送、远端 SHA 核对与脱敏 PR 草稿生成 | 本地 bare Fork 仓库运行 `--target-branch dev` 预检与常规推送，远端 SHA 一致且草稿符合模板 |

## 非功能验收标准

| 编号 | 标准 | 验证方式 |
| --- | --- | --- |
| NFR-01 | 无硬编码凭据（AK/SK）、私钥口令或真实设备私网地址 | 安全扫描与人工核查 `findings=0` |
| NFR-02 | 无硬编码本机工作区或用户目录绝对路径与未清理临时产物 | 运行脚本全部使用 `mktemp -d` + `trap` 清理，无本机路径残留 |
| NFR-03 | 不包含 `tests/`、`test/` 目录或 `test_*.py` / `*_test.py` 测试源码 | 仅使用 `templates/test-vars.json` 与 `scripts/test-cli-commands.sh` |
| NFR-04 | `SKILL.md` frontmatter 合法、包含 `触发条件：` 冒号句式且无跨 Skill 调用 | `yaml.safe_load` 解析通过，正则命中 `触发条件：` |
| NFR-05 | 参考文档全为 kebab-case；总文件数 `<= 30`、总大小 `<= 40 MB`、`SKILL.md <= 500` 行 | `validate-skill.sh` 结构检查全部符合规范 |
| NFR-06 | 所有对远端仓库的推送或 PR 创建必须先取得用户明确授权 | `SKILL.md` 与 `references/github-submit.md` 明确限定授权前置条件 |

## 测试用例汇总

| 测试类别 | 用例数量 | 对应编号 | 说明 |
| --- | --- | --- | --- |
| 语法与结构静态检查 | 1 | `TC-01` | Python 编译与 Shell 语法校验 |
| 交付盘点正反例 | 2 | `TC-02` ~ `TC-03` | 目录/ZIP、SHA-256、路径穿越与链接协议拦截 |
| 无真机 Dummy 联调 | 3 | `TC-04` ~ `TC-06` | 离线闭环（`dry_run` 开关+`>=3` 位置门禁）及可选 `cloudrobo` CLI 实跑 |
| PDF 跨平台构建与校验 | 2 | `TC-07` ~ `TC-08` | macOS/Linux 字体自动与显式配对、复合区块校验及负例拦截 |
| Git 合并预检与模拟提交流程 | 3 | `TC-09` ~ `TC-11` | 可合并、冲突路径输出、上游 URL 守卫及 `dev` 分支模拟 PR 推送与草稿脱敏 |
| **合计** | **11** | **`TC-01` ~ `TC-11`** | 机器可读定义见 `templates/test-vars.json`，执行入口为 `scripts/test-cli-commands.sh` |

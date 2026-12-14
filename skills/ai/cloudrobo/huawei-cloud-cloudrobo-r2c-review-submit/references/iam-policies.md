# 权限与访问控制

本 Skill 不调用华为云 REST API 或 `hcloud` CLI，因此不需要华为云 `AK`/`SK`，也不需要配置 IAM 权限策略。

## 认证与凭据边界

所有材料审核、离线联调与 PDF 生成均在本地或隔离测试环境完成；仅在用户明确授权推送或创建 PR 时使用本机 Git / GitHub 身份：

| 组件 / 操作 | 用途说明 | 所需认证 / 凭据 |
| --- | --- | --- |
| 交付盘点脚本（`scripts/inspect_delivery.py`） | 只读解析厂商交付目录或 ZIP 压缩包 | 无 |
| 无真机 Dummy 联调测试（`scripts/test-cli-commands.sh`） | 在临时隔离目录运行合成 `dummy_vendor` 闭环测试 | 无 |
| PDF 构建与校验（`scripts/build_review_pdf.py`、`scripts/verify_review_pdf.py`） | 读取评审 JSON 并生成/校验 A4 补件 PDF 与拼图 | 无 |
| 本地合并预检（`scripts/check_submission.py`） | 本地只读计算 Git `merge-tree` 可合并性 | 无（仅校验上游远端 URL） |
| 可选 R2C SDK 端侧实跑 | 使用 `dummy` 适配器启动 `cloudrobo r2c client` | 用户自行导出的 mTLS 接入包或本机 `127.0.0.1` 回环 `peer` 会话 |
| 可选 GitHub PR 推送与创建 | 仅在用户明确授权后向获准分支推送或创建/更新 PR | 本机已认证的 Git / `gh` 身份（目标限制为 `huaweicloud/cloudrobo-sdk-client` 或获准 Fork） |

## 最小权限与安全约束

- **禁止硬编码凭据**：严禁在文档、脚本、测试配置或提交差异中写入华为云 AK/SK、设备接入证书包、私钥或口令。
- **不导出或托管设备证书**：设备 mTLS 接入包由用户自行保管并通过外部参数（如 `--bundle <path>`）或环境变量（如 `--private-key-password-env`）传入，本 Skill 不生成、不读取私钥明文、不打印口令。
- **远端写入需显式授权**：执行 `git push` 或 `gh pr create` / `gh pr edit` 前必须取得用户明确授权，并先确认来源仓库、分支与目标分支。
- **公开提交脱敏**：推送前必须核对候选代码、配置、测试、README 与 PR 正文，移除真实设备内网 IP、私网网关、RTSP 地址、序列号、个人联系方式及本机工作区绝对路径；示例与测试仅使用占位符或本机回环地址 `127.0.0.1`。

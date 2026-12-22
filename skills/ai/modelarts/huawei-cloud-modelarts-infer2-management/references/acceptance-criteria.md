# 验收标准（Acceptance Criteria）

发布前逐项核对，全部通过方可视为可用。

## 结构与内容
- [ ] `SKILL.md` frontmatter 仅含 `name`/`description`，`name = huawei-cloud-modelarts-infer2-management`。
- [ ] description 含能力概述 + 明确 triggers（中英文）。
- [ ] 有 **Scope boundary**（只做 V2 推理服务管理，指向其它 skill）。
- [ ] 有 **Security & Credential Check**（禁止 echo/读取 AK/SK、禁止命令行传密钥）。
- [ ] 有 **Known Capability Limitations**（真机验证的限制）。
- [ ] `references/` 关键文档齐全：api-paths / known-issues / cli-installation-guide / cli-command-examples / iam-policies / verification-method / acceptance-criteria / dataflow-diagram / pricing-inquiry。
- [ ] `scripts/` 含 infer_api.py / auth.py / api_catalog.json（+ query-pricing.sh）。

## 功能（真实可跑）
- [ ] `python3 infer_api.py list-ops` 输出 **61** 个接口。
- [ ] `show-op create_infer_service` 能显示 method/path/body 字段。
- [ ] `--dryrun` 不联网、无需 token 即可打印将发出的请求。
- [ ] 只读接口（list/show/events/flavors）在真实账号返回 HTTP 200。
- [ ] 创建接口能通过校验（补齐 auth_type/upgrade_config、去掉 image.id 后 HTTP 200）。
- [ ] 扩缩容走 PUT + body `{count}`。
- [ ] `service-log`：服务开启 LTS 时走 LTS、未开启时走 V2 `/log` WebSocket，均能查到真实运行日志（含部署中）。
- [ ] 删除走 `batch_delete_infer_services`。

## 安全
- [ ] 无硬编码密钥/Token；不 echo/读取凭证文件。
- [ ] IAM Token 只经 env/600 文件/getpass 提供。
- [ ] 含 token 的临时文件写 `/tmp`。

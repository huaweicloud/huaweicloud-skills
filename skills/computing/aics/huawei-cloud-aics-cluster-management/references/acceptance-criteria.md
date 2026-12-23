# Acceptance Criteria — huawei-cloud-aics-cluster-management

- [ ] All 13 operations are registered and listed by `--list-operations`.
- [ ] Every operation returns the unified `status / data / error / source / markdown` contract.
- [ ] `source` identifies the successful layer (`cli`, `sdk`, `api`).
- [ ] L1 output error markers trigger a fallback even when the exit code is 0.
- [ ] Risky operations require `confirm_token`; without a token zero API calls are made.
- [ ] A confirm token is single use and bound to the operation and parameters.
- [ ] `delete` / `irreversible` prompts carry the `IRREVERSIBLE:` directive and
      `data.human_confirmation_required=true`; the agent relays them instead of self-approving.
- [ ] Credentials resolve from environment variables first, then the active hcloud profile.
- [ ] No credentials are printed, logged or written by the skill.
- [ ] SKILL.md trigger words cover Chinese and English user intents.
- [ ] This skill's operation set does not overlap the other AICS skills.
- [ ] A complex body reaches all three layers: L1 sends `--cli-jsonInput`, L2 merges it into the SDK
      request kwargs, L3 into the HTTP body; no layer silently drops it.
- [ ] `metadata` / `tags` travel as `[{"key": ..., "value": ...}]`; an object input is rewritten for
      every layer (the service answers `SYS.0400 expected ArrayList` to an object).
- [ ] A failed or empty result is final: no re-submitted request and no cross-operation
      "confirmation" call.
- [ ] The region is free-form: any commercial region the user names works (the sample list is not an
      allow-list, so a newly launched site needs no code change); a malformed code returns
      `invalid_region` with zero API calls.
- [ ] Public documentation only cites officially published information — no internal version or
      release-batch codes.

## 中文对照 Acceptance Criteria 验收清单（中文）

- [ ] 13 个 operation 全部注册且可被 `--list-operations` 列出。
- [ ] 每个 operation 都返回统一契约 `status / data / error / source / markdown`。
- [ ] `source` 标识实际成功的层级（`cli` / `sdk` / `api`）。
- [ ] L1 输出含错误标记时即使退出码为 0 也触发降级。
- [ ] 风险操作需要 `confirm_token`；无 token 时零 API 调用。
- [ ] confirm token 单次有效且绑定 operation 与参数。
- [ ] `delete` / `irreversible` 的提示带 `IRREVERSIBLE:` 指令与 `data.human_confirmation_required=true`。
- [ ] 凭证先取环境变量、再兜底活动 hcloud profile。
- [ ] Skill 不打印、不记录、不落盘任何凭据。
- [ ] 本 Skill 的操作集与其它 AICS Skill 无交集。
- [ ] 复杂请求体三层一致下发：L1 走 `--cli-jsonInput`，L2 并入 SDK 请求 kwargs，L3 并入 HTTP body，任何一层都不静默丢弃。
- [ ] `metadata` / `tags` 按 `[{"key": ..., "value": ...}]` 发出；传对象时三层都会改写（对象形态会被服务回 `SYS.0400 expected ArrayList`）。
- [ ] 失败或空结果是终态：不重复提交请求、不改调其它 operation 做「复核」。
- [ ] 区域为自由填写：用户给出的任何商用区域都可直接用（示例清单不是白名单，新上局点无需改代码）；
      代号格式不合法返回 `invalid_region` 且零 API 调用。
- [ ] 对外文档只引用官方已发布的信息，不出现内部版本号或发布批次代号。

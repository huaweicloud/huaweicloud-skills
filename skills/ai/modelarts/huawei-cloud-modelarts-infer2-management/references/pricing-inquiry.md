# 按需询价（BSS Pricing Inquiry）

创建/扩容 V2 推理服务会占用 NPU/GPU 规格并产生费用。**在创建/扩缩容等计费操作前，建议先展示预估费用供用户确认。**

## 现状与限制
- **KooCLI（hcloud）新版本已不再支持 BSS 询价接口**（如 7.3.12+ 移除相关 Action），因此用 hcloud 直接询价可能不可用。
- 参考做法：`scripts/query-pricing.sh` 在 BSS 不可用时**明确报错并给出回退方案**，不静默失败。

## 推荐询价途径（按可用性）
1. **BSS 询价 API（若账号/版本支持）**：`POST /v2/bills/ratings/on-demand-resources`（BSS OpenAPI），根据 region、规格 `flavor`、数量、周期获取按需价格。需要 `bss:bill:view` 等权限与 BSS endpoint。
2. **API Explorer / 控制台费用计算器**：在华为云"费用中心 / 价格计算器"按规格与用量估算。
3. **规格信息**：`list_infer_cluster_flavors?type=MANAGED` 返回的 `billing.code`（如 `modelarts.bm.arm.48u.384g.npu.2d910b`）可用于价格计算器检索。

## 使用建议（供 Agent）
- 在 `create_infer_service` / `update_infer_deployment_scale` 前，先向用户说明：**将占用的 NPU 卡数（`ascend.npu`）×实例数、预计按量费用、可随时 stop 止损**。
- 若无法自动询价，明确告知用户"未能自动询价，请以控制台价格为准"，**不要**编造价格数字。

> 详见 `scripts/query-pricing.sh`（BSS 不可用时会打印上述回退说明）。

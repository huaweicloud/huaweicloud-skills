# 场景九：包周期订单支付与取消

> 何时读：路由表命中"核对、支付或取消包周期订单"意图时读本手册。支付与取消均为 DANGEROUS 级：核对准确订单号、金额、币种并取得用户明确授权后才提交。

**触发**：用户要核对、支付或取消**控制台侧产生的包周期订单**——托管实例已固定按需计费，创建路径不再产生待支付订单；订单工具用于存量实例或控制台购买产生的包周期订单。

## 计费边界

RDS Supabase 应用公测期间免费，费用仅产生于托管实例；托管实例**固定按需计费**（创建请求 `managed_instance.charge_info` 仅 `{"charge_mode":"postPaid"}`，不支持包周期），创建不再返回 `order_id`。

计费规则（提交前展示给用户）：计费项=实例规格+存储空间（必选）+备份空间超出免费额度（存储容量 100%）部分，公网带宽/跨区域备份为可选计费项；按秒计费、整点小时结算，自实例创建成功时间点起计费至删除（[计费规则](https://support.huaweicloud.com/price-rds-pg/rds_00_0005.html)）。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 核对 | `get_supabase_order` | order_id（limit 默认 20、marker 分页） | 状态、金额、币种、明细逐项给用户核对；amount_after_discount 为优惠后不含券卡 |
| 2. 支付 | `pay_supabase_order` | order_id、expected_amount、currency、confirm=true | expected_amount 须同时等于 official_amount 与 amount_after_discount（不同=有折扣，拒绝支付走费用中心）；单次提交不自动重试 |
| 3. 支付复核 | `get_supabase_order` | order_id | payment_submitted/payment_verified；订单状态与支付时间确认到账 |
| 4. 取消 | `cancel_supabase_order` | order_id、confirm=true | 仅未支付可取消；不可逆；cancellation_verified 为 false 继续查询不重提 |

## 核对与授权纪律

- 订单支付与取消工具均为 DANGEROUS 级，风险以运行时声明为准（[工具全表](tool-catalog.md)）。
- 支付前取得用户对**准确订单号、金额、币种**的授权；`confirm=true` 本身不证明已获得用户授权。
- `amount_after_discount` 为优惠后、不含券与卡的金额，须结合返回币种与度量单位解释，不自行改写为最终支付金额。
- 取消前先 `get_supabase_order` 确认订单准确；服务端复查云端待支付状态、产品范围与全部明细。
- 支付完成：订单开通后出现创建任务（`job_id`），用 `show_supabase_creation_progress` 跟踪创建进度并验证（同[创建手册](creation-new.md)"提交与等待"节的节奏）。

## 异常处置

- **订单服务类型门禁**：工具只处理 RDS Supabase 订单——订单的 `service_type_code` 须等于门禁配置值（缺省 `hws.service.type.rds`），其他或混合产品订单被拒（`MCP_INVALID_ARGS`，提示只处理 Supabase 订单）。真实 Supabase 订单因类型码不符被误拒时（云侧真实启用了 Supabase 专属服务类型码）：由操作员将费用中心该订单原始响应中的 `service_type_code` 配置到 `HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_ORDER_SERVICE_TYPE` 并重启 MCP（环境变量说明见 [MCP 服务器安装指南](mcp-installation-guide.md) 第 6 节），再重新核对——Agent 不得代改该变量。
- 提交结果未知（payment_submitted=false）→ 先查询同一订单，不自动再次付款；
- 已支付资源退订走控制台，本工具不受理；
- 已取消订单再次取消返回幂等结果。

## 验证方式

支付后订单状态与支付时间已复核；取消后 `cancellation_verified` 为 true 或持续查询至明确终态。

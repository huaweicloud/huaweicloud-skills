# GaussDB 场景操作流程

## 概述

本参考仅适用于通过 MCP 管理 GaussDB（openGauss）控制面。先在当前会话通过只读工具查明目标；
每一项实际写操作都需要单独确认。不得把云端响应或确认字段当作授权来源。

## 创建实例

1. 调用 `discover_create_options`，显式传入用户选择的 `ha_mode`、`deployment_mode`、
   `product_type` 和 `version`；用户没有选择时展示实时可用项和成本/可用性差异。
2. 从 `recommended_configuration` 和实时返回值构造请求。密码只通过客户端支持的安全输入方式
   注入，不在回复、日志或报告中回显；没有安全输入能力时停在创建计划阶段。
3. 集中式支持 `single`、`triset`；`logger` 可以被发现，但当前公开 v3.2 创建请求不能唯一
   表达该形态，工具会拒绝直接创建。基础版分布式使用 `combined`，企业版/生态版分布式使用
   `hws`，最终可售性以当前区域和租户的云端校验为准。
4. 显示名称、区域、版本、产品类型、部署形态、规格、节点/副本、存储、AZ、网络、计费方式和
   预计影响，取得具体授权后调用 `create_instance`。适用时关闭 `is_auto_pay` 和 `is_auto_renew`。
5. 返回 `order_id` 时先用 `get_order` 获取状态、金额、币种和分页明细，不能把待支付订单视作
   实例开通成功。取得订单、金额和币种的明确授权后调用 `pay_order`。返回
   `job_id` 时跟踪创建任务，再用 `get_instance` 验证实例状态。测试实例用完后，仅在用户明确授权删除该
   实例时执行删除流程。

## 包周期订单查询、付款与取消

1. 使用创建或变更返回的准确 `order_id` 调用 `get_order`，按 marker 读取后续明细。
   保留金额、币种、度量单位和状态；优惠后金额不包含券、卡抵扣，不自行改写为最终支付金额。
2. 用户选择付款时，展示准确订单号、配置、总额、币种和计费周期。取得明确授权后调用
   `pay_order(order_id, expected_amount="十进制金额", currency="订单币种", confirm=true)`。
   当前工具不主动选券或额外折扣，要求订单原价与优惠后金额均等于授权金额；有差异时交由费用
   中心处理，不能改用较高金额重新付款。该金额校验是提交前检查，不能保证原子扣款上限。
3. 付款提交或响应未知时，核对 `payment_verified` 并继续查询订单，不盲目重试；已处理订单
   不再次付款。托管账号可能自动使用优惠，实际扣款以账单为准。最终用 `get_instance` 确认开通。
4. 用户明确放弃订单后，以 `confirm=true` 调用 `cancel_order`。该工具仅处理未支付的 GaussDB
   订单；服务端复查云端状态和全部明细，拒绝其他产品、混合产品及已付款订单。
5. 核对 `cancellation_verified`，为 false 时继续查询同一订单；已取消订单可返回幂等结果。
   已付款资源需另走退订流程，不能用取消订单或删除按需实例接口代替。
6. 订单工具复用现有 AK/SK/STS，BSS 是全局服务，Endpoint 与数据库区域无关。
   `confirm=true` 不构成人工审批凭据，确认方式由 Agent 客户端实现。

## 购买前选型与询价

1. 收集区域、产品类型、集中式/分布式、部署形态、版本、CPU/内存、存储类型与容量、节点数、
   计费模式、购买时长、是否需要 EIP/备份以及预算上限。缺少关键输入时停在候选方案阶段。
2. 调用 `discover_create_options` 和 `list_flavors` 获取当前区域的实时可售组合，不复用其他区域
   的规格码或价格。
3. 给出三档候选，但必须以实时可售性为准：开发测试优先 `single`，生产高可用优先 `triset`，
   大容量或横向扩展场景比较 `combined` / `hws` 分布式方案。
4. 本 MCP 的 BSS 工具覆盖已有订单查询、付款和待支付订单取消。购买前询价和余额通过独立的 BSS/计费工具调用
   `ListOnDemandResourceRatings`（按需）、`ListRateOnPeriodDetail`（包周期）和
   `ShowCustomerAccountBalances`（账户余额）。请求字段和商品编码必须来自 BSS 实时查询或价格
   计算器，不能从 GaussDB `spec_code` 猜测。
5. 将计算节点、存储、备份、公网和其他计费项分开列出，再给出三档总价、币种、价格单位、
   优惠口径和查询时间。只有返回单位明确为小时价时，才可按用户认可的月小时数换算月成本，
   并把该小时数标为估算假设。
6. 余额查询失败、账号无 BSS 权限或商品编码无法映射时，返回“未取得权威报价”，并提供价格
   计算器或人工确认路径；不得编造金额，也不得据此自动创建实例。

详细流程、权限边界和结果模板见
[购买前选型与询价](purchase-estimation.md)。

## 参数修改

1. 调用 `get_instance_parameters(instance_id, name, modifiable_only=true)` 获取当前实例的实时
   参数元数据。
2. 只提交云端明确标记可修改且通过类型和值域校验的参数。先展示旧值、新值、风险等级和是否
   需要重启。
3. 所有实际修改都先取得用户确认。对需要重启或被标记为敏感的参数，先获取工具预览，
   确认后再以 `confirm=true` 调用 `update_instance_parameters`。
4. 修改后再次查询参数确认生效。需要重启时单独说明影响并取得重启授权。

## 监控诊断

需要解释指标、单位或状态码时，读取
[监控指标参考](monitoring-metrics.md)；指标是否可用仍以实时发现为准。

1. 先用 `get_instance` 获取节点和组件；分别查询实例层、逐个 node_id 的节点层，再查询各
   DN/CN component_id 的组件层，并分别分页。仅传 instance_id 不会返回节点/组件指标；
   CES 不展开层级，也不能用 `*` 替代真实 ID。不要固定任何区域、版本或拓扑的指标清单。
2. 将选中的条目连同完整 `dimensions` 传给 `query_monitoring_metrics`；不要省略 CPU 的节点
   维度或会话指标的组件维度。工具会归一维度顺序；时间使用带时区 ISO 8601 或毫秒时间戳。
3. 新建实例可能尚未上报全部指标，缺项时在有界等待后重新发现；不要因缺少某项就创建新资源。
   无数据不等于零或正常。检查 `status`、`observed_window` 和采样数量；曲线截断时摘要仍基于
   本次收到的全部窗口内数据。范围超限时拆批、增大 period 或缩短时间，不自动省略历史窗口。
4. CES 查询复用现有凭证，另需 `ces:metrics:list` 和 `ces:metricData:list` 权限。

## 变更已有实例的部署形态

先用 `get_instance` 核对区域、实例 ID、状态、部署类型、节点及角色、内核版本和计费方式。副本数
不足以区分一主两备和一主一备一日志。如果实例详情缺少判定所需的信息，先从实例控制台核实。
工具返回当前已是目标形态时，直接报告当前状态。

| 当前形态 → 目标形态 | MCP 的 `operation` | `request.body` 和适用条件 |
|---|---|---|
| 集中式单副本 → 一主两备或一主一备一日志 | `change_deployment_solution` | `solution` 分别填 `triset` 或 `logger`。`availability_zone` 为以英文逗号分隔的部署可用区编码。`master_az` 省略时沿用当前主可用区。目标为 `logger` 时必须传 `logger_az`。实例须正常、按需计费、内核为 V2.0-8.0 及以上。 |
| 分布式独立部署一主两备 → 一主一备一日志 | `switch_logger_replica` | `availability_zone` 为选中的日志节点可用区编码。要求内核为 V2.0-3.200.0 及以上，且每个分片为一主两备。 |
| 分布式独立部署一主一备一日志 → 一主两备 | `switch_replica` | `request.instance_id` 必填。按需实例的 `request.body` 为 `{}`，包周期实例的 `request.body` 为 `{"is_auto_pay": false}`。 |

1. 用 `describe_openapi_operation(operation)` 核对 `request_schema`，确认 `reviewed` 和
   `direct_invoke_supported` 均为 `true`。形态变更只使用表中匹配的一项。遇到集中式与分布式互转、
   基础版与企业版互转、混合与独立部署互转或集中式降回单副本，说明该原地变更路径不可用。
2. 先用只读工具预检。集中式变更以该实例控制台的候选部署 AZ 为准。创建选型工具返回的区域可售
   AZ 仅供参考。分布式切换到日志节点时，可用该实例控制台核对日志节点候选 AZ。若用户已授权使用
   可写 MCP 连接，也可在单独确认查询后调用 `switch_logger_replica_availability_zones`。
   此接口为只读 GET，MCP 0.1.1 将其归为 `DANGEROUS`，通过 `invoke_dangerous_openapi` 传入
   `request.instance_id` 和 `confirm=true`，候选见响应的 `availability_zone_infos` 字段。
   当前 MCP 连接为只读时，保留 `HUAWEICLOUD_MCP_READ_ONLY=true`，在控制台查询候选 AZ。
   候选无法核实时停在计划阶段。
3. 展示准确的实例、当前和目标形态、可用区、计费影响、业务影响、维护窗口和验证计划。集中式升多
   副本会中断业务，完成后触发自动备份，且无法原地降级回单副本。分布式切换到日志节点期间暂停
   PITR，结束后自动全备。金额无法核实时标明未取得权威报价。
   正式提交前，取得用户对变更方案及使用目标区域和项目的可写 MCP 连接的明确授权。只有只读连接
   时停在计划阶段，等待用户配置或选择授权的可写连接。切到可写连接后重新核对目标实例和状态，
   确认与计划一致后调用 `invoke_dangerous_openapi`，传入 `operation`、`request.instance_id`、
   按 schema 构造的 `request.body` 和 `confirm=true`。目标或关键参数变化时重新取得确认。
4. 返回 `order_id` 时先用 `get_order` 核对状态和金额，待付款时遵循上文的订单付款流程并另取授权。
   返回 `job_id` 时用 `wait_job` 跟踪同一任务，超时后继续查询同一 ID。再次用 `get_instance`
   核对目标形态、实例及节点状态。适用时用 `list_backups` 核对自动备份。若实例仍在自动备份，
   继续查询，实例恢复正常前暂停后续写操作。提交结果不明确时先查实例、任务或订单，避免重复变更。

## 主备切换与容灾

本 Skill 可用 `get_instance` 查询实例拓扑。收到主备倒换或容灾变更请求时，说明能力边界并停止
执行。通用 OpenAPI 工具同样受此限制。此类变更由用户在华为云控制台或经授权的运维工具中处理。

## 删除或其他危险操作

1. 用 `get_instance` 重新读取目标实例，核对 ID、名称、标签、计费方式、备份和保护规则。
2. 展示不可逆影响并取得对该精确资源的明确确认。
3. 调用 `delete_instance(..., confirm=true)`。
4. 跟踪任务并重新查询，直到删除完成或返回可解释的终态。

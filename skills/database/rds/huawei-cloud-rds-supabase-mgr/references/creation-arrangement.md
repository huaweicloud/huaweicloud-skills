# 场景三：创建前置编排与参数基线

> 何时读：路由表命中"创建前置编排与参数基线"意图（用户要先出方案/参数清单/预算基线，先别创建）时读本手册；执行复杂场景或排障时加载，不必全读。字段级秘密契约见 [本地请求与字段契约](local-requests.md)。

**触发**：用户说"先别创建，先出方案/参数清单/预算基线"，或任何创建动作前的参数固化。`plan_supabase_creation_arrangement` 为 READ 级编排工具（[工具全表](tool-catalog.md)），仅做规划（planning_only），不创建任何资源。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 收集意图 | — | manage_type（不确定则作为决策点呈现两种来源）、az_code、mode、instance_id、detect_access_ip | 不确定的意图保持省略（开放决策点），不替用户决定 |
| 2. 生成基线 | `plan_supabase_creation_arrangement` | 三态意图参数 needs_*（needs_storage/needs_public_access/needs_ssl/needs_email_login/needs_github_login；省略=开放决策点，true=规划该分支，false=规划排除） | planning_only，不创建任何资源；应用与实例规格分开单独询问，实例规格按 group_type 十大类分组展示全部可售、默认推荐与应用同规格，磁盘类型展示中文名与实时兼容规格类型 |
| 3. 追问决策点 | — | — | 按 decision_points 逐项追问到明确答复 |
| 4. 展示 | visual 输出 | — | 表格/流程图直接给用户；三大必选模块参数注明实时来源 |

## 基线输出结构

按以下顺序输出：

1. **托管来源两决策**：推荐且默认新建实例；已有实例分支输出候选清单（每页 20 条分页渲染，逐项标注 action 锁）——分页渲染仅出现在本基线的候选展示，候选发现/清单工具本身返回全量列表（场景二 creation-existing.md）。
2. **三必选模块**（各注明所依赖的发现工具）：Supabase 基本信息（`discover_supabase_create_basic_options`）/ 托管实例（`discover_db_instance_for_create`）/ 网络控制（`discover_network_for_create`）。
3. **OBS 关键可选模块**：needs_storage 答复后给复用/新建两方案。
4. **SSL 配置与公网访问（EIP）两个独立模块**：needs_ssl/needs_public_access 答复后输出——
   - SSL 给证书获取三路径：复用（`list_ssl_certificates`）/ 购买（`purchase_supabase_ssl_cert`，推荐）/ 导入自有，免费档 DV_SSL_CERT_BASIC；SCM 为全局服务，证书盘点与购买区域固定 cn-north-4，`list_ssl_certificates` 的 limit 参数硬约束 10-50。
   - 公网给 EIP 购买基线：按需计费固定（不支持包周期）+ 全动态 BGP 独享带宽；计费方式（bandwidth 按带宽/traffic 按流量）与带宽大小均由用户决策（无默认），基线附收费标准（官方示例：bandwidth 6Mbps≈0.565 元/小时、traffic 0.64 元/GB、IP 保有费 0.02 元/小时；traffic 单 EIP 峰值上限 300Mbps）；承接时序决策——提前购/创建后配均对应 needs_public_access=true，仅内网为 false；提前购分支在创建等待期内购 EIP、应用就绪后绑定（购买可先于应用，绑定须应用就绪后）。
5. **步骤化 creation_flow**：实际创建 1:1 严格按 creation_flow 执行（新建见场景一 creation-new.md，挂载见场景二 creation-existing.md），不偏离目标与计划。
6. **创建后动作**：SSL 分支 `list_ssl_certificates`→`purchase_supabase_ssl_cert`→`change_supabase_ssl`。
7. **decision_points 与秘密边界**。

## 验证方式

- 基线中存储、公网、HTTPS 等关键决策点均已明确，未明确的以 decision_points 开放呈现，不替用户决定；
- 三大必选模块参数均来自实时发现而非写死；
- 应用规格选型必须告知推荐语义：推荐为生产档（通用型 ≥8GB 最小可售，如 2U8G），向用户展示 `flavor_options.production` 块——具体规格码与 vCPU/内存、最低适配档性质（更大负载可在 groups 清单选更高档）；2U4G 级规格不推荐，仅测试验证场景可用、生产环境不可用；无生产档时 recommended 为 null 且如实告知。
- 公网访问时序三选一（等待期内提前购 / 创建后配置 / 仅内网）已答复并落到 needs_public_access；提前购分支明确购买与绑定时点（购买可先于应用、绑定须应用就绪后）。

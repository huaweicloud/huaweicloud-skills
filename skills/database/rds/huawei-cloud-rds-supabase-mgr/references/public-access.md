# 场景四：公网开通（EIP 购买与绑定）

> 何时读：路由表命中"公网访问/EIP/HTTPS"意图时读本手册。字段级秘密契约见 [本地请求与字段契约](local-requests.md)。

**触发**：应用已创建但 `public_ip` 为空（用户访问不了），或创建流选择"等待期内提前购 EIP"（购买可先于应用，绑定须应用就绪后），或用户要求开通/变更公网访问、开启 HTTPS。刚创建的应用没有公网地址——购买 EIP、绑定、同步 `api_external_url`、探活全部完成才算公网可访问。`create_supabase_eip`/`bind_supabase_eip`/`purchase_supabase_ssl_cert` 为 DANGEROUS 级，`change_supabase_eip`/`change_supabase_ssl`/`update_supabase_auth_config` 为 WRITE 级，风险以运行时声明为准（[工具全表](tool-catalog.md)）。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 购买 | `create_supabase_eip` | prefer_idle=true、billing_method=<bandwidth/traffic 用户按场景选>、bandwidth_size_mbps=<用户决策：bandwidth 1-1000 计费尺寸 / traffic 1-300 峰值限速> | 空闲优先：列出未绑定 EIP 供用户选定（选定后直接用于绑定、不新建）；无空闲按需新建（**计费方式与大小先问用户并展示收费标准再执行**——bandwidth 带宽费=峰值×时长不限流量[官方示例 6Mbps≈0.565 元/小时]、traffic 流量费按出云 GB[官方示例 0.64 元/GB，单 EIP 峰值上限 300Mbps]，另含 IP 保有费[未绑定时官方示例 0.02 元/小时]；全动态 BGP+独享+自动添加 USAGE_FOR 标签）；时序口径：购买可先于应用（创建等待期内即可购买），绑定须应用就绪后；计费细节与提交保护见下节 |
| 2. 绑定 | `bind_supabase_eip` | instance_id、public_ip_id、public_ip | 三重校验全过：in32 结尾应用 ID（in32：RDS Supabase 应用 ID 的固定结尾形态——应用 ID 以字符 `in32` 结尾，用于区别普通实例 ID）且真实存在（应用详情接口核对）、UUID 规范、IPv4 合法；仅未绑定应用的首次绑定，经应用级 public-eip 接口 |
| 3. 同步 URL | `update_supabase_auth_config` | 请求文件别名只含 api_external_url | 拼装的公网访问地址；预览→确认→查任务→回查 |
| 4. 探活 | 本地 curl | 访问地址 | 任何状态码都算网络可达；不通查安全组规则与 EIP（放行口径见下） |
| 5. HTTPS（可选） | `list_ssl_certificates` / `purchase_supabase_ssl_cert` → `change_supabase_ssl` | cert_id 即 `change_supabase_ssl` 入参 | 证书获取三路径（见下节）；纯 EIP 公网 IP 无域名时仅文件验证；切换闪断低峰执行，生效后回调协议改 https |

## EIP 购买（计费决策与提交保护）

- **按需计费固定**（不支持包周期）、全动态 BGP（`type=5_bgp`）、独享带宽。
- **计费方式由用户按场景选择（无默认，缺失即拒）**：`bandwidth`（按带宽计费——带宽费=带宽峰值×时长、不限流量，流量大或访问量稳定场景更优；阶梯计费 0-5M 统一单价、超 5M 按 Mbps 计费，官方示例 6Mbps≈0.565 元/小时）/ `traffic`（按流量计费——流量费按出云流量 GB 计、入云不计，带宽仅作峰值限速，流量低或波动大场景更优；官方示例 0.64 元/GB；单 EIP 峰值上限 300Mbps、同账号区域峰值总和 ≤5Gbps）。
- **带宽大小由用户决策**（bandwidth 1-1000 计费尺寸 / traffic 1-300 峰值限速，无默认，缺失即拒）。两项均须购买前向用户展示收费标准并确认：费用 = 带宽费/流量费 + IP 保有费（未绑定云资源且未释放时收取，官方示例 0.02 元/小时），精确单价以[官网价格详情](https://www.huaweicloud.com/pricing.html?tab=detail#/eip)为准（[计费场景](https://support.huaweicloud.com/price-eip/eip_billing_0005.html) / [收费标准](https://support.huaweicloud.com/price-eip/eip_billing_0007.html)）；自创建起持续计费直至释放。
- 自动添加 USAGE_FOR 标签标记来源与用途，用于在控制台区分流程自动创建的 EIP。
- 提交响应丢失时工具先按基线差集+参数匹配实查核对：确认已创建直接返回实际结果（`reconciliation.verified`）；实查未发现报 `verified_absent`（可全新预览重试）；多候选报 `ambiguous_candidates`（不自动归属）；实查清单不可读才报 `submission_unknown`；标签写入失败仅降级为 `tag_warning`，不影响创建结果。
- 同一意图的提交被 `MCP_GUARDRAIL_BLOCKED (Equivalent intent has an unresolved execution)` 拦截时：按错误信息中的 job 用 `show_operation_job_status` 查询至终态后自动解除；无 job 或无法查询时 24 小时后自动解除。不重复提交，不删除本地执行记录，不改 `name` 等参数绕过；解除后先查看空闲 EIP 清单（`prefer_idle` 可复用），避免重复创建产生空闲 EIP 保有费。

## 绑定与解绑

- 首次绑定 `bind_supabase_eip` 三重校验：`instance_id` 必须为 in32 结尾的 Supabase 应用 ID 且真实存在（以应用详情接口核对，404 会明示核对源）、`public_ip_id` 为规范 UUID、`public_ip` 为合法 IPv4；仅运行中（normal）且无进行中操作、尚未绑定 EIP 的应用可首次绑定，经应用级 public-eip 接口提交（与 `change_supabase_eip` 同一后端契约）。
- 已绑定应用更换或解绑改用 `change_supabase_eip`：解绑（is_bind=false，不带绑定参数）不释放 EIP、不停计费；解绑后旧公网地址失效，与用户确认改回内网地址还是等重新绑定。

## 绑定后必须同步 api_external_url

绑定成功后必须同步 `api_external_url`：邮箱确认链接与 OAuth 回调都指向该地址，不同步则登录链路是断的。把拼装的公网访问地址写入请求文件别名（只含 `api_external_url` 字段）→ `update_supabase_auth_config` 预览 → 确认 → 查任务 → `show_supabase_auth_config` 回查不再是 localhost。字段契约（合法 URL、省略=不变）见 [本地请求与字段契约](local-requests.md)。

## 证书获取三路径与 HTTPS

| 路径 | 工具 | 要点 |
|---|---|---|
| 复用 | `list_ssl_certificates` | 盘点账号已有证书，`cert_id` 直接用于 `change_supabase_ssl` |
| 购买（推荐） | `purchase_supabase_ssl_cert` | 两段式；免费档 DV_SSL_CERT_BASIC；付费档生成待支付订单（支付与取消见[包周期订单](orders.md)） |
| 导入自有 | — | 导入账号自有 SCM 证书 |

- **SCM 为全局服务**：证书盘点（`list_ssl_certificates`）与购买（`purchase_supabase_ssl_cert`）区域固定 `cn-north-4`，与应用所在区域无关；`list_ssl_certificates` 的 `limit` 参数硬约束 10-50。
- 纯 EIP 公网 IP 无域名时，证书仅支持文件验证。
- 开关 SSL 前可用 `plan_supabase_ssl` 做切换前规划评估（READ）。
- 切换会闪断：低峰执行，保留中断告警；生效后回调协议改 https——提醒用户针对性检查 URL、OAuth 回调、邮件模板与登录，不自动全量替换 http/https、不修改 SMTP host。

## 安全组放行与全 0 网段口径

探活不通时回头查安全组规则与 EIP 绑定状态。放行口径：

- 规则工具 `add_supabase_security_group_rule` 按设计**拒收 0.0.0.0/0 全 0 网段**（入/出方向均拒）——MCP 流程内不存在放行全网的常规操作。
- 创建流程传 `public_access_cidr=open` 时，全 0 规则由工具内部经 KooCLI 执行（须用户明确确认）。
- 事后对既有安全组单独放行 /0，才需操作方在 MCP 之外经 KooCLI 原生命令执行（须用户明确确认）——**Agent 侧唯一例外**；KooCLI 安装与隐私协议处置见[CLI 安装指南](cli-installation-guide.md)。

## 验证方式

- `show_supabase_application` 的 `public_ip` 非空；
- `api_external_url` 已指向公网地址（回查不再是 localhost）；
- 访问地址网络可达（任何状态码都算可达）；开通 HTTPS 后回调地址已针对性检查。

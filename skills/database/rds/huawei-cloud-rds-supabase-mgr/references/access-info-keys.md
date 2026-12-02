# 场景七：接入信息与密钥交付

> 何时读：路由表命中"查询接入信息或交付 API Key"意图时读本手册。字段级秘密契约见 [本地请求与字段契约](local-requests.md)。

**触发**：用户要接入信息（地址、端口、Key 概览）或要看 Key 值。创建场景的最后一步就是完整跑一遍本手册。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 地址素材 | `show_supabase_application` | application_id | 协议←enable_ssl、主机←public_ip（公网）/private_ip·traffic_vip（内网）、端口←port |
| 2. Key 元数据 | `list_supabase_api_keys` | application_id | 四类（secret/publishable/service_role/anon）只返回记录不返回值 |
| 3. 交付 | `deliver_supabase_api_key` | application_id、key_id、delivery_ref | 每类 Key 一个别名一个**新文件**（同别名二次交付失败）；需写开关；交付前用户逐个确认 |
| 4. 信息卡 | — | — | 按输出格式输出；验证状态如实标注 |

## 地址拼装

素材取自 `show_supabase_application`：协议←`enable_ssl`（开=https/关=http）、主机←`public_ip`（公网，绑定 EIP 后才有）或 `private_ip`/`traffic_vip`（内网）、端口←`port`。例：`https://<EIP>:8443`。

## Key 元数据与交付纪律

- `list_supabase_api_keys` 只返回 id/name/status/type 等元数据记录，**永不返回 Key 值**。
- 用户要看 Key 值 → `deliver_supabase_api_key(application_id, key_id, delivery_ref)` 逐个交付到受保护本地文件：每类 Key 一个别名一个**当前不存在的新文件**（同一别名二次交付会失败），交付前经用户逐个确认。
- 需写开关开启——只读防护 `HUAWEICLOUD_MCP_READ_ONLY` 为 true 时交付被拦截，交操作员处理，不绕过。
- `deliver_supabase_api_key` 风险级别为 **DANGEROUS**——受控交付用途的写文件工具（风险以运行时声明为准，全表见[工具全表](tool-catalog.md)）。
- 交付别名引用对象：`{ "output_file": "操作方选择的新文件绝对路径" }`——文件必须当前不存在（独占创建 0600），父目录属当前用户且无组/其他权限；工具不返回文件路径或密钥值，只返回 delivery_ref。字段契约见 [本地请求与字段契约](local-requests.md)。
- **Key 值永远不会出现在对话里**——这是红线，用户要也是本地文件交付。

## 输入契约与失败处置

输入契约：已核验的 application_id（状态 normal 且无进行中操作）+ 用户对每个 Key 值查看的明确授权。

| 失败 | 处置 |
|---|---|
| key 非 normal 或不唯一 | 护栏拒绝，刷新元数据重选 |
| 交付文件已存在 | 换别名 |
| 中途失败 | 操作员检查目标文件，不再拉取、不读内容 |

## 信息卡（输出格式）

```text
【接入信息】应用名 / ID
访问地址（公网）：<协议+public_ip+port，例 https://<EIP>:8443>
访问地址（内网）：<同规则换内网 IP>
API Key：四类（secret/publishable/service_role/anon）元数据表
Key 值：已按别名交付到本地受保护文件，向操作员索取，不在对话展示
验证状态：资源已核验 / 网络已探测 / 登录功能未验证（如实标注）
```

## 验证方式

- 地址拼装三要素齐全（协议/主机/端口）；
- Key 元数据与交付记录一一对应；
- `api_external_url` 已随 EIP 绑定同步（场景四第 3 步）。

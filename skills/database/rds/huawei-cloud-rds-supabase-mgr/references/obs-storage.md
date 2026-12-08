# 场景五：OBS 存储对接

> 何时读：路由表命中"OBS 存储/文件上传"意图时读本手册。字段级秘密契约（含省略 SK 的条件）见 [本地请求与字段契约](local-requests.md)。

**触发（识别即接入）**：任一环节识别出文件存储诉求——意图四问、需求澄清、日常对话中的"要传图片/视频/附件"——立即进入本场景完成对接，不等事后：新建应用随创建意图当场启用；已建应用先探测对接状态（`show_supabase_application` 详情存储组件）再对接。存储对接**首选创建时一次成型**（强烈建议：业务确认需要文件存储就当场启用，避免遗漏与流程拉长）；未启用的应用可经 `update_supabase_storage` 补开（首次须全量凭据：桶名+AK/SK，经本地请求文件）——可补开是后备能力，但识别出诉求的当下就应触发对接，不得作为拖延理由。`create_supabase_new_obs` 为 DANGEROUS 级、`update_supabase_storage` 为 WRITE 级、`discover_supabase_storage` 为 READ 级，风险以运行时声明为准（[工具全表](tool-catalog.md)）。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 两选择 | `discover_supabase_storage` | app_name | 启用与否按 discovery 的 default+decision_rule 消费——default 仅意图未明回退值，decision_rule/用户答复定夺：要传文件→创建时当场启用并接线，不要→`{"enabled":false}` 事后可 `update_supabase_storage` 补开；已决定启用后选桶方案：复用（私有优先，公共桶标注匿名公开风险）/ 新建（桶方案默认）；附读测试与凭证检测 |
| 2. 新建桶 | `create_supabase_new_obs` | app_name、redundancy=multi_az/single_az | 私有桶、标准存储、阻止公共访问固定开启；重名自动追加 4 位短 uuid |
| 3. 创建对接 | 创建工具自动处理 | storage_component{enabled, bucket_name, ak, sk} | 创建工具确保桶存在（已有复用、缺失新建）并回填最终桶名；凭据必须持久 AK/SK |
| 4. 变更轮换 | `update_supabase_storage` | 请求文件别名 | 首次或换 AK 给全（桶名+AK+SK）；AK 未变换桶名可只带原 AK 省 SK；禁用三字段全空 |

## 两选择（复用还是新建，问用户）

`discover_supabase_storage(app_name)`（READ，附 OBS 读测试与凭证检测）：

- **复用已有桶**：优先私有桶；公共桶标注匿名公开风险，尽量不用，无可选转新建。
- **新建专用桶**（桶方案默认）：输出新桶完整参数规格。

## 新建桶

`create_supabase_new_obs(app_name, redundancy)` 预览 → 确认：

- 桶名按应用/业务名推导（非法字符折叠、小写、`supabase-` 前缀），全局重名自动追加 4 位短 uuid；
- 私有桶、标准存储；数据冗余 `multi_az`（默认）/ `single_az` 可选；
- 阻止公共访问默认开启且固定不可修改。

## 创建场景对接与事后补开

- 创建场景：桶名与 AK/SK 进创建请求的 `storage_component`；创建工具自动确保桶存在（已有复用、缺失新建）并回填最终桶名；凭据必须持久 AK/SK。
- 存储对接强烈建议创建时一次成型（业务确认需要就当场启用）——这是意图四问（[从零创建](creation-new.md)）在创建前问清存储的原因。
- 未启用的应用事后可经本手册第 4 步 `update_supabase_storage` 补开对接（首次须全量凭据：桶名+AK/SK）。

## 变更与轮换

`update_supabase_storage` 字段与省略 SK 的条件（服务端提交前实时核验）：

- 首次对接或换 AK：必须给全（桶名+AK+SK）；
- 已启用且 AK 未变时换桶名：可只带原 AK、省略 SK；
- 禁用（enabled=false）：三个字段（桶名/AK/SK）必须全空；
- **创建路径没有"省略 SK"**——启用存储必须全凭据。

## 临时凭证检测

环境使用 SecurityToken 临时凭证时，发现工具明确提示不可作 `storage_component` 凭据，引导经本地请求文件提供持久 AK/SK——避免凭证过期后应用无法访问 OBS。

## 验证方式

- `show_supabase_application` 的存储组件指向目标桶；
- 真实上传并读取一个文件才算业务验证——对接配置成功不等于业务可用，未验证项如实标注。

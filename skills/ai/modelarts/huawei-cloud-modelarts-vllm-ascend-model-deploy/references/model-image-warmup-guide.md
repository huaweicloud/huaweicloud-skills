# 模型预热 / 镜像预热 对接指南（部署加速）

> **适用**：仅「方式 A（API 自动部署）」+「专属资源池（`POOL_TYPE=专属池`）」。公共池 / 方式 B（控制台手动）无预热能力，直接跳过、不提示。
> **定位**：预热是**可选加速增强**——任何"依赖未装且装不上 / 功能未上线 / 接口未注册"情形都降级为「不使用预热」的正常 OBS/SWR 部署，**绝不阻断基础部署**。
> **执行方**：预热全部委托 `huawei-cloud-modelarts-resource-pool-management` skill —— 镜像预热=其 hcloud `PatchNodeConfig`；模型预热=其 `scripts/pool_warmup_api.py`（raw REST，ckpt-warm-up-task）；任务负载/节点查询=其 `ListWorkloads`/`ShowPoolNode`（hcloud 缺失时按 §2 raw REST 兜底）。本 skill 仅新增 `scripts/compute_custom_spec.py`（custom_spec 计算/校验）。
> **挂载点**：SKILL.md 步骤 4.2 选定「方式 A + 专属池」后调用本指南；步骤 4.5 构建请求体时按 §5/§6 改写。

## 目录
1. 流程总览与方案输入
2. 依赖 skill 检查与代装
3. 镜像预热（含 PD 两镜像）
4. 模型预热（四参数 + 存在性判断）
5. 部署请求体字段对接
6. 模型预热下的 custom_spec 换算
7. 能力缺失降级
8. 部署服务名称自动生成（支持自定义）
9. 验证清单

---

## 1. 流程总览与方案输入

执行顺序（均在 4.1 选定「方式 A + 专属池」之后、4.3 `create_infer_service` 之前）：
1. **依赖代装**：先确保 `infer2-management` 可用（§2）。
2. **总开关确认**：AskUserQuestion「是否使用资源池的模型/镜像预热加速（使用已预热好的镜像/模型可大幅降低部署时间）？」→ **不使用**：`IMAGE_WARMUP_MODE=off`、`MODEL_WARMUP_MODE=off`，按正常 OBS/SWR 部署，不再涉及 resource-pool；**使用**：继续。
3. **预热依赖代装**：使用预热则先确保 `resource-pool-management` 可用（§2）。
4. **容量探测（强制，先于镜像/模型预热）**：经 raw REST 取池节点数与节点余量（§2 兜底路径），输出"池节点数 / 每节点卡数 / `availableResources`"，供 `replicas` 判定（§4.1）与排队判定（§6）使用。**禁止**凭规格表推算节点数。
5. **镜像/模型预热**：**确认阶段串行**（先镜像 §3、再模型 §4 各一次确认）；**确认后的“创建+轮询”阶段并行**（同时发起镜像 PATCH 与模型 POST，再并发轮询至两者都完成，独立失败互不阻断）。依赖 skill 安装保持**串行**（§2）。
6. **改写请求体**（§5/§6）→ 4.3 部署。
7. **服务名生成**（§8，部署前）。

**方案输入记录**：`IMAGE_WARMUP_MODE ∈ {off, create, prewarmed}`、`MODEL_WARMUP_MODE ∈ {off, create, prewarmed}`，及镜像/模型预热任务名、预热 `accDir`（不写入请求体）等。

> **并行说明**：镜像预热（§3）与模型预热（§4）**确认串行、创建+轮询可并行**，两者独立失败互不阻断；依赖 skill 安装（§2）保持串行。平台并发预热能力需真实环境验证（后端可能排队串行）。

## 2. 依赖 skill 检查与代装

**检查方式**：在用到对应能力前先用 `skill_search`/`Skill` 检查；未安装 → **必须**运行 `python -B scripts/install_skill_dependency.py <skill-name>` 代为安装（脚本经官方门户 `skills-dataset.developer.huaweicloud.com` 取 `skill_id` → `package/download-url` 下载 zip → 解压到 `.cac/skills/<name>/`）；**仅当脚本退出码 1（网络不可达/下载/解压/校验失败）时**，才用 AskUserQuestion 让用户选择“自行安装 / 明确同意等价直连 API 兜底 / 跳过预热”，并记录 `DEP_SKILL_POOL ∈ {installed, install_failed_user_installs, install_failed_user_approved_direct_api, skipped}`；**禁止把“搜不到”当作“装不上”跳过代装**。

| 依赖 | 缺失影响 | 处理 |
|------|---------|------|
| `infer2-management` | 方式 A 基础部署无法执行（部署 API 全委托它） | 未装 → **必须**运行 `python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management` 代装；仅退出码 1 时才给门户地址让用户自行装，或经用户明确同意改用等价直连 API / 方式 B |
| `resource-pool-management` | 预热**代建**能力缺失（镜像 `PatchNodeConfig` / 模型 `create_ckpt_warm_up_task`）；节点/负载/镜像配置**查询**可用 raw REST 兜底，不受影响 | 未装 → **必须**运行 `python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-resource-pool-management` 代装；仅退出码 1 时才给门户地址，或经用户明确同意跳过预热/等价直连兜底 |

> **节点/负载查询的 raw REST 兜底（强制）**：`ListWorkloads`/`ShowPoolNode`/`ShowPoolNodeConfig` 在 hcloud 缺失时**不构成跳过预热的理由**，直接用 AK/SK 调 REST（与 infer2-management 同一鉴权：`HW_ACCESS_KEY`/`HW_SECRET_KEY` 签名，或 `IAM_TOKEN`）：
> - `GET /v2/{project_id}/pools/{pool_name}/nodes` —— 节点列表（`status.resources`/`status.availableResources`）
> - `GET /v2/{project_id}/pools/{pool_name}/nodes/{node_name}` —— 节点详情（含 `privateIp`，用于定位预热节点）
> - `GET /v2/{project_id}/pools/{pool_name}/workloads` —— 负载列表（按 `jobUUID`/`jobName` 定位预热任务所在 `hostIps`）
> - `GET /v2/{project_id}/pools/{pool_name}/node-config` —— 镜像预热配置（见 §3.2）

> **安装串行（不建议并行）**：infer2 与 resource-pool 的检查/代装保持**串行**（先 infer2、后按需 resource-pool）；两者不在同一决策点（门控在后），且 skill 安装工具有共享暂存/包锁，并发易冲突 → 不并行。

## 3. 镜像预热（`PatchNodeConfig`）（可与模型预热并行）

**能力**：PATCH `/v2/{project_id}/pools/{pool_name}/node-config`（merge-patch），参数 `spec.configs.image_warm_up.N.*`（**N 从 1**，`name`/`image` 同请求内唯一）→ 一次 PATCH 可提交 **1~N 个镜像预热条目**（支持 PD 两镜像同时预热或只预热一个）。

### 3.1 涉及镜像（按部署形式）
- **single / multi_node**：1 个 —— vllm-ascend 推理镜像 `SWR_IMAGE_ADDRESS`（master/worker 单元）。
- **pd**：2 个 —— vllm-ascend `SWR_IMAGE_ADDRESS`（prefill/decode 单元）+ **RouteServer 镜像** `ROUTESERVER_SWR_IMAGE_ADDRESS`（routeserver 单元）。

### 3.2 查询（强制：解析 `configsStatus.image_warm_up.message`）
`ShowPoolNodeConfig`（GET node-config）的响应结构为：

```json
{
  "spec":   {"configs": {"image_warm_up": []}},
  "status": {"configsStatus": {"image_warm_up": {"state": "Success", "message": "{}"}}}
}
```

- `state` 是**聚合态（单值）**：多镜像预热任务并存时无法区分具体哪个镜像成功/在拉取，**禁止**用它判定某个镜像是否预热好。
- 明细在 **`status.configsStatus.image_warm_up.message`**（转义 JSON 字符串），必须解析后取 `successfulImages`（已预热好）/ `pendingImagesConfig`（预热中）。

**解析规则（按序执行）**：
1. `raw = status.configsStatus.image_warm_up.message`
2. `obj = json.loads(raw)`；若结果是字符串（双重转义），**再 `json.loads` 一次**
3. `obj` 为 `{}` / `null` / 空串 → **无任何镜像预热记录**
4. 取 `obj.get("successfulImages", [])`、`obj.get("pendingImagesConfig", [])`
5. 条目兼容两种形态：字符串（镜像地址）或对象（含 `name` + `image`/`imageUrl`）
6. **解析失败必须打印 `message` 原文**并降级为"未发现预热记录"，禁止 `2>/dev/null` 吞错

**判定表**：

| 解析结果 | 判定 | 动作 |
|---|---|---|
| `successfulImages` 按镜像地址命中 | 已预热好 | 取该条目 `name` → `image.os_warm_up_name` |
| 仅 `pendingImagesConfig` 命中 | 预热中 | 轮询至 `Success`，或让用户改"不使用/代建" |
| 两者均未命中（含 `message="{}"`） | **未发现该镜像的预热记录** | 明确告知用户，按正常 SWR 拉取；**不得**声称已预热 |
| 解析失败 | 未知 | 打印 `message` 原文，按"未发现"处理并提示 |

### 3.3 交互确认
先问「要预热哪些镜像」（pd 多选：仅 vllm-ascend / 仅 RouteServer / 两个都；single/multi_node 仅 vllm-ascend）；再对每个选中镜像选：**不使用** / **skill 代为添加** / **已经预热好**。选"已经预热好"时：用户给出的预热名必须与 §3.2 中**同一镜像地址**对应的 `successfulImages[].name` 一致；用户只给镜像地址时，直接取该条目 `name`。匹配不到 → 明确告知"未匹配到该镜像的预热记录，将按正常 SWR 拉取"，不得声称已预热。两次询问均提示「使用已预热好的镜像可大幅降低部署时间」。

### 3.4 代建 + 轮询（识别"假 Success"）
对每个选中镜像生成 `spec.configs.image_warm_up.N{name,type=SWR,image}`（`name` 4–32 位小写字母/数字/连字符、字母开头结尾、同请求唯一；如 `imgwarmup-<模型>-<角色>-<序号>`），**一次 PATCH 批量提交**。
轮询状态机：创建后**立即**查 → 若状态**直接 `Success`** 视为**假状态**（预热需过程）→ **每 10s 再查** → 变为 **`Pulling`**=真正开始 → 继续等到 **`Success`** 才判完成；全部选中镜像完成后进入部署。
- **代建成功后立即记录名字（强制）**：把本次提交的 `spec.configs.image_warm_up.N.name` 按镜像写入方案输入 `IMAGE_WARMUP_NAMES={vllm:..., routeserver:...}`，请求体直接引用；**禁止**部署前再靠 §3.2 反查（多任务并存时易错配）。

### 3.5 部署映射
routeserver 单元 `image.os_warm_up_name`=RouteServer 预热任务名；prefill/decode（及 single/multi_node 单元）`image.os_warm_up_name`=vllm-ascend 预热任务名；未预热的镜像维持原 `swr_path`。

## 4. 模型预热（`ckpt-warm-up-task`，raw REST）（可与镜像预热并行）

### 4.1 查询与存在性判断
`list_ckpt_warm_up_tasks`（GET ckpt-warm-up-task）取 `items[]`；用 `spec.obsUrl == MODEL_PATH` 匹配已存在任务；`status.phase`：`AllReady`=预热好 / `Processing`=预热中（另含异常态）。
已存在时判断是否满足：`spec.replicas ≥ 所需预热节点数` 且 `phase=AllReady`。**所需预热节点数（强制）= `min(ceil(单元总卡数 / 单节点卡数), 池内实测节点数)`**——按卡数装箱取下限并以池节点数为上限，**禁止**按"prefill 节点数 + decode 节点数"相加（会把所有 P+D ≤ 单节点卡数的 PD 方案高估一倍，导致 `replicas=1` 被误判不足）。**满足**→可复用（作"已经预热好"候选）；**不满足**→ 告知用户当前任务（名/节点数/状态）与所需差异，由用户选：**修改已有**（`update_ckpt_warm_up_task` PATCH `{spec:{replicas}}`，仅节点数可改）或 **新增预热任务**。**禁止**在未核对池节点数前直接判定"预热不可用"。

> **⚠️ 预热任务有两个名字，查询与引用必须区分（强制）**：
>
> | 用途 | 字段 | 示例 |
> |------|------|------|
> | `show/update/delete_ckpt_warm_up_task` 的路径参数 | `metadata.name` | `ckpt-warm-up-task-279b4d5b-dee1-582c-91d2-1518193ccb7e` |
> | 创建时的用户 label、服务 `group_configs[].model.source_name` | `metadata.labels["os.modelarts/name"]` | `qwen38-27b-warm` |
>
> **禁止**用 label 名调 `show/update/delete`（返回 `404 ModelArts.50005101`）；也**禁止**把 `metadata.name` 写进服务 `source_name`。

### 4.2 交互确认（3 选项）
不使用模型预热 / skill 代为添加 / 已经预热好（用户给任务名，校验存在且 `obsUrl` 匹配）；提示「使用已预热好的模型可大幅降低部署时间」。

### 4.3 代建 + 轮询
`create_ckpt_warm_up_task`（POST）→ **从创建响应记录 `metadata.name`**（或先 `list_ckpt_warm_up_tasks` 按 `spec.obsUrl == MODEL_PATH` 匹配取 `items[].metadata.name`）→ **每 10s** 用 `metadata.name` 调 `show_ckpt_warm_up_task` 轮询，直到 `status.phase == AllReady` 再进入部署。
- **禁止**用 `metadata.labels["os.modelarts/name"]` 作为 `show` 的路径参数；遇 404 时重新 `list` 刷新名字，不得继续用旧名空转。
- **禁止** `2>/dev/null` 吞掉错误；解析失败必须打印原始响应并退出；轮询设置最大等待时间/次数（如 60 次 × 10s）。

### 4.4 模型预热任务四参数
| 参数 | 字段 | 规则 |
|------|------|------|
| **名称** | `metadata.labels["os.modelarts/name"]` | 由部署模型推断；正则 `^[a-z][a-z0-9-]{2,28}[a-z0-9]$`（4–30、仅小写字母/数字/中划线、首字符小写字母、尾字符小写字母或数字），如 `qwen38-27b-warm` |
| **模型来源** | `spec.obsUrl` | = 步骤 1.3 的 `MODEL_PATH` |
| **预热节点数** | `spec.replicas` | `min(ceil(单元总卡数 / 单节点卡数), 池内实测节点数)`：single=1；multi_node=`min(ceil(TP×N/节点卡数), 池节点数)`；pd=`min(ceil((TP_prefill+TP_decode)/节点卡数), 池节点数)`（**禁止**按角色相加） |
| **文件占用空间** | `spec.maxCacheSize`(GB,字符串) | = 步骤 1.1 记录的 `MODEL_WEIGHT_GB` 向上 +5G（55G→60G、781G→786G） |

其余：`spec.provider="MEM"`；`spec.extendParams.userId/userGroupId` 可选。

## 5. 部署请求体字段对接（4.3 构建请求体时）

| 预热模式 | 改写 |
|---------|------|
| **不使用**（off） | 维持现状：`model={address:MODEL_PATH, mount_path:/home/ma-user/model/, source:OBS, type:MODEL, read_only, host_cache}`；`image={source:SWR, swr_path:SWR_IMAGE_ADDRESS}` |
| **镜像预热**（create/prewarmed） | 对应单元 `image` 追加 `os_warm_up_name`（§3.5；`source:SWR`、`swr_path`=已预热镜像地址）。例：`{"source":"SWR","swr_path":"swr.<region>.../hw_rs:0.2.1","os_warm_up_name":"imgwarmup-<模型>-routerserver-1"}`（routeserver 单元）/ `{"source":"SWR","swr_path":"swr.<region>.../vllm-ascend:<tag>","os_warm_up_name":"imgwarmup-<模型>-vllm-1"}`（prefill/decode 单元） |
| **模型预热**（create/prewarmed） | `group_configs[].model` 改为 `{"source":"OBS","source_name":"<预热任务名>","mount_path":"/home/ma-user/model/","address":"<原始 OBS 权重路径 MODEL_PATH>","os_warm_up":true,"file_sys":""}`；`source_name` 取 `metadata.labels["os.modelarts/name"]`，`address` 填 `status.accDir` 报 `400 ModelArts.8137` |

> 不做预热时逐字段与现状一致；做预热时**仅替换上述来源字段**，其余单元/探针/`files`/`flavor`（非预热时）不变。

## 6. 模型预热下的推理规格换算（custom_spec）

**规则优先级（强制）**：当 `MODEL_WARMUP_MODE ∈ {create, prewarmed}` 时，**除 routeserver 外**的推理单元一律用 `custom_spec` 替代 `flavor`（与 SKILL.md 4.3 前置校验 1.5 例外②一致）；预热关闭时仍用 `flavor`。`flavor` 与 `custom_spec` **互斥**，禁止同时下发。

当 `MODEL_WARMUP_MODE ∈ {create, prewarmed}`：
1. **锁定预热节点**：`ListWorkloads`（GET workloads）按预热任务 `jobUUID`/`jobName` 定位其 `hostIps`（预热节点）；多节点池取与 `spec.replicas` 一致的节点集合。
2. **查节点资源（口径强制）**：`ShowPoolNode`（GET nodes/{node_name}）取：
   - **总量** `status.resources`（`card`/`cpu`/`memory`）——**CPU/内存按总量计算**；`25 核`/`150 GiB` 是给系统与进程开销预留的余量，**不是**"剩余可用"。
   - **预热占用** `ListWorkloads` 中该预热任务（`type=warmUpTask`、`jobUUID=metadata.name`）的 `resourceRequirement.memory`（如 `57 GiB`）——**内存必须再扣除这部分**，否则会与预热缓存争用。
   - **余量** `status.availableResources`（缺失回退 `remainingResources`）——**仅用于卡余量排队判定**，不参与 CPU/内存分摊。
3. **改写规格**：**除 routeserver 外**的推理单元 `flavor` → `custom_spec`（`TOTAL_CARDS`=节点 `resources.card`，`UNIT_CARDS`=当前推理单元所需卡数=TP_SIZE）：
   - `card` = `UNIT_CARDS`
   - `cpu`（核）= `floor((cpu_total − 25) / TOTAL_CARDS × UNIT_CARDS)`
   - `memory`（Mi）= `floor(((memory_total_Mi / 1024 − 150 − warmup_memory_GiB) / TOTAL_CARDS × UNIT_CARDS) × 1024)`（GiB→Mi ×1024，向下取整；`warmup_memory_GiB` = 预热任务 `resourceRequirement.memory`）
   - `arch="arm64"`；`ascend` 与 `card` 按芯片：**A3(910C) `ascend = card × 2`；非 A3(A2/910B、A5/950、310P 等) `ascend = card`**。不写 `ratio`/`type_alias`（平台回显会自动补，校验时忽略）。
   - **routeserver 单元不改**（保持原 `custom_spec card=0`、`cpu=8`、`memory=32768`）。
4. **校验（强制，脚本化）**：调用 `scripts/compute_custom_spec.py` 计算并校验，**禁止手算后直接下发**：
   - `cpu`/`memory` 须为正，且聚合满足 `Σcpu ≤ cpu_total`、`Σmemory ≤ memory_total_Mi`；`cpu_total ≤ 25` 或 `memory_total/1024 − 150 − warmup_memory_GiB ≤ 0` → FAIL（节点太小无法切分，禁止下发负数/零值）。
   - **A3 必须 `ascend == card*2`，非 A3 必须 `ascend == card`**。
   - **卡余量不足不是 FAIL**：`availableResources.card < ΣUNIT_CARDS` → 输出"仅剩 X 卡，需 Y 卡，服务将进入排队（Pending），资源释放后自动调度"，继续创建（`async_scheduling=true` 已注入）；**禁止**改小 `custom_spec` 或降级回 `flavor`。
   - 示例（A2，节点总量 8 卡 / `191450m` / `1506275Mi`，预热任务占 57 GiB）：`cpu=floor((191.45−25)/8×2)=41`；`memory=floor(((1506275/1024−150−57)/8×2)×1024)=323576`；`custom_spec={"arch":"arm64","ascend":2,"card":2.0,"cpu":41,"memory":323576.0}`
   - A3 示例（同资源）：`custom_spec={"arch":"arm64","ascend":4,"card":2.0,"cpu":41,"memory":323576.0}`（A3 `ascend=card×2`）。
   - 聚合示例：2 个推理单元 + routeserver → `cpu=41×2+8=90`、`memory=323576×2+32768=679920Mi`、`card=4`。

## 7. 能力缺失降级

预热相关接口报错 **"不存在 / 未注册"** = 该环境未上线预热功能 → **仅在控制台打印说明并跳过该功能**，继续正常部署（不阻断）。注意与 §2 区分：§2 是客户端未装依赖（先代装、装不上再给地址）；本节是服务端未上线功能（直接打印跳过）。

## 8. 部署服务名称自动生成（支持用户自定义）

**格式**：`{模型全名称小写}-{tpN}-{部署形态}-{时间}`（适用于 4.2 方式 B / 4.3 方式 A 收集服务名处）。
- **模型全名称小写**：模型全名转小写并**删除小数点**（服务名禁小数点等特殊字符）——`Qwen3.8-27B` → `qwen3.8-27b` → `qwen38-27b`。
- **tp 值**：小写 `tp`+数字，如 `tp2`。
- **部署形态**：single=`single`；multi_node=`mn`；**pd=明确数量 `<P>p<D>d`**（如 `1p1d`=1 prefill+1 decode）。
- **时间**：精确到分钟 `YYYYMMDDHHmm`（如 `202612151704`）。
- **示例**：`qwen38-27b-tp2-single-202612151704`、`qwen38-27b-tp2-1p1d-202612151705`。
- **用户自定义**：部署前**自动生成默认名并展示**，支持用户自定义覆盖；自定义值须过服务名合规校验（1–64 字符、同地域唯一、仅合规字符），非法则 AskUserQuestion 让用户修正（遵循"禁止静默修改用户输入"）。
- **边界兜底**：拼接过长（超服务名上限）截断模型名或提示自定义；同一分钟内同"模型/tp/形态"撞名 → 追加 `-2` 等序号或提示改名（复用现有 8006 换名逻辑）。

## 9. 验证清单
1. **触发隔离**：方式 B / 公共池不出现预热确认；方式 A+专属池才出现。
2. **镜像预热**：`configsStatus.image_warm_up.message` 已 JSON 解析（含双重转义），`successfulImages`/`pendingImagesConfig` 按**镜像地址**匹配正确；**未用聚合 `state` 判定具体镜像**；PD 两镜像可同时预热或只预热一个；代建后按"假 Success→Pulling→Success"轮询并当场记录 `IMAGE_WARMUP_NAMES`；各单元 `image.os_warm_up_name` 填对。
3. **模型预热**：按 `obsUrl==MODEL_PATH` 匹配；`AllReady`/`Processing` 判定正确；`replicas ≥ min(ceil(单元总卡数/节点卡数), 池节点数)`；存在不满足时可改节点数/新建；四参数符合规则，`maxCacheSize`=权重+5G。
4. **请求体**：不用预热=维持现状；镜像预热→`image.os_warm_up_name`；模型预热→`model.source_name`=预热任务名、`address`=原始 OBS 权重路径（accDir 报 8137）；其余单元/探针不变。
5. **规格换算**：`ListWorkloads` 锁节点→`ShowPoolNode` 取**总量** CPU/内存（`status.resources`）与卡余量（`status.availableResources`）→非 routeserver 单元 `custom_spec` 经 `scripts/compute_custom_spec.py` 计算：`card`=本单元卡数；`cpu=floor((总量CPU−25)/总卡数×本单元卡数)`；`memory=floor(((总量Mi/1024−150−预热占用GiB)/总卡数×本单元卡数)×1024)`；`ascend` A3=card×2、非 A3=card；routeserver 不变；卡余量不足时输出排队提示但**不 FAIL、不改小规格**。
6. **降级**：预热接口"不存在/未注册"→打印跳过、继续部署；依赖未装→先代装、装不上给地址。
7. **服务名**：按 §8 格式生成、可自定义、合规、撞名兜底。
8. **行数与回归**：SKILL.md < 500 行；步骤 1-3/4.2/4.4/5/6 与模板不改；无非功能性注释。
9. **并行执行**：镜像/模型预热确认串行、创建+轮询并行、独立失败互不阻断；依赖安装串行；平台并发预热能力经真实环境验证。


## 10. 预热 gate 子流程(由 SKILL.md 步骤 4.3 引用)

**4.3 预热加速确认(强制 gate,禁止跳过)**

**触发条件**: 仅当用户在 4.2 选定**方式 A + 专属池**时执行;公共池 / 方式 B 不出现、不提示。
**强制动作**: 选定方式 A + 专属池后,**必须立即用 AskUserQuestion 询问「是否使用模型/镜像预热加速(使用已预热好的镜像/模型可大幅降低部署时间)」**——这是**强制 gate**,不得以"预热是可选项/加速项"为由跳过询问,也不得直接进入 4.3 构建请求体。
**子流程概要(详细见 guide)**: ① **容量探测(强制,先于镜像/模型预热)**: 经 raw REST `GET /pools/{pool_id}/nodes` + `/nodes/{node_name}` 取池节点数、每节点卡数、`availableResources`;输出"节点数/每节点卡数/可用卡",供 `replicas` 与排队判定使用——**hcloud 缺失不得作为跳过预热的理由**。② 镜像预热: single/multi_node 1 个 vllm-ascend 镜像、pd 2 个(vllm-ascend + RouteServer);`ShowPoolNodeConfig` 取 `status.configsStatus.image_warm_up.message` → **JSON 反转义解析** → 用其中的 `successfulImages`/`pendingImagesConfig` 按**镜像地址**匹配具体镜像(聚合 `state` 仅一个值,多任务并存时无区分力,**禁止**用于判定具体镜像) → 确认预热哪些镜像及方式(不使用/代建/已预热好) → `PatchNodeConfig` 批量提交 → 轮询"假 Success→Pulling→Success"。③ 模型预热: `list_ckpt_warm_up_tasks` 按 `obsUrl==MODEL_PATH` 匹配 → 判断 `replicas≥所需预热节点数 且 phase=AllReady`,**所需预热节点数 = min(ceil(单元总卡数/节点卡数), 池节点数)**(不满足则告知用户改节点数/新建) → 确认方式(不使用/代建/已预热好) → `create_ckpt_warm_up_task` → 记录 `metadata.name`(或按 `obsUrl` 从 list 取) → 每 10s 用 `metadata.name` 轮询至 `AllReady`(禁用 label 名查询)。④ 四参数: 名称 `^[a-z][a-z0-9-]{2,28}[a-z0-9]$`(4–30)、`obsUrl=MODEL_PATH`、`replicas=min(ceil(单元总卡数/节点卡数), 池节点数)`、`maxCacheSize=MODEL_WEIGHT_GB+5G`。⑤ **卡余量不足直接排队**: `availableResources.card < 单元总卡数` → 打印"仅剩 X 卡,需 Y 卡,服务将进入排队(Pending),资源释放后自动调度"并继续创建(`async_scheduling=true` 已注入),**不阻断、不改小 `custom_spec`**。⑥ **`custom_spec` 必须经脚本校验**: 预热模式下 prefill/decode 的 `custom_spec` 由 `scripts/compute_custom_spec.py` 按 guide §6 计算(节点总量口径、预留 25 核/150G、内存再扣预热任务已占用 `resourceRequirement.memory`)并做聚合校验,禁止手算后直接下发。
**不使用**: 用户选"不使用" → 记录 `IMAGE_WARMUP_MODE=off`、`MODEL_WARMUP_MODE=off`,按正常 OBS/SWR 部署,不涉及 resource-pool;**使用**: 先确保 `resource-pool-management` 可用(未装则 skill 主动代装,装不上给地址,用户可装后继续或跳过预热正常部署),再按 `references/model-image-warmup-guide.md` 执行镜像/模型预热(**确认串行、创建+轮询并行、独立失败互不阻断**;依赖安装串行)。
**记录(强制)**: 方案输入必须记录 `IMAGE_WARMUP_MODE`/`MODEL_WARMUP_MODE ∈ {off, create, prewarmed}`;任一未记录 = 4.3 未完成,4.3 **禁止**构建请求体。
预热接口"不存在/未注册"→打印跳过并记 `off`,继续正常部署。

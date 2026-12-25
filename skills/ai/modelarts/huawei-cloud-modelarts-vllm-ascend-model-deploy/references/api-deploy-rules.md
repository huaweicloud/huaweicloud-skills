# 新版在线服务 API 部署规则(api-deploy-rules)

本文件承载 SKILL.md 步骤 4 方式 A(API 自动部署)的全部规则: 方案输入与环境确认、方式选择与依赖代装、请求体前置校验 A1~A12、部署流程与关键约束、生命周期操作。请求体完整骨架与控制台字段对照另见 `references/modelarts-console-guide.md`。

## 一、4.2 方案输入与环境确认

**为什么用新版部署?** ModelArts 平台的"创建 AI 应用 + 部署在线服务"两步式流程(旧版)已废弃下线。新版在线服务**不再创建 AI 应用**,直接在部署配置中指定 SWR 镜像 + OBS 权重挂载 + 探针命令 + 副本/角色结构(请求体结构 `service.deployment.roles[]`,对应部署副本与推理单元)。

### 4.1 前置: 确认方案输入

**⚠️ 方式选择先于 API 信息收集(强制,违反=收集用户不需要的信息)**: 本节(4.1)的 ModelArts 域名/工作空间/区域确认与 4.5 的服务名/认证方式收集,**仅在用户经 4.1 选定方式 A(API 自动)后才执行**;用户选方式 B(控制台手动)时,4.1 API 环境信息与 4.5 凭据**全部跳过**(4.4 明确"方式 B 不索要 API 环境信息")。**执行顺序**: 先 4.1 AskUserQuestion 选方式 A/B → 选 A 才进入 4.1 确认环境 + 4.3 委托 infer2-management 部署 → 选 B 直接打印 4.2 控制台指导。**禁止**在 4.1 方式选择前索要 API 环境信息、确认服务名等步骤 4 专属信息。

进入部署前,确认以下方案输入已齐备(均由前序步骤产出): **`SWR_IMAGE_ADDRESS`**(推理地址,步骤 2)/ **`ROUTESERVER_SWR_IMAGE_ADDRESS`**(PD routeserver 单元镜像,步骤 2.2,仅 pd)/ **`CODE_OBS_PATH`**(code 目录,含该形态全部启动/探针/角色识别脚本;pd 的 RouteServer 由镜像提供、code 目录不含二进制,步骤 3.5)/ **`MODEL_PATH`**(权重 OBS 目录,只读挂载到容器 `/home/ma-user/model`,步骤 1.4)/ **`DEPLOY_FORM` + `NNODES` + `REPLICAS` + `INSTANCE_COUNT`**(single/multi_node/pd + 单副本内节点数 + 副本数 R + 实例数 N,步骤 1.3)/ **资源池信息**(芯片型号、TP 大小,步骤 1.2;专属池另含资源池名称/ID)/ **`POOL_TYPE`**(专属资源池/公共资源池,步骤 4.2 与部署方式同批确认)/ **方式 A 另需推理平台环境信息(endpoint/workspace/project-id),由 `huawei-cloud-modelarts-infer2-management` skill 在调用时确认**。

**资源池类型(POOL_TYPE,强制)**: **专属池**=传 `--pool-id`、flavor 从 ShowInferServiceCluster 按池查询、PD routeserver 用 custom_spec card=0、部署前必查池可用卡数。**公共池**=不传 `--pool-id`(请求体无 pool_id)、flavor 从公共池规格列表查询接口获取(见 4.5)、**不支持自定义规格**(PD routeserver 改选公共池 CPU 预置规格 vcpus≥4/内存≥16GB)、无池节点查询(资源不足由平台排队,`async_scheduling=true` 已默认注入)。

**⚠️ 调用推理 2.0 API 前必须先确认环境信息(强制)**: **方式 A 委托 `huawei-cloud-modelarts-infer2-management` skill 调用 API,环境信息(endpoint/workspace/project-id/鉴权)由该 skill 在调用时确认**。域名须与资源池同区域(统一 `modelarts.<region>.myhuaweicloud.com`,不存在 dev 域名)。**禁止**不确认环境就凭默认域名直接调 API。

## 二、4.4 选择部署方式与依赖代装

**用 AskUserQuestion 交互式确认部署方式**(options: 方式 A — API 自动部署 / 方式 B — 控制台手动部署,附适用场景说明),两种方式等价,按用户偏好选择:

**资源池类型同批确认(强制)**: 4.1 方式选择的 AskUserQuestion 须同时含资源池类型 question(**专属资源池** / **公共资源池**),记录为 `POOL_TYPE` 进入 4.1 方案输入;公共池 option 须披露: 共享资源可能排队、不支持自定义规格、多机/PD 的跨节点网络与超节点亲和不保证(约束限制第 4 条)。

**方式 A 依赖检查(强制,不得跳过代装)**: 用户选方式 A 后按序执行: ① `skill_search`/`Skill` 检查 `huawei-cloud-modelarts-infer2-management` 是否已安装; ② 未安装时**必须**运行 `python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management` 代为安装(脚本经官方门户 `skills-dataset.developer.huaweicloud.com` 取 `skill_id` → `package/download-url` 下载 zip → 解压到 `.cac/skills/<name>/`); ③ 安装成功后加载该 skill 并按其流程调用; ④ **仅当脚本退出码 1(网络不可达/下载/解压/校验失败)时**,才用 AskUserQuestion 让用户选择"提供地址由用户自行安装 / 明确同意用等价直连 `/v2/{project_id}/...` API 兜底 / 改用方式 B",并记录 `DEP_SKILL_INFER2 ∈ {installed, install_failed_user_installs, install_failed_user_approved_direct_api, method_b}`; **禁止把"本地没有/市场搜不到"直接当作"装不上"而跳过代装**; 选方式 B 时不检查、不提示。

| 方式 | 适用场景 | 特点 |
|------|---------|------|
| **方式 A — API 自动部署** | 通过 `huawei-cloud-modelarts-infer2-management` skill 嵌套调用推理 2.0 API 完成部署 | 本 skill 构建请求体,委托 infer2-management skill 发出 API 调用(鉴权/endpoint/workspace 由该 skill 处理) |
| **方式 B — 控制台手动部署** | 用户希望在控制台保留人工确认每个配置项 | **skill 将完整操作步骤直接打印在对话中**(含该模型的具体取值),用户照此在控制台点击操作 |

**方式 B 输出要求(强制)**: 用户选择方式 B 后,skill **必须将 4.4 的完整操作步骤逐条打印输出到对话中**,并用 4.1 的方案输入替换所有占位符,生成**自包含、可直接照做**的分步指导。**禁止**只给文件路径或"详见 references/xxx"让用户自行查阅。部署完成后回到步骤 5 验证服务就绪与步骤 7 调用验证(方式 B 不进入步骤 6 监控)。

## 三、请求体前置校验 A1~A12(强制,提交前逐项核对)

**API 部署前置校验(强制)**: 调用 CreateInferService 创建服务前,必须逐项核对以下规则,违反=请求必然失败:
A1. **必须构建符合以下规则的请求体 JSON,经 `huawei-cloud-modelarts-infer2-management` skill 的 `create_infer_service` 操作提交(强制)**: 本 skill 负责构建请求体(含 `flavor`/`cmd`/`image.swr_path`/探针/`service_invoke` 三项/`deploy_timeout_minutes=300` 等),实际 API 调用委托给 infer2-management skill。**禁止手写临时脚本直接 POST `/v2/{project_id}/services`**(必填字段缺失只能靠平台 400 报错回填,如 `8003 Cannot find a specific flavor`)。
A2. **请求体是顶层平铺结构**(`name`/`type`/`group_configs[]`/`runtime_config` 直接放顶层)——**禁止用 `service.deployment.roles[]` 包裹**(旧骨架报 400 `name/type/group_configs/runtime_config` 缺失)
A3. **`unit_configs[].flavor` 必填(强制)**: 每个推理单元必须显式携带 `flavor`——**专属池**从 ShowInferServiceCluster `flavors[]` 按 `ascend.npu` 取 id(见`references/api-deploy-rules.md` A3),**公共池**从公共池规格列表 `GET /v2/{project_id}/services/flavors?type=MANAGED` 的 `data[]` 中 category=ASCEND 按 `ascend.npu` 取 id(见 4.5);字段缺失或值为空报 `400 ModelArts.8003 Cannot find a specific flavor`(非格式错误);误填不存在的 id 报 `6404 Flavor not found`。**PD 分离 routeserver 单元例外**: routeserver 不消耗 NPU 卡——**专属池**无 0 卡预置 flavor,必须用 `custom_spec`(JSON,统一 0卡 8u32g: `card=0.0`+`cpu=8`+`memory=32768`)替代 `flavor`(`recovery=Instance` + `termination_grace=1s` 与其他单元一致,骨架统一注入;方式 A 用 `--routeserver-custom-spec '<JSON>'` 自动注入,方式 B 控制台在 routeserver 单元"规格"处选"自定义规格"填 card=0);**公共池**不支持自定义规格,routeserver 改用预置 CPU 规格 flavor(vcpus≥4/内存≥16GB,见 4.5)。**例外②(模型预热)**: `MODEL_WARMUP_MODE ∈ {create, prewarmed}` 时,非 routeserver 推理单元按 `references/model-image-warmup-guide.md` §6 用 `custom_spec` 替代 `flavor`(此时 `flavor` 非必填、`custom_spec` 必填,两者互斥);`custom_spec` 的 `ascend/card` 必须符合 §6 芯片规则(A3 `card×2`、非 A3 `card`)
A4. **`group_configs[].secret_type: "agency"`**(OBS 挂载委托认证)——`dew`/`obspool`/`obs` 报 `ModelArts.8162/8163`;此字段易在修改请求体时被覆盖丢失(修正端口/其他字段后必须复查)
A5. **`runtime_config.service_invoke.port` 必须与启动脚本 `PORT` 一致(8080)**——否则探针探测端口错位
A6. **PD 三单元无需注入任何 envs**(角色由 cmd 指向的脚本文件名区分: routeserver→`start_vllm_routeserver.sh`/prefill→`start_vllm_prefill.sh`/decode→`start_vllm_decode.sh`;`PORT` 已在脚本内按角色内置默认值 routeserver=8080/prefill=8080/decode=7100)
A7. **健康检查参数**: `failure_threshold=300`/`initial_delay_seconds=60`/`period_seconds=60`(`failure_threshold=30` 窗口不足,vLLM V1 首启 10~20 分钟触发 Unhealthy)
A8. **`runtime_config.service_limit` 必填三项**: `request_timeout=300`(秒,平台默认 30s 会掐断慢速推理请求,报 `ModelArts.8909 request timeout: 30s`——PD 分离首请求需 prefill+decode 协作、大模型首请求含权重加载/CUDAGraph 编译,>30s 必触发)、`request_size_limit=20`、`rate_limit`(如 `{"num": 200, "unit": "SECONDS"}`);**`group_configs[].weight`(100)必填**
A9. **不确定请求体结构时**: 查询已部署成功的现有服务(`show` 返回 `version.instance_groups[].unit_configs[]` 即完整参考),对照构造,不凭空猜
A10. **部署超时时间统一 300 分钟(强制)**: CreateInferService 请求体顶层必须显式设置 **`deploy_timeout_minutes: 300`**(单位分钟),控制台部署时"部署超时时间"填 **300 分钟**。**禁止使用平台默认(20~60 分钟)**——多节点/大模型(如 GLM-5.2 MoE)首次启动含模型加载 + CUDAGraph 编译,60 分钟仍不足以 RUNNING,会触发部署超时失败(`status: FAILED`,详情 `deploy_timeout_minutes: 60`)。字段在请求体顶层(与 `name`/`type` 同级);构造请求体后复查该字段未被覆盖丢失。
A11. **创建请求体自检(强制,提交前逐项核对;实测缺项必报 4xx)**: ① **OBS 目录地址一律以 `/` 结尾**(模型与 code 均如此,缺尾斜杠报 `400 ModelArts.6709 Invalid obs directory url format`);② **`group_configs[].advanced_config` 必填且含 `port`/`protocol`**(本平台强制,仅给 `upgrade_config` 仍报 `400 ModelArts.6400 advanced_config.port must not be null`);③ **模型预热**: `model` 除 `source_name`(=label 名)与 `address`(=原始 MODEL_PATH)外,**必须同时带 `os_warm_up: true` 与 `file_sys: ""`**——仅传 `source_name` 时平台回显 `os_warm_up: false`、预热不生效;④ **更新配置(update_infer_service)**: 必须提供**新版本号**(如 `1.0.1`,同版本仅可改 description,否则报 `400 ModelArts.8031`);若报 `400 ModelArts.6758 Cannot choose the pool`(即使池 ACTIVE、卡空闲),说明该池原地更新不可行,**改用正确请求体新建服务**,旧服务 STOPPED 后确认删除;⑤ **`advanced_config.ports` 若存在,不得包含主 `port` 的值**(平台把 `ports` 解释为**额外**端口,重复报 `400 ModelArts.6400 Additional port X duplicates the main port X`;单端口服务**省略** `ports` 字段,只保留 `port`/`protocol`)。
A12. **LTS 默认关闭(强制)**: 用户未主动要求日志持久化时,**禁止**在 CreateInferService 请求体传 `lts_strategy`/`log_configs`;参照已部署服务构造请求体时**只对照结构与必填字段,禁止照搬 `lts_strategy`/`log_configs`/`secret_name`/`traffic_ratio` 等策略字段**(参照服务可能已开 LTS)。仅当用户明确要求持久化日志时传 `lts_strategy:"AUTO_CREATE"` + `log_configs:[{"type":"STDOUT","status":"ON"},{"type":"EVENT","status":"ON"}]`,并告知「开启后运行日志走 LTS,需安装 hcloud;否则监控用 `service-log --source ws`」。误开 LTS 会导致步骤 6 监控优先走 LTS,在无 hcloud 环境直接失败。
    **例外(强制询问)**: 当 `DEPLOY_FORM=pd` 或 `MODEL_WEIGHT_GB>100` 时,必须在 4.3 同批用 AskUserQuestion 增问「是否开启 LTS(重启后可回溯日志,推荐开启)」;用户同意才传上述字段(至少含 `EVENT`,用于捕获 init 容器/k8s 事件),未同意则维持默认关闭。**理由**: 这类部署实例重建概率高,未开 LTS 时 pod 销毁后日志不可回溯(init 阶段无应用日志、`list_infer_deployment_pod_events` 在部分环境返回 6404)。

## 四、4.7 方式 A 部署流程与关键约束

本 skill 负责构建请求体,实际 API 调用委托给 `huawei-cloud-modelarts-infer2-management` skill。

**前置**: 加载 `huawei-cloud-modelarts-infer2-management` skill(若未安装则按 4.2 依赖检查经华为云 skill 市场官网获取安装命令)。鉴权(endpoint/workspace/project-id/IAM token/AK-SK)由 infer2-management skill 处理。

**服务名称自动生成（支持自定义）**：服务名默认按 `{模型名小写}-{tpN}-{形态}-{时间}`（模型名去小数点、tp 小写、multi_node=`mn`、pd=`<P>p<D>d`、时间 `YYYYMMDDHHmm`（精确到分钟））自动生成并展示，支持用户自定义覆盖；合规校验（1–64 字符/同地域唯一/合规字符），非法 AskUserQuestion 修正，撞名追加 `-2`（详见 `references/model-image-warmup-guide.md` §8）。
**预热请求体应用**：若 `IMAGE_WARMUP_MODE`/`MODEL_WARMUP_MODE` 生效，构建请求体时按 `references/model-image-warmup-guide.md` §5/§6 改写 `unit_configs[].image.os_warm_up_name`、`group_configs[].model`（**模型预热必须同时设置 `os_warm_up: true` 与 `file_sys: ""`**，`source_name`=预热任务名（`metadata.labels["os.modelarts/name"]`）、`address`=原始 OBS 权重路径；**仅传 `source_name` 而漏 `os_warm_up: true` 时平台回显 `os_warm_up: false`、预热不生效**；accDir 报 `ModelArts.8137`）、非 routeserver 单元 `custom_spec`（按节点总卡数分摊，见 guide §6）。

**流程**:
0. **预热 gate 校验(强制,违反=禁止构建 body)**: 进入请求体构建前,必须确认 4.3 已执行且 `IMAGE_WARMUP_MODE`/`MODEL_WARMUP_MODE` 均已记录(off/create/prewarmed);任一未记录 → **禁止构建请求体**,先回到 4.3 用 AskUserQuestion 询问并记录。
1. **构建请求体**: 按 4.6 映射表 + API 部署前置校验规则,构建 CreateInferService 请求体 JSON,写入 `/tmp/create_service_body.json`(含 workspace_id/flavor/image/探针/A5 字段等)
2. **DryRun 校验**: 调用 infer2-management 的 `create_infer_service` 操作加 `--dryrun` 复核请求
3. **用户确认**: 展示请求摘要,等待用户确认
4. **执行创建**: 调用 infer2-management 的 `create_infer_service --body-file /tmp/create_service_body.json`
5. **记录结果**: 服务 id/status 与调用端点

**关键约束(违反=请求失败)**:
1. **请求体顶层平铺结构**: 非 `service.deployment.roles[]` 包裹;顶层 `workspace_id` 必填;`runtime_config.service_invoke` 三项(port=8080/auth_type/protocol=HTTP)必填;`deploy_timeout_minutes=300`;探针 `failure_threshold=300`/`initial_delay_seconds=60`/`period_seconds=60`;`group_configs[].weight=100` + `service_limit` 三项(request_timeout=300/request_size_limit=20/rate_limit)必填(详见 `references/modelarts-console-guide.md` 第二节)
2. **A5 特殊字段**: 950 系列资源池须经 `--chip-model a5` 由 infer2-management 请求体注入 `workload_type="LWS"`/`advanced_config`/`secret_type="dew"` 等;`async_scheduling=true` 所有芯片默认注入(排队等待,资源不足时异步排队而非 8118 拒绝);非 A5 不注入其他 A5 字段
3. **8006/8118 处理**: 不自动停止任何服务;查占用服务清单告知用户;换新服务名(原名加 `-2`);用户明确指示才执行 stop 指定 service_id;禁止 DELETE
4. **候选展示与确认**: 多条目匹配同一卡数时 AskUserQuestion 列候选(id/type_alias/vcpus/内存),与步骤 1.2 芯片型号明显不符时标注由用户确认(禁建 type_alias→芯片硬编码映射);高规格 routeserver 可提升性能与并发处理能力

## 五、4.7 生命周期管理(方式 A)

| 操作 | 委托 infer2-management 操作 | 说明 |
|------|---------------------------|------|
| 扩缩容 | `update_infer_deployment_scale` | 调整部署副本数 |
| 查看事件/日志 | `list_infer_service_events` / `service-log`(**默认 `--source ws`**,每 pod 一条 `/log` WebSocket、无需 hcloud;仅服务已开 LTS 且本机装有 hcloud 时才用 `--source lts`) | 部署事件排障 / 运行日志(步骤 6 监控主接口) |
| 启停服务 | `start_infer_service` / `stop_infer_service` | 由用户明确指示才执行;步骤 6 修复闭环按 `references/post-deploy-monitor.md` §6(`--dryrun` + 确认后 stop→start) |
| 资源释放 | **不自动操作** | 资源不足时 `async_scheduling=true` 已默认注入排队等待(不阻断创建);服务名占用(8006)时换新服务名;**8118 仅在 async_scheduling 未生效时发生**——查可用卡数 + 占用清单告知用户,由用户自行在控制台停止,或明确指示 skill 停止指定 service_id。**禁止未经用户确认调 stop/DELETE 触发实例重建/重启拉取修复后的 OBS 产物**——实例反复 readiness 失败自然重启会触发 OBS 重新拉取(host_cache 在实例销毁时清理);**步骤 6 修复闭环中 stop→start 仅在 `--dryrun` + AskUserQuestion 明确确认后执行**(见 `references/post-deploy-monitor.md` §6),其余场景修复产物上传 OBS 后告知用户由用户决定是否 stop/start,不得擅自调用服务生命周期 API 中断平台已投入的算力调度与权重加载 |

# 部署后运行日志监控与自愈(post-deploy-monitor)

本文件支撑 SKILL.md 步骤 6:方式 A 部署成功后,持续拉取**全部实例**运行日志、判定异常、定位根因、修复脚本类问题并停旧建新,直到收敛后进入步骤 7 调用验证。所有 infer2 操作均委托 `huawei-cloud-modelarts-infer2-management` skill 的 `scripts/infer_api.py`(下文 `<INFER2>` = 该 skill 的 `scripts/infer_api.py` 路径,`<R>/<PID>/<WS>/<SID>` = 区域/project-id/workspace-id/服务 id)。

## 一、适用范围与触发(强制)

| 部署方式 | 处置范围 |
|---------|---------|
| 方式 A(API 自动) | 全流程可自动: 轮询/事件/多 pod 日志/根因/脚本类修复重建;stop/start 须 `--dryrun` + AskUserQuestion 确认(§6) |
| 方式 B(控制台手动) | **不自动监控、不自动处置**: 只打印 §8 手动指引,不索要 API 环境信息 |

> **触发 gate(强制)**: 仅方式 A `create_infer_service` 返回 `service_id` 后触发,必须用 AskUserQuestion 询问「是否开启部署后运行日志监控与自愈」(options: 开启 / 不开启直接进入步骤 7),记录 `POST_DEPLOY_MONITOR ∈ {on, off}`;`off` 时直接进入步骤 7,不打印监控流程。方式 B 不出现该询问。

> **启动前置(强制)**: ① 按 §9 完成 infer2 版本校验(旧版先重装);② WS 通道需 `websocket-client`、LTS 通道需 `hcloud`——任一缺失时打印安装命令并降级为"仅事件巡检 + 手动指引",**不阻断**步骤 7;③ 临时日志目录固定 `/tmp/vllm-mon-<SID>/`(Windows 按 SKILL.md 安全编码规范第 ④ 条用绝对路径),**禁止写入 skill 目录**。

> **M00 监控建立门(强制,先于一切状态轮询)**: 监控是否开启,只认**建立表**,不认"已执行过步骤 6"。建立表列 `role | pod | instance | pid | logfile | state`,每个存活 pod 一行;通过条件 = ① 日志文件数 ≥ 存活 pod 数(不含 `events.log`);② follower 进程数 ≥ 存活 pod 数且全部存活;③ 每个 `state=INIT_WAIT` 的文件 mtime ≤ 6s(2×retry-interval,心跳在跳);④ 建立表已打印。任一不满足 → **M00 失败**,禁止进入阶段①、禁止进入步骤 7。**先建流、后轮询**: 必须先为全部 pod 起 `--follow` 再开始任何 `show` 轮询。

> **监控身份与主动上报(强制)**: 监控必须经 `scripts/monitor_service.py` 运行(内含 M00、状态机、逐 pod 写入器)。它写 `<out-dir>/monitor.json`(pid / service_id / started_at / followers)与 `state.json`(service_status / instance / 各 pod state / updated_at / hits);**停止或清理只认 `monitor.json` 里的 pid,禁止按进程创建时间/年龄猜**(按年龄猜会误杀正在工作的监控)。**状态变化驱动退出**: 出现 `RUNNING` / `FAILED` / `STOPPED`、实例重建、pod 消失、`HIT`、`ESCALATE` 任一情况,即写 `summary-<ts>.json` 并**退出(0)**,由调用方在收到完成通知后**立即汇报**并按需重启;**禁止长驻静默轮询导致"服务已 RUNNING 但没人上报"**。

> **pod 状态机(替代"日志是否非空"判据)**: `PENDING`(枚举不到)→ `INIT_WAIT`(文件仅含 `[WS] … 握手未就绪 HTTP 400,重试 N/∞` 心跳)→ `STREAMING`(出现 `[WS] … 已连接 pod=`,有应用日志)→ `READY`(命中 P01/P02,pd 另 P04)→ `DEAD`(pod 消失)。**init 阶段没有应用日志是正常状态**,由心跳证明 follow 存活;`DEAD` 时 state ∈ {PENDING, INIT_WAIT}(从未 STREAMING)= **证据缺口**,必须显式记录且不得宣称收敛。

## 二、阶段①: 轮询部署状态

每 **5 s** 调一次 `show_infer_service`,并在**同一轮**重新枚举 pod(新实例/新 pod 5s 内补流),总等待上限 **60 min**(自 create 起算):

```bash
python3 <INFER2> --region <R> --project-id <PID> --workspace-id <WS> \
    call show_infer_service --service-id <SID>
```

| `status` | 处置 |
|---------|------|
| `CREATING` / `DEPLOYING` / `UPGRADING` | 继续轮询(每 15 s),同时进入阶段②做事件巡检 |
| `RUNNING` | 进入阶段③,对全部 pod 起实时跟读 |
| `FAILED` | 立即进入阶段②+④(事件给阶段上下文,日志给根因) |
| `STOPPED` | 先经阶段②确认是否人为停止(`Stopping deployment`);非人为则按 §5 定位 |
| `CONCERNING` | 视同异常: 进入阶段②+④定位 |
| `DELETING` | 服务已被删除: 立即 `kill` 跟读进程并汇报,停止监控 |

> **回显核对(强制)**: 每次轮询顺带核对 `version.instance_groups[].unit_configs[]` 的 `files`/`envs`/`flavor` 回显是否与提交请求体一致(平台在状态循环期可能丢 decode 单元 files 挂载,回显为空须先按 SKILL.md 步骤 5 补齐再继续监控)。超时 60 min 仍未就绪 → 输出"仍未就绪"+ 当前 `status` + 事件摘要,停止自动处置并交由用户决策。

## 三、阶段②: 部署事件巡检

每 **10 s** 巡检一次(init 阶段唯一故障通道,见 §四 4.4):
```bash
python3 <INFER2> --region <R> --project-id <PID> --workspace-id <WS> \
    call list_infer_service_events --service-id <SID> --query event_type=abnormal --query limit=50
```

服务端不接受 `event_type=abnormal` 过滤时,改为 `service-events <SID> --limit 50` 全量拉取,再在结果中按 `event_type`/`event_info` 筛异常事件。事件按特征给阶段上下文(根因仍需阶段④日志确认):

| 事件特征 | 阶段/类别 | 指向 |
|---------|----------|------|
| `Stopping deployment` | 人为停止 | 平台/用户侧操作,询问用户后按需 `start` 沿用原 id(避 8006 重名) |
| `FailedScheduling` / 资源不足 | 调度 | 资源池可用卡数不足 → 平台排队/等资源 |
| `ErrImagePull` / `ImagePullBackOff` | 拉镜像 | 镜像类(§5 I 类) |
| `CrashLoopBackOff` / `BackOff` / `Killing` | 容器崩溃 | 读该 pod 日志定根因 |
| `Unhealthy` | 探针 | 探针参数/路径/端口与启动脚本是否一致 |
| `OOMKilled` | 资源 | 显存/内存不足(§5 R 类) |

## 四、阶段③: 多实例运行日志实时监控(全部实例)

### 4.1 三级枚举(取全部 pod)

```bash
# ① 部署单元(部署单元=推理单元 group;取 id 与 service_group_name)
python3 <INFER2> ... call list_infer_deployments --service-id <SID> --query limit=50
# ② 每个部署单元下的实例(name 不是路径别名,须用 --path name=<部署ID>)
python3 <INFER2> ... call list_infer_deployment_instances --id <SID> --path name=<DEP_ID> --query limit=50
# ③ 每个实例下的真实 k8s pod
python3 <INFER2> ... call list_infer_deployment_pods --id <SID> --deployment-name <DEP_ID> \
    --path name=<INSTANCE_NAME> --query limit=50
```

- `DEP_ID` 取 `list_infer_deployments` 返回项的 `id`;`service_group_name` 即 WebSocket 的 `instance_group`。列 instances/pods 的 `name` **必须用部署 ID**(infer2 已知限制)。
- 必须遍历**全部**部署单元 × 全部实例 × 全部 pod,覆盖 single 单实例、multi_node 的 master/worker、pd 的 routeserver/prefill/decode、多副本多实例;**禁止只跟第一个 pod**(`service-log` 缺省只解析首个部署单元的首个实例)。
- `pod_name` 优先取 `pod_name`,缺省回退 `name`;`pod_role_name` 用于日志标签。

### 4.2 逐 pod 跟读

每个 pod 一条持续跟随命令(WS 通道按 pod 独立连接;后台运行并落盘到临时目录):

```bash
mkdir -p /tmp/vllm-mon-<SID>
nohup python3 <INFER2> --region <R> --project-id <PID> service-log <SID> \
    --source ws --follow --auto-retry --retry-interval 3 --max-attempts 0 --tail-lines 500 \
    --deployment-name <SERVICE_GROUP_NAME> --instance-name <INSTANCE_NAME> --pod-name <POD_NAME> \
    >> /tmp/vllm-mon-<SID>/<role>_<instance>_<pod>.log 2>&1 &
echo $! >> /tmp/vllm-mon-<SID>/pids
```

- 三个定位参数(`--deployment-name`/`--instance-name`/`--pod-name`)必须**同时给出**,否则脚本会回落到"首个部署单元/首个实例"导致漏实例。
- **`--deployment-name` 必须填 `list_infer_deployments` 返回的 `service_group_name`(形如 `infer-<部署ID>`),不是 `id`(强制,违反=WS 握手 400)**: 实测同一 RUNNING 服务的同一 pod,`instance_group=<部署ID>` → **HTTP 400**,`instance_group=infer-<部署ID>` → **101 CONNECTED**;控制台页面日志 URL 的 `instance_group` 参数即此值。部署 ID 只用于 `list_infer_deployment_instances`/`list_infer_deployment_pods` 的 `name` 路径参数。
- **控制台网关不可程序化使用**: 控制台日志走 `wss://<region>-console.<env>/<tenant>/rest/v2/...`,用浏览器会话(`J_SESSION_ID`)鉴权;AK/SK 签名会返回 **HTTP 200 + 清空会话 cookie**(非 101),拿不到日志。程序化只能走 API 主机 `wss://modelarts-.../v2/{project_id}/services/{sid}/log`。
- `--retry-interval 3`(强制,<10s): 握手 400 = 主容器未就绪(init 阶段),脚本每 3s 向 stderr 打印 `[WS] … 握手未就绪 HTTP 400,重试 N/∞` 并随 `2>&1` 落盘——**心跳即证据**;禁止因此判定"不可监控"、禁止改用快照(`follow=false`)。连接建立后为**流式推送**,不存在轮询间隔;3s 只决定"pod 起来后多久开始有日志 / 崩溃后多久重连"。
- 单 pod 日志超过 200MB 时截断并写 `[truncated]`,避免写满 `/tmp`。
- **一个 pod 一个日志文件,回放 + 行哈希去重(强制)**: 应用日志文件名 `<role>_<pod>.log`(pod 名天然唯一),只追加、**禁止轮转/重命名/截断**;每次连接统一 **`--tail-lines 500`**(首次拿头部,重连补齐断线期间),并**必须经 `scripts/ws_append.py` 写入**——它保留最近 5000 行哈希,在每次连接后的回放窗口内跳过已存在的行,因此**重连不会产生重复**,且回放不足 500 行时新行(不在哈希集合内)不会被误删。`[WS]` 心跳/连接/断开控制行写 `<role>_<pod>.log.ws.log` sidecar,主日志只留应用输出。
- **服务端单连接约 60s 上限(实测)**: 即使期间持续有日志(实测 111/228 行)也会在 59–63s 被断开,属服务端限制;由 `--retry-interval 1` 快速重连 + 回放去重保证不丢不重,日志中每分钟一次的连接/断开是正常现象,不按异常处理。
- **禁止 `--tail-lines 0`(强制,违反=连上但无日志)**: 服务端不回放历史,而容器启动日志在连接前已输出 → 文件里只剩心跳、看起来"没有日志"(控制台页面用 `tailLines=200` 所以能看到)。
- **单写入者**: 监控启动时先终止同 SID 的残留 `service-log` follower **及其包装写入器(`ws_append.py`)** 进程,保证同一 pod 只有一个写入者(多写入者=重复根因);被 `kill` 的监控父进程不会自动带走子进程,必须按 SID 显式清理。
- `--source ws`(**默认**): 每 pod 一条 `/log` WebSocket,无需 hcloud,可按 pod 定位;`--follow --auto-retry` 自动等 pod 就绪(握手 400 退避重试)+ 断线重连(重连时重新三级定位,跟得上 pod 变更)。
- `--source lts` 仅在**服务已开 LTS 且本机装有 hcloud** 时使用;`--source auto` 会在 LTS 开启时优先选 LTS,本 skill 新建服务默认不开 LTS(见 `api-deploy-rules.md` A12),故监控默认用 `ws`。
- **LTS 通道为服务级日志流**: 一条流已汇聚全部 pod 的 stdout,无法按 pod 分通道也无法按 pod 过滤——需要**按 pod 定位**时必须用 `--source ws`(每 pod 一条)。
- **汇聚视图**: 文件名 `<role>_<instance>_<pod>.log` 即实例/pod 标签;每次扫描按 pod 分组输出"pod → 新增行/命中规则"到控制台,原始日志只留 `/tmp/vllm-mon-<SID>/`(**不写入 skill 目录**)。
- 每 15–30 s 扫描各 `.log` 增量(见 §5.1),发现命中即进入阶段④;收敛或超限时 `kill` `pids` 中全部进程。

### 4.3 实例间对照(强制,多实例必做)

同配置多实例中"一成功一失败"时,**差异点即根因**(troubleshooting ⑭/⑲): 对比两侧日志最后一条公共行、失败侧的端口/rank 推导、是否出现 127.0.0.1 回环探针请求。禁止只看失败实例单侧日志就下结论。

### 4.4 实例重建补流与 init 阶段处置(强制)

- **重建补流**: 每轮(5s)比对 `instance_name`/`pod_name` 集合;出现新 pod 必须在同一轮内起 follow(不等下一轮);消失的 pod 标 `DEAD`,日志文件**保留原名**(文件名已含 pod 名,天然唯一),**不重命名、不轮转**。
- **实例重建/DEAD → 强制根因上报(强制,违反=漏报)**: 检测到 `instance_name` 变化,或任一 pod 转 `DEAD`/`ABNORMAL`,必须在**同一轮内**读取该 pod 日志尾部(≥200 行)与全部 `[HIT]`,按五要素(报错特征/命中规则/根因/证据行/建议动作)输出报告,再决定是否继续;**禁止只打印状态表、只报"仍在 init"而不读日志**。上一实例的日志文件保留(不删),作为根因证据。
- **init 阶段无应用日志是正常状态**: `/log` 只连主容器 stdout,init 容器未完成时握手 400;心跳行(`[WS] … 握手未就绪 HTTP 400,重试 N/∞`)每 3s 落盘,证明 follower 存活。**禁止**因 400 判定"不可监控"、**禁止**因文件无应用日志而跳过 follow、**禁止**用快照代替。
- **init 阶段唯一故障通道 = 服务事件**(`list_infer_service_events`,10s): 本环境 `list_infer_deployment_pod_events` 返回 `ModelArts.6404`,不可用;init 容器自身 stdout 不在 `/log` 内。
- **init 失败升级(强制)**: 同一致命 init 事件 10 分钟内出现 ≥2 次 → 停止等待,按下表归类并上报,不得耗到 300 分钟部署超时:

  | 事件特征 | 归类 | 动作 |
  |---|---|---|
  | `init container … insufficient memory or CPU` | R | 提高该单元 CPU/内存(routeserver `custom_spec`) |
  | `OBS download … disk full/corruption` | W | 查节点磁盘;考虑 `host_cache=false` 或模型预热 |
  | `FailedScheduling` | P | 查池可用卡/节点 |
  | `ErrImagePull`/`ImagePullBackOff` | I | 镜像类(回步骤 2) |

## 五、阶段④: 异常判定与根因定位

### 5.1 判定方式

每 **5 s** 扫描一次 `/tmp/vllm-mon-<SID>/*.log` 增量并做规则匹配(关键字/正则,大小写敏感按规则书写),命中即记录"pod + 行号 + 原始行"。`M01` 为兜底锚点,单凭它不下结论,须结合其后续 3 行归类。

### 5.2 规则库

类别: **S**=脚本/参数类(可自动修复)/ **C**=部署配置类(cmd/探针/envs/端口,需回步骤 4 处置)/ **I**=镜像类 / **W**=权重与 OBS 挂载类 / **R**=资源类(TP/KV/卡数) / **N**=端口网络类 / **P**=平台调度类。

| ID | 匹配(正则/关键字) | 类别 | 根因 | 处置 |
|----|------------------|------|------|------|
| M01 | `Traceback \(most recent call last\)\|Fatal Python error` | 兜底 | 崩溃锚点 | 结合后续 3 行按对应规则归类 |
| M02 | `ValidationError: \d+ validation error` | S | 启动参数非法(JSON/枚举/取值) | 按报错字段改脚本 `MODEL_ARGS` |
| M03 | `Flash Comm v1 is only supported when tp_size > 1` | S | TP=1 仍带 `enable_flashcomm1` | 移除该键(H17) |
| M04 | `attention heads \(\d+\) must be divisible by tensor parallel size` | S | TP 非注意力头数约数 | 改 TP 为头数约数(H12);若合法值超单节点卡数则升级为 R 类 |
| M05 | `expected src to have a size equal to the slice of self` | S | TP≥8 混合注意力 CUDAGraph 捕获崩溃 | 加 `--enforce-eager` 并移除 `--compilation-config`(H27) |
| M06 | `must use --headless\|must not use --headless` | S | DP LB 模式与 `--headless`/`--data-parallel-start-rank` 冲突 | 按模板 `DP_LB_MODE` 分支与"仅 rank>0 传 start-rank"修正(H14/H34) |
| M07 | `KV transfer 'prefill' config has a conflicting data parallel size` | S | 稠密模型误用单引擎跨实例 DP | `PREFILL_DP_SIZE`/`DECODE_DP_SIZE` 固定 1(H33) |
| M08 | `Did not receive response from front-end process within 5 minutes` | S | `DP_START_RANK` 未按组内 POD_IP 推导 | 按 rank table group 推导(H25) |
| M09 | `Syntax error: "\(` | C | 启动命令用 `sh` 执行 bash 数组脚本 | 回步骤 4 把 cmd 改为 `bash /home/ma-user/code/start_vllm[_<role>].sh` |
| M10 | `No available memory for the cache blocks\|KV cache is needed, which is larger than\|estimated maximum model length` | S/R | `--max-model-len` 超单卡 KV 上限 / TP 与卡数不足 | 按 min(文档示例值, 引擎实测上限−余量) 调小 `--max-model-len`(S);仍不足改卡数(→R,H35) |
| M11 | `OOMKilled\|ExitCode 137\|out of memory` | R | 显存/内存不足 | 降 `--max-model-len`/`--gpu-memory-utilization` 或扩卡,回步骤 1.1 |
| M12 | `exec format error` | I | 镜像架构非 arm64 / 非标准镜像自定义 Entrypoint | 换 arm64 标准 vllm-ascend 镜像(回步骤 2) |
| M13 | `Repo id must be in the form` | W | 权重未挂载(MODEL_PATH 下无 config.json) | 核对模型存储地址层级/挂载路径/挂载认证,回步骤 1.3/4 |
| M14 | `can't open file '/code/\|No such file or directory\|target dir is invalid\|Permission denied` | W/C | code 目录未挂载、路径硬编码、OBS 挂载不保留执行位 | 核对 `CODE_OBS_PATH` 与挂载路径 `/home/ma-user/code/`;脚本内改 `$(dirname "$0")`;执行位问题按模板复制到 `/tmp` 后 `chmod +x` |
| M15 | `Address already in use\|ZMQError` | S/N | `kv_port+rank` 被占用(hostNetwork 共享端口空间) | `kv_port` 基址上移 ≥40000(prefill/decode 错开百位)重传后重启(S);单实例失败且对照实例正常即带外冲突,重启自愈(N) |
| M16 | `hcclCommInitRootInfoConfig\|EI0009\|transport init error\|RootInfoDetect failed\|error code is (4\|19)` | P/N | 数据面网络/RDMA 库/网口 down | 平台侧排查(不自动处置);确认亲和调度与 `host-lib64` 挂载 |
| M17 | `HCCL_BUFFSIZE_EP is too SMALL\|errno 561002\|561000` | S/R | MoE dispatch 通信窗口不足 / decode KV 贴线 | 按 plog `NEEDED_HCCL_BUFFSIZE` 调大 `HCCL_BUFFSIZE`(S);decode 降 `--max-model-len` 并等 prefill `/health`(S) |
| M18 | `device hrn5_\d+ already allocated` | P | rdma 网卡未释放 | 等待释放/平台处理;禁止强删 pod |
| M19 | `ImportError\|ModuleNotFoundError\|does not recognize this architecture` | I | 镜像内 transformers/依赖版本不配套 | 换模型文档对应版本镜像(回步骤 2) |
| M20 | `ModelArts\.\d{4}` | API | 平台 API 错误码 | 交 infer2 `references/known-issues.md` 查询,不自动处置 |
| M21 | `Signature\|signature\|decrypt token fail` | 凭据 | 鉴权签名/token 失效 | 交 infer2 鉴权流程处理;**禁止打印凭据** |
| M22 | `FailedScheduling\|ErrImagePull\|ImagePullBackOff\|CrashLoopBackOff\|Unhealthy\|Stopping deployment` | 事件 | 部署事件(阶段②) | 按 §3 事件表定类 |

**正向信号**(用于收敛判定,不计异常):

| ID | 匹配 | 含义 |
|----|------|------|
| P01 | `Application startup complete` | vLLM 引擎启动完成 |
| P02 | `Uvicorn running on http://` | API server 已监听 |
| P03 | `GET /health HTTP/1\.1" 200\|127\.0\.0\.1.*\/health` | 探针回环请求成功(无此行说明探针打在死端口) |
| P04 | `Route server (started\|listening)` | routeserver 已起(仅 pd) |

### 5.3 输出(强制)

每次命中输出五要素: **报错特征(原始行)** / **命中规则 ID** / **根因归类(S/C/I/W/R/N/P)** / **建议修复动作** / **证据(pod 名 + 日志文件 + 行号)**。多规则同时命中时按"最早出现的致命规则"定主根因,**每次仅处理一个已确认根因**(避免连环误改)。

## 六、阶段⑤: 修复

### 6.1 可自动修复(仅 S 类: 脚本/参数)

```bash
# ① 改本地产物脚本(start_vllm_<role>.sh / health_check_<role>.sh 等,取值以模型文档与本 skill 模板为准)
# ② 产物自检(FAIL 禁止上传)
python -B scripts/check_artifacts.py --artifact-dir <产物目录> --deploy-form <single|multi_node|pd> <其余参数同步骤 3.4>
# ③ 重传原 code 目录(覆盖)
python -B scripts/upload_code_to_obs.py --code-dir <产物目录> --code-obs-path <CODE_OBS_PATH>
# ④ 停旧(start/stop 均为写+计费操作: 先 dryrun,再 AskUserQuestion 确认;--dryrun 为全局参数,须置于子命令前)
python3 <INFER2> --region <R> --project-id <PID> --dryrun call stop_infer_service --service-id <SID>
# ⑤ 确认后执行 stop → start(OBS 重新挂载,容器重建后加载新脚本)
python3 <INFER2> ... call stop_infer_service --service-id <SID>
python3 <INFER2> ... call start_infer_service --service-id <SID>
# ⑥ 回到阶段①
```

> **stop/start 安全红线(强制)**: ① 执行前必须 `--dryrun` 打印请求并向用户展示"根因/改动文件/重传路径/服务 id/计费影响";② 必须经 AskUserQuestion 获得**明确同意**后才可调用,**禁止未经确认调用服务生命周期 API**;③ **禁止 `batch_delete_infer_services`/DELETE**,禁止删服务;④ 用户不同意时仅保留"已重传 OBS,由用户自行决定是否 stop/start";⑤ 每次修复只针对一个已确认根因。

### 6.2 不自动处置(C/I/W/R/N/P 类)

给出"根因 + 修复动作"后**停止自动处置**,由用户或回到对应步骤处理: 镜像类→步骤 2 换 tag/架构;权重与挂载类→步骤 1.3/4 核对存储地址与挂载;资源类→步骤 1.1 重新核算 TP/卡数/max_model_len;端口网络/平台调度类→平台侧排查或换资源池;**禁止擅自改镜像、改权重、改卡数或 stop/delete 服务**。

## 七、阶段⑥: 重建后回归与收敛

- stop→start 后回到阶段①,对**重建后的新实例**重新枚举 pod 并跟读(旧 pod 已销毁,旧日志文件归档为 `<pod>.log.attempt<N>`)。
- **收敛判定(全部满足)**: ① `show_infer_service` 为 `RUNNING`;② 连续 **5 min** 监控窗口内无 `M*` 命中;③ **全部 pod 状态机达 `READY`**(P01/P02,pd 另 P04);④ 各单元 readiness 探针就绪;⑤ 无**证据缺口**——若某 pod 为 `DEAD` 且 state 从未到过 `STREAMING`(日志文件为空或仅心跳),必须显式记录"该 pod 生命周期内日志缺失",**不得宣称收敛**。满足后 `kill` 全部跟读进程,输出监控汇总(含建立表最终 state),进入步骤 7。
- **上限(强制)**: 重建 **≤2 次**、总监控时长 **≤60 min**;任一超限 → 立即停止自动处置,输出"已尝试根因 + 修复动作 + 当前状态/事件摘要",交用户决策(禁止无限重试)。

## 八、方式 B 手动指引模板(打印到对话,不自动处置)

> 服务名/`{服务id}`/部署形式/单元与实例数用步骤 4.1 方案输入的实际值替换,输出自包含。

1. **看状态**: 控制台 模型推理 > 在线推理 > 单击服务名,确认状态(部署中/运行中/失败)与实例列表。
2. **看事件**: 服务详情 > 事件页签,筛异常事件(人为停止/调度失败/拉镜像失败/容器崩溃/探针 Unhealthy)。
3. **看日志**: 服务详情 > 日志页签(未开 LTS 时用控制台"实例日志"入口),**逐个实例**查看(多机看 master 与各 worker;PD 看 routeserver/prefill/decode),不要只看第一个。
4. **对现象**: 按 §5.2 规则库对照报错行 → 得到根因类别与修复动作。
5. **改产物**: 脚本类问题改本地 `start_vllm_<role>.sh`/`health_check_<role>.sh`,重跑 `check_artifacts.py` 后覆盖上传 `{CODE_OBS_PATH}`。
6. **重建**: 控制台对服务执行"停止"再"启动"(OBS 重新挂载);或按 SKILL.md 步骤 4 方式 B 重新部署。
7. **回归**: 重建后重复 1–3 步,连续 5 min 无异常且探针就绪即进入步骤 7 调用验证;同一根因重建 2 次仍未解决请停止并反馈根因证据。

## 九、infer2 版本校验与重装(强制,监控启动前)

**判定规则**: 最新版暴露 `service-log` 子命令且运行日志接口为 `/v2/{project_id}/services/{service_id}/log`(单数,WebSocket);若只有 `service-logs`/`logs`(复数,仅 LTS)则为旧版。**以子命令与 dryrun 打印的实际路径为准,不看文档字符串**。

```bash
# ① 是否安装
python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management --check
# ② 子命令探测(新版返回 0 且含 --source/--follow;旧版报 invalid choice: 'service-log')
python3 <INFER2> service-log --help
# ③ 接口探测(不联网;--dryrun 为全局参数,须置于子命令前): 打印的 WSS 路径必须为 /services/<SID>/log(单数)
python3 <INFER2> --region <R> --project-id <PID> --dryrun service-log <SID> --source ws \
    --deployment-name x --instance-name y --pod-name z
```

判定三种输出: ① 打印 `[dryrun] WSS wss://modelarts.<R>.myhuaweicloud.com/v2/<PID>/services/<SID>/log?...`(单数)→ 新版;② 报 `invalid choice: 'service-log'` 或子命令帮助缺失 → 旧版;③ 报"需要 websocket-client" → **子命令已是新版**但缺依赖,先 `pip install websocket-client` 再复测(不得误判为旧版)。

- 旧版(缺 `service-log` 或路径为 `/logs`)→ 重装最新版: `python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management --force`,并**在对话中明确告知**: 「检测到 infer2 skill 为非最新版(缺少 `/log` WebSocket 运行日志接口,仅有 `logs`/LTS),已重新安装最新版」;重装后重跑 ②③ 确认。
- 重装失败(退出码 1,网络不可达)→ 打印门户地址 `https://skills.developer.huaweicloud.com/detail/huawei-cloud-modelarts-infer2-management` 交用户自行安装,本次监控**降级为"仅事件巡检 + 手动指引"**(不自动取日志),并在对话中告知降级原因。

## 十、命令速查(完整闭环)

```bash
INFER2=<infer2>/scripts/infer_api.py; SID=<服务id>
# ① 就绪轮询
python3 $INFER2 ... call show_infer_service --service-id $SID
# ② 事件巡检
python3 $INFER2 ... call list_infer_service_events --service-id $SID --query event_type=abnormal --query limit=50
# ③ 多实例枚举 → 逐 pod 跟读(见 §4.1/§4.2)
# ④ 规则匹配 → 根因归类(见 §5)
# ⑤ 脚本类修复: check_artifacts → upload_code_to_obs → stop(--dryrun+确认) → start
# ⑥ 回归至收敛 → 步骤 7
```

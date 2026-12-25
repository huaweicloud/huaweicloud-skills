# ModelArts 新版推理部署详解(控制台手动 / API 自动)

本文件补充 SKILL.md 中步骤 4 的**新版在线服务部署**各字段说明,覆盖两种部署方式:
- **方式 B — 控制台手动部署**(第一节,一步步点击操作指导,供用户不提供 Token 时使用)
- **方式 A — API 自动部署**(请求体结构与映射矩阵见第三/六节;实际 CreateInferService API 调用委托 `huawei-cloud-modelarts-infer2-management` skill)

新版在线服务通过 API 或控制台直接部署,已废弃旧版"创建 AI 应用 + 部署在线服务"两步式流程。**字段名以 API 文档/API Explorer 为准**,本文为参考骨架。

## 一、控制台手动部署分步操作(方式 B)

> 适用: 用户不便提供 IAM Token,或希望保留人工确认每个配置项。以下为通用分步指导,**各步骤取值按 SKILL.md 步骤 4.6 的 3 种部署形式映射表选用**。控制台路径以实际版本为准(公有云新版入口: 左侧菜单 **模型推理 > 在线推理**;部分版本为 **模型部署 > 在线服务**)。

### 第 1 步 — 进入部署页面

1. 登录 ModelArts 管理控制台,左侧菜单选择 **模型推理 > 在线推理**(或 **模型部署 > 在线服务**),进入在线服务管理页面。
2. 单击 **"部署服务"**(或服务列表右上角 **"部署"**),进入"部署在线服务"页面。

### 第 2 步 — 基础信息

| 配置项 | 说明 | 推荐值 |
|--------|------|--------|
| 部署名称/服务名称 | 服务标识,1-128 字符,同地域唯一,支持大小写字母/数字/中划线/下划线/中文,禁小数点等特殊字符 | `qwen3-8b` 等(从模型名生成时小数点等特殊字符替换为连字符) |
| 描述 | 可选备注 | 按需 |
| 请求超时时间（秒） | 请求发送后等待响应的超时时间 | 300 |

填写后单击 **"下一步"** 进入部署配置。

### 第 3 步 — 资源配置

| 配置项 | 说明 | 推荐值 |
|--------|------|--------|
| 资源池类型 | 按 SKILL.md 4.2 确认的 POOL_TYPE: 公共资源池(开发测试,共享可能排队;须有 ASCEND 规格)/ 专属资源池(生产,独占) | **专属资源池**(默认)或 **公共资源池**(POOL_TYPE=公共时) |
| 选择专属资源池 | 昇腾 NPU 专属资源池,芯片型号与步骤 1.2 确认一致(**仅 POOL_TYPE=专属时出现**;公共池无此项,直接进部署副本数) | 用户资源池 |
| 部署副本数 R | 副本数 R(group_configs[].count,可靠性维度),默认 R=1 单副本;可靠性需求 R>1 多副本(平台内置流量分发) | **1**(默认)或 >1(步骤 1.3b 决策;节点数按总卡数 = 部署单元 × 推理单元 × TP × 实例数 N 动态推导) |

### 第 4 步 — 模型配置

| 配置项 | 说明 | 推荐值 |
|--------|------|--------|
| 模型来源 | 选择模型来源 | 自定义模型 |
| 存储类型 | 选择权重位置 | 对象存储 OBS - 对象桶 |
| 存储地址(权重) | 选择权重 OBS 位置 | `obs://<bucket>/<prefix>/model/<模型目录>`(SKILL.md 步骤 1.4 的 `MODEL_PATH`) |
| 权重挂载路径 | 权重在容器内的只读挂载路径 | **`/home/ma-user/model`**(与启动脚本 `MODEL_PATH` 默认值一致) |
| 本地存储加速   | 开启本地存储加速后，文件会下载到节点上，如原始存储地址路径上的文件发生变化，将无法实时更新，若需更新请重启服务。 | 开启                                                         |

### 第 5 步 — 单元配置(角色/推理单元,含启动命令/健康检查/文件存储挂载)

> **单元配置是部署核心**: 推理单元(角色)、镜像、环境变量、启动命令、三层探针、code 目录文件存储挂载全部在本步配置。各推理单元配置项逐一填写后,再按下方"启动命令/健康检查"子项为每个单元配置探针与启动命令。
> **⚠️ 字段边界(强制,填写时逐项对照本表格字段清单)**: 本步**只包含下表列出的配置项**——单元名称/单元内实例数/单元实例规格/镜像类型/环境变量/文件存储挂载/启动命令,加上下方"健康检查"子项(启动/就绪/存活探针+探针参数)。**本步没有"容器端口"配置项**——容器端口属**第 6 步部署管理配置**,是**服务级对外端口,单一值 8080**。PD 分离的 prefill/decode 差异端口(8080/7100)与角色区分**均已由 cmd 指向的专用脚本承载(start_vllm_<role>.sh),无需在本步"环境变量"子项注入任何项**;**禁止**写入第 6 步容器端口。速查表(如 SKILL.md 4.6)中的关键值仅作提示,**字段归属以本表格为准**。

| 配置项 | 说明 | 推荐值 |
|--------|------|--------|
| 单元名称 | 推理单元名(即 API 的 `unit_configs[].name`,只允许 0-16 字符,仅小写字母/数字/连字符,且以字母或数字开头结尾) | **single**: `role-1`;**multi_node**: `master` + `worker`(2 个推理单元,小写);**PD 分离**: `routeserver`/`prefill`/`decode`(同一部署单元内,大写 `Prefill`/`Decode` 会报 400) |
| 单元内实例数(资源实例数) | 单元内实例数(即 API 的 `unit_configs[].count`) | single=1;**multi_node: master=1, worker=N-1**(N=data-parallel-size,用户选;N=2 时 master=1 + worker=1);**PD 分离: routeserver=1, prefill=跨节点数(PP 节点数或 DP 节点数,以文档为准), decode=跨节点数(DP 节点数);ModelArts 平台无 PP/PCP/DCP 概念,跨节点 PP/DP 经 count 表达,节点内 PCP/DCP 经每实例卡数表达** |
| 单元实例规格 | 预置规格;**PD 分离 routeserver 按池类型选规格**(routeserver 不消耗 NPU: 专属池无 0 卡预置规格,公共池不支持自定义规格) | single/multi_node: 按节点卡数选预置规格(如 `npu=2`);**pd prefill/decode: 每实例单节点内所有并行度乘积**(prefill=TP×PCP,decode=TP×DCP,以文档为准;如 Kimi K3.1 Pro Prefill TP=4×PCP=4=16 卡占满 A3 单节点,违反=vLLM `local_world_size=TP×PCP` 启动 worker,实例规格 npu<TP×PCP 时 local_rank 越界 `out of bounds` 崩溃);**pd routeserver: 专属池自定义规格 `card=0.0`**(统一 0卡 8u32g,如 `{"arch":"arm64","card":0.0,"cpu":8,"memory":32768.0}`);**公共池选预置 CPU 规格 `vcpus≥4` 且 `memory≥16GB`**(如 `modelarts.vm.arm.cpu.8u.32g`,无自定义规格入口);`recovery=Instance`+`termination_grace=1s` 三种形态所有推理单元共用(routeserver 与其他单元一致,不特殊化) |
| 镜像类型 | 自定义镜像 | **容器镜像服务 SWR** 中的 `SWR_IMAGE_ADDRESS`(步骤 2;tag 以模型文档确认的版本为准,不要用 `latest`);**PD 分离 routeserver 单元镜像用 RouteServer 镜像 `ROUTESERVER_SWR_IMAGE_ADDRESS`,prefill/decode 用 vllm 镜像 `SWR_IMAGE_ADDRESS`** |
| 环境变量                 | **仅注入部署单元配置项,其余脚本自动推导/有默认值**(见 SKILL.md 4.4 分类速查表) | **无需填 `TP_SIZE`/`PORT`/`DATA_PARALLEL_SIZE`/`PREFILL_DP_SIZE`/`DECODE_DP_SIZE`**(脚本按资源池实例规格自动推导、按角色内置默认值,multi_node 的 `DATA_PARALLEL_SIZE=N` 与 PD 的 `PREFILL_DP_SIZE`/`DECODE_DP_SIZE` 由模板按 1.3b 确认值固定填入并 export);pd(PD 分离)3 个推理单元 cmd 各自指向专用脚本(角色由脚本文件名区分),**无需注入任何环境变量**。`MODEL_PATH`/`PORT`/昇腾环境变量等**不用填**(容器内固定/模板默认,PD 三角色 PORT 已在脚本内置 routeserver=8080/prefill=8080/decode=7100)。**部署形式已固定在生成的脚本中,无需也不应再传 `DEPLOY_FORM` 环境变量** |
| 文件存储挂载(code 目录)  | 部署脚本目录,关键                                            | **存储地址 `CODE_OBS_PATH`(如 `obs://<bucket>/models/code/`)→ 挂载路径 `/home/ma-user/code/`→ 本地存储加速`开启`**;`start_vllm[_<role>].sh`/`health_check[_<role>].sh`/`get_master_ip.py` 均经此挂载访问,命令一律用容器内路径 `bash /home/ma-user/code/...` |

**健康检查(每个推理单元均需配置,关键)**

单击 **启动探针** / **就绪探针** / **存活探针**,均选择 **"执行命令检查"**,命令为(code 目录已通过文件存储挂载到 `/home/ma-user/code/`,用容器内路径):

| 探针     | 命令                                                |
| -------- | --------------------------------------------------- |
| 启动探针 | `bash /home/ma-user/code/health_check[_<role>].sh startup`(按单元指向)   |
| 就绪探针 | `bash /home/ma-user/code/health_check[_<role>].sh readiness`(按单元指向) |
| 存活探针 | `bash /home/ma-user/code/health_check[_<role>].sh liveness`(按单元指向)  |

> **PD 分离 routeserver 单元探针语义**: startup/liveness 查 route-server 进程;readiness 探 RouteServer HTTP 端点 `/internal/worker/readiness`(判定 prefill≥1 且 decode≥1 就绪,后端未就绪前入口不接流量);prefill/decode 单元使用各自专用探针脚本(`health_check_prefill.sh`/`health_check_decode.sh`)。

> **启动延迟(initial delay)设置 60 秒**(超时 60s、周期 60s),**失败次数(failureThreshold)设置为 300**(周期 60s ≈ 18000s/300 分钟容忍窗口)——vLLM V1 引擎首次启动需编译 IR + 捕获 CUDAGraph,耗时 5~10 分钟;探针过早探测超时 → 实例被杀 → 重启 → 重新编译 → 死循环。启动延迟 + 大失败阈值双保险,彻底规避重启循环。

| 启动命令 | 容器启动命令(code 目录已挂载到 `/home/ma-user/code/`) | `bash /home/ma-user/code/start_vllm[_<role>].sh`(single=start_vllm.sh;multi_node/pd 按单元指向 start_vllm_<role>.sh;**必须用 bash**,禁用 `sh`,脚本使用 bash 数组) |

### 第 6 步 — 部署管理配置

> **⚠️ 本步是"容器端口"唯一归属处(强制)**: "容器端口"**只在本步配置**,第 5 步单元配置无此字段。值为**服务级对外端口,单一 8080**(与启动脚本 `PORT` 默认值一致)。**禁止**将 PD 分离的 prefill/decode 三角色差异端口(8080/7100)填入此处——那是脚本内按角色内置的 `PORT` 默认值(envs 无需注入),与本步容器端口是两个不同层级。

| 配置项 | 说明 | 推荐值 |
|--------|------|--------|
| 容器协议 | 镜像内服务协议 | HTTP(或 HTTPS,与镜像一致) |
| 容器端口 | 镜像监听端口,与探针一致 | **8080**(服务级对外端口,单一值;与启动脚本 `PORT` 默认值一致) |

### 第 7 步 — 更多配置 > 部署超时时间 (分钟)

| 配置项 | 说明 | 推荐值 |
|--------|------|--------|
| 部署超时时间 | 单次部署超时 | **300 分钟**(统一设置,多节点/大模型首启含模型加载 + CUDAGraph 编译,60 分钟不足会超时失败) |

### 第 8 步 — 更多配置 > 亲和调度(仅多机 multi_node)

1. 单击 **"亲和调度"**,亲和类型选 **"节点亲和"**,强度选 **"强亲和"**,添加节点选 **目标超节点**。
2. 将所有单元(副本内多节点)的亲和调度指向**同一超节点**(等效"超节点亲和组实例数=N",否则跨超节点调度报业务错误)。

### 第 9 步 — 确认部署

1. 核对全部配置后,单击 **"确定部署"**(或 **"确认部署"**)。
2. 部署一般耗时几分钟到几十分钟,在服务列表等待状态变为 **"运行中"**;若反复重启,优先检查健康检查启动延迟与失败次数配置(见常见排查)。
3. 部署完成后,在服务详情页获取 **"公网调用 URL"**(`access_address`),进入 SKILL.md 步骤 7 验证(方式 B 不进入步骤 6 监控,手动排障指引见 `references/post-deploy-monitor.md` §8)。

### 3 种部署形式控制台配置速查

> 统一单部署单元;副本数 R 与实例数 N 由步骤 1.3b 两维独立决策(默认单副本单实例 R=1, N=1;可靠性需求时 R>1,并发需求时 N>1,两维独立升级)。

| 部署形式 | 部署副本数 | 单元数 | 单元名 | 单元内实例数(count) | 亲和调度 | **需在部署单元/模型配置中处理的项** |
|---------|-----------|--------|--------|---------------------|---------|-------------|
| **single** 单节点 | 1(默认)或 M | 1 | role-1 | 1 | 无 | 无需环境变量(`TP_SIZE` 脚本按卡数自动推导;`MODEL_NAME` 建议填,非必填) |
| **multi_node** 多节点 | 1(默认)或 M | **2** | master / worker | master=1, worker=N-1(N=data-parallel-size,用户选;N=2 时 master=1 + worker=1) | **强亲和=同一超节点(亲和组=N)** | ModelArts 注入 `GLOBAL_RANK_TABLE_FILE_PATH`(rank table JSON 路径)与 `POD_IP`(当前节点 IP);脚本经 `get_master_ip.py 0` 读 rank table group 0 取 master IP,与 `POD_IP` 比较判定 master/worker 角色;`DATA_PARALLEL_SIZE=N` 由脚本按方案固定填入,worker 追加 `--headless` |
| **pd** PD 分离 | 1(默认)或 M | **3**(同一部署单元内) | routeserver / prefill / decode | routeserver count=1, prefill count=跨节点数(PP 节点数或 DP 节点数), decode count=跨节点数(DP 节点数);实例规格 npu=每实例单节点内所有并行度乘积(TP×PCP 或 TP×DCP) | 无 | **routeserver 单元: 专属池用 custom_spec card=0 替代 flavor(资源池无 0 卡预置规格),公共池用预置 CPU 规格 flavor(vcpus≥4/内存≥16GB),单元运行 RouteServer 单例(singleton/PD/pipeline,不运行 vllm serve)**;`recovery=Instance`+`termination_grace=1s` 三种形态所有推理单元共用;**同一部署单元内 3 个推理单元 cmd 各自指向专用脚本 `start_vllm_routeserver.sh`/`start_vllm_prefill.sh`/`start_vllm_decode.sh`,角色由脚本文件名区分,无需注入 `VLLM_ROLE`**(PORT 已在脚本内按角色内置默认值 routeserver=8080/prefill=8080/decode=7100) |

## 二、请求体结构(顶层平铺)

> **⚠️ 注意**: 新版 CreateInferService 请求体是**顶层平铺结构**——**不是**旧文档的 `service.deployment.roles[]` 嵌套结构(旧结构报 400 `name/type/group_configs/runtime_config` 缺失)。正确结构: 顶层直接放 `name`/`type`/`deploy_type`/`task_type`/`workspace_id`/`group_configs[]`/`runtime_config`。**⚠️ 顶层 `workspace_id` 必填(强制,违反=报 8179)**: POST 创建请求的 `workspace_id` 放请求 body 顶层(与 `name`/`type` 同级)——**不是请求头 `X-Workspace-Id`、也不是 URL 查询参数**;实测缺失报 `400 ModelArts.8179 Resource pool does not exist or the x-infer service is disabled`(资源池实际存在且 X-Infer 已启用),body 顶层补 `workspace_id` 后创建成功。**部署超时统一 300 分钟**: 顶层必须显式设置 **`deploy_timeout_minutes: 300`**(单位分钟),禁止使用平台默认(20~60 分钟,多节点/大模型首启超时会 FAILED)。

```json
{
  "name": "qwen3-8-27b-pd",
  "type": "REAL_TIME",
  "deploy_type": "MULTI",
  "task_type": "TEXT_GENERATION",
  "workspace_id": "<workspace-id>",
  "deploy_timeout_minutes": 300,
  "group_configs": [
    {
      "name": "group-0",
      "weight": 100,
      "pool_id": "<资源池ID>",  # 专属池必填;公共池删除本行(请求体无 pool_id)
      "secret_type": "agency",
      "model": {
        "address": "obs://my-bucket/llm/model/Qwen3-8B/",  # OBS 目录地址必须以 / 结尾(缺尾斜杠报 ModelArts.6709)
        "mount_path": "/home/ma-user/model/",
        "source": "OBS",
        "type": "MODEL",
        "read_only": true,
        "host_cache": true
      },
      "count": 1,
      "schedule_strategy": "HIGH_AVAILABILITY",
      "advanced_config": {"protocol": "HTTP", "port": 8080, "deploy_timeout_minutes": 300, "upgrade_config": {"type": "ROLLING", "rolling_update": {"max_surge": "1%", "max_unavailable": "1%"}}},  # 必填:本平台强制 advanced_config.port/protocol(缺 port 报 ModelArts.6400 must not be null)
      "unit_configs": [
        {
          "name": "routeserver",
          "count": 1,
          "role": "COMMON",
          "custom_spec": {"arch": "arm64", "card": 0.0, "cpu": 8, "memory": 32768.0},  # 专属池 routeserver 不消耗 NPU 卡,用 custom_spec card=0;公共池用预置 CPU 规格 flavor(vcpus≥4/内存≥16GB)
          "cmd": "bash /home/ma-user/code/start_vllm_routeserver.sh",
          "image": {"source": "SWR", "swr_path": "swr.cn-north-4.myhuaweicloud.com/my-org/hw_rs:0.2.1"},  # RouteServer 镜像,非 vllm-ascend 镜像
          "files": [
            {"address": "obs://my-bucket/llm/code/", "mount_path": "/home/ma-user/code/", "source": "OBS", "type": "FILE", "read_only": true, "host_cache": true}
          ],
          "liveness_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_routeserver.sh liveness", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "readiness_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_routeserver.sh readiness", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "startup_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_routeserver.sh startup", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "recovery": "Instance"
        },
        {
          "name": "prefill",
          "count": 2,
          "role": "COMMON",
          "flavor": "modelarts.vm.arm.16u.64g.npu.16snt9c",  # 专属池从 ShowInferServiceCluster flavors[] / 公共池从 MANAGED 规格列表 data[] 按 ascend.npu=16 取 id
          "cmd": "bash /home/ma-user/code/start_vllm_prefill.sh",
          "image": {"source": "SWR", "swr_path": "swr.cn-north-4.myhuaweicloud.com/my-org/vllm-ascend:v0.23.0"},
          "files": [
            {"address": "obs://my-bucket/llm/code/", "mount_path": "/home/ma-user/code/", "source": "OBS", "type": "FILE", "read_only": true, "host_cache": true}
          ],
          "liveness_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_prefill.sh liveness", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "readiness_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_prefill.sh readiness", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "startup_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_prefill.sh startup", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "recovery": "Instance"
        },
        {
          "name": "decode",
          "count": 2,
          "role": "COMMON",
          "flavor": "modelarts.vm.arm.16u.64g.npu.16snt9c",  # 专属池从 ShowInferServiceCluster flavors[] / 公共池从 MANAGED 规格列表 data[] 按 ascend.npu=16 取 id
          "cmd": "bash /home/ma-user/code/start_vllm_decode.sh",
          "image": {"source": "SWR", "swr_path": "swr.cn-north-4.myhuaweicloud.com/my-org/vllm-ascend:v0.23.0"},
          "files": [
            {"address": "obs://my-bucket/llm/code/", "mount_path": "/home/ma-user/code/", "source": "OBS", "type": "FILE", "read_only": true, "host_cache": true}
          ],
          "liveness_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_decode.sh liveness", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "readiness_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_decode.sh readiness", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "startup_health": {"check_method": "EXEC", "cmd": "bash /home/ma-user/code/health_check_decode.sh startup", "failure_threshold": 300, "initial_delay_seconds": 60, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60},
          "recovery": "Instance"
        }
      ]
    }
  ],
  "runtime_config": {
    "service_invoke": {"auth_type": "NONE", "port": 8080, "protocol": "HTTP", "internet_access_enable": true},
    "service_limit": {"request_timeout": 300, "request_size_limit": 20, "rate_limit": {"num": 200, "unit": "SECONDS"}},
    "service_secret": {"group_enable": false, "secret_enable": false, "secret_volumes": []}
  }
}
```

> **⚠️ 创建请求体自检(强制,提交前逐项核对;实测缺项必报 4xx)**: ① **OBS 目录地址一律以 `/` 结尾**(模型与 code 均如此,如 `obs://bucket/dir/`;缺尾斜杠报 `400 ModelArts.6709 Invalid obs directory url format`);② **`group_configs[].advanced_config` 必填且含 `port`/`protocol`**(本平台强制,仅给 `upgrade_config` 仍报 `400 ModelArts.6400 advanced_config.port must not be null`);③ **模型预热**: `model` 除 `source_name`(=`metadata.labels["os.modelarts/name"]`)与 `address`(=原始 MODEL_PATH)外,**必须同时带 `os_warm_up: true` 与 `file_sys: ""`**——仅传 `source_name` 时平台回显 `os_warm_up: false`、预热不生效;④ **更新配置(update_infer_service)**: 必须提供**新版本号**(如 `1.0.1`,同版本仅可改 description,否则报 `400 ModelArts.8031`);若报 `400 ModelArts.6758 Cannot choose the pool`(即使池 ACTIVE、卡空闲),说明该池原地更新不可行,**改用正确请求体新建服务**,旧服务 STOPPED 后确认删除;⑤ **`advanced_config.ports` 若存在不得包含主 `port`**(报 `400 ModelArts.6400`),单端口服务省略 `ports`;⑥ 用户未主动要求时**不得**传 `lts_strategy`/`log_configs`(新建服务默认关闭 LTS,见 `api-deploy-rules.md` A12)。

> **多节点结构要点(与 PD 的差异)**: 多节点(multi_node)用 **2 个 unit_configs**(master count=1 + worker count=N-1,N=data-parallel-size 用户选;`group_configs[].count=1` 单副本)。**平台把 unit_configs[].count 解释为单元内资源实例数**(非单元副本数/group 级实例数);平台不会自动注入 `NODE_RANK`/`MASTER_ADDR`/`VC_WORKER_HOSTS` 等组网变量——**start_vllm.sh/get_master_ip.py 需自带确定性主从判定**(get_master_ip.py 优先读 `MASTER_ADDR`,其次 `VC_WORKER_HOSTS` 取第一个 IP 为 master,多网卡按本机 IP 遍历比较,禁止退回 127.0.0.1 导致全部实例判为 worker)。上方 JSON 示例是 **PD 分离三单元结构**(单部署单元内 routeserver + prefill + decode 三个推理单元);multi_node 用 2 个 unit_configs(master + worker);PD 分离用 3 个 unit_configs(routeserver + prefill + decode)。

> **⚠️ A5(snt9e/950 系列)特殊字段(强制,与 A2/A3 差异)**: 上方 JSON 骨架与字段说明是在 **A2(910B)/A3(910C)资源池**上验证过的。本次 A5(950 系列 `ascend-snt9e`)控制台实际创建请求体相比 A2/A3 骨架,**多出以下字段**——部署到 A5 资源池时必须补充(执行方式 A 时经 infer2-management skill 创建并指定 chip-model a5,自动注入对应字段;手工构造请求体时逐项核对)。**非 A5 场景(a2/a3)保持原骨架,不注入这些字段**。

| 字段位置 | A5 取值 | 说明 |
|---------|--------|------|
| 顶层 `tags` | `[]` | A5 请求体实测必带空数组 |
| 顶层 `schedule` | `[]` | A5 请求体实测必带空数组 |
| `group_configs[].workload_type` | `"LWS"` | A5 轻量服务调度策略(LWS);A2/A3 骨架无此字段 |
| `group_configs[].async_scheduling` | `true` | **资源不足时异步排队而非立即 8118 拒绝**;所有芯片骨架默认注入(A2/A3/A5 统一),控制台部署时资源不足任务进入排队等待,资源释放后自动调度 |
| `group_configs[].priority` | `1` | 调度优先级 |
| `group_configs[].framework` | `"COMMON"` | 框架类型 |
| `group_configs[].system_log_dump_enable` | `false` | 系统日志转储开关 |
| `group_configs[].deploy_type` | `"MULTI"` | group 级部署类型 |
| `group_configs[].advanced_config` | 对象,含 `protocol`/`port`/`network_isolation_enable`/`deploy_timeout_minutes`/`dynamic_routing_enable`/`mooncake_enable`/`custom_metrics_path`/`upgrade_config`/`service_secret`;**`ports` 仅在需要额外端口时填写,且不得包含主 `port` 的值**(平台把 `ports` 解释为额外端口,重复报 `400 ModelArts.6400 Additional port X duplicates the main port X`;单端口服务省略 `ports`) | **A5 的 `deploy_timeout_minutes: 300`、`port: 8080`、`protocol`、`upgrade_config`、`service_secret` 全在这个对象里**(非 A2/A3 骨架的顶层 `deploy_timeout_minutes`/`runtime_config.service_invoke.port`) |
| `group_configs[].secret_type` | `"dew"` | A5 控制台实测用 `dew`(A2/A3 骨架用 `agency`;两者平台均接受,但 A5 以 `dew` 为准) |
| `unit_configs[].group_count` | `replicas` | 单元所属 group 内实例数 |
| `unit_configs[].termination_grace` | `{"termination_grace_period_seconds": 30}` | 终止宽限期 |
| `unit_configs[].npu_reset_enable` | `false` | NPU 复位开关 |
| `unit_configs[].cpu_affinity` | `false` | CPU 绑核开关 |
| `unit_configs[].codes` | `[]` | A5 实测必带空数组 |
| `unit_configs[].models` | `[]` | A5 实测必带空数组 |
| `unit_configs[].dumps` | `[]` | A5 实测必带空数组 |
| `unit_configs[].secret_type` | `"dew"` | unit 级也有 secret_type |
| `unit_configs[].{liveness,readiness,startup}_health.name` | `"survival_probe"`/`"ready_probe"`/`"start_probe"` | A5 探针对象带 name;A2/A3 骨架无 |
| `runtime_config.service_invoke.direct_channel_enable` | `false` | 直连通道开关 |
| `runtime_config.service_invoke.intranet_approval_enable` | `true` | 内网审批开关 |
| `runtime_config.service_limit.ip_white_list` | `[]` | IP 白名单 |
| `runtime_config.service_limit.ip_black_list` | `[]` | IP 黑名单 |

### 字段说明(以 API 文档为准)

| 字段 | 必选 | 类型 | 说明 |
|------|------|------|------|
| `name` | 是 | String | 服务名,1-64 字符,同地域唯一(顶层,非 service 包裹) |
| `type` | 是 | String | 服务类型: `REAL_TIME`/`BATCH`/`EDGE`/`ASYNC_REAL_TIME`/`ASYNC_EDGE` |
| `deploy_type` | 否 | String | 部署类型: `MULTI`(多单元/PD)等 |
| `task_type` | 否 | String | 任务类型: `TEXT_GENERATION` |
| `workspace_id` | **是** | String | **所有环境必填,放请求 body 顶层字段(与 `name`/`type` 同级)——POST 创建请求经 body 传递,不是请求头 `X-Workspace-Id`、也不是 URL 查询参数**。**实测缺失报 `400 ModelArts.8179 Resource pool does not exist or the x-infer service is disabled`**(资源池实际存在且 X-Infer 已启用,仅因 body 缺 `workspace_id`)。GET 查询接口则带头 `X-Workspace-Id` + URL 双查询参数 `?workspaceId={}&workspace_id={}`(除工作空间列表接口外) |
| `deploy_timeout_minutes` | 否 | Integer | **部署超时时间(分钟),统一设置 300**。**禁止用平台默认(20~60 分钟)**——多节点/大模型(如 GLM-5.2 MoE)首次启动含模型加载 + CUDAGraph 编译,60 分钟不足会触发部署超时失败(`status: FAILED`)。请求体顶层字段,构造后复查未被覆盖丢失。控制台对应"部署超时时间"填 300 分钟 |
| `group_configs[].name` | 是 | String | 部署组名称(如 group-0) |
| `group_configs[].weight` | **是** | Integer | 流量权重,必填(如 100) |
| `group_configs[].pool_id` | 是(专属池)/ 不传(公共池) | String | 专属资源池 ID;公共资源池部署请求体不含 `pool_id`(公共/专属按 `pool_id` 有无判定) |
| `group_configs[].secret_type` | **是** | String | OBS 挂载认证: **`agency`**(委托,控制台默认);`dew`/`obspool`/`obs` 均报错 |
| `group_configs[].model` | 是 | Object | 权重挂载: `address`=MODEL_PATH、`mount_path`=`/home/ma-user/model/`、`source`=OBS、`type`=MODEL、`read_only`=true、**`host_cache`=true(本地加速,OBS 挂载缓存到主机本地,加速模型权重加载;所有芯片 A2/A3/A5 统一开启)** |
| `group_configs[].count` | 是 | Integer | **副本数 R(部署单元级,可靠性维度)**: 默认 1(单副本);可靠性需求时 >1(多副本,平台内置流量分发)。与实例数 N(`unit_configs[].count`)正交独立 |
| `group_configs[].schedule_strategy` | 否 | String | 调度策略: `HIGH_AVAILABILITY` |
| `unit_configs[].name` | 是 | String | 单元名称。**single**: `role-1`;**multi_node**: `master` + `worker`(2 个推理单元);**PD 分离**: `routeserver`/`prefill`/`decode`(同一部署单元内)。**命名规范**: 只允许 0-16 字符,仅小写字母/数字/连字符 `-`,且以字母或数字开头结尾——**大写 `Prefill`/`Decode` 报 400** |
| `unit_configs[].count` | 是 | Integer | **单元内资源实例数(实例数,非节点数)**: single=1;**multi_node: master=1, worker=N-1**(N=data-parallel-size,用户选;N=2 时 master=1 + worker=1);PD 分离: routeserver=1, prefill=跨节点数(PP 节点数或 DP 节点数,以文档为准), decode=跨节点数(DP 节点数) |
| `unit_configs[].role` | 否 | String | 角色: `COMMON` |
| `unit_configs[].flavor` | 是(专属池非 routeserver)/ 否(专属池 routeserver 用 custom_spec)/ 是(公共池全部单元含 routeserver) | String | **推理实例规格**: **专属池**从**查询纳管资源池详情(ShowInferServiceCluster)** `GET /v2/{project_id}/services/clusters/{pool_id}` 获取(见 SKILL.md `references/api-deploy-rules.md` A3): 响应 `flavors[]` 中按 `ascend.npu`(实际使用卡数,一般 `card=npu`,A3 `card×2=npu`;**以 `npu` 为准**)选所需卡数条目,取其 `id`(如 `modelarts.vm.arm.16u.64g.npu.16snt9c`);**公共池**从 `GET /v2/{project_id}/services/flavors?type=MANAGED` 响应 `data[]` 中 `category=ASCEND` 按 `ascend.npu` 取(routeserver 选 `category=CPU` 且 `vcpus≥4`/内存≥16GB,`sold_out=true` 剔除,见 SKILL.md `references/api-deploy-rules.md` A3)。**禁止从节点规格推导**(前缀 `vm`/`bm` 与内存取整档无法从节点规格得出);**禁止填资源池节点规格**(如 `modelarts.bm.npu.arm.ssd`——这是 ECS 物理机 flavor,报 `400 ModelArts.6404 Flavor not found`)。**PD 分离 routeserver 单元例外**: routeserver 不消耗 NPU 卡——**专属池**资源池无 0 卡预置 flavor,必须用 `custom_spec`(JSON,`card=0.0` + `cpu`/`memory`/`arch`)替代 `flavor`(`recovery=Instance`+`termination_grace=1s` 与其他单元一致,骨架统一注入,不特殊化;方式 A 用 `--routeserver-custom-spec '<JSON>'` 自动注入);**公共池**不支持自定义规格,routeserver 用预置 CPU 规格 flavor(vcpus≥4/内存≥16GB) |
| `unit_configs[].cmd` | 是 | String | 启动命令 `bash /home/ma-user/code/start_vllm[_<role>].sh`(standard 角色名映射专用脚本,单 role 用 start_vllm.sh;非标准名回退统一脚本,经 --role-extra-json 覆盖) |
| `unit_configs[].envs` | 否 | Object | 环境变量(**标准三形态无需注入**:pd 角色由 cmd 指向 `start_vllm_<role>.sh` 区分,`PORT` 已在脚本内按角色内置默认值;multi_node/pd 节点主从角色由 `get_master_ip.py` 读 rank table 自动判定;pd routeserver 单元可选注入 `PREFILLER_HOSTS_ENV` 等兜底,及 `PREFILL_DP_SIZE`/`DECODE_DP_SIZE` master 集合模式——默认 1=独立引擎全部实例路由,仅 MoE 单引擎跨实例 DP 传实例数) |
| `unit_configs[].image` | **是** | Object | SWR 镜像: `source`=SWR、`swr_path`=SWR_IMAGE_ADDRESS |
| `unit_configs[].files[]` | 是 | Array | code 目录挂载: `address`=CODE_OBS_PATH、`mount_path`=`/home/ma-user/code/`、`type`=FILE、`read_only`=true、**`host_cache`=true(本地加速,OBS 挂载缓存到主机本地;所有芯片 A2/A3/A5 统一开启)** |
| `unit_configs[].{startup,liveness,readiness}_health` | 是 | Object | 探针: `check_method`=EXEC、`cmd`、**`failure_threshold`=300、`initial_delay_seconds`=60、`period_seconds`=60**、`timeout_seconds`=60 |
| `unit_configs[].recovery` | 否 | String | 恢复策略: `Instance`(所有推理单元统一,含 PD 分离 routeserver);`termination_grace` 统一 `{"termination_grace_period_seconds":1}`(骨架默认注入所有单元) |
| `runtime_config.service_invoke` | 是 | Object | `auth_type`=NONE/TOKEN/API_KEY、**`port`=8080(必须与启动脚本一致)**、`protocol`=HTTP |
| `runtime_config.service_limit` | 是 | Object | `request_timeout`=300、`request_size_limit`=20、**`rate_limit` 必填** |
| `runtime_config.service_secret` | 否 | Object | 服务访问密钥配置 |

> **获取正确结构的最可靠方法**: 查询**已部署成功的现有服务**(`show` 返回 `version.instance_groups[].unit_configs[]` 即完整参考),对照其字段构造创建请求。字段名以 API Explorer 为准。

## 三、模型来源与挂载(新版,无需创建 AI 应用)

新版在线服务**不再需要先创建 AI 应用**,直接在 `roles[]` 中配置:

| 模型来源方式 | 说明 | 大模型场景(vLLM 镜像 + OBS 权重) |
|-------------|------|----------------------------------|
| SWR 容器镜像 | 自有镜像 / 共享镜像 / 企业版镜像 | **采用**: `roles[].image` 填 `SWR_IMAGE_ADDRESS` |
| OBS 权重挂载 | OBS 桶指定文件夹只读挂载到容器路径 | **采用**: `roles[].model.obs_path` 填权重目录,`mount_path` 填 `/home/ma-user/model` |
| 资源池已预热模型 | 提前预热权重到资源池 | 备选(需预热流程) |
| ModelArts 预置镜像 | 平台预置镜像 | 不适用于 vllm-ascend 定制镜像 |

**OBS 挂载机制**: OBS 挂载把 OBS 桶指定文件夹内的文件**只读挂载**到容器指定路径。实际部署以镜像为基础拉起容器,以只读文件系统形式挂载 OBS 文件。优点: OBS 文件变动无需重新创建镜像。

**目录结构(model/ 与 code/ 同级)**: 权重目录 `obs://<bucket>/<prefix>/model/<模型目录>` 与部署脚本目录 `obs://<bucket>/<prefix>/code` 同级。code 目录(CODE_OBS_PATH)存放该形态全部启动/探针脚本(single=start_vllm.sh/health_check.sh;multi_node=start_vllm_master/worker.sh+health_check_master/worker.sh;pd=start_vllm_routeserver/prefill/decode.sh+health_check_routeserver/prefill/decode.sh)、角色识别脚本 `get_master_ip.py` 等全部部署产物,由 `scripts/upload_code_to_obs.py` 上传。

## 四、探针配置(命令检查方式)

新版在线服务推荐**执行命令检查**方式,三类探针:

| 探针 | 命令示例 | 语义(K8s) |
|------|---------|-----------|
| 启动探针 | `bash /home/ma-user/code/health_check[_<role>].sh startup` | 启动初期查 vllm 进程存活,防止启动误杀 |
| 就绪探针 | `bash /home/ma-user/code/health_check[_<role>].sh readiness` | 服务就绪判定,失败移出流量端点 |
| 存活探针 | `bash /home/ma-user/code/health_check[_<role>].sh liveness` | 运行期查进程,失败重启容器 |

> **启动延迟(initial delay)设置 60 秒,失败次数(failureThreshold)自动设置为 300**(超时 60s、周期 60s;失败次数 300 × 周期 60s ≈ 18000s/300 分钟容忍窗口)——vLLM V1 引擎首次启动需编译 IR + 捕获 CUDAGraph,耗时可达 5~10 分钟;探针过早探测超时 → 实例被杀 → 重启 → 重新编译 → 死循环(详见常见问题排查"服务反复重启")。启动延迟 + 大失败阈值双保险,彻底规避重启循环。

## 五、3 种部署形式 → 请求体映射矩阵

> **单部署单元结构**: 所有推理单元放在同一 `group_configs[0].unit_configs[]`;`group_configs[0].count`=副本数(默认 1),`unit_configs[].count`=单元内实例数(跨节点数)。

| 部署形式 | group_configs[0].count(副本数) | unit_configs[](推理单元) | 关键 envs / 字段 |
|---------|-------------------------------|--------------------------|------------------|
| **single** 单节点 | 1(默认)或 M | 1 个 role-1,`count`=1 | `TP_SIZE`=卡数、`ASCEND_RT_VISIBLE_DEVICES`、`MODEL_NAME` |
| **multi_node** 多节点 | 1(默认)或 M | **2 个: master + worker**,`count` 分别 1 与 N-1(N=data-parallel-size,用户选;N=2 时 master=1 + worker=1) | ModelArts 注入 `GLOBAL_RANK_TABLE_FILE_PATH` + `POD_IP`;脚本经 `get_master_ip.py 0` 读 rank table group 0 取 master IP,与 `POD_IP` 比较判定 master/worker;`DATA_PARALLEL_SIZE=N` 由脚本按方案固定填入,worker 追加 `--headless`;超节点亲和组=N |
| **pd** PD 分离 | 1(默认)或 M | **3 个: routeserver + prefill + decode**,各 `count`按形态自适应(routeserver=1, prefill=跨节点数(PP 节点数或 DP 节点数), decode=跨节点数(DP 节点数);实例规格 npu=每实例单节点内所有并行度乘积 TP×PCP 或 TP×DCP) | cmd 各自指向 `start_vllm_routeserver.sh`/`start_vllm_prefill.sh`/`start_vllm_decode.sh`(无需注入任何 envs,PORT 已在脚本内按角色内置默认值;routeserver 单元运行 RouteServer 单例(singleton/PD/pipeline),不运行 vllm serve) |

> 详细场景决策依据见 `references/deployment-form-decision.md`。**部署形式已固定在生成的脚本中,无需也不应再传 `DEPLOY_FORM` 环境变量**。

## 六、关键约束与限制

- 单个在线服务最多 **5 个部署**、最多 **10 个版本**、单个部署副本数有上限(以官方约束页为准)
- 最大昇腾卡规模 **384 卡**;单用户最多 20 个在线服务(新版推理)
- 部署在线服务支持专属资源池、公共资源池;逻辑资源池**不支持**多角色分离部署、亲和调度
- 跨节点 TP(multi_node)必须配置**超节点亲和组实例数=N**(实例数: 跨节点子场景 N=跨节点数,单节点多实例子场景 N=实例数),否则部署后报业务错误(参见故障排除 inference2.0-modelarts-0042)
- 忙态流控: 单用户 120 次请求/分钟、单接口 1000 次请求/分钟

## 七、常见排查

| 现象 | 处理 |
|------|------|
| 创建 API 返回 401/403 | IAM Token 失效(24h)或权限不足(缺 modelarts:service:create);重新获取 Token / 确认权限 |
| 创建 API 返回 4xx(参数错误) | `roles[]` 请求体字段名与当前 API 版本不符;在 API Explorer 生成完整请求体,用 `--raw-json` 传入 |
| 创建 400 `ModelArts.6400 advanced_config.port must not be null` | `group_configs[].advanced_config` 必填且须含 `port`/`protocol`(见第二节骨架),仅给 `upgrade_config` 不够 |
| 创建 400 `ModelArts.6709 Invalid obs directory url format` | OBS 目录地址必须以 `/` 结尾(模型与 code 均如此) |
| 更新 400 `ModelArts.8031 already has version X` | `update_infer_service` 改配置须提供新版本号(如 `1.0.1`);同版本只能改 description |
| 更新 400 `ModelArts.6758 Cannot choose the pool` | 该专属池原地更新不可行(即使池 ACTIVE、卡空闲);**改用正确请求体新建服务**,旧服务 STOPPED 后确认删除 |
| 服务一直"部署中" | 查看实例日志,重点看模型加载是否完成、探针是否通过;`show` 轮询状态 |
| 实例反复重启 | 探针 startup 延迟过短;确认启动延迟 60s 与失败次数 300 已配置 |
| 启动报 CANN/驱动错误 | 镜像 tag 与资源池昇腾版本不兼容,换用匹配的镜像版本 |
| OOM | 调小 MAX_MODEL_LEN / GPU_MEM_UTIL,或增加卡数 |
| 跨节点 TP(multi_node)报业务错误 | 超节点亲和组实例数未配置或不等于 N,改为 N(实例数: 跨节点子场景 N=跨节点数,单节点多实例子场景 N=实例数) |
| 多副本实例间端口冲突 | vllm 原生 DP 多副本实例的 `--data-parallel-rpc-port` 需区分(`DATA_PARALLEL_RPC_PORT` 环境变量按副本注入不同值) |
| 实例间通信失败 | DP 通信端口未放通或 master/worker 角色判定失败;核对 `--data-parallel-rpc-port`(13389)放通、`get_master_ip.py` 读 rank table 角色判定正确 |
| pd(分离)请求 502/504 | 前置 LB 或流量权重配置错误;核对双推理单元流量权重与前置 LB 健康检查 |

## 八、ModelArts 平台适配清单(从 vllm-ascend 官方脚本到 ModelArts 适配)

> vllm-ascend 官方模型适配文档给出的启动命令是为裸机/容器直跑设计的(本地路径、8000 端口、直接 CLI 参数),不能直接用于 ModelArts 在线服务部署。下表是模板填充完成后的**自检清单**(参考华为云官方最佳实践 modelarts_10_3121 section7),逐项核对模板是否符合 ModelArts 适配要求;模板已内置大部分适配点,仅需按模型文档填充环境变量与 `MODEL_ARGS` 数组。

| 适配维度 | vllm-ascend 官方 | ModelArts 适配后 | 原因 |
|---------|-----------------|-----------------|------|
| 启动命令 | `vllm serve ...` | `exec python -m vllm.entrypoints.openai.api_server` 包成 bash 脚本 | ModelArts 启动命令引用 OBS 上的 bash 脚本路径 |
| 监听端口 | 8000(默认) | **8080**(与探针一致) | ModelArts 探针端口约定 |
| 模型路径 | 本地绝对路径 | `${MODEL_PATH:-/home/ma-user/model}`(OBS 只读挂载) | 权重与镜像分离,实例重建后权重仍在 |
| 参数传递 | 直接 CLI | bash 数组 `MODEL_ARGS=(...)` + 环境变量覆盖 | JSON 参数引号不丢失;ModelArts 通过环境变量覆盖 |
| TP_SIZE(多节点) | 本机卡数 | **每台推理单元 NPU 卡数**(如 8) | TP 是单节点内并行,多机 DP 由 `--data-parallel-*` 参数承载 |
| 健康检查(多节点) | 所有节点探 /health | **所有节点探 master 的 /health**(调用 `get_master_ip.py` 取 master IP) | worker 不直接对外提供 API,但探 master /health 反映集群就绪状态 |
| 健康检查(PD 分离) | 无 | **三层探针**(prefill/decode: startup/liveness 查 vllm 进程,readiness 调用 `get_master_ip.py` 取 master IP 探 `/health`;routeserver: startup/liveness 查 route-server 进程,readiness 探 RouteServer `/internal/worker/readiness`,判定 prefill≥1 且 decode≥1 就绪) | 入口 readiness 经 RouteServer 判定后端就绪度,后端未就绪前不接流量,规避 PD 分离启动慢导致的重启循环 |
| 新增文件 | 无 | `start_vllm.sh`、`health_check.sh`、`get_master_ip.py`(multi_node) | ModelArts 平台要求 |
| 文件存储挂载 | 无 | OBS `model/` 与 `code/` 同级,挂载到容器内 | 权重与脚本分离 |
| 探针配置 | 无 | 路径 /health、端口 8080、启动延迟 60s、超时 60s、周期 60s、失败次数 300 | 规避 vLLM V1 首启 5~10 分钟导致的重启循环 |
| 环境变量 | 文档给定 | 同文档;健康检查失败次数自动设 300(首启容忍窗口) | 规避 ModelArts 探针误杀重启循环 |
| 启动命令执行 | 任意 shell | **`bash /home/ma-user/code/start_vllm.sh`**(code 目录挂载到容器后;禁用 `sh`) | bash 数组语法 `sh` 不识别 |
| 脚本内文件引用 | 任意 | `$(dirname "$0")` 相对定位,禁硬编码 `/code/` | 挂载路径由用户配置决定 |
| JSON 参数 | 字符串变量 | bash 数组,单引号包裹 | 避免引号丢失 |
| 权重自检 | 无 | `config.json` 存在性检查,缺失时打印挂载目录并退出 | 规避 `OSError: Repo id must be in the form...` 晦涩报错 |
| 多副本(可靠性) | 无 | ModelArts `group_configs[].count` 承载,平台流量分发,模板无需修改 | 副本即独立 TP 域 |
| 超节点亲和组(multi_node) | 无 | **=N**(实例数: 跨节点子场景 N=跨节点数,单节点多实例子场景 N=实例数),确保多实例调度到同一超节点 | 跨超节点通信带宽低,直接报业务错误 |
| PD 分离(pd) | 无 | **单部署单元内 3 个推理单元(routeserver + prefill + decode)**,cmd 各自指向 start_vllm_routeserver/prefill/decode.sh(无需注入任何 envs,PORT 已在脚本内按角色内置默认值;routeserver 单元运行 RouteServer 单例,启动以 RouteServer 镜像运行(镜像内含 route-server/config_generator/模板,运行时按 rank table 生成 route-server.yaml 后 exec 镜像内 route-server) | PD 分离平台承载,单部署单元三 unit |
| PD 分离(pd) | 无 | **单单元 N 节点**(`unit_configs[].count`=N),vLLM 引擎内部 PD 分工,无需 `VLLM_ROLE` | 对齐官方 glm_5_2.sh 单引擎 DP 形态 |

## 九、方式 B 打印规则(由 SKILL.md 步骤 4.4 引用)

**方式 B 不索要 API 环境信息(强制)**: 用户选择方式 B 后,**不得向用户索要 ModelArts 域名、工作空间名、资源池名称、project-id 等 API 部署(方式 A)才需要的参数**——控制台部署时这些都在控制台页面上由用户直接选择。打印指导前只需确认**方式 B 自身需要的输入**: 服务名(按 `references/model-image-warmup-guide.md` §8 自动生成或让用户填)、部署形式/资源规格(步骤 1.1/1.2 已确认)。**唯一例外**: 打印完整指导后,按本小节末尾的强制要求主动询问一次"是否需要 API 代为部署(方式 A)"——那是给出选项,不是索要参数。
**公共池控制台差异(仅 POOL_TYPE=公共池)**: 第 3 步资源池类型选**公共资源池**(无"选择专属资源池"项,部署副本数照常)。
**公共池 PD routeserver 规格(仅 pd 形式)**: 第 5 步 5.1 实例规格处选**公共池预置 CPU 规格(vcpus≥4/内存≥16GB)**,公共池无自定义规格入口;专属池保持自定义规格 card=0 不变,single/multi_node 无 routeserver 单元不涉及。
**本小节是打印输出模板,不是让用户查阅的文档。** 用户选择方式 B 后,skill 按 **`references/modelarts-console-guide.md` 第一节的 9 步结构**完整打印到对话中,并把所有占位符(`{CODE_OBS_PATH}`/`{MODEL_PATH}`/`SWR_IMAGE_ADDRESS`/服务名/场景取值等)替换为 4.1 方案输入的实际值,输出一份该模型专属的分步指导。控制台路径以实际版本为准(公有云新版入口: 左侧菜单 **模型推理 > 在线推理**;部分版本为 **模型部署 > 在线服务**)。
**打印格式(强制)**: 每步用 `**第 N 步 — <标题>**` 开头(1 进入部署页面 / 2 基础信息 / 3 资源配置 / 4 模型配置 / 5 单元配置(含启动命令/健康检查/文件存储挂载) / 6 部署管理配置 / 7 部署超时时间 / 8 亲和调度 / 9 确认部署),下方列出该步要做的具体动作与**已填好的具体值**(不是占位符、不是"按场景选择"式描述);3 种部署形式差异(见 4.4 与 reference 速查表)在打印时直接展开为该形式对应的确定值。整个输出必须自包含——用户无需打开任何其他文件。**关键取值速查与字段归属**(每个值填到其标注的归属步骤,禁止跨步骤放置)见 `references/modelarts-console-guide.md` 第一节分步骤表格,速览: 服务名大小写字母/数字/中划线/下划线/中文,1-128 位,禁小数点等特殊字符(第 2 步);权重挂载 `/home/ma-user/model`(第 4 步);code 挂载 `CODE_OBS_PATH → /home/ma-user/code/`(第 5 步 5.5 文件存储挂载);镜像 `SWR_IMAGE_ADDRESS`(tag 以模型文档为准,勿用 latest)(第 5 步 5.1 推理单元基础);单元副本数 R/实例数 N(第 5 步 5.1);**容器端口 8080 仅属第 6 步部署管理配置,第 5 步无"容器端口"项**(见下方端口层级规则);探针命令 `bash /home/ma-user/code/health_check[_<role>].sh startup|readiness|liveness`(按单元指向,第 5 步 5.4);启动延迟 **60s**/失败次数 **300**/超时 60s/周期 60s(第 5 步 5.4);启动命令 **`bash /home/ma-user/code/start_vllm[_<role>].sh`**(按单元指向,禁 sh)(第 5 步 5.3);PD 单元名小写 `routeserver`/`prefill`/`decode`(第 5 步 5.1);pd 三单元 cmd 各自指向 `start_vllm_<role>.sh`(**无需注入任何 envs**,PORT 已在脚本内按角色内置默认值),与第 6 步"容器端口"(8080)是两个层级;multi_node 亲和调度强亲和指向同一超节点(亲和组实例数=N)(第 8 步)。
**端口层级强制规则(强制,违反=指导作废)**: 端口在控制台指导中出现于**两个不同层级**,必须严格区分归属:
① **第 5 步单元配置-环境变量(角色端口)**: PD 分离时**三单元无需注入任何环境变量**(`PORT` 已在脚本内按角色内置默认值 routeserver=8080/prefill=8080/decode=7100,角色由 cmd 指向 `start_vllm_<role>.sh` 区分)——与第 6 步"容器端口"(8080)是两个层级;非 PD 分离场景 envs 不填(脚本默认 8080,与下方"环境变量唯一来源"规则一致)**;
② **第 6 步部署管理配置-容器端口**: **单一值 8080**,是**服务级对外端口**(与启动脚本 `PORT` 默认值一致,console-guide.md 第 6 步)。**禁止**将 PD 三角色差异端口填入第 6 步"容器端口"(该处只接受单一 8080);**禁止**在第 5 步单元配置中写入"容器端口"配置项(该表格无此字段,console-guide.md 第 5 步)。
**字段归属强制校验(强制,打印前逐项核对)**: 打印 9 步指导前,必须按 `references/modelarts-console-guide.md` 第一节该步骤表格的**实际字段清单**逐项核对待填值——速查表仅提示"有哪些关键值",**字段归属以 console-guide.md 分步骤表格为准**;凡速查表中的值,必须确认其归属步骤与该步骤表格确有对应字段后才填入,表格中不存在的字段(如第 5 步的"容器端口")一律禁止写入,无论速查表是否出现。打印完成后对每个已填值做反向自检(依据=console-guide.md 哪一行),发现越级/错位立即修正后再输出。
**第 5 步单元配置中环境变量唯一来源(强制)**: 只列 4.6 表格该场景行第 4 列"需处理"单元格要求的项——该列写"无需注入"则直接写"无需填写任何环境变量"(**pd 三单元即如此:角色由 cmd 指向 `start_vllm_<role>.sh` 区分,PORT 已在脚本内按角色内置默认值**);**禁止自行展开脚本默认值参数**(`TP_SIZE`/`MODEL_PATH`/`PORT`(含 PD 三角色差异端口)/昇腾环境变量/`MODEL_NAME` 等一律不列,脚本已有默认值或自动推导);**pd routeserver 单元可选注入 `PREFILLER_HOSTS_ENV`/`PREFILLER_PORTS_ENV`/`DECODER_HOSTS_ENV`/`DECODER_PORTS_ENV` 作为兜底**(平台未注入 `GLOBAL_RANK_TABLE_FILE_PATH` 时,routeserver 从 envs 推导 hosts;平台已注入时 rank table 优先)与 `PREFILL_DP_SIZE`/`DECODE_DP_SIZE`(master 集合模式: 默认 1=独立引擎,全部实例均为接受请求的 master,routeserver 路由全部 P;仅 MoE 单引擎跨实例 DP 传实例数,routeserver 仅路由组内首 P)。**部署形式已固定在脚本中,无需也不应再传 `DEPLOY_FORM` 环境变量**。
**文件存储挂载必须完整打印(强制)**: 第 5 步打印时**必须包含"文件存储挂载"子项**——code 目录(`CODE_OBS_PATH` 实际值)挂载到 `/home/ma-user/code/`(权重已在第 4 步模型配置挂载到 `/home/ma-user/model`,本步不重复),不得遗漏。缺失会导致启动/探针脚本无法访问(报 `can't open file`)。
**第 5 步子章节固定打印顺序(强制,所有 3 种部署形态统一适用,违反=指导可读性差)**: 第 5 步单元配置打印时**必须按以下 5 个子章节的固定顺序展开**(用 `### 5.x <子标题>` 或 `**5.x <子标题>**` 标记),**禁止调整顺序、禁止省略子章节**(single 形态"5.2 环境变量"无注入项时也保留该子标题,正文写"无需填写任何环境变量",见"环境变量唯一来源"规则);multi_node/pd 形态每个推理单元都按此 5 子章节展开(单元名前缀如 `5.1.1 推理单元基础(master)` / `5.1.2 推理单元基础(worker)`):
1. **5.1 推理单元基础** — 单元名称(single=`master`;multi_node=`master`+`worker`;pd=`routeserver`+`prefill`+`decode`,小写)、单元副本数 R(`group_count`,1.3b 确认值默认 1)、单元部署实例数 N(`count`,按形态自适应:single=1/multi_node master=1 worker=N-1/pd routeserver=1 prefill=跨节点数(PP 节点数或 DP 节点数) decode=跨节点数(DP 节点数))、实例规格(npu=本单元单实例卡数,single/multi_node=flavor TP_SIZE,**pd prefill/decode=flavor 每实例单节点内所有并行度乘积 TP×PCP 或 TP×DCP(以文档为准)**,**pd routeserver: 专属池 custom_spec card=0 替代 flavor(资源池无 0 卡预置规格),公共池选预置 CPU 规格 flavor(vcpus≥4/16GB)**;`recovery=Instance`+`termination_grace=1s` 三种形态共用,routeserver 不消耗 NPU)、镜像地址(`SWR_IMAGE_ADDRESS`,3 种形态共用);
2. **5.2 环境变量** — 按下方"环境变量唯一来源"规则:single 形态写"无需填写任何环境变量";multi_node 写 ModelArts 自动注入项(`GLOBAL_RANK_TABLE_FILE_PATH`/`POD_IP`,**用户不手动填,仅说明由平台注入**)与 `DP_LB_MODE`(可选,默认加 `--headless`);pd 三单元无需注入任何环境变量(角色由 cmd 指向 `start_vllm_<role>.sh` 区分,PORT 已在脚本内按角色内置默认值 routeserver=8080/prefill=8080/decode=7100);**pd routeserver 单元可选注入 `PREFILLER_HOSTS_ENV`/`PREFILLER_PORTS_ENV`/`DECODER_HOSTS_ENV`/`DECODER_PORTS_ENV` 作为兜底**(平台未注入 `GLOBAL_RANK_TABLE_FILE_PATH` 时,routeserver 从 envs 推导 hosts;平台已注入时 rank table 优先)与 `PREFILL_DP_SIZE`/`DECODE_DP_SIZE`(master 集合模式,默认 1=独立引擎全部实例路由),
3. **5.3 文件存储挂载** — 仅 code 目录表格(`CODE_OBS_PATH` → `/home/ma-user/code/`,勾选 host_cache);**权重已在第 4 步模型配置挂载,本步不重复挂载**;3 种形态共用(多实例/pd 各单元共享同一 code 目录)。**必须在启动命令/健康检查子章节之前打印**——启动命令与探针命令引用 `/home/ma-user/code/`,文件存储挂载先于命令子章节说明挂载关系;
4. **5.4 健康检查** — 三层探针表格(启动/就绪/存活),每层含命令 `bash /home/ma-user/code/health_check[_<role>].sh startup|readiness|liveness`(single 为 health_check.sh,multi_node/pd 按单元指向 `health_check_<role>.sh`)+ 启动延迟 **60s** + 超时 60s + 周期 60s + 失败次数 **300**;3 种形态探针行为差异(single/单实例探本地 /health;multi_node worker 探 master /health;pd decode 独立 API 端口、pd routeserver 查 route-server 进程、readiness 探 HTTP)在表格下方注释说明,不在表格中分裂列;
5. **5.5 启动命令** — `bash /home/ma-user/code/start_vllm[_<role>].sh`(禁 sh,按单元指向各自专用脚本: single=start_vllm.sh,multi_node=start_vllm_master.sh/start_vllm_worker.sh,pd=start_vllm_routeserver.sh/start_vllm_prefill.sh/start_vllm_decode.sh;pd routeserver 脚本优先从 `GLOBAL_RANK_TABLE_FILE_PATH` 推导 prefiller/decoder hosts 与 ports(按 `PREFILL_DP_SIZE`/`DECODE_DP_SIZE` 模式取 master 集合: 默认独立引擎=全部实例,单引擎跨实例 DP=仅组内首实例),平台未注入 rank table 时 fallback 到 `PREFILLER_HOSTS_ENV`/`DECODER_HOSTS_ENV` 等 envs,复制 `routeserver/` 到 /tmp 经 config_generator 生成 route-server.yaml 后 exec 运行 RouteServer,部署时无需也不应让用户填写 hosts/ports 占位符);
**输出自包含(强制)**: 各步打印时把占位符全部替换为该模型的确定值;`references/modelarts-console-guide.md` 与 `references/deployment-form-decision.md` 仅供 skill 填充取值时参考,**不推给用户**。
**控制台指导展示后主动询问 API 部署(强制)**: 输出完整 9 步控制台指导后,**必须立即用 AskUserQuestion 交互式询问**: 是否由 skill 直接通过 API 代为部署(方式 A)?(options: 代为部署(委托 infer2-management skill) / 自己在控制台操作)。若用户同意,按 4.3 方式 A 执行;若用户选择控制台操作,则结束交付。**不得默认用户自己操作控制台,也不得默认替用户部署——必须询问**;**禁止**输出指导后不加询问静默等待。

## 十、3 种部署形式 → 部署配置完整映射(由 SKILL.md 步骤 4.6 引用)

### 4.4 3 种部署形式 → 部署配置映射(API group_configs/unit_configs 与控制台单元共用)

下表同时适用于方式 A(API `group_configs[]`/`unit_configs[]` 字段)与方式 B(控制台单元配置/环境变量);**完整映射表、环境变量分类速查(①脚本自动推导/默认值 `TP_SIZE`/`PORT`/`MAX_MODEL_LEN`/`DTYPE`/`MODEL_NAME` ②容器内固定 `MODEL_PATH` ③PD 角色由 cmd 指向的脚本文件名区分,无需平台注入环境变量)与控制台速查表见 `references/modelarts-console-guide.md` 第一节与第六节**。要点速览:

| 部署形式 | 推理单元(group 0/1/...) | R | 需在部署单元/模型配置中处理的项 | 探针 |
|---------|-------------------------------|--------|------------------------------|------|
| **single** | 1(group 0=master) | 1/R | 无需注入(`TP_SIZE`/`MODEL_NAME` 脚本默认值已按 3.1 查文档填充) | 探本地 /health |
| **multi_node** | **2**(group 0=master count=1, group 1=worker count=N-1) | 1/R | master/worker 单元各运行专用脚本 `start_vllm_master.sh`/`start_vllm_worker.sh`(master 不加 --headless;worker 加 --headless,默认加,`DP_LB_MODE=external\|hybrid` 时不加);ModelArts 注入 `GLOBAL_RANK_TABLE_FILE_PATH`/`POD_IP`,两脚本各自 `get_master_ip.py 0` 推导;**超节点亲和组=N** | master 探本地 /health;worker 探 master /health |
| **pd** | **3**(group 0=routeserver, group 1=prefill, group 2=decode) | 1/R | **同一部署单元内 3 个推理单元,cmd 各自指向专用脚本(routeserver→`start_vllm_routeserver.sh`/prefill→`start_vllm_prefill.sh`/decode→`start_vllm_decode.sh`,无需注入任何 envs)**: ① routeserver(group 0,**专属池 custom_spec card=0 替代 flavor**(资源池无 0 卡预置规格),**公共池用预置 CPU 规格 flavor(vcpus≥4/16GB,经 `--role-extra-json` 注入)**,`recovery=Instance`+`termination_grace=1s` 与其他单元一致,实例数=1,运行 RouteServer 单例不运行 vllm serve、**镜像为 RouteServer 镜像 `ROUTESERVER_SWR_IMAGE_ADDRESS`**(方式 A 经 `--routeserver-image` 注入,方式 B 控制台选 RouteServer 镜像);方式 A 专属池用 `--routeserver-custom-spec '<JSON>'` 自动注入);② prefill(group 1,`count`=跨节点数(PP 节点数或 DP 节点数),实例规格 npu=TP×PCP,脚本内经 `get_master_ip.py 1` 判定单元内部主从);③ decode(group 2,`count`=跨节点数(DP 节点数),实例规格 npu=TP×DCP,脚本内经 `get_master_ip.py 2` 取 D 组 master,端口每实例递增);**启动顺序: 先 P 后 D 最后 RouteServer**;kv_port ≥28000(8卡)/≥36000(16卡),**推荐 ≥40000 高非常用段**(hostNetwork 下 pod 与节点其他进程共享端口空间,3xxxx 段实测发生过带外进程占用 kv_port+rank 致 Mooncake 线程启动失败,模板默认 prefill 40000/decode 40100) | routeserver 探 route-server 进程 + `/internal/worker/readiness`;prefill 探 group master /health;decode 探本地独立端口 /health |

**结论**: 需要用户/部署配置处理的只有 multi_node(2 推理单元)+ pd(3 推理单元);**核心规范(强制)**: 第一推理单元(`unit_configs[0]`/group 0)不能是 worker/decode,必须是 master(single/multi_node)或 routeserver(PD 分离);非 single 形式 master/worker 角色均由 `get_master_ip.py <group_idx>` 按 group_idx 获取(multi_node=0;pd prefill=1;pd decode=2);`TP_SIZE`/健康检查失败次数 300 等已由脚本自动推导/设置,无需用户输入。
**A5 差异**: A5 资源池部署时请求体须补充 A5 特殊字段(`workload_type="LWS"` 等,见 4.5 与 reference §12;`async_scheduling=true` 所有芯片骨架默认注入,非 A5 特有)——方式 A 用 `--chip-model a5` 自动注入;方式 B 控制台自动生成。详细字段映射与 PD 三角色配置见 `references/modelarts-console-guide.md`。

**预热字段**：请求体改写（`image.os_warm_up_name`/`model.source_name`/`custom_spec`）见 4.5 与 `references/model-image-warmup-guide.md` §5/§6；不使用预热时严格维持本表映射不变。

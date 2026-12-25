# 部署产物自检清单(artifact-check)

本文件定义 ModelArts 部署产物(single=`start_vllm.sh`/`health_check.sh`;multi_node=`start_vllm_master/worker.sh`+`health_check_master/worker.sh`;pd=`start_vllm_routeserver/prefill/decode.sh`+`health_check_routeserver/prefill/decode.sh`+`get_master_ip.py`)在**上传 OBS 前的强制自检关卡**(SKILL.md 步骤 3.5)。自检依据: **华为云官方最佳实践《从 vLLM-Ascend 开源社区获取模型部署在 ModelArts 推理平台》(modelarts_10_3121)+ vllm-ascend 模型适配文档(该模型页面)**。

> **执行方式(强制)**: 产物生成后、上传 OBS 前,运行 `scripts/check_artifacts.py` 自动静态校验:
> ```bash
> python scripts/check_artifacts.py --artifact-dir ./<模型名>-<部署方式> \
>     --deploy-form single|multi_node|pd \
>     --doc-params '<模型文档推荐参数 JSON>' \
>     --model-doc-url <模型文档 URL> \
>     --tp-size <卡数> --dp-size <节点数> --chip-model <a2|a3|a5> --max-model-len-cap <max_model_len 实测上限,H35>
> ```
> 退出码 0 = 全部硬性通过可上传;1 = 存在 FAIL(禁止上传);2 = 参数错误。

## 一、可用性检查(硬性,FAIL 不得上传)

| 编号 | 检查项 | 判定标准 | 违反后果 |
|------|--------|---------|---------|
| H01 | 产物文件齐全(按角色布局) | single 必含 `start_vllm.sh`/`health_check.sh`;multi_node 必含 `start_vllm_master.sh`/`start_vllm_worker.sh`/`health_check_master.sh`/`health_check_worker.sh`(DP>1 加 `get_master_ip.py`);pd 必含 `start_vllm_routeserver.sh`/`start_vllm_prefill.sh`/`start_vllm_decode.sh`/`health_check_routeserver.sh`/`health_check_prefill.sh`/`health_check_decode.sh`/`get_master_ip.py`(RouteServer 由镜像提供,产物不含 routeserver/ 二进制);定制统一脚本布局(pd 含 start_vllm.sh 且无角色脚本)必含 `start_vllm.sh`/`health_check.sh` | 部署时脚本缺失,实例启动失败 |
| H02 | LF 行尾 | 全部 `.sh`/`.py` 无 CRLF(`\r\n`);Windows 编辑/复制会带 CRLF,bash 报 `$'\r': command not found` | bash 无法执行,startup 探针失败转 FAILED |
| H03 | bash 语法 | `bash -n` 对产物全部 `.sh` 脚本逐个通过 | 语法错误直接启动失败 |
| H04 | bash 数组 | 各 vllm 承载启动脚本含 `MODEL_ARGS=(...)` bash 数组定义(routeserver.sh 豁免) | 脚本被 `sh` 执行时报 `Syntax error: "(" unexpected` |
| H05 | 权重挂载自检 | 各 vllm 承载启动脚本检查 `${MODEL_PATH}/config.json` 存在,缺失时打印挂载目录并退出(routeserver.sh 豁免) | 权重未挂载时 vllm 报晦涩错误 `OSError: Repo id must be in the form...` |
| H06 | 端口一致性 | master/single/定制统一脚本默认 `PORT=8080`;prefill.sh 含 `PORT=$((VLLM_START_PORT + DP_START_RANK))`、decode.sh 含 `PORT=$((DECODE_START_PORT + DP_START_RANK))` 推导式;health master/worker/prefill/routeserver 默认 8080(decode 按 rank 推导归 H22) | 探针探测端口错位,健康检查失效 |
| H07 | 探针命令 | 每个 health 脚本含 `startup`/`liveness`/`readiness` 三类探针分支 | 探针命令缺失,部署无法就绪 |
| H08 | 多实例/PD 适配 | DP>1 时各 vllm 承载脚本引用 `get_master_ip.py` 且文件存在;DP=1 时各脚本调用均被条件包裹跳过(逐脚本;routeserver.sh 豁免) | 跨节点无法判定 master/worker,分布式启动失败 |
| H09 | PD 角色布局 | pd 标准布局: `start_vllm_routeserver.sh` 以镜像启动 RouteServer(config_generator/route-server 来自镜像,exec 镜像内 route-server),**prefill.sh/decode.sh 全文无 `VLLM_ROLE`**(角色由 cmd 指向的脚本文件名区分);定制统一脚本布局: `start_vllm.sh` 保留 VLLM_ROLE 分支 | 角色实例无法区分角色,启动失败 |
| H10 | 相对路径定位 | 全部启动/探针脚本内文件引用用 `$(dirname "$0")` 相对定位,禁硬编码 `/code/` | 挂载路径非 `/code/` 时探针报 `can't open file '/code/xxx.py'` |
| H11 | 模型文档必备参数 | `--doc-params` 传入的模型文档推荐参数均包含在**各 vllm 承载脚本**中(routeserver.sh 豁免) | 缺模型必要参数,模型无法加载/精度异常 |
| H12 | TP_SIZE 固定值与文档一致 | **各 vllm 承载脚本**的 `TP_SIZE`/`TENSOR_PARALLEL_SIZE` 默认值为**固定数字**(非动态推导),且与 `--tp-size` 一致;提供 `--num-attention-heads` 时 TP 必须能被头数整除(逐脚本) | TP 动态推导/装不下显存 → `No available memory for the cache blocks` 启动崩溃 |
| H13 | 角色专属参数归属校验(角色拆分后分治) | multi_node: master 脚本**必含** `--api-server-count`(exec 段内置 `API_SERVER_COUNT` 变量,vLLM ≥0.34 缺省取 `data_parallel_size` 起 DP 个前端偏离文档),worker 脚本**全文不得含** `--api-server-count`(与 `--headless` 冲突);其余各 vllm 承载脚本(worker/pd prefill+decode 内部主从共享 MODEL_ARGS)的 `MODEL_ARGS=(...)` **不得包含**角色专属参数(`--api-server-count`/`--nnodes`/`--node-rank`/`--master-addr`/`--master-port`)(逐脚本;routeserver.sh 豁免) | worker 节点参数校验崩溃 / master 起多前端偏离文档,部署失败 |
| H14 | `--headless` 与 DP LB 模式匹配 | multi_node 校验 `start_vllm_worker.sh`、pd 校验 `start_vllm_prefill.sh`(内部 worker fork): `--headless` 按 `DP_LB_MODE` 条件判断(默认加,external/hybrid 不加);**全部启动脚本禁占位 http.server** | worker 分支报 RuntimeError 或卡在 distributed_init |
| H15 | 量化参数 × 权重文件交叉校验 | **各 vllm 承载脚本**(逐文件)含量化交叉校验段(quant_model_description.json),且位于 `MODEL_ARGS=(` 定义**之后** | 量化版权重误报/非量化权重防护失效 |
| H16 | PD 模板 kv-transfer-config 变量化 | **pd 标准布局**: `start_vllm_prefill.sh` 与 `start_vllm_decode.sh` **各含完整 KV_TRANSFER_CONFIG**(prefill+decode 两半区,四项变量引用 `${TP_SIZE}`/`${PREFILL_DP_SIZE}`/`${DECODE_DP_SIZE}` 齐全,禁裸数字);定制统一脚本布局沿用 `start_vllm.sh` 原逻辑 | pydantic 校验 conflicting tensor/data parallel size 秒级崩溃 |
| H17 | enable_flashcomm1 × TP_SIZE 通用交叉校验 | **全部启动脚本覆盖**(含 routeserver.sh): `--tp-size` 入参为 1 时启用 `enable_flashcomm1: true` 即 **FAIL**;TP>1 时按模型文档携带,不限制 | TP=1 pydantic 崩溃 |
| H18 | 第一推理单元不能是 worker/decode | multi_node: 产物含 `start_vllm_master.sh`;pd 标准布局: 产物含 `start_vllm_routeserver.sh`(第一单元 cmd 按单元名指向专用脚本);定制统一脚本布局沿用 start_vllm.sh routeserver 分支检查;请求体侧由 infer2-management skill 校验承载 | 请求发到不具备接受请求功能的单元,服务 404 |
| H19 | PD 分离 kv_port 范围校验 | **逐文件**: `start_vllm_prefill.sh` `KV_PORT:-40000`、`start_vllm_decode.sh` `KV_PORT:-40100`(定制统一脚本沿用 start_vllm.sh);须避开 Mooncake AscendDirectTransport 随机端口范围(8 卡 ≥28000,16 卡 ≥36000 硬性下限);**<40000 WARN 推荐高段**(hostNetwork 下 pod 与节点其他进程共享端口空间,实测 3xxxx 段 kv_port+13=36013 被带外进程占用致单实例崩溃,同配置对照实例成功) | kv_port 冲突间歇性 `zmq.error.ZMQError: Address already in use` |
| H20 | decode 探针探本地 /health | pd 标准布局: `health_check_decode.sh` 始终探本地(127.0.0.1),**无 group 首 server(master)解析**;定制统一脚本布局沿用 health_check.sh `VLLM_ROLE != decode` 条件包裹原逻辑 | decode 探 group master 跨节点不通,readiness 永久失败 |

| H21 | health 脚本 worker 进程匹配 | **全部非 routeserver 探针脚本**的 `check_process()` 除 `vllm serve`/`vllm.entrypoints.openai.api_server` 外须匹配 `vllm.v1.worker`/`base_worker.py`(routeserver 探针查 route-server 进程豁免) | PP/DP worker 探针误判进程不存在,实例反复重启 |
| H22 | decode PORT 按 DP rank 推导 + DP>1 守护对称 | pd: `health_check_decode.sh`(定制统一为 health_check.sh)含 `PORT=$((DECODE_START_PORT + _dp_rank))`,禁硬编码 7100;**rank 偏移分支须含 `DECODE_DP_SIZE>1` 条件守护**(与 start_vllm_decode.sh 的 DATA_PARALLEL_SIZE>1 守护对齐——实测 2P2D 独立引擎 DP=1 时,无守护偏移使 rank table group 2 index 1 实例探 7101 而实际监听 7100,readiness 永久失败) | D1-D3 全探 D0 端口,readiness 失败;独立引擎非首位实例探不存在端口,实例永不就绪 |
| H23 | PP master_port 独立于 API port | **PD 形式含 PP 多节点**时: 各启动脚本的 `--master-port`(PP 分布式通信端口)**禁止与 `--port` 同变量** | uvicorn bind 失败,readiness 探针连接拒绝 |
| H24 | worker 探针探 master | multi_node: `health_check_worker.sh` 含 rank table group 0 首 server 解析(worker --headless 不监听 API,须探 master /health)+ `PORT=8080`,全文无 `VLLM_ROLE` 条件 | worker 探本地 /health 永不通,实例重启循环 |
| H25 | DP_START_RANK 动态推导(multi_node + PD 单引擎多 DP) | multi_node: `start_vllm_master.sh` 与 `start_vllm_worker.sh` **两脚本各含** `get_master_ip.py --dp-rank` 与 `--dp-size` 调用(ModelArts multi_node 不注入这两项 envs);pd 且 DP>1: prefill/decode 各含 rank table **group 1/2 内按 POD_IP 索引**推导(平台不按实例注入 DP_START_RANK envs,禁全局索引) | HELLO message from remote engine 0 冲突/PD worker 重复 EngineCore_DP0 握手超时 |
| H26 | PD 分离 MODEL_ARGS 填充约束(两级判定) | pd: `start_vllm_prefill.sh` 与 `start_vllm_decode.sh`(+定制统一脚本)默认不得含 `--speculative-config`(MTP)与 `enable_flashcomm1: true`;**文档背书降级**: `--doc-params` 含 `--speculative-config`/`--additional-config` 键(目标模型文档 PD 示例携带,GLM-5.2/5.3 A3 PD 实测背书)时对应项降级 WARN 由用户裁决携带;检测剥离注释行(旧正则曾漏检 MODEL_ARGS 数组行首格式) | CUDAGraph 捕获阶段 `RuntimeError: src size vs slice size` 崩溃(文档以 config 内 enforce_eager:true 缓解) |
| H27 | TP≥8 + 混合注意力架构 enforce-eager | `--tp-size` ≥8 且模型为混合注意力架构(Qwen3_5)时: 各 vllm 承载脚本须含 `--enforce-eager` 且不含 `--compilation-config` | CUDAGraph 捕获 shape 不匹配崩溃 `src size = [B, 5120], slice size = [B/TP, 5120]` |
| H28 | MoE 模型 HCCL_BUFFSIZE 通信窗口预算 | 传 `--moe-config` 后按 plog NEEDED 公式+max_num_seqs 上界估算×1.25 安全系数,**逐 vllm 承载脚本**读取 HCCL_BUFFSIZE/MAX_NUM_SEQS 独立预算(actual=2×HCCL_BUFFSIZE 不足即 FAIL);跨脚本取值不一致仅 WARN(PD 形态 prefill/decode 按模型文档各自取值是常态,实测 GLM 文档 prefill 512/decode 1024);`plog_verified: true` 跳过 | warmup 阶段 MoE dispatch tiling errno 561002 确定性崩溃 |
| H29 | PD RouteServer 镜像启动正确性 | **pd 标准布局校验 `start_vllm_routeserver.sh`**(定制统一为 start_vllm.sh): 以镜像启动(exec 镜像内 route-server,二进制/模板/pipelines/metrics 来自镜像,无旧二进制制品);config_generator 调用含 `--mode singleton`/`--infer-mode PD`/`--infer-module-version pipeline`/`--port "${ROUTESERVER_PORT}"`,`--prefills/--decodes` 变量化;`ENV_ROUTE_SERVER_CONFIG_PATH` 导出;`health_check_routeserver.sh` readiness 探 `/internal/worker/readiness`;产物无 load_balance_proxy 残留 | routeserver 启动失败/路由错误/探针失效 |
| H30 | DP 五参数条件包裹(vLLM 0.32.0 DP=1 崩溃防护) | 逐 vllm 承载脚本扫描 `--data-parallel-size`/`--data-parallel-size-local`/`--data-parallel-start-rank`/`--data-parallel-address`/`--data-parallel-rpc-port` 五参数:出现在 `DP_ARGS` 数组块外(裸 exec 续行),或所在 DP_ARGS 块前无 `DATA_PARALLEL_SIZE -gt 1` 条件守护,均 FAIL;五参数完全不出现(single 形态)PASS | vLLM 0.32.0 DP=1 时 pydantic 崩溃 `data_parallel_external_lb can only be set when data_parallel_size > 1`(start_rank is not None 推断 hybrid LB → size_local=1 自动切 external LB → external 要求 dp>1;≤0.23.0 truthy 判断使 start-rank 0 恰好不触发,0.32.0 起传即崩) |
| H31 | CHIP_MODEL 默认值非空且与 --chip-model 一致 | 逐 vllm 承载脚本匹配 `CHIP_MODEL="${CHIP_MODEL:-X}"`:X 为空 → **FAIL**(模板 case 语句空串曾归入 A5 分支,A2/A3 误触 hixlep 生成);`--chip-model=a2`/`a3` 时 X 须精确匹配;`--chip-model=a5` 时 X 须属于 950DT/950PR/950;未提供 `--chip-model` 时 PASS(跳过) | A2/A3 部署 CHIP_MODEL 为空时误入 A5 hixlep 路径,报错 `a5_hixlep/` 离线包缺失 |
| H32 | 混合 Mamba 模型 max-num-batched-tokens >= block_size(分级) | 提供 `--block-size` 时逐 vllm 承载脚本精确比较,任一 < block_size → **FAIL**;未提供时混合 Mamba 模型按已知版本最大对齐值(v0.23=1536/v0.30=896,取 1536)做保守下限校验,任一显式值 < 1536 → **FAIL**(decode 512 即被拦截),通过时 WARN 提示取得精确值(取值优先级: 镜像版本速查/镜像内 vllm-ascend 源码/首启日志,首次部署也可得) | 混合 Mamba+Attention 架构(如 Qwen3.8-27B)decode `--max-num-batched-tokens 512` < block_size 1536,启动断言 `In Mamba cache align mode, block_size must be <= max_num_batched_tokens` 崩溃 |
| H33 | 稠密(非 MoE)模型 PD 独立引擎 | pd 形式且未提供 `--moe-config` 时,prefill/decode 脚本 `PREFILL_DP_SIZE`/`DECODE_DP_SIZE` 默认值必须为 1——vLLM 非 MoE DP 引擎被强制独立(core.py `data_parallel_size=1`),单引擎跨实例 DP 仅 MoE 可用(须 `--moe-config` 声明);稠密多 P/多 D 经单元 count 承载(每实例完整 API server,routeserver 路由全部实例) | 稠密模型(实测 Qwen3.8-27B BF16 3P1D 单引擎 DP=3)握手后 `ValueError: KV transfer 'prefill' config has a conflicting data parallel size. Expected 1, but got 3` 崩溃 |
| H34 | API 节点省略 `--data-parallel-start-rank` | multi_node 校验 `start_vllm_master.sh`,pd 校验 `start_vllm_prefill.sh`/`start_vllm_decode.sh`(组内 rank 0 头实例即 API 节点;worker 豁免): 传 `--data-parallel-start-rank` 时必须由 `DP_START_RANK>0` 条件包裹经 `DP_ARGS+=(...)` 追加,禁止在 `DP_ARGS=(...)` 数组字面量内无条件传入 | vLLM ≥0.30.0 对"start_rank 已设且非 headless"的节点推断 external/hybrid LB,dp_local=1 时自动切 external LB,远端 `--headless` 引擎被拒 `RuntimeError: Remote engine N must not use --headless in external or hybrid dp lb mode` |
| H35 | max_model_len 实测上限对照 | 提供 `--max-model-len-cap`(同模型同拓扑引擎实测上限,来源: 引擎报错 `estimated maximum model length is Z` 反推/排查表已知锚点,如 GLM-5.2-w8a8c8 TP16=30080)时,逐 vllm 承载脚本校验 `MAX_MODEL_LEN` 默认值 ≤ 上限,超出 **FAIL**(建议留余量,如 cap−1024);未提供时 PASS 并提示已有实测上限时建议提供。"剩余 KV ≥ 1GB"(H12/1.2 公式)与 max_model_len 无关——vLLM 启动硬校验要求单卡 KV cache 装下至少 1 条 max_model_len 请求,文档示例值本身也可能超实测上限(实测 GLM-5.2-w8a8c8 TP16: 剩余 KV 1.56GiB ≥ 1GB 过公式,32768 单请求需 1.69GiB≈53.4KB/token/卡,差 0.13GiB 即崩,1P1D/2P2D 均复现) | 启动即崩 `To serve at least one request with the model's max seq len (N), X GiB is needed, larger than the available KV cache memory (Y GiB)`,实例反复重启直至部署失败 |

> **预热模式专项校验(强制,`MODEL_WARMUP_MODE ∈ {create, prewarmed}` 时)**: prefill/decode 的 `custom_spec` **必须**由 `scripts/compute_custom_spec.py` 计算并校验,禁止手算后直接写请求体:
> ```bash
> python scripts/compute_custom_spec.py --node-json <ShowPoolNode 响应.json> \
>     --tp <TP_SIZE> --chip-model <a2|a3|a5|310p> --deploy-form <single|multi_node|pd> \
>     --roles <单元名,逗号分隔;pd 默认 prefill,decode> \
>     --warmup-memory-gib <预热任务 resourceRequirement.memory,如 57>
> ```
> 判定: **退出码 0**(含"卡余量不足 → 排队 `pending_queue`")可下发;退出码 1(余量不足以切分 / 聚合超总量 / ascend 规则不符)禁止下发;退出码 2 为参数/解析错误。计算口径: CPU/内存取节点**总量** `status.resources`,预留 **25 核 / 150 GiB**,内存再扣除**预热任务已占用内存**(`ListWorkloads` 中 `warmUpTask` 的 `resourceRequirement.memory`);卡余量 `status.availableResources.card` 仅用于排队提示。样例(8 卡 / `191450m` / `1506275Mi`、预热占 57 GiB、TP=2、A2)→ `{arch:arm64, ascend:2, card:2.0, cpu:41, memory:323576.0}`。

> **说明**: H01~H10 由脚本静态检查;H11 依赖 agent 从模型文档提取的参数清单(经 `--doc-params` 传入),未提供时脚本提示"建议提供"而非 FAIL——但 skill 流程要求**必须从模型文档提取参数清单并传入**(见 SKILL.md 步骤 3.1)。**H12 为硬性检查**: ① TP_SIZE 默认值从 `ASCEND_RT_VISIBLE_DEVICES` 动态推导时直接 FAIL(根因: ModelArts 注入单卡 → TP=1 → OOM 崩溃),必须改为模型文档推荐的固定数字;② 提供 `--num-attention-heads` 时,TP 必须能被模型注意力头数整除(硬性,FAIL)——头数从模型 config.json 的 `num_attention_heads` 字段获取(如 Qwen3.8-27B=24),TP 取值必须为头数的约数且 ≤ 单节点卡数(实测头数 24 + TP=16 → vLLM 启动校验崩溃)。**H13 为硬性检查**: 针对非 single 形式(multi_node/pd);`--headless` 本身由模板 `WORKER_OPTS` 自动处理,不在检查范围,不得误报。

## 二、性能最优检查(软性,WARN 提示不阻断上传)

| 编号 | 检查项 | 提示内容 | 处理建议 |
|------|--------|---------|---------|
| S01 | 模型文档性能参数齐全度 | 文档推荐参数未在脚本中发现(可能经 `EXTRA_ARGS` 注入,或确实缺失) | 对照模型文档核对;确认是否通过环境变量/`MODEL_ARGS` 注入 |
| S02 | 昇腾环境变量 | `PYTORCH_NPU_ALLOC_CONF`/`HCCL_BUFFSIZE`/`OMP_PROC_BIND` 等未发现(以模型文档为准,文档未要求可不加) | 按模型文档补充;`PYTORCH_NPU_ALLOC_CONF=expandable_segments:True` 减少显存碎片 |
| S03 | DP 匹配 | 脚本默认 `DATA_PARALLEL_SIZE` 与资源规格不符(TP 已由 H12 硬性检查) | 部署时用环境变量覆盖或按资源规格修正模板默认值 |
| S04 | 部署配置建议 | 非 single 形式需超节点亲和组=N;标准 pd 形态 3 单元无需注入任何 envs(角色由 cmd 指向 start_vllm_<role>.sh 区分,PORT 已在脚本内按角色内置默认值);定制统一脚本场景经 --role-extra-json 逐单元覆盖 cmd 与 envs | 按 SKILL.md 4.4 部署配置核对 |

> **性能最优判断依据**(对照模型文档,软性项):
> - vLLM V1 引擎参数: `--max-model-len`(上下文长度,按模型支持上限与显存)、`--gpu-memory-utilization`(显存利用率,默认 0.9)、`--max-num-batched-tokens`(每步 token 上限,chunk prefill 生效)、`--max-num-seqs`(并发上限,按吞吐/显存)
> - 图模式优化: `--compilation-config '{"cudagraph_mode":"FULL_DECODE_ONLY"}'`(全解码 ACL 图,降算子调度开销,推荐)
> - CPU 绑定: `--additional-config '{"enable_cpu_binding":true}'`(工作线程绑核,稳定解码延迟,950PR 实测单流 decode 32→63 tok/s)
> - MTP 投机解码: `--speculative-config '{"method":"qwen3_5_mtp","num_speculative_tokens":3,...}'`(解码密集场景,按模型文档确认支持)
> - MoE 专家并行: `--enable-expert-parallel`(MoE 模型按文档)
> - 前缀缓存: `--enable-prefix-caching`
> - 以上参数是否启用、取何值**一律以 vllm-ascend 该模型页面为准**,禁止凭经验猜测;页面未给出的不要擅自补。

## 三、自检结果处置(强制)

1. **FAIL = 0 且通过全部硬性检查** → 可上传 OBS(进入 SKILL.md 步骤 3.5 上传)。
2. **任一 FAIL** → **禁止上传**。按检查项修复产物(转 LF、改 bash 数组、补权重自检、补探针、补模型文档参数等)后**重新运行自检**,直至全部硬性通过。
3. **WARN(软性)** → 不阻断上传,但 agent 必须向用户**披露提示项**(性能优化建议),由用户决定是否调整;若调整则重新生成产物并重跑自检。

## 四、自检与部署验收的关系

- 本自检是**部署前**的产物级检查(静态,本地执行);
- 部署后仍有**运行时验收**(SKILL.md 步骤 5/7: `RUNNING` 状态 + OpenAI 兼容调用验证,见 `references/acceptance-criteria.md`;步骤 6 运行日志监控与自愈见 `references/post-deploy-monitor.md`);
- 自检通过 ≠ 部署成功;但自检是部署成功的前置保障,硬性项不通过时部署必然失败或反复重启。

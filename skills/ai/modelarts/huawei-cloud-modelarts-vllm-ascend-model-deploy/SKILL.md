---
name: huawei-cloud-modelarts-vllm-ascend-model-deploy
description: "指导在华为云 ModelArts 推理平台通过 vLLM-Ascend 推理框架部署开源大语言模型(GLM/Qwen/DeepSeek/Llama 等)为昇腾 NPU 在线推理服务的完整流程。覆盖:确认模型后按 vllm-ascend 社区文档与用户确认部署形式(单机部署/多机部署/PD分离部署 3 种形式,统一单部署单元承载),从 HuggingFace/ModelScope 下载模型权重并上传 OBS、从 Quay.io 拉取 vllm-ascend 镜像并推送 SWR、按确认的部署形式选用专用脚本模板(single 一套;multi_node master/worker 两套;pd routeserver/prefill/decode 三套,每个推理单元使用自己的专用启动/探针脚本)生成启动/探针/角色识别脚本并上传 OBS、按 ModelArts 平台适配要点(端口 8080、OBS 挂载、bash 数组、探针命令检查、超节点亲和组)通过新版在线服务部署(二选一: 方式A 通过推理 2.0 管理 skill(`huawei-cloud-modelarts-infer2-management`)嵌套调用 CreateInferService API 自动部署 / 方式B 在 ModelArts 控制台按一步步点击指导手动部署;不再创建 AI 应用——该模块已废弃)、部署后运行日志监控与自愈(多实例日志、异常定位、脚本类修复重建)、通过 OpenAI 兼容 API 调用验证。Triggers include: \"ModelArts 部署大模型/开源模型\", \"vllm-ascend\", \"昇腾 NPU 推理\", \"HuggingFace/ModelScope 模型上云\", \"OBS/SWR 镜像迁移\", \"大模型在线服务\", \"多机部署\", \"多副本部署\", \"PD 分离部署\", \"超节点亲和组\", \"新版在线服务\", \"CreateInferService\", \"控制台手动部署在线服务\", \"部署后日志监控/异常定位\". 当用户提到以上任一场景时都应使用本技能,即使没有明确说出'部署'二字。"
tags: [huawei-cloud, modelarts, vllm-ascend, npu-inference, llm-deploy]
triggers: [ModelArts 部署大模型, 开源模型, vllm-ascend, 昇腾 NPU 推理, HuggingFace, ModelScope 模型上云, OBS/SWR 镜像迁移, 大模型在线服务, 多机部署, 多副本部署, PD 分离部署, 超节点亲和组, 新版在线服务, 控制台手动部署在线服务, 部署后日志监控]
version: 1.3.0
---
# ModelArts vLLM-Ascend 开源大模型部署

## 概述

把 HuggingFace / ModelScope 的开源大模型用 vLLM-Ascend 部署到 ModelArts 昇腾 NPU,提供 OpenAI 兼容 API。流程共 7 步: 模型与资源规格 → 镜像 → 启动/探针脚本 → 部署(方式 A API 自动 / 方式 B 控制台手动)→ 就绪验证 → 部署后监控与自愈 → 调用验证。SKILL.md 只承载决策点、关键约束与 reference 指针,判定细则在 `references/`。

> **重要声明**: 本部署方案基于 vLLM-Ascend 开源社区提供的模型与镜像,仅适用于功能验证、原型测试等场景。生产环境的高可用、安全合规、可观测性及运维管控要求,请勿直接将本方案用于业务生产。模型能力与性能取决于开源社区。

## 全局强制约束

> **全局约束(强制,适用于全文)**: 本 skill 中所有显式写出的取值、格式、顺序、流程、字段、命令与判定规则均为强制要求,必须逐字执行;只有明确标注"可选"的项才允许跳过或改写。**未标注"强制/禁止"不等于可选,沉默不等于许可**。
> 1. **安全编码**: 传给工具的参数在拼接进命令前必须校验(URL 主机白名单 + 用户输入格式校验),禁止未校验拼接;临时文件一律写 `/tmp`(禁止污染 skill 目录);OBS AK/SK、SWR 密钥、IAM token **一律不回显**(占位符 `***`),凭据只经环境变量 / 600 权限文件 / stdin 注入。
> 2. **产物生成前置校验**: 生成任何部署产物前必须重新 Read/grep 本 SKILL.md 对应章节 + `templates/` 实际文件;确定性取值(端口 8080、失败次数 300、启动延迟 60s 等)**必须来自 skill 或模型文档**,禁止凭记忆填写。
> 3. **以官方文档为准**: 镜像 tag、启动参数、部署形式一律以 vllm-ascend 模型适配文档为准;文档不可达时按降级机制**披露**后再继续(禁止用论坛/博客/搜索摘要替代)。
> 4. **计划期决策**: 模型、资源规格、部署形式、部署方式必须在对应步骤与用户确认后固定为方案输入,后续步骤直接引用,不重复询问。
> 5. **用户确认**: 所有决策点一律用 AskUserQuestion 交互式组件,禁止纯文本"请提供 X"后静默等待。
> 完整细则(安全编码 5 条 + 关键原则 + 产物校验 + 文档降级 + 8 条约束限制 + 确认规范)见 `references/global-constraints.md`。

## 核心流程总览

**步骤 1 模型与资源规格** — 确认模型(硬 gate)→ 确认芯片型号 + TP → 确认部署形式/节点/副本 → 确认权重 OBS 就绪
**步骤 2 部署镜像** — 按模型文档定版本/tag → 确认 SWR 就绪(已就绪/自传/代传)→ 记录 `SWR_IMAGE_ADDRESS`;PD 另备 RouteServer 镜像
**步骤 3 脚本与探针** — 按形式选模板 → 生成启动/探针脚本 → 平台适配 → 产物自检(`check_artifacts.py` 全 PASS)→ 上传 OBS
**步骤 4 部署** — 二选一: 方式 A API 自动(委托 infer2 skill 调 CreateInferService)/ 方式 B 控制台 9 步打印;可选模型/镜像预热(仅方式 A + 专属池)
**步骤 5 就绪验证** — `show` 查状态与调用端点 → 确认 `RUNNING`
**步骤 6 监控与自愈** — 方式 A 可选: 全部 pod `service-log --follow` 实时监控(M00 建立表 / 3s 重试 / 5s 枚举)→ 根因归类 → 脚本类修复重建 → 收敛
**步骤 7 调用验证** — OpenAI 兼容 API 调用 `/v1/chat/completions`

## 何时使用本技能

- 把 HuggingFace / ModelScope 上的开源 LLM 部署到华为云 ModelArts(昇腾 NPU 推理);制作推理镜像并推送 SWR;配置 OBS 权重挂载与启动脚本;用 OpenAI 兼容接口验证已部署服务;判断部署形式(单节点/多节点/PD 分离);部署后盯多实例日志并定位异常、修复重建。

## 约束限制(先向用户确认)

1. **模型支持列表**: 目标模型必须在 vllm-ascend 官方支持列表中,否则需用户自行验证适配,不承诺跑通。
2. **模糊模型名必须列全候选(强制)**: 系列名/模糊描述必须先检索全部相关模型页面并列候选,由用户确认,禁止 skill 自行决策(见 1.1)。
3. **部署形式须与用户确认(强制)**: 单节点 / 多节点 / PD 分离三选一,确认后固定为方案输入,脚本按形式生成专用版本,不做运行时分支(见 1.3)。
4. **网络互通**: 多节点与 PD 分离必须确保节点间 HCCL / KV 传输网络互通,资源池需支持多机(见 `references/global-constraints.md` §七)。
5. **区域/资源池**: 确认区域有昇腾 NPU 资源池(专属池或公共池),专属池需确认多节点规格能力。
6. **芯片型号与资源规格(关键)**: 必须确认芯片型号与卡数;**950 系列必须细分 950DT / 950PR**(单卡显存与文档示例参数不同)。
7. **版本配套**: 镜像内 CANN / torch_npu / vllm-ascend 版本须按官方配套表整行匹配,与资源池驱动兼容。
8. **生产免责**: 本方案仅适用于功能验证 / 原型测试。

## 前置条件核对清单

开始前逐项与用户确认,缺失则提示补齐:

| 项 | 说明 | 确认方式 |
|----|------|----------|
| 华为云账号 | 已开通 ModelArts / OBS / SWR 并实名认证;提供 OBS AK/SK 与 Endpoint | 用户确认 |
| OBS 桶 | 存放模型权重与部署脚本,建议同区域 | 用户提供桶名与区域 |
| SWR 镜像仓库 | 存放 vllm-ascend 推理镜像 | 用户提供组织名 |
| 昇腾 NPU 资源池 | 专属池(资源池 ID、自定义规格、多机能力)或公共池(免 ID、仅预置规格、可能排队);均需芯片型号与卡数 | 用户提供池类型/ID/芯片型号(**950 须细分**)/卡数 |
| ModelArts 域名 | `modelarts.<region>.myhuaweicloud.com`,与资源池同区域(方式 A 才需要) | 用户确认 |
| 工作空间名 | 服务所属工作空间(方式 A 由 infer2 skill 处理,方式 B 控制台选择) | 用户确认 |
| 部署形式 + 节点数 | 3 形式之一 + 可用节点数 ≥ 最小节点数(见 1.3c) | 模型文档核对 + 用户确认 |
| 模型权重来源 | HuggingFace / ModelScope 模型 ID,权重格式(BF16 / W8A8 等)以适配文档为准 | 用户提供 + 文档核对 |
| 网络 | 本地可访问 Quay.io / HuggingFace / ModelScope(必要时代理);curl 前按白名单校验并加 `-k` | 实际执行验证 |
| 工具 | OBS Python SDK(`esdk-obs-python`,上传必需)、obsutil(可选)、SWR 登录凭据、docker | 本机环境 |
| Skill 依赖 | 步骤 4 方式 A 与步骤 6 依赖 `huawei-cloud-modelarts-infer2-management`;缺失时按 4.2 代装(**禁止跳过**) | `skill_search` / `Skill` 检查 |
| 预热确认 | 仅方式 A + 专属池: 4.3 强制 gate,记录两模式 | AskUserQuestion 记录 |

## 交互式确认规范(强制)

> **核心原则**: 所有需要用户确认、选择、提供信息的决策点一律用 **AskUserQuestion**(枚举/文本/流程走向);禁止纯文本提问后静默等待;相互独立的确认项合并到同一次提问(≤4 question);敏感凭据的 question 必须写明"请通过环境变量/本地文件提供,不要粘贴明文到 notes"。
> **确认点速查**(逐项必问): 1.1 模型 / 1.2 芯片 + TP / 1.3a 部署形式 / 1.3b 副本 R 与实例 N / 1.3c 节点汇总 / 1.4 权重路径 / 2.2 镜像就绪 / 2.4 组织名 + login / 3.5 code 目录 + OBS 凭据 / 4.2 部署方式 + 池类型 / 4.3 预热 / 4.4 末是否 API 代部署 / 6 监控开关 / 7 调用 URL + token。
> 用法细则与"敏感凭据禁止明文进 notes"完整要求见 `references/global-constraints.md` §八。

## 步骤 1: 模型与资源规格准备

### 1.1 确认要部署的模型(硬性 gate,违反=流程作废)

> **强制**: 无论提示词里的模型名多精确,进入 1.2 前**必须至少完成一次 AskUserQuestion 模型确认**;模糊名/系列名必须检索索引页全部候选并列表(候选模型 | 权重版本 | 硬件要求 | 镜像 tag | 部署形式)供用户选择;正文标注 Experimental 且覆盖目标芯片时必须二次确认风险。**确认前禁止**查硬件、问节点数、查镜像、写脚本。
> 索引页(`md-nav` 侧栏,非正文)与单模型页(剥离导航)解析差异、实验性标注归属判定、页名与正文 model ID 不一致的处理: 见 `references/model-selection-and-sizing.md` §一。
> 记录: 最终模型 ID、权重格式、下载来源、适配文档链接。

### 1.2 确认资源规格(芯片型号 + TP 大小)

> AskUserQuestion 先确认**芯片型号**(910B(A2)/ 910C(A3)/ 310P / 950;950 必须再细分 **950DT / 950PR**),再确认 **TP**。
> **TP 候选 = 四条件交集**: 注意力头数约数 ∩ 资源池卡数档位(非 A3: 1/2/4/8;A3: 2/4/8/16)∩ ≥ 模型文档 `--tensor-parallel-size` ∩ 显存可容纳(剩余 KV ≥ 1GB 且 ≥ 单请求 `max_model_len` 需求)。只列合法候选,用户经 Other 自定义输入须重跑四条件校验,不合法即拒绝。
> 头数获取 5 条途径、显存核算公式(权重 ×1.12 + 激活项 + PD 未计开销)、`max_model_len` 拓扑绑定与实测上限(`--max-model-len-cap` / H35): 见 `references/model-selection-and-sizing.md` §二;芯片与显存速查见 `references/ascend-hardware-matrix.md`。
> 记录: `CHIP_MODEL`、`TP_SIZE`、`ATTENTION_HEADS`、`MODEL_WEIGHT_GB`。

### 1.3 确定部署形式与节点/副本

> **核心规范(强制)**: 三种形式 `single` / `multi_node` / `pd`;**第一推理单元(`unit_configs[0]`)不得是 worker 或 decode**——必须是 master(single/multi_node)或 routeserver(pd),否则平台请求无处落地。
> **1.3a 部署形式**: 按模型文档线索给出推荐 + AskUserQuestion 三选一(节点不足时隐藏不可行项);PD 三角色 routeserver / prefill / decode,启动顺序**先 P 后 D 最后 RouteServer**。
> **1.3b 副本数与实例数**: 单元副本数 R(`group_count`)与实例数 N(`count`)两维正交,默认 R=1、N 按形态自适应(multi_node: master=1 / worker=N-1;pd: routeserver=1、prefill 与 decode = 跨节点数);先探测池容量 M,再按 M 推 N 候选并让用户选(禁止钉死计算结果)。
> **1.3c 节点汇总确认**: single = ceil(TP/单节点卡数)、multi_node = ceil(TP×N/单节点卡数)、pd = ceil((TP_prefill+TP_decode)/单节点卡数)(按卡数装箱取下限,**禁止按角色相加**);routeserver 不额外占 NPU 节点;节点数必须按 `GET /pools/{id}/nodes` 实测,卡余量不足仅排队不阻断。
> **1.3d 记录**: `DEPLOY_FORM` + `NNODES` + `UNIT_REPLICAS` + `INSTANCE_COUNT` + PD 角色分配;`DEPLOY_FORM` 仅方案记录项,**不注入 envs、不写进脚本**。
> 3 形式对比、层级概念、超模板能力判定(PP/PCP/DCP 多节点): 见 `references/deployment-form-decision.md`。

### 1.4 确认模型权重是否已就绪(不代下载)

> 权重由用户下载并放 OBS,skill 只确认就绪与路径;未下载时给出 HF / ModelScope 地址与权重格式要求,下载动作由用户执行。
> AskUserQuestion 收集 `obs://bucket/prefix/model/<模型名>`(目录须含 `config.json`),确认存在后记录为 `MODEL_PATH`(部署时只读挂载到 `/home/ma-user/model`)。

## 步骤 2: 部署镜像准备

### 2.1 确定镜像版本与 tag(强制前置)

> 打开 1.1 确认模型的适配文档页面,取 vllm-ascend 版本、镜像 tag 与芯片变体(A2 无后缀 / A3 `-a3` / 310P `-310p`),并记录 tag 来源(页面 URL)。
> **判定顺序**: ① 页面标注唯一 `docker pull` tag → 直接采用(**禁止**按 OS 变体改选);② 仅当页面按 OS 给出多个镜像时 → 选 openEuler(`-openeuler`,ModelArts 资源池为 openEuler,选 Ubuntu 报 libc/`exec format error`)。
> 页面解析与 tag 提取方法见 `references/vllm-ascend-model-doc-guide.md`;文档不可达时按全局约束 §3 降级披露。

### 2.2 确认 SWR 镜像就绪状态

> AskUserQuestion 三分支: **已就绪**(收 `swr.<region>.myhuaweicloud.com/<org>/<name>:<tag>`,校验 tag 与 2.1 一致、region 与池同区域)/ **用户自传**(按 2.3)/ **skill 代传**(按 2.4)。
> **镜像类型识别(强制)**: 非标准镜像(含 `ATB_*` / `LCCL_*`、自定义 Entrypoint)必须披露"标准脚本可能不兼容"并确认启动方式;记录镜像内 vllm / vllm-ascend 实际版本(tag 与版本可能不一致)。
> 记录 `SWR_IMAGE_ADDRESS`;**PD 分离另需 RouteServer 镜像**(默认 `quay.io/hwt2027/hw_rs:0.2.1`),记录 `ROUTESERVER_SWR_IMAGE_ADDRESS`。
> 识别细则见 `references/image-push-guide.md` §16。

### 2.3 拉取 Quay.io 镜像并推送 SWR(分支 B-1)

> 必须 `docker pull --platform linux/arm64`(昇腾节点为 ARM64),拉取后 `docker inspect` 校验 `Architecture=arm64`(非 arm64 删除重拉);SWR 密码经 stdin 注入(`--password-stdin`),**禁止 `-p` 明文**;推送到 `swr.<region>.myhuaweicloud.com/<org>/vllm-ascend:<tag>`。
> 完整命令与 `--platform` 报错处理见 `references/image-push-guide.md` §15。

### 2.4 由 skill 代下载上传(分支 B-2)

> AskUserQuestion 收集 SWR 组织名与 docker login 命令(密码经 `SWR_PASSWORD` + stdin);运行 `scripts/pull_push_image.sh`(源镜像 / `--org` / `--name` / `--login`),全程转述 `[1/4]`~`[4/4]` 进度、禁止中途打断;完成后记录地址并提醒 `docker logout`。

## 步骤 3: 启动脚本与探针准备

> **阶段门控(强制)**: 步骤 3 完成前禁止收集/使用步骤 4 的 API 信息(域名/工作空间/资源池 ID/服务名/认证方式);产物生成与自检上传只需模型、镜像、芯片与 TP、模型文档参数、OBS 凭据。

### 3.1 查询模型适配文档(脚本参数的唯一来源)

> 打开用户确认模型的页面,按"模型 + 部署形式 + 芯片型号 + 卡数 + 权重版本 + 并行拓扑"六维匹配,提取版本、启动命令示例、通信与昇腾环境变量、vllm 参数、`--served-model-name`(填 `MODEL_NAME`,禁止保留模板兜底值 `model`)。
> **权重版本 × 量化参数硬绑定**: BF16 不带 `--quantization ascend`;w8a8 / w8a8-mxfp8 / w8a8c8-mxfp8 必带;w8a8-310p 另带 `--dtype float16` + `--mamba-ssm-cache-dtype float16`。
> **拓扑绑定(强制)**: `--max-model-len` / `--max-num-batched-tokens` / `--max-num-seqs` 与并行度是拓扑绑定值,禁止跨拓扑照抄;已知实测上限经 `--max-model-len-cap` 传入自检 H35。
> 提取清单、绑定表、`enable_flashcomm1` × TP 规则、混合 Mamba `block_size`(v0.23=1536 / v0.30=896): 见 `references/script-generation-guide.md` §二。

### 3.2 编写启动脚本(按形式选专用模板)

> 按 `DEPLOY_FORM` 选模板: single → `start_vllm_single.sh`;multi_node → `start_vllm_master.sh` + `start_vllm_worker.sh`;pd → `start_vllm_routeserver.sh` + `start_vllm_prefill.sh` + `start_vllm_decode.sh`。
> **必须遵守**: `TP_SIZE` 填模型文档固定数字(**禁止**从 `ASCEND_RT_VISIBLE_DEVICES` 推导);`TP≥8` + 混合注意力架构必须 `--enforce-eager` 且移除 `--compilation-config`;TP=1 禁止 `enable_flashcomm1`;JSON 参数一律进 `MODEL_ARGS` bash 数组(禁止字符串变量);启动命令用 `bash`(禁止 `sh`);脚本内引用同目录文件用 `$(dirname "$0")`(禁止 `/code/` 硬编码);启动前自检 `${MODEL_PATH}/config.json`;**模板函数体原样保留,只改取值段**。
> **PD 分离另需**: `kv-transfer-config` 的 `tp_size` / `dp_size` 必须引用变量(禁止硬编码 1);MODEL_ARGS 默认不含 `--speculative-config` / `cudagraph_capture_sizes` / `enable_flashcomm1` / 多模态参数(目标模型文档 PD 示例背书时降级 WARN 由用户裁决);`kv_port` ≥28000(8 卡)/ ≥36000(16 卡),推荐 ≥40000。
> 模板选择细则、12 条共同要点、PD 三级约束与对应自检项(H14/H16/H25/H27/H32/H33/H34): 见 `references/script-generation-guide.md` §三。**模板即权威**,生成前重新 Read `templates/`。

### 3.3 ModelArts 平台适配(逐项核对)

> 端口 **8080**;模型路径 `${MODEL_PATH:-/home/ma-user/model}`;code 挂载 `/home/ma-user/code/`;健康检查 启动延迟 **60s** / 超时 60s / 周期 60s / 失败次数 **300**;multi_node 的 `DATA_PARALLEL_SIZE` / `DP_START_RANK` 从 rank table 推导(`get_master_ip.py`),头实例省略 `--data-parallel-start-rank`;PD 的 `PREFILL_DP_SIZE` / `DECODE_DP_SIZE` 由脚本固定、`DP_START_RANK` 由 envs 注入;超节点亲和组 = N。
> 完整适配清单见 `references/script-generation-guide.md` §四。

### 3.4 编写探针脚本(命令检查,三层)

> 探针按角色文件名区分(single `health_check.sh`;multi_node `health_check_master/worker.sh`;pd `health_check_routeserver/prefill/decode.sh`),命令 `bash /home/ma-user/code/health_check[_<role>].sh startup|readiness|liveness`。
> 探针目标: single 探本地 `/health`;multi_node worker 与 pd prefill 探 group master;pd decode **始终探本地**(端口 = `DECODE_START_PORT` + 本地 DP rank);routeserver 查 route-server 进程 + `/internal/worker/readiness`;PP/DP worker(`--headless`)需匹配 `vllm.v1.worker` / `base_worker.py` 进程。**multi_node 与 pd 必须复制 `get_master_ip.py`**,single 不复制。
> 行为矩阵见 `references/script-generation-guide.md` §五。

### 3.5 产物自检与上传 OBS

> 归集到 `./<模型名>-<部署方式>/`(single / `tp{N}` / `mn` / `pd`),`chmod +x`,**必须 LF 行尾**(CRLF 报 `$'\r': command not found`);A5 场景另复制 `scripts/a5_hixlep/`。
> **自检门(强制)**: 上传前必须运行 `python scripts/check_artifacts.py --artifact-dir <目录> --deploy-form <形式> --doc-params '<文档参数 JSON>' --tp-size <N> --num-attention-heads <H> ...`,**任一 FAIL 禁止上传**;H01~H35 清单见 `references/artifact-check.md`。
> 上传: AskUserQuestion 确认目标目录(默认 `obs://<bucket>/<prefix>/code`)→ 记录 `CODE_OBS_PATH` → 凭据经 `OBS_AK` / `OBS_SK` / `OBS_ENDPOINT` 环境变量运行 `scripts/upload_code_to_obs.py --code-dir <目录> --code-obs-path <CODE_OBS_PATH>`。
> 自检命令全参数与 H 项逐条说明见 `references/script-generation-guide.md` §六。

## 步骤 4: 部署新版在线服务

### 4.1 确认方案输入

> 齐备项: `SWR_IMAGE_ADDRESS` / `ROUTESERVER_SWR_IMAGE_ADDRESS`(pd)/ `CODE_OBS_PATH` / `MODEL_PATH` / `DEPLOY_FORM` + `NNODES` + `REPLICAS` + `INSTANCE_COUNT` / `POOL_TYPE` / 芯片与 TP。
> **顺序(强制)**: 先 4.2 选方式;方式 A 才确认域名(`modelarts.<region>.myhuaweicloud.com`,与池同区域)/ 工作空间 / project-id;**方式 B 不索要任何 API 环境信息**。
> 细则见 `references/api-deploy-rules.md` §一。

### 4.2 选择部署方式(与池类型同批确认)

> AskUserQuestion: 方式 A(API 自动)/ 方式 B(控制台手动),同批确认 `POOL_TYPE`——**专属池**: 传 `--pool-id`、flavor 查池、routeserver 用 `custom_spec card=0`;**公共池**: 不传 pool_id、不支持自定义规格、可能排队、跨节点网络与亲和不保证。
> **方式 A 依赖检查(强制)**: 先查 `huawei-cloud-modelarts-infer2-management` 是否安装,缺失**必须**运行 `python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management` 代装;仅退出码 1 时才让用户选择(自装 / 等价直连 / 改方式 B),并记录 `DEP_SKILL_INFER2`。

### 4.3 预热加速确认(强制 gate,禁止跳过)

> 仅**方式 A + 专属池**出现: 必须用 AskUserQuestion 询问"是否使用模型/镜像预热",并记录 `IMAGE_WARMUP_MODE` / `MODEL_WARMUP_MODE ∈ {off, create, prewarmed}`;**任一未记录禁止进入 4.5 构建请求体**。公共池 / 方式 B 不出现、不提示。
> 卡余量不足(`availableResources.card < 单元总卡数`)仅打印排队提示并继续创建(不阻断、不改小 `custom_spec`)。
> 容量探测、镜像预热状态机、模型预热四参数与 `AllReady` 轮询、`custom_spec` 换算、能力缺失降级: 见 `references/model-image-warmup-guide.md`。

### 4.4 方式 B: 控制台手动部署(9 步自包含打印)

> 必须把 9 步(进入部署页面 / 基础信息 / 资源配置 / 模型配置 / 单元配置 / 部署管理 / 部署超时 / 亲和调度 / 确认部署)逐条打印到对话,占位符替换为该模型确定值,**输出自包含**(禁止只给文件路径或"详见 reference")。
> **端口层级**: 容器端口 **8080** 只属第 6 步;第 5 步无"容器端口"项;PD 三单元无需注入 envs(角色由 cmd 脚本名区分)。
> 9 步字段表、打印格式、字段归属校验、环境变量唯一来源、文件存储挂载打印要求: 见 `references/modelarts-console-guide.md` §一与 §九。

### 4.5 方式 A: API 自动部署

> 本 skill 构建请求体,委托 infer2 skill 调用: 写 `/tmp/create_service_body.json` → `--dryrun` 复核 → AskUserQuestion 展示摘要确认 → `create_infer_service --body-file` → 记录 id / status / 端点。
> **必填与易错项(A1~A11)**: 顶层平铺(`name` / `type` / `group_configs[]` / `runtime_config`);`workspace_id` 放 body 顶层;`unit_configs[].flavor` 必填(pd routeserver 用 `custom_spec` card=0);`secret_type: agency`;`service_invoke.port=8080` 且与脚本一致;健康检查 `failure_threshold=300` / `initial_delay_seconds=60` / `period_seconds=60`;`service_limit` 三项(`request_timeout=300` / `request_size_limit=20` / `rate_limit`)+ `group_configs[].weight=100`;`deploy_timeout_minutes=300`;OBS 目录地址一律以 `/` 结尾。
> **A5**: 950 系列经 `--chip-model a5` 注入 `workload_type="LWS"` 等字段;`async_scheduling=true` 所有芯片默认注入。**8006 / 8118**: 不自动停服务,查占用清单告知用户,换新服务名(加 `-2`),禁止 DELETE。
> A1~A11 逐条细则、请求体骨架、错误码处置: 见 `references/api-deploy-rules.md` §三与 §四。

### 4.6 部署形式 → 配置映射

| 部署形式 | 推理单元 | R | 需处理项 | 探针 |
|---|---|---|---|---|
| **single** | 1(group 0 = master) | 1/R | 无需注入(`TP_SIZE` / `MODEL_NAME` 脚本已按 3.1 填) | 探本地 /health |
| **multi_node** | **2**(master=1 + worker=N-1) | 1/R | 两单元各用专用脚本;`get_master_ip.py 0` 推导角色;超节点亲和组=N | master 探本地;worker 探 master |
| **pd** | **3**(routeserver / prefill / decode) | 1/R | 三角色各用专用脚本,无需 envs;先 P 后 D 最后 RouteServer;kv_port 分档 | routeserver 探进程+readiness;prefill 探 master;decode 探本地 |

> 完整映射(flavor / custom_spec / PP·PCP·DCP 表达)、A5 差异、预热字段改写: 见 `references/modelarts-console-guide.md` §十。

### 4.7 生命周期管理(方式 A)

> 扩缩容 `update_infer_deployment_scale`;事件 `list_infer_service_events`;运行日志 `service-log`(**默认 `--source ws`**,每 pod 一条 `/log` WebSocket、无需 hcloud;仅服务已开 LTS 且本机装有 hcloud 时才用 `--source lts`);启停 `start_infer_service` / `stop_infer_service`。
> **新建服务默认不开启 LTS(强制)**: 请求体不传 `lts_strategy`/`log_configs`,参照已有服务时只对照结构与必填字段、禁止照搬 LTS/secret/traffic 等策略字段(见 `references/api-deploy-rules.md` A12)。
> **禁止未经用户明确确认调 stop / DELETE**;资源不足不阻断(排队);服务名占用(8006)换新名;禁止 skill 主动 stop 触发实例重建(步骤 6 修复闭环除外,见 `references/post-deploy-monitor.md` §六)。
> 操作表与错误码见 `references/api-deploy-rules.md` §五。

## 步骤 5: 验证服务就绪与获取调用端点

> **方式 A**: `show_infer_service` 查状态与端点,**逐单元核对** `unit_configs[].files/envs/flavor` 回显与提交一致(平台可能丢挂载,回显为空须补齐再验证);**方式 B**: 控制台看状态与"公网调用 URL"。
> 状态须为 **`RUNNING`**;`access_address` 为 null 时取 `predict_url[].urls[]` 中 `type=PUBLIC`;调用 URL 为 `http://{PUBLIC_IP}/v2/infer/{service_id}/v1/chat/completions`(必须 http + 带 `/v2/infer/{service_id}` 前缀)。
> `list` 查不到 ≠ 服务不存在(非运行态不返回但仍占卡);以池可用卡数与 create 的 8006 / 8118 为准。
> 详见 `references/verification-method.md` §一与 §二。

## 步骤 6: 部署后运行日志监控与自愈(方式 A,可选)

> **闭环(强制 gate)**: 方式 A `create_infer_service` 成功后必须用 AskUserQuestion 询问是否开启并记录 `POST_DEPLOY_MONITOR ∈ {on, off}`(方式 B 只打印手动指引,不自动处置)→ **M00 监控建立门(强制,先于一切状态轮询)**: 经 `scripts/monitor_service.py` 运行(写 `monitor.json`/`state.json` 身份与状态,**状态变化即退出上报**,禁止长驻静默;清理只认 monitor.json 的 pid,禁止按进程年龄猜);立即枚举 deployments/instances/pods,对**每个存活 pod** 后台起 `service-log <SID> --source ws --follow --auto-retry --retry-interval 1 --max-attempts 0 --tail-lines 500`,**经 `scripts/ws_append.py` 写入**(行哈希去重;应用日志落 `role_<pod>.log`、`[WS]` 控制行落 `role_<pod>.log.ws.log`),并打印**建立表 `role|pod|instance|pid|logfile|state`**;握手 400 = 主容器未就绪,由 `--auto-retry` 每 3s 重试并写心跳,**禁止放弃、禁止用快照(follow=false)代替监控**;未打印建立表 = 监控未开启,不得进入后续阶段与步骤 7 → ①每 **5s** 轮询 `show_infer_service`(上限 60 min),**同一轮**重新枚举 pod,新实例/新 pod 5s 内补流(旧日志归档 `.attempt<N>`)→ ②每 **10s** `service-events` 巡检 abnormal 事件 → ③每 **5s** 扫描日志增量命中 M01~M22→根因归类 → ④**仅脚本/参数类**自动修复(改脚本→`check_artifacts.py`→重传 `CODE_OBS_PATH`→`stop`→`start`,须 `--dryrun` + 确认)回到①;镜像/权重/资源/端口/平台类只给根因与动作,**不擅自改镜像权重或 stop/delete**;**收敛 = 全部 pod 达 `READY`(P01/P02,pd 另 P04)+ 连续 5 min 无 M* 命中 + 探针就绪**→步骤 7;`DEAD` 且从未 `STREAMING` 的 pod = **证据缺口,不得宣称收敛**;**实例重建或 pod 转 `DEAD`/`ABNORMAL` 时必须在同一轮内读该 pod 日志尾部(≥200 行)+ 全部 `[HIT]`,输出五要素根因报告(特征/规则/根因/证据/建议)后再继续,禁止只报状态不报根因**;日志文件一 pod 一个、`--tail-lines 500` + 行哈希去重只追加(禁止 `--tail-lines 0`,否则连上但无日志);`[WS]` 控制行写 `.ws.log` sidecar(服务端单连接约 60s 上限,每分钟重连属正常);重建 ≤2 次、总监控 ≤60 min 超限即停并汇报。
> **详见 `references/post-deploy-monitor.md`**(异常规则库 M01~M22 + 正向信号 / 根因→处置映射 / 多实例枚举与逐 pod 跟读 / 收敛与重试上限 / infer2 版本校验 / 方式 B 手动指引)。

## 步骤 7: 调用服务验证

> 服务 `RUNNING` 后运行 `python scripts/test_inference.py --url <调用 URL> --token <token> --model <MODEL_NAME> --prompt "你好,请介绍一下你自己" --max-tokens 512`;配置了推理请求认证时用 AskUserQuestion 收集 token。**思考模型(如 GLM-5.3)需预留 reasoning 预算**: `max_tokens` 过小会被思考链占满,返回 `content=null` + `finish_reason=length`,脚本会给出提示,按提示增大 `--max-tokens` 后重试。
> **成功判定**: `choices[0].message.content` 有正常文本;本地可先对 `http://127.0.0.1:8080/v1/chat/completions` 联调。
> 调用示例与失败定位见 `references/verification-method.md` §三与 §四。

## 输出格式

各步骤输出: ① 交互式确认 — AskUserQuestion options;② 部署产物 — `./<模型名>-<部署方式>/` 下该形态全部脚本(含 `get_master_ip.py`),上传至 `CODE_OBS_PATH`;③ 控制台指导 — 9 步分步打印(占位符已替换);④ API 部署 — 服务 `id` / `status` 与调用端点;⑤ 监控自愈 — **建立表(pod→日志→pid→state)** + 各 pod 日志视图 + 命中规则/根因 + 修复与重建结果;⑥ 调用验证 — `choices[0].message.content`。

## 最佳实践

- 一切决策点先用 AskUserQuestion 与用户确认,禁止替用户决策。
- 镜像 tag 与启动参数一律以 vllm-ascend 模型文档为准(不可达时按降级机制披露);生成产物前重新 Read/grep 模板与 SKILL.md,确定性取值不凭记忆填。
- AK/SK 经环境变量传递;IAM token / endpoint / workspace 由 `huawei-cloud-modelarts-infer2-management` skill 处理。
- 部署失败重试前先查资源池可用卡数;资源不足时 `async_scheduling=true` 已默认注入排队(不阻断创建);**8118 仅在 async_scheduling 未生效时发生**——查占用清单告知用户,由用户决定是否释放(禁止 skill 自动 stop/DELETE)。

## 常见问题排查

> 高频速览(完整 20+ 项"现象→根因→动作"见 `references/troubleshooting.md`,含运行期高频速览段): ① 服务反复重启 → 启动延迟 60s + 失败次数 300;② `No available memory for the cache blocks` → TP/权重装不下(见 1.2 四条件);③ PD `src size vs slice size` → MODEL_ARGS 去掉 `--speculative-config`;④ `Flash Comm v1 only supported when tp_size > 1` → TP=1 移除 `enable_flashcomm1`;⑤ `exec format error` → 镜像非 arm64。
> 部署中/部署后按步骤 6 的规则库 M01~M22 定位;平台错误码(8006/8118/8179/6404/8003/6400)交 `huawei-cloud-modelarts-infer2-management` skill 的 known-issues 文档查询。

## 参考文件

- `references/global-constraints.md` — **全局强制约束与交互规范**: 安全编码 5 条(URL 白名单/输入校验/临时文件 /tmp/凭据脱敏)、关键原则、产物生成前置校验、官方文档降级机制、8 条约束限制、交互确认规范与确认点速查
- `references/model-selection-and-sizing.md` — **模型确认与资源规格**: 候选检索与实验性判定、TP 四条件与显存核算、`max_model_len` 拓扑绑定与实测上限、部署形式与节点/副本决策、权重就绪
- `references/script-generation-guide.md` — **脚本与探针**: 阶段门控、模型文档参数提取(权重×量化绑定/flashcomm1/block_size)、模板与 12 条共同要点、PD MODEL_ARGS 约束、平台适配清单、三层探针矩阵、产物归集与自检命令
- `references/api-deploy-rules.md` — **方式 A API 部署**: 方案输入与环境确认、方式选择与依赖代装、请求体校验 A1~A11、部署流程与关键约束、生命周期操作
- `references/deployment-form-decision.md` — **部署形式决策矩阵**: 3 形式对比、ModelArts 层级概念、文档线索判断、1.3a~1.3d 四阶段决策、超模板能力判定
- `references/modelarts-console-guide.md` — **控制台与请求体详解**: 9 步分步操作与速查表、请求体结构与字段说明、3 形式映射矩阵、方式 B 打印规则、完整映射
- `references/model-image-warmup-guide.md` — **模型/镜像预热**: 依赖代装、镜像预热状态机、模型预热四参数与 AllReady 轮询、`custom_spec` 换算、服务名生成、预热 gate 子流程
- `references/artifact-check.md` — **产物自检清单**: 可用性硬性 H01~H35 + 性能软性 S01~S04,FAIL 禁止上传
- `references/troubleshooting.md` — **常见问题排查全表**(现象→根因→动作)+ 运行期高频速览
- `references/verification-method.md` — **验证方法**: 就绪判定、调用端点获取、OpenAI 兼容调用、验证失败定位
- `references/post-deploy-monitor.md` — **部署后监控与自愈**: M00 监控建立门与建立表、pod 状态机(PENDING/INIT_WAIT/STREAMING/READY/DEAD)、init 阶段心跳与事件升级、实例重建补流、阶段①~⑥闭环、异常规则库 M01~M22、根因映射、收敛上限、infer2 版本校验、方式 B 手动指引
- `references/vllm-ascend-model-doc-guide.md` — **模型文档查阅**: URL 结构、页面章节、tag 提取、部署形式线索、环境变量速查
- `references/ascend-hardware-matrix.md` — **芯片型号速查**: 产品形态、显存、芯片 × 模型规模卡数配置
- `references/iam-policies.md` — **IAM 最小权限策略**(OBS/SWR/ModelArts 各操作 Action)
- `references/acceptance-criteria.md` — **验收标准**(部署成功判定、交付物核对清单)
- `references/image-push-guide.md` — **镜像拉取/推送**: ARM64 `--platform` 完整命令、登录与推送、镜像类型识别
- `references/hixlep-guide.md` — **A5 hixlep 离线生成**: hccl_rootinfo / route.conf / ub_endpoint 三步
- `references/cli-installation-guide.md` — **KooCLI(hcloud)安装**: 下载地址、跨平台步骤、AK/SK 配置
- `scripts/` — `check_artifacts.py`(自检 H01~H35)/ `upload_code_to_obs.py`(上传 code)/ `ws_append.py`(单 pod 日志回放+行哈希去重写入)/ `monitor_service.py`(监控编排:M00/状态机/身份与状态文件/状态变化退出上报)/ `install_skill_dependency.py`(依赖代装)/ `pull_push_image.sh`(镜像拉推)/ `compute_custom_spec.py`(预热规格换算)/ `get_master_ip.py`(角色识别)/ `test_inference.py`(调用验证)/ `download_model.py` / `obs_upload.sh`
- `templates/` — `start_vllm_single.sh`、`start_vllm_master/worker.sh`、`start_vllm_routeserver/prefill/decode.sh`(启动模板,按角色专用);`health_check.sh`、`health_check_master/worker/routeserver/prefill/decode.sh`(三层探针模板)

## 文档来源

- 华为云官方最佳实践《从vLLM-Ascend开源社区获取模型部署在ModelArts推理平台》: https://support.huaweicloud.com/intl/zh-cn/bestpractice-modelarts/modelarts_10_3121.html
- 创建推理服务(CreateInferService)API / 新版在线服务使用指南: https://support.huaweicloud.com/api-modelarts/CreateInferService.html · https://support.huaweicloud.com/intl/zh-cn/inference-modelarts/inference2.0-modelarts-0080.html · https://support.huaweicloud.com/intl/zh-cn/inference-modelarts/inference2.0-modelarts-0002.html;ModelArts 跨超节点调度故障排除: https://support.huaweicloud.com/intl/zh-cn/trouble-modelarts/inference2.0-modelarts-0042.html

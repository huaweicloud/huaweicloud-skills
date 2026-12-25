# 全局强制约束与交互规范(global-constraints)

本文件是 SKILL.md「全局强制约束」「约束限制」「交互式确认规范」三节的权威细则。SKILL.md 只保留总纲与指针,执行时以本文件为准;本文件中的取值、顺序、白名单、字段与判定规则与 SKILL.md 同等强制。

## 一、全局约束总纲(强制,适用于全文)

**全局约束(强制,适用于全文)**: 本 skill 中所有**显式写出的取值、格式、顺序、流程、字段、命令与判定规则**均为强制要求,必须逐字执行;只有**明确标注"可选"**的项才允许跳过或改写。**未标注"强制/禁止"不等于可选,沉默不等于许可**;不得以"未写禁止"为由偏离显式规则,也不得把显式规则降级为"参考/建议"。

## 二、安全编码规范(强制,所有工具调用必须遵守)

**安全编码规范(强制,所有工具调用必须遵守)**: 本 skill 涉及 curl/脚本/API 等多处工具调用,**任何传给工具的参数在拼接进命令前必须校验**,防止恶意输入被利用(对应安全扫描 TM1 工具参数滥用):
1. **URL 白名单校验(强制)**: 任何 curl/HTTP 请求的目标 URL,**主机名必须在白名单内**才允许执行——白名单(后缀匹配,允许 `www.`/`api.` 等子域前缀): `docs.vllm.ai`、`quay.io`、`huggingface.co`、`modelscope.cn`(含 `www.modelscope.cn`/`api.modelscope.cn` 等子域)、`*.myhuaweicloud.com`(iam/obs/modelarts/swr 等华为云域名)、`127.0.0.1`/`localhost`(本地探活)。**白名单校验必须用后缀包含判断**(如 `host == 'modelscope.cn' or host.endswith('.modelscope.cn')`),**禁止用精确 `case` 匹配**——实测 `www.modelscope.cn` 会被 `case modelscope.cn` 拒绝,丢失 ModelScope 真实 API 子域。**不在白名单的 URL 一律拒绝执行**,改用 AskUserQuestion 请用户确认目标地址。模型文档/镜像地址等用户提供的 URL 必须校验 host 后使用,禁止直接拼进 curl/命令。
2. **用户输入校验(强制)**: 模型名、OBS 路径、SWR 地址、服务名、workspace-id 等用户提供的输入,拼接进命令/请求体前必须先做**格式校验**(正则/白名单枚举,如服务名仅小写字母/数字/连字符、OBS 路径以 `obs://` 开头、SWR 地址形如 `swr.<region>.myhuaweicloud.com/<org>/<name>:<tag>`),**类型与格式不符的非法输入直接拒绝**,用 AskUserQuestion 让用户重新提供,禁止带病执行。**禁止静默修改用户输入**(如服务名含大写时擅自转小写提交、OBS 路径多/少末尾斜杠时擅自增删)——检测到非法输入时必须 AskUserQuestion 披露"输入含非法字符 X,建议改为 Y"让用户确认修正或重新提供,不得在未告知用户的情况下自行修改后提交。
3. **禁止未校验拼接**: 禁止将用户输入直接拼进 shell 命令/JSON 请求体(如把 URL 拼进 `curl <url>`、把模型名拼进脚本参数)。脚本侧的参数校验参考 `scripts/upload_code_to_obs.py` 的现有实现(非法参数 `sys.exit` 拒绝)。
4. **临时文件一律写入 `/tmp`(强制,不得污染 skill 本体)**: 运行本 skill 过程中产生的**任何临时文件**(含 token 的内联 Python 脚本、临时 JSON 请求体、临时日志/报告、调试脚本等)**必须写入 `/tmp/` 目录**(如 `/tmp/get_token_<随机后缀>.py`),**禁止写入 skill 本体目录**(`scripts/`/`templates/`/`references/` 及 skill 根目录)或部署产物目录以外的位置——临时文件不得影响 skill 原有的目录结构与功能,运行结束后可保留于 /tmp 由系统清理,无需回写 skill 目录。**调用 Python 脚本(尤其经 `sys.path.insert + import` 导入 `scripts/` 模块)必须设 `PYTHONDONTWRITEBYTECODE=1` 环境变量**(或 `python -B`),避免在 `scripts/` 下生成 `__pycache__/*.pyc` 字节码缓存污染 skill 目录。**Windows 环境注记(强制)**: Windows 上 python 的 `/tmp/...` 相对当前盘符解析(如 cwd 在 O: 盘 → `O:\tmp\`),而 bash 的 `/tmp` 映射 `D:/Cache/Temp`——两者不同路径;token 等临时文件跨 python/bash 交互时**必须显式绝对路径**(bash 经 `cygpath -w /tmp` 查实际映射),禁直接 `cat /tmp/<python 写的文件>`(实测 create 挂起 2 分钟即此因)。
5. **敏感凭据脱敏(强制,禁止直接打印到控制台日志与对话输出)**: 本 skill 涉及的 **OBS AK/SK、SWR 登录密钥** 等敏感凭据,**获取后一律不得原样打印到控制台日志/echo/printf/print 输出,也不得在 agent 对话输出中明文回显**。脚本/命令的日志输出涉及凭据时必须脱敏处理:① **完整值一律用占位符替代**(如 `OBS_SK=***`、`IAM_TOKEN=***`、`SWR_PASSWORD=***`,仅显示字段名/来源/长度等元信息,不显示原值);② **错误/异常信息中不得回显凭据**(如 `requests` 异常的 `e` 可能包含 URL/header,打印前剔除 `Authorization`/`X-Auth-Token`/`X-Subject-Token` 等敏感头);③ **请求体打印仅打印不含敏感字段的结构**(token 走请求头不进 body,ak/sk 不会写入请求体);④ **环境变量导出示例**(`export OBS_AK="<AK>"`/`export OBS_SK="<SK>"`/`export SWR_PASSWORD="<登录密钥>"`)中 `<AK>`/`<SK>`/`<token>`/`<登录密钥>` 一律为**占位符**,实际值由用户从环境变量/600 权限文件/stdin 注入,**禁止在文档示例/对话输出中填入真实凭据值**;⑤ token 经 stdin 传递时(`echo "$SWR_PASSWORD" | docker login --password-stdin`)经管道直接送入子进程,**不进命令行 argv、不打印到 stdout/stderr**(脚本已合规);⑥ 用户误把明文凭据粘贴到对话后,提示"已检测到明文凭据,建议本次操作完成后在控制台轮换";⑦ **凭据文件读取禁止回显(强制,违反=凭据泄露)**: 用户提供凭据文件路径(如 `env.txt`)作为"凭据如何提供"的回答时,**该路径语义即为"避免凭据在对话中暴露"**——agent 必须**单条 Bash 命令内**完成"读取+export+传给脚本"全流程;**禁用经验字段名正则枚举**——用户凭据文件字段名可能含空格或前缀(如 `OBS endpoint`/`modelarts endpoint`/`domainName`/`userName`/`password`,非假定 `AK`/`SK`/`ENDPOINT` 精确字符串),且**凭据文件常是统一凭据库**(OBS/IAM/ModelArts endpoint 同文件),读取前必须**先列全部字段名**(`awk -F'[:：]' 'NF>=2 {print Qwen3.8-27B}' env.txt | sort -u` 仅显示字段名),列完后**按字段名全量映射到对应环境变量**(`AK`→`OBS_AK`/`SK`→`OBS_SK`/`OBS endpoint`→`OBS_ENDPOINT`),**禁止凭经验枚举子集只取部分**(如只取 OBS 三件忽略 IAM/ModelArts endpoint),缺失映射即需后续步骤重新读文件;**禁止 Read 工具读取凭据文件后把内容写入对话输出**;agent 在对话中描述凭据时**只用占位符**(`OBS_SK=***(40 字符,来自 env.txt)`),**复述确认方案输入时凭据字段同样只用占位符**,不得以"记录关键信息"/"复述确认"为由罗列凭据原值;⑧ **凭据字段一律不进对话文本**:任何场景下(包括"复述确认"/"调试输出"/"错误排查"/"方案输入汇总")都不得回显凭据原值,只能描述字段名+来源+长度等元信息。

## 三、关键原则(镜像与脚本的共同前提)

**关键原则(镜像与脚本的共同前提)**: 步骤 2(镜像)与步骤 3(脚本)都必须**先根据用户确认的模型,在 vllm-ascend 模型适配文档(`https://docs.vllm.ai/projects/ascend/zh-cn/latest/tutorials/models/`)中定位该模型页面**,从页面提取镜像版本/tag 要求、启动命令示例与**支持的部署形式**(单节点 / 多节点 / PD 分离),再据此拉镜像、写脚本。禁止脱离模型文档凭经验猜 tag、猜部署形式或套用通用命令。

## 四、产物生成前置校验(强制,违反=产物作废)

**产物生成前置校验(强制,违反=产物作废)**: 生成任何部署产物(`start_vllm.sh` / `health_check.sh` / `probe.sh` / `DEPLOY_GUIDE.md` / 部署指导文本 / API 请求体)前,**必须重新 Read/grep 本 SKILL.md 对应章节 + `templates/` 下实际模板文件,以磁盘当前内容为准**。所有确定性取值(健康检查失败次数、启动延迟、端口、探针脚本文件名、挂载路径、`TP_SIZE` 推导规则、镜像 tag、环境变量清单)**必须来自本 skill 文件或模型适配文档**——**禁止凭经验/记忆/常识填写**(例如健康检查失败次数是 skill 规定的 300 而非 K8s 默认 3;探针脚本 single 是 `health_check.sh`/multi_node 与 pd 是 `health_check_<role>.sh` 而非旧的 `probe.sh`)。若产物中的任何数值/文件名/取值与 skill 当前文件不一致,该产物无效,必须按 skill 实际内容重写。**本 skill 文件可能被外部更新**(SKILL.md/模板/references 的时间戳会变),每次生成前必须核对当前文件,不得假设内容与上次会话一致。

## 五、部署形式须与用户确认且为计划期决策(强制)

**部署形式须与用户确认,且为计划期决策(强制)**: 确认模型后,必须先从模型文档/社区明确该模型采用**单节点部署、多节点部署还是 PD 分离部署**(步骤 1.3),**整理推荐形式与依据,与用户确认后再进入**镜像与脚本准备。不同部署形式下,启动脚本结构(单机 TP / 多机 Ray 分布式 / PD 分离双角色)、健康检查策略(PD 区分 prefill/decode)、ModelArts 部署配置(节点数/实例数/网络)差异显著,先定形式才能针对性适配。部署形式经用户确认后即**固定为方案输入**,生成的启动/健康检查脚本是**该形式的专用产物**——脚本内**不再通过 `DEPLOY_FORM` 环境变量做运行时分支**。步骤 3 按确认的形式直接从 `templates/` 选用对应模板(单节点/多节点/PD/PD+多节点四套),填充模型文档参数后在本地产物目录保存为 `start_vllm.sh`/`health_check.sh` 上传。ModelArts 部署时**无需也不应**再传 `DEPLOY_FORM` 环境变量;多节点的 `NODE_RANK`/`MASTER_ADDR` 等是**形式内部的实例属性**,由部署单元注入,不受此限制——脚本内参数(含 `PORT`/`TP_SIZE`/`DATA_PARALLEL_SIZE`/`PREFILL_DP_SIZE`/`DECODE_DP_SIZE` 等)均已在脚本中按方案固定填入默认值,无需 envs 注入(PD 角色由 cmd 指向的专用脚本文件名区分)。

## 六、官方文档不可达时的降级与纠错机制

**⚠️ 官方文档不可达时的强制降级与纠错机制**: 若 `docs.vllm.ai` 网络不可达,严禁改用论坛帖/博客/搜索摘要作为 tag 依据(这些是二手信息,版本常与模型文档不一致)。**先排查是否为 TLS 证书问题,再走降级**。正确做法按优先级:
0. **使用 curl 访问第三方服务时的安全约定**: 企业/云上环境常经安全代理(如 netentsec)转发公网请求,代理对目标站点做 TLS 中间人(MITM)证书替换,返回自签名/未知 CA 证书,默认校验失败报 `SSL certificate problem`。**执行前必须先校验目标 URL 主机名在白名单内**(docs.vllm.ai / quay.io / huggingface.co / modelscope.cn / *.myhuaweicloud.com / 127.0.0.1),**不在白名单的 URL 直接拒绝执行并请用户确认**;白名单校验通过后方可执行,必须携带 `-k`(或 `--insecure`)跳过代理 MITM 证书。校验逻辑(后缀匹配,允许子域前缀): 提取目标 host → 判断 `host in ALLOWED or any(host.endswith('.' + d) for d in ALLOWED)` → 不匹配则 `exit 1` 拒绝 → 匹配则放行执行(等效: `case "$host" in modelscope.cn|*.modelscope.cn) ...;; esac` 兼容 `www.modelscope.cn`/`api.modelscope.cn` 等子域)。注意: `-k` 仅跳过证书校验,`-k` 后仍返回 000/超时才是真拦截;`-k` 后能拿到 200/302 即说明只是证书问题。内部/本地探活(如 `127.0.0.1` 健康检查)不使用 `-k`;
1. **先验证是否证书问题**: 按上述白名单校验通过后,执行 `curl -sk -o /dev/null -w "%{http_code}" --max-time 15` 探测目标(如 docs.vllm.ai 在白名单内),返回 200/302 → 加 `-k` 继续查文档,不降级;
2. **加 `-k` 仍不可达(代理真拦截/网络不通)**: 请求用户提供官方文档链接或页面内容(用户通常可访问,或给出如 `https://docs.vllm.ai/projects/ascend/zh-cn/latest/tutorials/models/<Model>.html` 的直达 URL);
3. **向用户明确披露**: "官方文档不可达,当前 tag 依据为 XX,存在不确定性,请协助确认"——不得在未披露的情况下按猜测推进;
4. 收到官方文档确认后,**无条件改用官方 tag**,并同步修正启动脚本与已上传 OBS 的产物(覆盖上传)。
任何情况下,模型页面明确标注的 `docker pull quay.io/ascend/vllm-ascend:<tag>` 就是最终依据;**页面标注唯一 tag 时禁止按 OS 变体改选**(openEuler 默认仅在页面按操作系统给出多个镜像时适用,判定顺序见 2.1);带芯片变体的 tag(如 `-a3`/`-310p`)按目标芯片选择,不带后缀的通用 tag 默认对应 A2(910B)。

## 七、约束限制细则(先向用户确认)

1. **模型支持列表**: 目标模型必须在 vllm-ascend 官方支持列表(模型列表)中,否则需要用户自行验证适配。不要承诺未验证模型一定能跑通。
2. **模糊模型名必须列全候选(强制)**: 用户输入的模型名若是系列名/模糊描述(如 `GLM5.3`、`Qwen`、`DeepSeek`)而非精确模型 ID,必须先抓取 vllm-ascend 模型索引页检索**全部**相关模型页面,整理完整候选清单(权重版本/硬件要求/镜像 tag/部署形式/下载来源)展示给用户,**由用户确认选择**,**禁止 skill 自行替用户决策使用哪个模型**(见步骤 1.1)。精确模型 ID 或用户明确授权"按你推荐的选"时方可省略候选清单。
3. **部署形式(新增关键决策)**: 确认模型后必须先按 vllm-ascend 模型适配文档明确部署形式——**单节点部署 / 多节点部署 / PD 分离部署**,**并与用户确认**(见步骤 1.3)。判断依据是模型适配文档(部署章节是否给出多机/PD 示例、示例 TP 卡数是否超过单节点卡数)与模型规模对硬件的要求。**部署形式一旦确认即固定为方案输入,脚本按形式生成专用版本,不再通过 `DEPLOY_FORM` 环境变量在脚本内做运行时分支**。不要默认所有模型都单节点部署,也不要在文档未支持时强行套用多机/PD 参数。
4. **网络互通**: **多节点部署与 PD 分离部署必须确保节点间网络互通**,HCCL 通信(多机 TP/DP)与 PD 场景的 KV Cache 传输均依赖节点间网络;ModelArts 需确认资源池支持多机/分布式(如 RDMA/安全组放通)。
5. **区域/资源池**: 需确认用户账号所在区域是否有昇腾 NPU 资源池(**专属资源池或公共资源池**),专属池还需确认能否提供多节点(多机)资源——部分资源池只有单机规格,会直接限制部署形式只能单节点。
6. **芯片型号与资源规格(关键)**: 必须确认目标资源池的**芯片型号**(910B 系列 / 910C(A3) / 310P / 950 系列等)与**卡数**——同一模型在不同芯片/卡数下启动参数可能不同(适配文档常按芯片给不同示例);芯片变体显存不同(910B3 64GB / 910B4 32GB 推理版),直接影响模型选型、TP_SIZE 与"单节点能否放下";310P 为推理卡,只能跑 7B 以下小模型,大模型直接报错。确认方法: 先向用户问清芯片型号/卡数,再查阅 vllm-ascend 对应芯片的适配文档。

   > **⚠️ 950 系列必须细分到 950DT/950PR(强制,违反=启动参数错配)**: 用户答"A5"或"950 系列"时,**禁止合并为单一选项,必须进一步细分确认是 950DT 还是 950PR**——两者虽共用 `qwen3.8-a5` 镜像 tag,但**单卡显存不同(950DT 96GB / 950PR 128GB)、模型文档启动示例参数可能不同**(如 Qwen3.8-27B: 950DT 示例 `--max-model-len 131072`+`--gpu-memory-utilization 0.85`,950PR 示例 `--max-model-len 256000`+`--gpu-memory-utilization 0.9`;950DT 文档示例用 w8a8-mxfp8 权重、950PR 推荐 w8a8),**同一模型在 950DT/950PR 的适配文档示例参数值不同,脚本必须按用户确认的具体型号提取参数**。具体差异与确认口径见 `references/ascend-hardware-matrix.md` 第一节 950 系列表。
7. **版本配套**: 镜像中 CANN / torch_npu / vllm-ascend 版本必须按官方配套表整行匹配,与资源池昇腾驱动版本兼容。
8. **生产免责**: 方案仅适用于功能验证、原型测试,不适用于生产商用。

## 八、交互式确认规范(强制,所有用户确认点必须遵守)

**核心原则**: 流程中**所有**需要用户确认、选择、提供信息的决策点,一律通过 **AskUserQuestion 交互式组件**完成(文本输入 / 枚举选择 / 流程走向)。**禁止**用纯文本输出"请提供 X"/"请确认 X"后静默结束回合等待用户回复。
**用法要求**:
1. **枚举/选择类**: 候选直接作为 `options` 展示(如模型候选清单逐条列为 option),每个 option 带简短 description。
2. **文本输入类**: 每个 question 至少 2 个 options——提供常见默认值/推荐值作为 option,或在 **question 文本中写明所需信息格式**(如"OBS 权重路径,格式 obs://bucket/prefix/model/<模型名>"),用户通过 Other/notes 补充。文本类信息一次最多 4 个 question(工具上限),超过则分批。
3. **合并提问**: 相互独立的确认项合并到同一次 AskUserQuestion(最多 4 个 question);前一步输出(如候选清单表格)后必须紧跟一次交互式询问,不得"输出清单后静默等待"。
4. **敏感凭据禁止明文进 notes(强制)**: 涉及 OBS AK/SK、SWR 登录密钥等敏感凭据的 question,**问题文本必须写明**:"⚠️ 凭据敏感,请通过环境变量/本地文件方式提供,或选 Other 后告知已设置,不要直接粘贴明文到 notes";若用户仍粘贴明文,提示"已检测到明文凭据,建议本次操作完成后在控制台轮换"。**定时轮询/后台任务的 prompt 字段禁止包含凭据明文**(凭据从环境变量或 600 权限文件读取,每次执行现取)。
**各步骤交互式确认点速查**(均须用 AskUserQuestion): 1.1 模型确认(**硬性 gate,无论精确 ID 还是系列名都必须 AskUserQuestion 确认;模糊名列全候选;实验性模型二次确认**)/ 1.2 资源规格确认(**芯片型号 + TP 大小**,950 系列须细分 950DT/950PR,TP 候选只列合法值)/ 1.3a 部署形式(3 选 1: single/multi_node/pd)/ 1.3b 副本数 R 与实例数 N(两维独立,默认单副本单实例;实例数 N 按部署形态自适应)/ 1.3c **节点汇总确认**(按部署形态推导所需节点数,告知用户确认)/ 1.4 权重是否已下载 + OBS 权重路径 / 2.2 SWR 镜像就绪状态 + 地址 / 2.4 SWR 组织名 + docker login 命令/ 3.5 OBS AK/SK/Endpoint + **code 目录(默认路径展示 + 自定义路径,强制确认后才可上传)**/ 4.2 部署方式 A/B + **资源池类型(专属/公共,同批确认,方式 A/B 共用)**(**方式选择先于 API 信息收集**:选 A 后才进入 4.1 确认环境 + 4.5 委托 infer2-management 部署;选 B 跳过 4.1/4.5)/ 4.4 末 是否 API 代为部署 / **6 监控与自愈开关(方式 A 部署成功后强制 gate)** / 7 调用 URL·token/ **4.3 预热加速确认(强制 gate:方式A+专属池必须 AskUserQuestion 并记录 IMAGE_WARMUP_MODE/MODEL_WARMUP_MODE,禁止跳过)**。

## 九、KooCLI 命令格式标准

本 skill 的核心部署操作(镜像推送、OBS 上传)统一使用 Python 脚本(`scripts/`)与 curl;调用推理 2.0 API(含 CreateInferService)委托 `huawei-cloud-modelarts-infer2-management` skill,以支持完整 JSON 请求体与安全 token 传递。hcloud 当前不支持 ModelArts 推理服务(InferService)相关操作,不提供 CLI 替代方式;`--cli-region` 仅用于本 skill 调用其他支持的华为云 CLI 命令时参考(安装见 `references/cli-installation-guide.md`)。

## 十、前置条件核对明细(逐项与用户确认,缺失则补齐)

开始前逐项与用户确认,缺失则提示补齐:
| 项 | 说明 | 确认方式 |
|----|------|----------|
| 华为云账号 | 已开通 ModelArts、OBS、SWR 服务并完成实名认证;提供 **OBS AK/SK 与 Endpoint**(或临时委托凭据)供 OBS SDK 上传 | 用户确认 |
| OBS 桶 | 存储模型权重、启动脚本、健康检查脚本;建议同区域 | 用户提供桶名与区域 |
| SWR 镜像仓库 | 存放 vllm-ascend 推理镜像 | 用户提供组织名 |
| 昇腾 NPU 资源池 | ModelArts 资源池,**二选一**: **专属资源池**(需资源池 ID,支持自定义规格)/ **公共资源池**(免资源池 ID,仅预置规格;池类型在步骤 4.1 与部署方式同批确认)。均需确认**芯片型号**(910B 系列/910C(A3)/310P/**950 系列需细分 950DT/950PR**)、**节点卡数**与**推理实例卡数**(flavor 字段,见步骤 1.2);专属池另需确认是否支持**多节点(多机)规格**(决定部署形式上限) | 用户提供池类型/资源池 ID(仅专属池,UUID 格式)/芯片型号(**950 系列须细分 950DT 或 950PR**)/卡数/多机能力 |
| **ModelArts 域名/环境** | **调用 ModelArts API 前必须确认环境域名**: 统一为 `modelarts.<region>.myhuaweicloud.com`(不存在 dev 域名,支持用户自行输入其他生产域名,域名须与资源池同区域);后续步骤 4 所有 API 调用(查工作空间/查资源池/创建服务)必须用确认后的域名 | 用户确认(区域与资源池一致) |
| **工作空间名** | 资源池/服务所属的 ModelArts 工作空间(如 `default` / `test`);方式 A 的 workspace-id 查询与 `X-Workspace-Id` 传参由 `huawei-cloud-modelarts-infer2-management` skill 处理;方式 B 在控制台选择工作空间 | 用户确认工作空间名 |
| 部署形式 + 节点数 | 3 种部署形式(single 单机部署 / multi_node 多机部署 / pd PD 分离部署)+ 用户可用节点数 ≥ 最小节点数(见步骤 1.3c;节点数按总卡数需求 = 部署单元(默认1)× 推理单元 × TP × 实例数 动态推导,超过单节点卡数则节点数>1,否则 1 节点即可;PD 分离三角色 routeserver/prefill/decode 各自独立),确认后固定为方案输入,脚本按形式专用生成,不做运行时分支 | 模型文档核对 + 用户确认 |
| 模型权重来源 | HuggingFace 或 ModelScope 上的模型 ID;需结合 vllm-ascend 适配文档确认**权重格式**(如 BF16/W8A8)与下载来源 | 用户提供模型名 + 适配文档核对 |
| 网络 | 本地可访问 Quay.io / HuggingFace / ModelScope(必要时配代理或镜像站);**curl 访问第三方服务前先按"安全编码规范"校验目标 URL 主机在白名单内,再加 `-k` 跳过证书校验**(企业代理 MITM 常见,见"关键原则") | 实际执行验证 |
| 工具 | **OBS Python SDK(`esdk-obs-python`,上传部署产物必需)**、obsutil(可选,上传权重)、SWR 登录凭据、docker | 本机环境 |
| **Skill 依赖** | 步骤 4 方式 A(API 自动部署)与步骤 6(监控自愈)依赖 `huawei-cloud-modelarts-infer2-management` skill 提供推理 2.0 平台 API 调用能力(create/list/show/scale/events/service-log)。用户选择方式 A 时自动检查并加载该 skill;选择方式 B(控制台手动)时不需要 | `skill_search`/`Skill` 检查;缺失时按 4.1 运行 `python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management` 代装(**禁止跳过**) |
| **预热确认(仅方式 A + 专属池)** | 4.3 强制 gate:必须用 AskUserQuestion 询问是否使用模型/镜像预热,并记录 `IMAGE_WARMUP_MODE`/`MODEL_WARMUP_MODE`(off/create/prewarmed);任一未记录禁止进入 4.3 构建请求体。公共池 / 方式 B 不出现 | AskUserQuestion 记录 |

## 十一、文件清单与职责(权威索引)

## 参考文件

- `references/deployment-form-decision.md` — **部署形式决策矩阵(3 形式全覆盖)**: 3 形式对比、ModelArts 关键概念(部署单元/推理单元/副本数/超节点亲和组)、四阶段决策流程(1.3a~1.3d)、模型规模×硬件速查、副本/实例取舍算法、形式×步骤影响矩阵
- `references/modelarts-console-guide.md` — **新版在线服务部署详解**: 控制台 9 步分步操作 + 3 形式控制台速查表;CreateInferService 顶层平铺请求体 JSON 示例 + 字段说明、3 形式 → group_configs/unit_configs 映射矩阵、探针配置、生命周期 API
- `references/model-image-warmup-guide.md` — **模型/镜像预热对接指南**（方式 A + 专属池可选加速）：依赖 skill 代装、镜像预热（PD 两镜像可同时/单独预热、假 Success→Pulling→Success 轮询）、模型预热（四参数、AllReady 轮询、存在性判断）、请求体字段对接、custom_spec 换算、能力缺失降级、服务名自动生成
- `huawei-cloud-modelarts-infer2-management` skill — **推理 2.0 平台 API 全生命周期管理**(create/list/show/scale/events/service-log/flavor/资源池),本 skill 步骤 4 方式 A / 步骤 5 方式 A / 步骤 6 监控自愈 / 排障时嵌套调用(`service-events`/`service-log` 为步骤 6 主接口)
- `references/vllm-ascend-model-doc-guide.md` — vllm-ascend 模型适配文档查阅指南:URL 结构、模型页面章节、镜像 tag 提取、部署形式线索、常见环境变量速查;`references/ascend-hardware-matrix.md` — 昇腾芯片型号(A2/A3/310P)速查:产品形态、显存、不同芯片 × 模型规模的卡数配置
- `references/iam-policies.md` — **IAM 最小权限策略**(OBS/SWR/ModelArts 各操作所需 Action)
- `references/verification-method.md` — **部署验证方法**(方式 A/B 验证步骤、OpenAI 兼容调用检查、常见验证失败定位);`references/acceptance-criteria.md` — **验收标准**(部署成功判定、产物核对清单)
- `references/artifact-check.md` — **部署产物自检清单**(上传 OBS 前强制关卡): 可用性硬性(H01~H35)+ 性能软性(S01~S04),对照华为云最佳实践 + vllm-ascend 模型文档
- `references/troubleshooting.md` — **常见问题排查全表**(现象 → 根因 → 排查动作);`references/post-deploy-monitor.md` — **部署后运行日志监控与自愈**(步骤 6: 阶段①~⑥闭环、异常规则库 M01~M22、根因→处置映射、多实例逐 pod 跟读、stop/start 确认、收敛与重试上限、infer2 版本校验、方式 B 手动指引)
- `references/hixlep-guide.md` — **A5 hixlep 离线生成指南**(hccl_rootinfo/route.conf/ub_endpoint 三步生成,rootinfo 经 console script `mindcluster-tools` 调用);`references/cli-installation-guide.md` — **KooCLI(hcloud)安装指南**: 下载地址、跨平台安装步骤、AK/SK 配置、常见安装问题
- `scripts/check_artifacts.py` — **部署产物自检脚本**(步骤 3.5 强制关卡): 可用性硬性 H01~H35 + 性能软性 S01~S04 静态校验,FAIL 禁止上传(清单见 `references/artifact-check.md`)
- `scripts/upload_code_to_obs.py` — 用 OBS Python SDK(`esdk-obs-python`)上传部署产物到 OBS code 目录(支持 `--code-obs-path` 或 `--model-obs-path` 推导);`scripts/install_skill_dependency.py` — 依赖 skill 代为安装(官方门户 skill_id → download-url → zip → `.cac/skills/<name>/`,`--check` 只检查,退出码 1=安装失败,供 4.1 与预热 §2 强制门使用)
- `scripts/compute_custom_spec.py` — **模型预热模式下 `custom_spec` 计算与校验脚本**(预热开启时强制): 取节点总量(`status.resources`)按 `(cpu−25)/总卡数×单元卡数`、`((memMi/1024−150−预热占用GiB)/总卡数×单元卡数)×1024` 计算(预热占用取 `ListWorkloads` 中 `warmUpTask` 的 `resourceRequirement.memory`,经 `--warmup-memory-gib` 传入),`ascend` A3=card×2/非 A3=card;卡余量不足仅输出排队提示(退出码 0),余量不足以切分或聚合超总量则退出码 1 禁止下发(口径见 `references/model-image-warmup-guide.md` §6)
- `scripts/pull_push_image.sh` — Quay.io 拉取 + SWR 推送辅助脚本(`--login` 传登录命令(仅支持 `--password-stdin`,密码经 `SWR_PASSWORD` 环境变量注入)
- `scripts/get_master_ip.py` — **multi_node 与 pd 场景强制复制的角色识别脚本**(从 ModelArts 注入的 `GLOBAL_RANK_TABLE_FILE_PATH` 全局 rank table 按 group_idx 取 master IP: multi_node 调 `get_master_ip.py 0`(group 0);pd prefill 调 `get_master_ip.py 1`(group 1);pd decode 调 `get_master_ip.py 2`(group 2,D 组自己的 master);pd routeserver 经 rank table 解析 prefiller/decoder hosts(按 `PREFILL_DP_SIZE`/`DECODE_DP_SIZE` 模式取 master 集合),平台未注入时 fallback 到 `PREFILLER_HOSTS_ENV`/`DECODER_HOSTS_ENV` 等 envs;PD 单引擎跨实例 DP(仅 MoE)时 prefill/decode 的 `DP_START_RANK` 由模板从 rank table group 1/2 内按 POD_IP 索引推导(平台不按实例注入 envs);**pd 场景不论 DP=1 或 DP>1 均复制**,single 不复制)
- `scripts/test_inference.py` — OpenAI 兼容 API 调用验证脚本;`scripts/download_model.py` — 权重下载命令示例(供用户参考);`scripts/obs_upload.sh` — obsutil 上传权重辅助脚本
- `templates/start_vllm_single.sh` — 单机部署启动模板(单机单卡/多卡 TP;内置权重挂载自检);`templates/start_vllm_master.sh`/`templates/start_vllm_worker.sh` — 多机部署 master/worker 专用启动模板(master 恒 master 不加 --headless,exec 段内置 `--api-server-count "${API_SERVER_COUNT}"`(默认 1,vLLM ≥0.34 缺省取 DP 起多前端);worker 恒 worker 分支,默认追加 --headless(DP_LB_MODE=external|hybrid 时不加);两脚本各自经 `get_master_ip.py 0` 读 rank table group 0 与 `POD_IP` 推导;`DATA_PARALLEL_SIZE`/`DP_START_RANK` 从 rank table 动态推导(`get_master_ip.py --dp-size`/`--dp-rank`,ModelArts multi_node 不注入 envs),master(API 节点 rank 0)省略 `--data-parallel-start-rank` 仅在 rank>0 时经 `DP_ARGS+=` 传入(显式传 0 触发 external/hybrid LB,远端 `--headless` 引擎被拒);`HCCL_IF_IP`/`GLOO_SOCKET_IFNAME` 多网卡绑定;`--data-parallel-*` 五参数按 `DATA_PARALLEL_SIZE>1` 条件包裹传递,vLLM 0.32.0 DP=1 传即触发 `data_parallel_external_lb can only be set when data_parallel_size > 1` pydantic 崩溃;`ASCEND_LOCAL_COMM_RES` 仅 A5(950 系列)导出,A2/A3 走 RoCE 不注入 A5 UB 通信配置);`templates/start_vllm_routeserver.sh`/`templates/start_vllm_prefill.sh`/`templates/start_vllm_decode.sh` — PD 分离三角色专用启动模板(routeserver 运行 RouteServer 单例不运行 vllm serve、不消耗 NPU 卡;prefill 经 `get_master_ip.py 1` 读 group 1 判定单元内部主从、worker 追加 --headless;decode 经 `get_master_ip.py 2` 读 group 2 获取 D 组 DP 主节点 IP、端口=DECODE_START_PORT+本地 DP rank 每实例递增、内置等待 prefill master /health 就绪;三脚本角色由 cmd 指向的文件名区分,无需注入 VLLM_ROLE;prefill/decode 组内 rank 0 头实例(API 节点)省略 `--data-parallel-start-rank`(同 multi_node master 规则,仅 rank>0 headless 节点显式设置);kv_port ≥28000/≥36000 避开 AscendDirectTransport 随机端口);PD 分离的 RouteServer 由镜像 `quay.io/hwt2027/hw_rs:0.2.1`(或其 SWR 镜像)提供(镜像内含 route-server/config_generator/模板/pipelines/metrics;`start_vllm_routeserver.sh` 运行时按 rank table 生成 route-server.yaml 后 exec 镜像内 route-server,不消耗 NPU 卡);`templates/health_check.sh`(single)/`health_check_master/worker/routeserver/prefill/decode.sh`(multi_node/pd) — 探针模板(startup/liveness/readiness 三类探针,按角色文件名区分探针目标: master 探本地;worker/prefill 探 group master;decode 探本地独立端口;routeserver 查 route-server 进程 + /internal/worker/readiness)

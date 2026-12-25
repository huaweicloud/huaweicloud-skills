# 镜像拉取与推送指南(Quay.io → SWR)

> 本文承载 SKILL.md 步骤 2.3 的完整 Docker 拉取/tag/push 命令示例与 `--platform` 报错降级处理(随 API 部署能力委托 infer2-management skill 后独立保留的镜像推送指南)。

## 15. 拉取 Quay.io 镜像并推送 SWR(分支 B-1 完整命令参考)

> SKILL.md 2.3 节只保留要点速览,完整命令示例与本节降级处理在此承载。

```bash
# 1. 拉取 ARM64 架构镜像(以模型文档确认的 tag 为准,示例为 0.23.0;模型专用镜像拉专用 tag)
#    必须带 --platform linux/arm64,昇腾 NPU 节点为 ARM64 架构,拉到 x86 镜像会 exec format error
docker pull --platform linux/arm64 quay.io/ascend/vllm-ascend:v0.23.0

# 2. 校验镜像架构必须为 arm64(强制,失败需重新拉取)
docker inspect quay.io/ascend/vllm-ascend:v0.23.0 | grep -i architecture
#    预期输出: "Architecture": "arm64"
#    若输出 "amd64"/"x86_64" 等非 arm64 架构,删镜像重拉并复查 --platform 参数

# 3. 登录 SWR(使用 SWR 控制台"操作指南"的登录指令,形如)
#    密码经 stdin 注入(不进命令行 argv,不暴露于 ps/proc/history)
export SWR_PASSWORD="<登录密钥>"
docker login -u cn-north-4@<AK> --password-stdin swr.cn-north-4.myhuaweicloud.com

# 4. 打 tag: <region 域名>/<组织>/<镜像名>:<tag>
docker tag quay.io/ascend/vllm-ascend:v0.23.0 \
  swr.cn-north-4.myhuaweicloud.com/<org>/vllm-ascend:v0.23.0

# 5. 推送(同样带 --platform linux/arm64,确保推送的目标镜像架构正确)
docker push --platform linux/arm64 swr.cn-north-4.myhuaweicloud.com/<org>/vllm-ascend:v0.23.0
```

### `--platform` 报错处理(强制,出现报错时按此降级)

若 `docker pull --platform linux/arm64` 报 `unknown flag: --platform` 或 `"--platform" is only supported on a Docker daemon with experimental features enabled`,原因使用的 Docker 版本较旧,或 Docker 守护进程(Daemon)未开启实验特性(Experimental features)。按以下步骤开启后重试:

a. 打开或创建 `/etc/docker/daemon.json` 文件;
b. 添加实验特性配置,在 JSON 文件中加入 `"experimental": true`:
   ```json
   {
     "experimental": true
   }
   ```
c. 执行 `sudo systemctl daemon-reload` 重新加载 systemd 配置;
d. 执行 `sudo systemctl restart docker` 重启 Docker 守护进程;
e. 重启后用 `docker version` 确认 `Server` 段 `Experimental` 字段为 `true`,再重试 `docker pull --platform linux/arm64`。

若重启后仍报错,改用 `docker pull` 不带 `--platform`(默认拉取宿主机同架构镜像,ARM64 宿主机拉到的即为 arm64 镜像),拉取完成后**必须**用 `docker inspect <image> | grep -i architecture` 校验为 `arm64` 后再推送。

- 镜像体积大、Quay.io 拉取慢时可配置代理或国内镜像加速(见 `references/troubleshooting.md` "拉取镜像失败");可用 `docker image inspect <image> | grep -i vllm` 核对镜像内 vllm-ascend 版本与文档一致
- 完成后按 SKILL.md 2.1 分支 B-1 要求将完整地址(`swr.<region>.myhuaweicloud.com/<org>/vllm-ascend:<tag>`)提供给 skill 记录

## 16. 镜像类型识别(非标准 vllm-ascend 镜像)

**⚠️ 镜像类型识别(强制,实验性模型尤其必要)**: 用户提供的镜像可能是**非标准 vllm-ascend 镜像**(团队基于 MindIE/ATB 链路构建,如环境变量含 `ATB_*`/`LCCL_*`、`SOC_VERSION=ascend910b1`、WorkingDir 非 `/vllm-workspace`、自定义 Entrypoint),其**启动方式可能与标准 `vllm serve` 不同**,直接套用本 skill 的 `start_vllm.sh` 可能启动失败。处理: 让用户确认是否标准官方镜像(或仅升级 transformers 的定制)——是则正常推进;否则**披露"该镜像可能不是标准 vllm-ascend 镜像,本 skill 标准脚本可能不兼容"**并询问镜像预期启动方式,必要时改用镜像自带入口。无法确认时请用户在 ARM 节点 `docker run --rm <镜像> bash -c "uname -m && which python && python -c 'import transformers; print(transformers.__version__)'"` 快速验证(排查 exec format error 与 transformers 版本)。**镜像内 vllm/vllm-ascend 版本须记录为部署输入**(首启日志 `vLLM x.y.z` 或 `docker run` 查询)——PD 多实例拓扑语义(非 MoE 引擎强制 dp=1)与混合 Mamba block_size 对齐值均版本相关,tag 与实际版本可能不一致(实测 tag `v0.32.0rc1-a2` 镜像实为 0.23.0 基)。

## 17. SWR 镜像就绪三分支(由 SKILL.md 步骤 2.2 引用)

### 2.1 确认 SWR 镜像就绪状态(部署镜像入口决策点)

**为什么先确认再拉推?** 镜像从 Quay.io 拉取后推送 SWR 是一次性且体积大(数 GB)的操作。用户环境可能已通过其他项目/团队镜像仓完成过该镜像的下载与上传(同一 SWR 镜像可复用,无需重复拉推);反之,若本地网络无法访问 Quay.io,则只能复用已有 SWR 镜像或改用代理。先确认镜像是否已就绪,可避免重复拉推、节省带宽与时间,也避免在用户本地环境做无意义的操作。 **PD 分离额外要求(仅 pd)**: 除 vllm 镜像外须另备 RouteServer 镜像(默认源 `quay.io/hwt2027/hw_rs:0.2.1`);用 AskUserQuestion 询问「已自备 SWR 地址(Other 提供)/ 未就绪由 skill 代从 quay.io 拉取并推送 SWR」,完成后记录方案输入 `ROUTESERVER_SWR_IMAGE_ADDRESS`(供步骤 4 routeserver 单元镜像使用);single/multi_node 不涉及。

1. **用 AskUserQuestion 交互式询问**: 是否已经下载并将 2.0 确认的镜像(`quay.io/ascend/vllm-ascend:<tag>`)上传到租户的 SWR 镜像仓?(options: 已就绪,提供地址 / 未就绪,自行拉推 / 未就绪,由 skill 代拉推)
2. **分支 A — 已就绪(用户已下载并上传)**: 用 AskUserQuestion 收集**完整的 SWR 镜像地址**(文本输入,question 中写明格式 `swr.<region>.myhuaweicloud.com/<组织>/<镜像名>:<tag>`,用户经 Other/notes 填写):
   ```
   swr.<region>.myhuaweicloud.com/<组织>/<镜像名>:<tag>
   ```
   - **校验**: tag 与 2.0 从模型文档确认的 tag 一致;region 与 ModelArts 资源池同区域
   - **⚠️ 镜像类型识别(强制,实验性模型尤其必要)**: 用户提供的镜像可能是**非标准 vllm-ascend 镜像**(团队基于 MindIE/ATB 链路构建,如环境变量含 `ATB_*`/`LCCL_*`、`SOC_VERSION=ascend910b1`、WorkingDir 非 `/vllm-workspace`、自定义 Entrypoint),其**启动方式可能与标准 `vllm serve` 不同**,直接套用本 skill 的 `start_vllm.sh` 可能启动失败。处理: 让用户确认是否标准官方镜像(或仅升级 transformers 的定制)——是则正常推进;否则**披露"该镜像可能不是标准 vllm-ascend 镜像,本 skill 标准脚本可能不兼容"**并询问镜像预期启动方式,必要时改用镜像自带入口。无法确认时请用户在 ARM 节点 `docker run --rm <镜像> bash -c "uname -m && which python && python -c 'import transformers; print(transformers.__version__)'"` 快速验证(排查 exec format error 与 transformers 版本)。**镜像内 vllm/vllm-ascend 版本须记录为部署输入**(首启日志 `vLLM x.y.z` 或 `docker run` 查询)——PD 多实例拓扑语义(非 MoE 引擎强制 dp=1)与混合 Mamba block_size 对齐值均版本相关,tag 与实际版本可能不一致(实测 tag `v0.32.0rc1-a2` 镜像实为 0.23.0 基)。
   - **记录**: 将完整地址记入方案输入 **`SWR_IMAGE_ADDRESS`**,向用户复述确认。后续步骤 4 部署新版在线服务时直接作为模型镜像来源,本步骤不再执行任何拉取/推送
3. **分支 B — 未就绪**: 用 AskUserQuestion 让用户选择处理方式:
   - **B-1 用户自行下载上传**: 用户在自己的环境按 2.3 的拉取与推送命令完成操作;完成后用 AskUserQuestion 收集完整的 SWR 镜像地址,**校验并记录为 `SWR_IMAGE_ADDRESS`**(同分支 A)
   - **B-2 由本 skill 代下载上传**: 按 2.4 执行——用 AskUserQuestion 收集 **SWR 镜像仓名称**与 **docker login 命令**,拉取/推送过程向用户展示进度,完成后返回并记录完整镜像地址
   - **禁止**: 纯文本"请提供 SWR 镜像地址"等待。

## 18. 由 skill 代下载上传(由 SKILL.md 步骤 2.4 引用)

### 2.3 由本 skill 代下载上传镜像(分支 B-2 执行)

适用前提: 本地环境可访问 Quay.io 且已安装 docker;用户已开通 SWR 并在控制台获取过登录指令。

**1. 用 AskUserQuestion 收集用户输入(两个文本项合并为同一次 ≤4 question,禁止纯文本等待)**: ① **SWR 镜像仓名称**(文本输入): 用户提供 SWR **组织名**(如 `my-org`)与**镜像名**(可省略,缺省取源镜像名 `vllm-ascend`);② **docker login 命令**(文本输入): 用户在 SWR 控制台(**组织管理 → 操作指南**)复制的登录指令,形如 `docker login -u cn-north-4@<AK> --password-stdin swr.cn-north-4.myhuaweicloud.com`(密码经 `SWR_PASSWORD` 环境变量 + stdin 注入,**禁止 `-p <密码>` 明文传 argv**)——skill 从该命令解析 SWR **登录域名/region** 与**登录凭据**(用户不便提供命令原文时改为提供 region + AK + 登录密钥)。

**2. 执行拉取与推送(全程展示进度,强制)**: 运行 `scripts/pull_push_image.sh`,入参: 源镜像 `quay.io/ascend/vllm-ascend:<tag>`(2.1 确认)、`--org <SWR组织名>`、`--name <SWR镜像名>`(缺省 vllm-ascend)、`--login "<docker login命令>"`。脚本打印 `[1/4]`~`[4/4]` 步骤标记并透传 docker layer 进度行;执行时设置足够长超时(镜像数 GB,建议 ≥ 30 分钟),**禁止中途打断**,同步转述执行输出。大镜像拉取慢时可配置代理或国内镜像加速,但 **tag 仍以模型文档为准**。

**3. 返回并记录结果**: 脚本完成时打印完整镜像地址(形如 `swr.cn-north-4.myhuaweicloud.com/my-org/vllm-ascend:v0.23.0`),skill 记录为方案输入 **`SWR_IMAGE_ADDRESS`** 并向用户复述确认,供步骤 4 部署使用;**安全提醒**: 提醒用户执行 `docker logout swr.<region>.myhuaweicloud.com` 清理本地登录凭据。

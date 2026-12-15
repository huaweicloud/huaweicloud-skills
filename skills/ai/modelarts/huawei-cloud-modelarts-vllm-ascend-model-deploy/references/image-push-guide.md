# 镜像拉取与推送指南(Quay.io → SWR)

> 本文承载 SKILL.md 步骤 2.2 的完整 Docker 拉取/tag/push 命令示例与 `--platform` 报错降级处理(随 API 部署能力委托 infer2-management skill 后独立保留的镜像推送指南)。

## 15. 拉取 Quay.io 镜像并推送 SWR(分支 B-1 完整命令参考)

> SKILL.md 2.2 节只保留要点速览,完整命令示例与本节降级处理在此承载。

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

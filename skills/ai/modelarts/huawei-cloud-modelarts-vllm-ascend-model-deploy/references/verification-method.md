# 部署验证方法(verification-method)

本文件支撑 SKILL.md 步骤 5/7 的验证流程,覆盖方式 A(API)与方式 B(控制台)两种部署方式的验证步骤、OpenAI 兼容调用验证与验证失败定位(步骤 6 部署后监控与自愈见 `references/post-deploy-monitor.md`)。

## 一、服务就绪验证

| 部署方式 | 就绪验证动作 | 成功判定 |
|---------|-------------|---------|
| 方式 A(API) | 委托 infer2-management skill 的 `show_infer_service` 操作查询服务状态 | `status == RUNNING`;反复重启则查探针配置(见 troubleshooting) |
| 方式 B(控制台) | 在线服务列表页查看服务状态 | 状态为**运行中**;反复重启优先查健康检查启动延迟/失败次数 |

> 状态取值: `DEPLOYING`(部署中)/ `RUNNING`(运行中)/ `STOPPED` / `FAILED`(失败)/ `DELETING` / `UPGRADING` / `CONCERNING`。

## 二、调用端点获取

- 服务详情 `access_address`(公网调用 URL)即为调用端点;**`access_address: null` 时改用 `predict_url[].urls[]` 中 `type=PUBLIC` 的地址**。
- **调用 URL 格式**: `http://{PUBLIC_IP}/v2/infer/{service_id}/v1/chat/completions`(OpenAI 兼容)。
  - 协议必须是 **http**(用 https 报 `400 ModelArts.8910 Request protocol: HTTPS does not match...`);
  - 路径必须带 `/v2/infer/{service_id}` 前缀(裸 IP + `/v1/chat/completions` 报 `404 ModelArts.2836 Path not found`)。

## 三、OpenAI 兼容调用验证(步骤 7)

推荐使用 `scripts/test_inference.py`:

```bash
python scripts/test_inference.py --url http://<PUBLIC_IP>/v2/infer/<service_id>/v1/chat/completions \
    --token <推理token,若配置了推理请求认证> --model <MODEL_NAME> --prompt "你好,请介绍一下你自己"
# 可选: --max-tokens 256 --temperature 0.7
```

**等价调用(Python)**:

```python
import requests
url = "http://<PUBLIC_IP>/v2/infer/<service_id>/v1/chat/completions"
headers = {"Authorization": "Bearer <token>"}   # 仅服务配置了推理请求认证时需要
payload = {"model": "Qwen2.5-7B-Instruct",
           "messages": [{"role": "user", "content": "你好,请介绍一下你自己"}],
           "max_tokens": 256}
resp = requests.post(url, json=payload, headers=headers, timeout=120)
print(resp.json()["choices"][0]["message"]["content"])
```

**成功判定**: 返回 `choices[0].message.content` 有正常文本 → 部署成功。本地联调可用 `http://127.0.0.1:8080/v1/chat/completions` 先验证脚本与参数,再上云。

## 四、验证失败定位速查

| 现象 | 定位方向 |
|------|---------|
| 连接失败/超时 | ① 服务是否 RUNNING;② 调用 URL 协议 http + `/v2/infer/{service_id}` 前缀是否正确;③ 网络到公网 IP 是否可达 |
| `400 ModelArts.8910` | 协议用了 https,服务 protocol=HTTP → 改用 http |
| `404 ModelArts.2836 Path not found` | 路径缺 `/v2/infer/{service_id}` 前缀 |
| 401/403 | 推理请求认证 token 错误/缺失;或 IAM token 失效 |
| `choices` 为空/报模型错误 | ① `--model` 参数与 `served-model-name`(部署的 MODEL_NAME)一致;② 权重/镜像版本是否配套 |
| 服务反复重启 | 健康检查 startup 延迟 60s + 失败次数 300 是否配置;探针路径/端口与启动脚本一致(详见 `references/troubleshooting.md` 首条) |

> 完整排查表见 `references/troubleshooting.md`。

## 五、步骤 5 原文细则(服务就绪与调用端点)

## 步骤 5: 验证服务就绪与获取调用端点(两种方式通用)

**方式 A(API 自动)**: 委托 `huawei-cloud-modelarts-infer2-management` skill 的 `list_infer_services` 操作查询服务列表(拿 service_id);再委托 `show_infer_service` 操作查询服务详情(拿部署状态与调用端点)。**⚠️ show 后逐单元核对 `unit_configs[].files/envs/flavor` 回显与提交请求体一致**(实测服务状态循环期间平台丢失 decode 单元 files 挂载,回显 files 为空时须更新服务配置补齐后再验证)。**⚠️ list 查不到 ≠ 服务不存在**: GetServices(list) 可能不返回 FAILED/DELETING/STOPPING 等非运行态服务,但该服务仍占用资源池卡数;判断是否有同名/旧服务,以**资源池可用卡数**与 create 返回的 `8006`/`8118` 为准,不要因 list 为空就认定可安全创建。

**方式 B(控制台手动)**: 在线服务列表页查看状态,单击服务名进入详情页获取 **"公网调用 URL"**(`access_address`)。

**⚠️ 调用端点(predict_url)**: 服务 `RUNNING` 后 `show` 详情若 `access_address: null`,调用端点位于 **`predict_url[]`** 字段(如 `"predict_url": [{"type": "PUBLIC", "urls": ["100.93.1.22"]}, ...]`)。**调用 URL 格式**: `http://{PUBLIC_IP}/v2/infer/{service_id}/v1/chat/completions`(OpenAI 兼容)。注意: ① 协议必须是 **http**(用 https 报 `400 ModelArts.8910 Request protocol: HTTPS does not match...`);② 路径必须带 `/v2/infer/{service_id}` 前缀(裸 IP + `/v1/chat/completions` 报 `404 ModelArts.2836 Path not found`)。

**通用要点**: 等待状态变为 **`RUNNING`**(部署中 `DEPLOYING`,失败 `FAILED`);若 `access_address` 为 None,改用 `predict_url[].urls[]` 中 `type=PUBLIC` 的地址按上述格式拼接;若反复重启,优先检查探针 startup 延迟与失败次数配置(见常见问题排查"服务反复重启");code 目录(`CODE_OBS_PATH`)通过**文件存储挂载**到容器内 **`/home/ma-user/code/`**,启动/探针命令一律用容器内路径(`bash /home/ma-user/code/start_vllm[_<role>].sh`、`bash /home/ma-user/code/health_check[_<role>].sh startup`),脚本内引用同目录文件用 `$(dirname "$0")` 相对定位。

## 六、步骤 7 原文细则(调用验证)

## 步骤 7: 调用服务验证

服务就绪后,通过 OpenAI 兼容 API 验证(脚本: `scripts/test_inference.py`)。**调用端点自动从步骤 5 获取(`access_address` 为 null 时为 `http://{PUBLIC_IP}/v2/infer/{service_id}/v1/chat/completions`);若服务配置了推理请求认证,用 AskUserQuestion 交互式收集推理 token(文本输入,question 中写明格式)**:

```bash
python scripts/test_inference.py --url https://<modelarts-inference-endpoint>/v1/chat/completions \
    --token <token> --model <MODEL_NAME> --prompt "你好,请介绍一下你自己"
# 可选参数: --max-tokens 256 --temperature 0.7
```

**验证要点**: 返回 `choices[0].message.content` 有正常文本 → 部署成功;本地联调可用 `http://127.0.0.1:8080/v1/chat/completions` 先验证脚本与参数,再上云。**完整调用逻辑见 `references/verification-method.md`**(OpenAI 兼容调用示例、认证处理、验证失败定位)。

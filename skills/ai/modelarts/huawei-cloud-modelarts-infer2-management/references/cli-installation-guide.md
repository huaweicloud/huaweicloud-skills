# 安装指南（KooCLI / Python 依赖）

## 1. Python 依赖
```bash
# 基础（Bearer Token 通道）
pip install requests

# AK/SK 签名通道需要 SDK core（用于 SDK-HMAC-SHA256 签名）
pip install huaweicloudsdkcore

# 可选：SDK modelarts（api_catalog.json 的数据来源，运行时不强制）
# pip install huaweicloudsdkmodelarts
```

## 2. KooCLI（hcloud）—— LTS 日志查询需要
- 官方安装指引：https://support.huaweicloud.com/qs-hcli/hcli_02_003.html
- 安装后确认：`hcloud version`
- 凭据由用户在会외自行配置（**不要**在 agent 会话里 `hcloud configure set` 传 AK/SK）：
  ```bash
  hcloud configure list          # 仅查看是否存在 profile（不打印密钥）
  ```
- 关键：KooCLI 参数必须是 `--key=value`（等号）格式，例如 `--cli-region=cn-southwest-2`。

## 3. 区域与 project_id
- endpoint 默认按 region 推导：`https://modelarts.<region>.myhuaweicloud.com`（也可 `--endpoint` 显式指定）。
- project_id：多数接口必需。可用 `hcloud IAM KeystoneListProjects --cli-region=<region>` 按 region/name 匹配获取。

## 4. 快速自检
```bash
cd scripts
python3 infer_api.py list-ops | head        # 应列出 56 个接口
python3 infer_api.py --dryrun --region <region> --project-id <PID> call list_infer_services
```

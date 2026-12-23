# Verification Method 验证方法 — huawei-cloud-aics-cluster-management

> 本文是 QA 口径下的完整验证方法：规范合规验证、功能测试、测试用例清单、验证流程与验证清单。
> This document is the complete verification method for the QA stage.

## 1. 规范合规验证 / Specification Compliance Verification

```bash
# run from the repository root
cd "$(git rev-parse --show-toplevel)"
bash skills/devtools/common/huawei-cloud-skill-creator/scripts/validate-skill.sh \
  -s skills/computing/aics/huawei-cloud-aics-cluster-management
```

Expected: `FAIL=0`; one directory-depth `WARN` for `skills/{category}/{subcategory}/{skill}`
is the repository's existing category layout and is not a defect.

**中文对照**：本仓库的通用校验器位于
`skills/devtools/common/huawei-cloud-skill-creator/scripts/validate-skill.sh`，用 `-s <仓库相对路径>`
指定技能目录。期望 `FAIL=0`；`skills/computing/aics/<skill>` 的类目目录层级 `WARN` 属仓库既有形态。

### 1.1 结构 / Structure

| Item 项 | Expected 期望 |
|---|---|
| `SKILL.md` | 存在且唯一 |
| `scripts/huawei-cloud.py` | operation 调度器，`100755` |
| `scripts/aics_sdk_fallback.py` | L2 SDK 适配器 |
| `scripts/aics_request.py` | L1/L2/L3 共用的请求体合并与 `metadata` / `tags` 数组化规则 |
| `scripts/ensure_cli.sh` | `skill-quality-cli` 显式 opt-in 引导；默认不联网、不阻塞 |
| `references/` | `aics-api-guide.md`、`aics-parameters.md`、`iam-policies.md`、`cli-installation-guide.md`、`troubleshooting.md`、`verification-method.md`、`acceptance-criteria.md`、`dataflow-diagram.md` |
| `templates/test-vars.json` | 冒烟用例清单 |

### 1.2 Frontmatter / Frontmatter 元数据

| Field 字段 | Rule 规则 |
|---|---|
| `name` | 与目录名 `huawei-cloud-aics-cluster-management` 完全一致 |
| `description` | 非空；含中英文触发词 |
| `version` | **不得出现** |
| `tags` | 建议保留 |

### 1.3 章节 / Required Sections

`SKILL.md` 必须包含：Overview / Prerequisites / Workflow / Core Commands /
Parameter Confirmation / Edge Cases / Best Practices / Verification Method / Reference Documents。

### 1.4 体积与文件数 / Size and File Count

| Metric 指标 | Limit 上限 |
|---|---|
| `SKILL.md` lines | ≤ 500 |
| Package size | ≤ 40 MB |
| File count | ≤ 30 |

## 2. 功能测试 / Functional Testing

```bash
cd skills/computing/aics/huawei-cloud-aics-cluster-management
python3 scripts/huawei-cloud.py --list-operations          # registry
python3 scripts/huawei-cloud.py ListClusters --region cn-north-4   # L1
AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters --region cn-north-4  # L2 or L3
AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters --region cn-north-4 --project-id <id>  # L3
```

**中文对照**：`--list-operations` 的数量必须等于 13。L1 失败只看输出标记；L2 在 SDK 可用时进入，
L3 在 SDK 缺失或失败时进入，`source` 标注实际层级。每层只尝试一次，失败即终态。

## 3. 测试用例清单 / Test Cases

| ID | 场景 | 命令 | 期望 | 类型 |
|---|---|---|---|---|
| TC-01 | operation registry | `python3 scripts/huawei-cloud.py --list-operations` | rc=0, data.count=13 | functional |
| TC-02 | cluster list | `python3 scripts/huawei-cloud.py ListClusters limit=20 --region cn-north-4` | unified contract returned | functional |
| TC-03 | create without a confirm token | `python3 scripts/huawei-cloud.py CreateCluster name=demo availability_zone_id=cn-north-4a --region cn-north-4` | status=confirm_required, data.api_calls=0 | confirm-gate |
| TC-04 | confirm token replay | `python3 scripts/huawei-cloud.py CreateCluster name=demo --confirm-token <old-token> --region cn-north-4` | error_code unknown_or_used_confirm_token or confirm_token_parameters_mismatch | negative |
| TC-05 | missing path parameter | `python3 scripts/huawei-cloud.py ShowCluster` | rc=2, error_code=missing_required_path_parameter, source=none | negative |
| TC-06 | forced L1 fallback | `AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4` | source is sdk or api | fallback |
| TC-07 | profile credential fallback | `env -u HUAWEICLOUD_SDK_AK -u HUAWEICLOUD_SDK_SK python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4 --timeout 3` | no credentials_missing; no AK/SK echoed | functional |
| TC-08 | no profile still returns credentials_missing | `env -u HUAWEICLOUD_SDK_AK -u HUAWEICLOUD_SDK_SK HCLOUD_CONFIG_PATH=/nonexistent/config.json python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4` | status=error, error_code=credentials_missing, source=none | negative |
| TC-09 | delete confirm gate relays to the user | `python3 scripts/huawei-cloud.py DeleteCluster cluster_id=<cluster-id> --region cn-north-4` | status=confirm_required, data.human_confirmation_required=true, confirm_prompt contains IRREVERSIBLE:, data.api_calls=0 | confirm-gate |
| TC-10 | failure is final (no retry) | `AICS_HCLOUD_BIN=/nonexistent/hcloud AICS_ENDPOINT=unreachable.invalid python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4 --timeout 3` | error.layers has cli/sdk/api exactly once | edge |
| TC-11 | no region returns region_required | `python3 scripts/huawei-cloud.py ListClusters` | status=region_required, data.options are samples (options_are_examples=true), source=none, zero API calls | functional |
| TC-12 | TLS skip goes through the confirm gate | `python3 scripts/huawei-cloud.py ListClusters --region cn-north-4 --no-verify-ssl` | status=confirm_required, data.insecure_tls=true, api_calls=0 | functional |
| TC-13 | malformed --body-json fails before the confirm gate | `python3 scripts/huawei-cloud.py CreateCluster --region cn-north-4 --body-json not-json; test $? -eq 2` | rc=2, error_code=invalid_body_json, source=none | negative |
| TC-14 | missing project id is reported, not sent as `{project_id}` | `env -u AICS_PROJECT_ID HCLOUD_CONFIG_PATH=/nonexistent/config.json AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4 --timeout 3` | error.layers sdk = project_id_missing; no literal `{project_id}` request | negative |
| TC-15 | list key `configs` is rendered | `python3 -c "import importlib.util as u; s=u.spec_from_file_location('hc','scripts/huawei-cloud.py'); m=u.module_from_spec(s); s.loader.exec_module(m); print(m._list_items({'configs':[{'name':'a'}]}))"` | prints `[{'name': 'a'}]` | functional |
| TC-16 | L1 body operation goes through `--cli-jsonInput` | `python3 -c 'import importlib.util as u,json; s=u.spec_from_file_location("hc","scripts/huawei-cloud.py"); m=u.module_from_spec(s); s.loader.exec_module(m); print(json.dumps(m._cli_request_plan(m._lookup_operation("CreateHypernode"),{"count":1,"root_volume":{"size":120},"metadata":{"o":"t"}},"cn-north-4","pid","")[0],sort_keys=True))'` | `{"body": {"count": 1, "metadata": [{"key": "o", "value": "t"}], "root_volume": {"size": 120}}, "path": {"project_id": "pid"}}` | functional |
| TC-17 | `metadata` object becomes an array at L3 | `python3 -c 'import importlib.util as u; s=u.spec_from_file_location("hc","scripts/huawei-cloud.py"); m=u.module_from_spec(s); s.loader.exec_module(m); print(m._build_request(m._lookup_operation("CreateHypernode"),{"metadata":{"o":"t"}},"pid","")[2])'` | prints `{'metadata': [{'key': 'o', 'value': 't'}]}` | functional |
| TC-18 | any commercial region is accepted (no allow-list) | `env -u HUAWEICLOUD_SDK_AK -u HUAWEICLOUD_SDK_SK HCLOUD_CONFIG_PATH=/nonexistent/config.json AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-southwest-2 --timeout 3` | no invalid_region / no region whitelist rejection; the call proceeds (credential/layer checks run) | functional |
| TC-19 | malformed region fails before any API call | `python3 scripts/huawei-cloud.py ListClusters --region "cn north 4"` | rc=1, error_code=invalid_region, source=none, data.api_calls=0 | negative |

**中文对照**：`negative` / `confirm-gate` / `edge` 用例只验证错误处理与门控，不作为功能正例。
`templates/test-vars.json` 与本节使用同一份 TC 编号与命令。

## 4. 验证流程 / Verification Flow

1. 规范合规 — 仓库根目录跑 `validate-skill.sh`。
2. 静态操作数 — `--list-operations` 数量 = 13，与其它 AICS Skill 操作集无交集。
3. 三级功能测试 — CLI / SDK / 裸 API，确认 `source` 随层级变化。
4. 异常分支 — 缺参、缺区域、非法 body、确认门、token 重放各跑一次。
5. 证据留档 — 命令、时间与 `source` 写入验证记录，交 QA 复核。

## 5. 验证清单 / Verification Checklist

- [ ] `validate-skill.sh` FAIL=0。
- [ ] `name` 与目录一致、`description` 含中英文触发词、无 `version` 字段。
- [ ] 九个章节齐全。
- [ ] `SKILL.md` ≤ 500 行、整包 ≤ 40 MB、文件数 ≤ 30。
- [ ] `--list-operations` 数量 = 13。
- [ ] CLI / SDK / API 三层各验证一次，`source` 标识正确。
- [ ] 负向用例退出码非 0、错误码可读、输出无 AK/SK 明文。
- [ ] `delete` / `irreversible` 的提示带 `IRREVERSIBLE:` 与 `data.human_confirmation_required=true`。
- [ ] 失败不重试：`error.layers` 中 `cli` / `sdk` / `api` 各只出现一次。
- [ ] 三处测试用例（本节、`SKILL.md`、`templates/test-vars.json`）TC 编号一致。

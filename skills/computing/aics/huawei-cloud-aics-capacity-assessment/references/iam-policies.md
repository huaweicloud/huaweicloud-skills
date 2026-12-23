# IAM Policies — huawei-cloud-aics-capacity-assessment

Use least privilege: grant only the actions this skill actually calls. The action names below follow
the `aics:<Operation>` convention and must be confirmed against the target environment's IAM policy
schema before production use.

## Operations in this skill 本 Skill 包含的操作

- `aics:ListCapacityEvaluation`
- `aics:ListHyperGroupCapacityEvaluation`
- `aics:ListClusterCapacityEvaluation`
- `aics:ListNodeTypes`
- `aics:ShowNodeType`
- `aics:ListHypernodeTypes`
- `aics:ShowHypernodeType`
- `aics:ListFeatureConfigs`
- `aics:ListImages`
- `aics:ListImageHypernodeTypeFamilies`
- `aics:ListImageNodeTypes`
- `aics:ListSoftware`

**中文对照**：按最小权限原则，只授予本 Skill 实际调用的 Action。下列 Action 名遵循
`aics:<Operation>` 约定，投产前需与目标环境的 IAM 策略模型核对。

## Read-only baseline 只读最小权限基线

For inspection-only usage, grant only the `List*`/`Show*` actions above. Write and batch actions
require the corresponding action plus any dependent resource permissions (for example EIP or EVS
permissions when attaching a volume or binding an EIP).

**中文对照**：只做巡检/查询时，仅授予上表中的 `List*` / `Show*` Action。写操作与批量操作还需其依赖的
资源权限（例如挂载卷需要 EVS 权限、绑定 EIP 需要 EIP 权限）。

## Risk classes present in this skill 本 Skill 涉及的风险等级

none

Never embed AK/SK in policy files, scripts or command lines. Use the platform's agency or temporary
credential mechanism for automation.

**中文对照**：本 Skill 涉及的风险等级为：只读，无需确认。绝不把 AK/SK 写进策略文件、脚本或命令行；自动化请
使用委托或临时凭证机制。

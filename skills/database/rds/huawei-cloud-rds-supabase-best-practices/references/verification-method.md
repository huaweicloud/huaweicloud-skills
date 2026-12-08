# 验证方法（verification-method.md）

> 何时读：技能合入 PR 前的验证；任何规则文件更新后的复核；触发质量存疑（该触发没触发、不该触发误触发）时。

## 1. 概述

本技能是**只读规则库型技能**（纯知识包：SKILL.md 路由 + `references/` 9 个分类规则文件，共 35 条规则；无脚本、无 MCP、无 KooCLI、无凭证），验证体系对应规范三级验证并落地为「结构验证 → 触发验证 → 规则应用验证」。三级全部通过才视为验证完成。

## 2. 第一级：结构验证（静态，机械可查）

首选仓库工具链（与 PR 门禁一致）：

```bash
bash skills/devtools/common/huawei-cloud-skill-creator/scripts/validate-skill.sh skills/database/rds/huawei-cloud-rds-supabase-best-practices
python3 skills/devtools/common/huawei-cloud-skill-creator/scripts/yaml-check-frontmatter.py   # 在技能目录下运行
```

逐项判据：

| # | 检查项 | 方法 | 成功标准 |
|---|---|---|---|
| V1.1 | 包结构 | 清点目录 | 仅 `SKILL.md` + `references/`；无 README/INSTALL/LICENSE 等非规范文件 |
| V1.2 | 文件数与体积 | `find . -type f \| wc -l` | ≤ 30 个文件（仓库校验器口径，严于规范 40）；单文件 ≤ 5MB |
| V1.3 | 扩展名白名单 | 逐文件检查后缀 | 全部 `.md`（白名单内） |
| V1.4 | 命名 | 逐文件检查 | 目录名 = frontmatter `name`；文件全部小写 kebab-case |
| V1.5 | Frontmatter 可解析 | `yaml.safe_load` 解析 SKILL.md | 解析成功；description 全英文、≤ 1024 字符；tags ≤ 5；**无 version 字段**（仓库规范 v1.0 要求新技能不带） |
| V1.6 | 行数 | `wc -l SKILL.md` | < 500 行 |
| V1.7 | 引用一致性 | SKILL.md 索引逐条对照目录 | 索引中每个文件都存在；references 无孤儿文件、无死链 |
| V1.8 | 一级标题 | 逐分类文件检查 | 每个文件以 `# 标题` 开头且与文件名语义一致；每条规则为 `## 规则标题` 小节 |
| V1.9 | 正文语言 | SKILL.md 全文 | 全英文（含 frontmatter description，触发词英文覆盖） |
| V1.10 | 规则完整性 | 统计 9 个分类文件的 `##` 规则小节 | 恒为 35 条；分类规则数 5/4/3/6/4/4/3/2/4 |

## 3. 第二级：触发验证（description 质量）

构造「应触发 / 不应触发」评估查询集（各约 10 条，含近失用例），装入任一 Agent 宿主后测触发率：

| # | 查询集 | 示例 | 期望 |
|---|---|---|---|
| V2.1 | 应触发（schema 类） | "帮我设计订单表结构，每天百万行写入" / "create table column types" | 触发本技能 |
| V2.2 | 应触发（诊断类） | "这条关联查询越来越慢，帮我优化" / "connection exhausted" | 触发本技能 |
| V2.3 | 应触发（RLS 类） | "给多租户表写 RLS 策略" / "tenant isolation policy" | 触发本技能 |
| V2.4 | 不应触发（实例运维） | "重启 RDS 实例" / "修改备份策略" | 不触发（属实例运维技能） |
| V2.5 | 不应触发（MCP 安装） | "安装配置 mcp-huaweicloud 服务器" | 不触发（本技能无运行时组件） |

判定：应触发命中率 ≥ 90%、不应触发误触率 = 0%；未达标则迭代 description（保持五要素与 ≤ 1024 字符）。

## 4. 第三级：规则应用验证（功能，行为级）

在宿主中给代表性 SQL 任务，检查 Agent 是否**先加载对应分类文件、再按 Correct 模式产出 SQL**：

| # | 任务 | 判据（Agent 产出应满足） |
|---|---|---|
| V3.1 | 设计高频写入表 | 主键选型遵循 query/schema 规则；列类型 text/timestamptz/numeric（schema-design.md） |
| V3.2 | 优化慢关联查询 | 先查 query-performance.md / monitoring-diagnostics.md，产出条件索引而非裸建议 |
| V3.3 | 写多租户 RLS | 身份判定优先 `auth.uid()` 且包 `(select ...)`（rds-deployment.md）；存量缺 helper 的实例走 claims 回退或 bootstrap；psql/MCP 直连下 `auth.uid()` 为 NULL 属预期（GUC 仅 PostgREST 设置） |
| V3.4 | 深分页任务 | 产出 keyset 分页（data-access-patterns.md），而非 OFFSET |
| V3.5 | 参数调整任务 | 指引走 RDS 参数模板通道（rds-deployment.md），而非 `ALTER SYSTEM` |

## 5. ✅/❌ 正误对比

- ✅ 每次改动后跑第一级全部机械检查 + 抽样跑 V2/V3
- ❌ 只看文件都在就认为通过（漏掉索引一致性 = 规则永远不会被路由到）
- ❌ 为测触发把 description 塞满关键词超 1024 字符（违反硬规则）

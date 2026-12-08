# 验收标准（acceptance-criteria.md）

> 何时读：技能包发版、合入 PR 前的最终验收；评审者核对规则库型技能质量门槛时。

## 1. 概述

本清单针对**只读规则库型技能**（知识包：SKILL.md 路由 + `references/` 9 个分类规则文件共 35 条规则，无脚本、无 MCP、无 KooCLI）的验收标准。逐项核对，全部通过才可合入。

## 2. 结构验收

- [ ] 技能包含 SKILL.md 与 references/；无 scripts/templates/demo（本技能不需要）与 README/INSTALL/LICENSE 等非规范文件；包内 13 个文件
- [ ] 目录位于 `skills/database/rds/<skill-name>/`，包目录名 = frontmatter `name`
- [ ] Frontmatter 通过 `yaml.safe_load`；description 块标量、全英文、深度提炼（五要素 + Use when / Triggers include / Not for 边界）、≤ 1024 字符；tags ≤ 5；**无 version 字段**（新建技能）
- [ ] SKILL.md < 500 行、正文英文；references 中英文皆可（本库为英文）
- [ ] 技能包文件数 ≤ 30（仓库校验器口径）、单文件 ≤ 5MB；扩展名全部在白名单内
- [ ] 文件全部小写 kebab-case；SKILL.md 引用为相对路径一级深度且指明何时加载
- [ ] 索引一致：SKILL.md 症状索引 35 行全部路由到 9 个分类文件，无孤儿文件、无死链
- [ ] references 具备 iam-policies.md（零 IAM 依赖边界声明）、verification-method.md 与 acceptance-criteria.md（cli-installation-guide 按纯知识形态豁免：无 CLI）
- [ ] 仓库工具链全绿：validate-skill.sh 0 FAIL；yaml-check-frontmatter.py OK

## 3. 内容验收

- [ ] 概述含架构文字说明（两层渐进式披露）+ 典型用例 3-5 个
- [ ] 正文章节顺序遵循规范 11 节（概述/边界/Gotchas/前置条件/工作流/核心命令/参数确认/输出格式/验证/最佳实践/参考文档/注意事项）
- [ ] 9 个分类文件：`# 分类标题` 开头与文件名语义一致；每条规则为 `## 规则标题` 小节，带 Impact 元数据行、Incorrect/Correct 对照、量化收益、出处引用
- [ ] 35 条规则数恒定（5/4/3/6/4/4/3/2/4），规则内容与上游 supabase/agent-skills 适配版逐字一致
- [ ] 部署 Gotchas 集中在 SKILL.md 靠前位置（auth.uid() NULL 陷阱、ALTER SYSTEM 无权限等反直觉事实）
- [ ] description 遵循四原则：祈使句、意图优先、明确边界（含 Not for）、触发词英文覆盖且无中英重复

## 4. 安全验收（MUST，一票否决）

- [ ] 全包 grep 无 AK/SK/密码明文（规则库本身零凭证、零执行）
- [ ] 无任何"在对话中输入凭证"的指引；无命令执行面（核心命令节仅含规则检索 grep/ls）
- [ ] 只读承诺成立：SKILL.md 明确不执行云操作、不绑定 MCP/KooCLI
- [ ] 规则文件中的外部文档链接仅为出处引用，不构成执行指令

## 5. 质量验收

- [ ] verification-method.md 三级验证（结构/触发/规则应用）可执行且当前全部通过
- [ ] 触发评估：应触发 ≥ 90% 命中、不应触发 0 误触（各约 10 条查询集）
- [ ] 与上游 supabase/agent-skills（commit c9be0e9, MIT）的适配与扩展在 Notes 中如实署名

## 6. 验收执行顺序

1. 结构验收（机械检查：工具链 + yaml 解析、行数、文件数、扩展名、命名、索引一致性）
2. 内容验收（人工对照章节与规则格式契约）
3. 安全验收（一票否决项）
4. 质量验收 + verification-method.md 三级验证记录

## 7. ✅/❌ 正误对比

- ✅ 验收记录附证据（工具链输出、触发命中率、代表性任务的规则应用判据）
- ❌ 「文件都在就算过」——结构存在 ≠ 索引可达、触发可靠、规则被遵循
- ❌ 用触发率换 description 超长（≤ 1024 字符是硬规则，不可交换）

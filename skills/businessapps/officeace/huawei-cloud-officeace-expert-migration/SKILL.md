---
name: huawei-cloud-officeace-expert-migration
version: 1.8.4
description: "把 桌面专家平台、千问办公（QwenWork）或百度搭子（DuMate）的专家、专家团/专家套件迁移成 OfficeAce 可用的专家卡、技能目录与专家团时使用。**强制第一步**：执行任何迁移动作前必须先问用户「这次迁移是跨机器的吗？」，得到答复前禁止运行任何迁移器的 --install（1.6.0 起 migrate.py / migrate_desktop.py / migrate_suite.py 三者共用脚本级闸门 migration_gate.py，直接调用子迁移器同样被拦截；跨机器时指导用户先把专家包传到本机再按路径迁移）。**1.8.0 起迁移前自动探测本机 OfficeAce 真实目录结构并回填**：`migrate.py` 入口会先从多处证据（known-project-roots.json、启动日志 projectRoot、常见安装位、环境变量）探测安装根，识别技能库目录与运行配置来源（`provider-profiles.json` v3 / `model.json`），写入 skill 目录下的 `env-resolved.json`（占位符回填位置），所有迁移器与校验脚本据此定位，彻底修掉旧版「自检全绿但重启 OfficeAce 失败」的路径错位。**1.8.4 纠正技能库判据（关键）**：`<app-root>/office-claw-skills` 是应用内置只读技能目录、不是迁移写入目标；真正的应用技能库是注册文件（capabilities/installed-skills）所在的 `.office-claw/skills`（应用 watcher 实际扫描），探测改以该判据优先，避免写进内置目录导致应用读不到。探测不到安装根时用 `--app-root` 显式指定、`--refresh-env` 强制重探。1.8.1 再补四处残留写死：本地 API 地址随环境回填（不再写死 3004）、预演 staging 跟随 `--officeace-home`、校验告警里的 skill 路径改占位符、无可用模型组合时打可见告警而非静默猜值。**1.8.2 修运行配置判据回归**：v3 的 `providers[]` 只是候选清单，须按 `bootstrapBindings.enabled` / `activeProfileId` 过滤出真正启用的 provider；运行配置以本机存量专家实际在用的组合为权威基准（应用自己写的、正在正常运行的卡），不再用静态白名单把 `huawei-maas` 之类历史别名判非法、进而误选未绑定的 `claude/claude-opus-4-6[1m]`；新增 `cold_precheck.py` 冷启动预检并在安装后自动运行，不依赖运行态 API，按应用冷加载口径扫全部注册 JSON。**1.8.3 修 catalog.json 结构导致的重启失败**：`user-catalogs/catalog.json` 必须含可迭代的 `breeds` 数组，残缺的 experts-only 格式会让应用启动主流程 Ko() 抛 `TypeError: g.breeds is not iterable`、api 进程 exit 1（迁移当场请求级 500 被捕获故正常，重启才致命）；迁移器写 catalog 时用完整骨架初始化并就地修复已写坏的文件，`cold_precheck.py` / `verify_install.py` 增加 breeds/roster 结构硬校验。**1.8.4 合并官方 1.7.7 的 `repair_catalog.py`**（已坏机器一次性急救：默认只读体检、`--fix` 先备份再原子写补齐四键，走统一环境探测定位 user-catalogs）。**支持一句话迁移**：用户说「把 X 迁过来 / 把这个专家团装到 OfficeAce」时，用 `<skill目录>/scripts/migrate.py` 一个命令自动定位源包、识别平台、选迁移器、装完自检并自动同步应用镜像目录，不需要用户给路径或指定脚本。覆盖格式识别、字段映射、技能正文改写、专家卡/团队注册、头像落地、安装与十一项校验全流程。1.2.0 起以「迁移完即可用」为验收线：人设取全文、技能按角色分工、脚本改绝对路径、运行配置取自本机 model.json、主理人与成员全部进专家目录，装完直接派任务即可跑。触发词：迁移专家、迁移专家团、专家套件迁移、套件移植、把套件装到 OfficeAce、把这个专家迁过来、帮我把专家团搬过去、专家包转换、plugin 转 expert、qwenwork 套件、dumate 套件、desktop 专家、desktop 专家团、有哪些专家可以迁、专家卡不存在、专家列表里没有、主理人出错、专家团跑不起来、成员人设一样、技能加载不到、专家头像乱码、头像不显示、头像是一块纯色、换专家头像、镜像不同步、改了技能没生效。"
---

# ⛔ 铁律 0（先于一切）：迁移前必须弹框确认是否跨机器

收到任何迁移请求后，**在执行定位/安装等任何动作之前**，**调用 ask_user_question 工具弹框**向用户提问（不要纯文本打断对话，也不要自己判断源包位置代替用户）：「这次迁移是跨机器的吗？（即专家源包不在本机，需要先从别的机器把专家文件包传到这台电脑）」
- 选「跨机器」→ 指导用户把整个专家套件文件夹传到本机（推荐 `~/.office-claw/.staging/`），等给出本地路径后 `migrate.py --source <路径> --install --confirm-local <nonce>`；源包未落地禁止安装。
- 选「不跨机器」→ 直接按名称走统一入口迁移。
- 未回答 → 只提醒一次，绝不默认本机直接迁移。本确认必须用户可见，不得静默跳过。
**脚本级强制（1.6.0 下沉为公共模块）**：闸门由 `scripts/migration_gate.py` 统一实现，`migrate.py` / `migrate_desktop.py` / `migrate_suite.py` 三个入口共用——**直接调用子迁移器的 `--install` 同样被拦截**（exit 4，stderr 输出 `[GATE-CROSS-MACHINE]`），不存在旁路。收到该错误时，正是要弹框提问的信号。闸门为**票据+冷却**机制：拦截输出会给出一枚 nonce 票据（携带会话标识，多会话并发不误用），你必须**调用 ask_user_question 工具弹框**把跨机器问题提给用户；用户答复后，带 `--confirm-local <nonce>` 重跑。距拦截不足冷却秒数会被以「确认时间过短」拒绝——默认 90 秒，可用 `--gate-cooldown <秒>` 或环境变量 `ESM_GATE_COOLDOWN` 调整。migrate.py 确认通过后写入 10 分钟、绑定当前进程的 confirmed 标记，同进程转调子迁移器时凭标记放行、不重复提问；此后任何新的独立安装进程（pid 不同）都重新拦截弹框——**每一次安装都要确认，确认过一次不放行后续所有安装**；确认时票据即被消费，旧票据不可重放。

---

# 铁律 0.5（1.8.0）：迁移前先让入口探测环境并回填，不要手工写死路径

`migrate.py` 入口在任何定位/安装动作前会**自动**跑 `scripts/env_config.py`：探测本机 OfficeAce 的
真实安装根、技能库目录、配置来源，结果写入本 skill 目录下的 `env-resolved.json`（占位符回填位置），
下游所有迁移器与校验脚本都读它。这一步是 1.8.0 的核心，用来根治 1.7.x「写入端与自检端共用同一套
写死旧路径 → 自检全绿、应用重启却读不到 → 启动失败」的坑。

- **正常情况不用管**：一句话入口会自动探测并回填， stderr 里会打印 `[env] 已探测：布局=… 安装根=… 技能库=… 配置=…`。
- **探测不到安装根**（stderr 出现 `[env] 警告：未找到可信 OfficeAce 安装根`）：
  先让用户确认 OfficeAce 的安装目录，再加 `--app-root "<安装目录>"` 重跑；不要凭猜测写路径。
- **换了 OfficeAce 版本 / 搬过安装目录**后迁移：加 `--refresh-env` 强制重探，覆盖旧的 `env-resolved.json`。
- **想单独看探测结果/排查**：`python <skill目录>/scripts/env_config.py`（加 `--json` 取机器可读结果，`--print` 只查不写盘）。
- **回退保障**：`env-resolved.json` 不存在或字段缺失时，各脚本自动回退到 1.7.x 旧路径逻辑，不会因探测失败而卡死。
- **本文命令里的 `<SKILL_DIR>`**：指本 skill 实际安装目录（1.8.0 起可能在 `~/.office-claw/skills/` 或 `<安装根>/office-claw-skills/` 下，取决于版本）；用 `python <SKILL_DIR>/scripts/env_config.py` 可打印它的位置，不要照抄某个写死路径。

> 两类真实差异（1.8.0 起已由探测覆盖，不要再手工补）：
> 1. 新版 OfficeAce（实测 build 1.9.0）技能库在 `<安装根>/office-claw-skills`，**不是** `.office-claw/skills`；
> 2. 运行配置在 `~/.office-claw/provider-profiles.json`（version 3，`providers[].id` + `models[]`），
>    `model.json` 可能不存在；`modelarts-shared` 在新版是**合法** profile，不要再当坏值拒绝，
>    也不要再手工造 `model.json`——探测会直接从 v3 配置读出真实组合。

---

# 铁律 0.6（1.8.2）：运行配置以「存量专家实际在用的值」为准，装完必须过冷启动预检

1.8.1 把 `model_catalog` 的数据源从「只读 `model.json`」改成「优先读 v3 `providers[]` 全表」，
在**纯 v3、没有含 `huawei-maas` 的 `model.json`** 的机器上引入回归：`providers[]` 里列了
`claude/codex/gemini/opencode` 等**未绑定**的内置 provider（`bootstrapBindings` 里
`enabled:false` + `mode:skip`），旧校验的 `valid()` 又把机器上 83 个预置专家在用的
`huawei-maas` 全判非法，最后 `next(iter(catalog))` 选中排第一的 `claude/claude-opus-4-6[1m]`
写进 7 个新专家卡 → 召唤即鉴权失败，且引发一长串手工补丁，重启仍失败。

**判据（1.8.2 起已固化到脚本，不要再用人工判断覆盖它）：**

- **权威基准是存量专家卡**：它们是应用自己写的、且正在正常运行的值（本机 33 个、另一台
  83 个预置专家都用 `huawei-maas`）。`provider-profiles.json` 的 `providers[]` 只是**可配置候选清单**
  ，不等于应用接受的值；`huawei-maas` 这类历史别名在 v3 清单里没有，但应用照样认，**不要因为
  校验脚本不认就手工改专家卡**。
- **硬拦的是「明确停用」**：`bootstrapBindings` 里 `enabled:false` / `mode:skip` 关联的 provider
  （claude 等）绝不写入。1.8.2 的 `disabled_providers()` 负责生成黑名单。
- **禁止手工补丁**：不要手工造 `model.json` 补别名、不要 `--refresh-env` 把校验端喂绿、不要
  手工批量替换 `providerProfileId`。这三次「自检全绿、重启才崩」都是同一模式：为了让静态校验
  通过而改数据，但应用冷启动读的是另一套。
- **装完必须跑 `cold_precheck.py`**（`migrate_desktop.py --install` 已自动调用）：它只读磁盘、
  不碰运行态 API，按应用冷加载口径扫 `experts/`、`user-catalogs/`、`users/*/user-*.json`，
  校验 JSON 可解析、provider 不在停用名单、model 与声明一致。**只有它报「通过」才建议重启**；
  `verify_install.py` 与 `check_runtime.py` 都证明不了冷启动（前者读可被污染的 `env-resolved.json`，
  后者只问运行中应用「专家在不在」，不校验 provider 合法性）。
- **换版本/换机器后**：删掉旧的 `env-resolved.json`（1.8.2 起 schema 升 v2，旧文件自动失效），
  让入口重新探测。

# 铁律 0.7（1.8.3）：catalog.json 必须有可迭代的 breeds，缺字段会让 api 进程重启即崩

`user-catalogs/catalog.json` 是 OfficeAce 启动主流程必读的注册文件。应用的 `Ko()` 直接执行
`for (let l of g.breeds)`——**只要 `breeds` 缺失 / 为 null / 非数组，遍历 `undefined` 抛
`TypeError: g.breeds is not iterable`，api 进程 exit 1，服务宿主在 runtime ready 前退出**。

- **同一个 bug 两种结局**：迁移后运行中的实例处理 `POST /api/experts` 也会触发，但那是请求级
  异常、返回 500 被捕获、进程存活（所以迁移当场"看起来正常"）；重启时错误落在启动主流程、
  未捕获、直接致命。这就是"迁移成功、重启才打不开"的又一种成因，与 provider/model 无关。
- **根因在写入端**：旧脚本用 `{"experts": []}` 初始化 catalog，只追加 experts，从不写 breeds。
  目标机若没有现成的 catalog.json，就会被写成 experts-only 残缺格式。**1.8.3 起统一走
  `ensure_catalog_skeleton()`**：新建用完整骨架（breeds/teams/experts=list，roster=dict，
  updatedAt=str），已写坏的 experts-only 文件重跑时就地补全、不丢任何 experts。
- **验收**：`cold_precheck.py` 与 `verify_install.py` 已增加 breeds/roster 结构硬校验，缺 breeds
  会明确报错。若目标机已崩且暂时无法重跑迁移，即时止血是给 catalog.json 补 `"breeds": []`
  （或换用同目录 hash 命名那份格式正常的 catalog），再重启；或用 `repair_catalog.py --fix`
  一键补齐（1.8.4 起随包附带，会自动定位 user-catalogs）。

---

# 铁律 0.8（1.8.4）：技能库写入目标是 `.office-claw/skills`，不是 `office-claw-skills`

`<app-root>/office-claw-skills` 是 OfficeAce 随安装分发的**内置只读技能目录**（实测 420 个），
**不是迁移写入目标**。应用真正读写用户技能的是 `<app-root>/.office-claw/skills`（实测 78 个、
含全部已迁移专家），证据：启动日志 `EM.startWatchers` 监视它，`capabilities.json` /
`installed-skills.json` 都在同级 `.office-claw`。

- **判据**：`probe()` 以「注册文件所在的 `.office-claw`，其同级 `skills`」为强判据
  （`layout=app-data`）。若只找到 `office-claw-skills` 而没有任何注册文件佐证，判为
  `builtin-fallback` 并打「可疑/可能写错」告警——此时务必用 `--app-root` 指向含
  `.office-claw/capabilities.json` 的安装根。
- **不要手动改脚本里的目录名去"适配"某台机器**：1.8.0~1.8.3 曾把内置目录当新版技能库，
  导致写入应用读不到。现在统一由 `env_config.py` 探测，入口打印的 `[env] 技能库 ...` 一行
  应指向 `.office-claw\skills`，确认无误再迁移。
- **验收**：迁移后到该目录确认 7 个技能目录真实存在，再去 `verify_install.py` / `cold_precheck.py`
  交叉验证（这两者本就走 `ec.app_skills()`，与写入端同一路径）。

---

# 专家套件迁移（→ OfficeAce）

## 概述

把别家的专家套件搬到 OfficeAce。核心判断只有一句：**技能正文不改，只换外壳**——套件的价值在提示词与知识库，不在 manifest 格式。

## 一句话入口（默认走这里）

用户不会说「用 migrate_desktop.py --source …」。他只会说「把投标响应作战团迁过来」。
<SKILL_DIR>/scripts/migrate.py 就是这句话的落地：给一个名字或路径，它自己定位包、识别平台、选迁移器，装完自己验收。

| 用户怎么说 | 你该执行 | 说明 |
|---|---|---|
| 「把 X 迁到 OfficeAce / 迁过来 / 装到这边」 | `python <SKILL_DIR>/scripts/migrate.py --source X --install --confirm-local <nonce>` | 这句话已经是安装指令，不必再问「要不要装」；闸门仍会拦一次要求弹框确认跨机器 |
| 「先看看会变成什么 / 能不能迁 / 会不会丢东西」 | `python <SKILL_DIR>/scripts/migrate.py --source X` | dry-run，产物落 `~/.office-claw/.staging/`，不写注册 |
| 「有哪些能迁 / 我这边都有什么专家」 | `python <SKILL_DIR>/scripts/migrate.py --list` | 只读，标注已迁移 / 未迁移 |
| 「全都搬过来 / 把自建的都迁了」 | 先 `python <SKILL_DIR>/scripts/migrate.py --list` 圈范围，再 `python <SKILL_DIR>/scripts/migrate.py --source <父目录> --all --install` | 纯技能包默认不迁（它们不是专家） |
| 「X 用不了 / 列表里没有 / 主理人出错」 | `python <SKILL_DIR>/scripts/verify_install.py -q --name <包名>` + `python <SKILL_DIR>/scripts/check_runtime.py` | 先诊断，别重装——重装会覆盖已验证的内容；单看一个专家加 `--name`，省得被几十条明细淹没 |
| 「头像不对 / 换张头像」 | `python <SKILL_DIR>/scripts/repair_avatars.py` / `python <SKILL_DIR>/scripts/set_avatar.py` | 与迁移无关，别走迁移流程 |

`--source` 接受三类写法，按顺序尝试：

1. **真实路径**（最稳，任何机器都认）；
2. **包名**（`bid-response-squad`）；
3. **中文名或关键词**（`投标响应作战团`、`比价`）——按目录名、清单名、中英显示名、团队角色名打分匹配。

唯一命中才继续；命中多个会列出来并以**退出码 3** 结束，**这时要问用户是哪一个，不要自己挑**。
一个都匹配不上（退出码 2）就给 `--list` 的结果让用户选，不要凭目录名猜。

默认值（这些不必每次问）：

- 数据目录 `~/.office-claw`、应用安装根自动探测；多账号机器上用 `--officeace-home` / `--app-root` 显式指定。
- 单专家的中文名与昵称沿用源包，要改才传 `--display-name` / `--nickname`。
- 预演产物落 `~/.office-claw/.staging/<name>-<时间戳>/`，不污染调用者当前目录。

装完入口会连跑两步验收（静态十一项 + 应用侧只读），结论只有三种，照它做：

| 结论 | 含义 | 下一步 |
|---|---|---|
| 迁移完成且可用 | 静态与应用侧都通过 | 直接交付，可以派任务 |
| 静态检查通过，应用侧未确认 | 应用没开或会话失效 | 启动 OfficeAce 后补跑 `check_runtime.py`，**不要当成已通过** |
| 自检未过 | 有 ✗ | 按 ✗ 逐条修，不要用「重启试试」掩盖 |

## 迁移完即可用（1.2.0 的硬约束）

「装上、界面里能看到」不等于可用。实测把六位迁移专家放进 OfficeAce 后，团队一召唤就报「主理人出错」，
成员交出来的成本数字比源端少三万——原因不在模型，而在下面五件事每一件都做错了。现在它们由
<SKILL_DIR>/scripts/runtime_contract.py 统一实现，迁移脚本与校验脚本共用同一套判据：

| # | 硬约束 | 做错的后果（实测） |
|---|---|---|
| 1 | **运行配置取自本机 `model.json`**：`providerProfileId` + `defaultModel` 必须是真实存在的组合，`variant.provider` 必须是 `relayclaw` | 写死 `modelarts-shared / glm-5`（本机不存在）→ 专家一召唤就鉴权失败；`provider` 写错会让专家从 `/api/agents` 整批消失 |
| 2 | **人设取 `agents/*.md` 全文**（去 frontmatter 与一级标题），不是团队简介或一句话 | 四个成员 personality 全是同一句团队简介 → 分工抹平、判据丢失，输出变成泛泛而谈 |
| 3 | **技能按角色绑定**：frontmatter `skills:` → 正文点名的包级技能 → 兜底全挂（标注待确认）；主理人只挂自己的人设技能 | 每个成员都挂满全队技能 → 越界执行别人的活，同一份数据算出两套口径 |
| 4 | **技能里的脚本引用写绝对路径**，并在人设里补「先跑脚本、不得自写算法」的执行纪律 | 团队会话 cwd 是 `team-workspace`，`skills/` 为空，`python <SKILL_DIR>/scripts/x.py 找不到文件 → 模型自己重写计算器，成本 803,520（应为 836,294.40） |
| 5 | **主理人与成员全部登记 `users/<uid>/user-experts.json`**；队级标量与 roster 运行态字段齐全 | 主理人只写 `user-teams.json` → `/api/experts` 里没有它 → 团队报「主理人出错」、成员档案回落成英文 id |
| 6 | **包级技能以磁盘扫描为准**（`package_skills(pkg)`），manifest 未声明 `skills:` 字段时也要把专家卡引用的技能装上（1.4.0，实测 3d-modeling） | install 只认 manifest → 专家卡引用了技能但技能目录不存在、capabilities 未登记，运行时报 configured but not installed |
| 7 | **SKILL.md 围栏脏格式归一化 + 包级 references/ 随迁**（1.4.0，实测 3d-modeling-kb 的 `\---` 围栏、合规专家 references 缺失）：应用侧解析不出技能元数据、静态知识查不到都会让专家退化成凭记忆作答 | 围栏写成 `\---` → 技能元数据解析失败；`references/` 不带走 → 「提示词+静态知识型」专家的知识库整体丢失 |

验收口径：`verify_install.py -q` 输出「通过」，且这五项逐条有对应 ✓。静态全绿之后再在应用里派一个真实任务，
数字与源端一致才算交付（比对方法见 [references/verification-method.md](references/verification-method.md)）。

## 前置条件（何时用 / 不适用）

- 手上有一个 桌面专家平台 / 千问办公 / 百度搭子的专家包（含 `plugin.json` + `agents/` + `skills/`），要装进 OfficeAce。
- 要把 **桌面专家平台 的专家团**（一包多角色 + 主理人 + 成员）搬成 OfficeAce 的专家团。
- 自己写的套件想同时在多个平台用，以 OfficeAce 为主力。
- OfficeAce 专家列表里缺专家、专家团缺成员、专家卡在但技能加载不到、`@昵称` 唤不起来。

**不适用**：从零新建专家（直接写 `skills/<name>/SKILL.md` + 专家卡更快）；只想改已有专家的提示词（直接编辑技能文件）。

## 三平台一句话对照

| | 桌面专家平台 | 千问办公 | 百度搭子 | OfficeAce |
|---|---|---|---|---|
| 清单 | `.codebuddy-plugin/plugin.json` | `.qwenwork-plugin/plugin.json`（新）/`.qoder-plugin`（旧） | `.claude-plugin/plugin.json` | 没有套件清单，专家卡即 `experts/<name>.json` |
| 一包多角色 | **支持（`expertType: team` + `teamInfo`）** | 不支持 | 不支持 | 团队走 `users/<uid>/user-teams.json` |
| 角色提示词 | `agents/<agent>.md`（真文件，保真度最高） | 无独立文件，散在各 SKILL.md | `agents/<name>.md` + manifest `agents[0].prompt` | `skills/<name>/SKILL.md`（约定与专家同名） |
| 能力单元 | `skills/<slug>/`（包级，全员共享） | `skills/<slug>/SKILL.md`（双语 frontmatter） | 同左 + `_meta.json` | 同左（frontmatter 只要 `name` + `description`） |
| 注册 | 放对市场目录即被发现 | 放对目录即被发现 | `plugins/user/<name>/` + `version` 变更触发 reload | **七处**：专家卡 + `catalog.json` + 用户目录 `breeds`/`roster` + `users/<uid>/user-experts.json` + 应用目录 `skills/` + `installed-skills.json` + `capabilities.json`（团队另加 `user-teams.json`） |
| 连接器 | 包内 `.mcp.json` / 应用内设置 | `.mcp.json`（guided-setup）+ `CONNECTORS.md` | manifest `agents[0].connectors` | 应用内连接器设置，无声明文件 |

## 核心命令（脚本清单：一个入口，两个迁移器）

**默认只用 `migrate.py`**。它按源平台自动路由到下面两个迁移器，不必自己判断平台。

| 脚本 | 读写 | 用途 | 什么时候直接用 |
|---|---|---|---|
| **`migrate.py`** | 读（默认 dry-run）/ **写**（`--install`） | 自然语言入口：按名字/路径定位 → 识别平台 → 路由 → 装完验收 | 默认。所有「迁 X」类请求都走这里 |
| `migrate_desktop.py` | 读 / **写**（`--install`） | 桌面专家平台 专家包/专家团（一包展开 N 个专家 + `user-teams.json`） | 需要看包级明细、批量 `--all` 定制、或入口不认这个包时 |
| `migrate_suite.py` | 读 / **写**（`--install`） | 千问办公 / 百度搭子（一包一专家，人设可能需转写） | 同上 |

配套脚本（按用途挑，不要重复实现）：

| 脚本 | 读写 | 用途 | 常用参数 |
|---|---|---|---|
| `inspect_suite.py` | 只读 | 只读识别源格式，不写盘（排查「入口说识别不了」时用） | `<套件目录>` |
| `verify_install.py` | 只读 | 装后静态自检（十一项：含人设长度、运行配置、绝对路径、团队结构、资源引用）；`-q` 折叠逐专家明细只看汇总 | `--name <name>`、`--app-root <安装根>`、`-q` |
| `check_runtime.py` | 只读 | 应用侧可用性确认（只读 API）：专家在不在 `/api/experts`、团队成员有没有解析出中文名与人设 | `--team <teamId>`、`--base https://127.0.0.1:3004` |
| `repair_avatars.py` | 读 / **写**（`--fix`） | 批量诊断/修复历史安装的头像 | 默认只诊断，`--fix` 写盘，`--avatar-pack <目录>` 指定预制头像 |
| `set_avatar.py` | **写** | 一次性给某专家/团队换头像，同步全部注册位置 | `--name`、`--image`、`--team`、`--file-name` |
| `mirror_sync.py` | 读（`--check`）/ **写**（`--fix`） | 应用镜像目录同步：改了 `~/.office-claw/skills/` 后让镜像跟上（应用读镜像，不同步=改了没生效） | `--check` 只报告、`--fix` 写盘、`--slug <名>`、`--reverse` 反向 |

内部依赖：`runtime_contract.py` 是运行态契约的唯一实现（运行配置探测、人设解析、技能分工、
脚本绝对路径、roster/breed 结构、队级标量）。改迁移逻辑时改它，不要在脚本里复制一份判据。

## 铁律

1. **先识别，再动手**。不要凭目录名猜平台。默认交给 `migrate.py` 解析；排查时用 `inspect_suite.py` 看原始识别结果。
2. **不猜路径、不猜指向**。用户说「迁 X」就给 X，不要自己拼 `~/.<源平台用户目录>/…/X` 这种路径——用入口解析，命中多个就回去问。
3. **正文零改写**。技能 markdown 正文原样保留，只在末尾加一行来源注释。改写正文等于改行为，迁移不该改行为。
4. **默认 dry-run，但听用户的话**。只问「能不能迁」时出 staging 产物给人看；用户说「迁过来 / 装到这边 / 搬过去」就是安装指令，直接 `--install`，不要为「要不要装」再往返一次。安装必须备份、必须幂等（重跑不产生重复专家）。
5. **七处注册缺一不可**。只写专家卡不写 `catalog.json`，列表里看不到；不写用户目录 `breeds`/`roster`，`@昵称` 唤不起；不写 `users/<uid>/user-experts.json`，UI 专家列表不显示；技能不放**应用安装目录** `.office-claw/skills` 并登记 `installed-skills.json`，重启后会被刷掉；漏登 `capabilities.json`，当次会话报 `configured but not installed`。团队另需 `user-teams.json`。
   **团队的主理人与成员同样要进 `user-experts.json`**——OfficeAce 的 `/api/experts` 只认这一个文件，主理人只写在 `user-teams.json` 时团队运行时解析不到它（实测报「主理人出错」，成员档案回落成英文 id）。专家列表里出现与团队重复的入口，是可用性的必要代价。
6. **有卡的 breed 必须能被运行时注册**。`breeds` 是数组、`variants` 是数组、`agentId` 非空且全局唯一、`defaultVariantId` 指向存在的变体、默认变体带 `mentionPatterns`——缺任一项，OfficeAce 启动即崩（不是降级）。
7. **不搬运平台专有物**。`_meta.json`、源平台的 connector 声明、`version` reload 机制一律剥离，并在报告里写明丢弃了什么。
8. **脚本与依赖要人看**。带 `scripts/` 的技能，Python/Node 依赖、路径分隔符、编码都可能不兼容——挪过去不等于跑得起来，必须在报告里列出待验证项。
9. **合成的东西要标注**。源套件没有入口提示词时，工具会拿最完整的技能正文转写、再不行才按元数据合成，两种情况都要在报告里说清来源，供人工复核。
10. **头像必须真实可加载**。`avatar` 会原样进 `<img src>`：文件不存在 → 浏览器显示 alt 文本（中文名挤进 40px 圆框＝「乱码」）；指向纯色占位图 → 一块色斑。写卡片前必须确认图片真实存在且不是占位图，不许按专家名硬拼路径。

## 工作流（执行流程）

### Step 0 —— 一条命令（默认路径）

```bash
# 预演：看会生成哪些专家、人设多长、技能怎么分工，不写盘
python <SKILL_DIR>/scripts/migrate.py --source "<名字或路径>"

# 安装 + 自动验收（闸门会先弹框确认跨机器，确认后带票据重跑）
python <SKILL_DIR>/scripts/migrate.py --source "<名字或路径>" --install --confirm-local <nonce>

# 批量：给父目录，逐个包串行迁移（纯技能包默认跳过）
python <SKILL_DIR>/scripts/migrate.py --source ~/.<源平台用户目录>/plugins/marketplaces/my-experts/plugins --all --install
```

这一步已经把 Step 1～Step 6 串起来了，输出里逐条列出：识别到的平台与类型、每个专家的角色/人设字数/技能分工及其依据、
团队结构与主理人、运行配置、写盘项数，最后是静态自检 + 应用侧确认的结论。

下面的分步说明保留给三种情况：**排查**（要看 staging 中间产物与 `report.md`）、
**定制**（要改 name / 昵称 / 分类）、**入口不认这个包**（识别为 unknown，需要手工判断）。

### Step 1 —— 识别（手动路径）

```bash
python <SKILL_DIR>/scripts/inspect_suite.py <套件目录>
```

输出：识别到的平台、清单路径、名称/版本/描述、技能数与每个技能的子目录（scripts/references/templates）。

识别不到平台时停：可能不是套件包（缺三种清单之一），或已经是 OfficeAce 结构。

### Step 1b —— 桌面专家平台 走专用脚本（单专家与专家团）

```bash
# 预演单包（自动判断 agent / team）
python <SKILL_DIR>/scripts/migrate_desktop.py --source <包目录>

# 批量预演整个自建专家目录
python <SKILL_DIR>/scripts/migrate_desktop.py --source ~/.<源平台用户目录>/plugins/marketplaces/my-experts/plugins --all

# 安装（幂等；已存在的专家卡沿用原 expertId，不打断既有会话）
python <SKILL_DIR>/scripts/migrate_desktop.py --source <包目录|plugins目录> [--all] --install [--force]
```

要点：
- **一包多角色**：`expertType: team` 的包会展开成「主理人 + N 个成员」共 N+1 个专家，并写一条 `user-teams.json`（`teamId = wb-team-<包名>`，重跑覆盖同一条）；
- **人设真文件**：`agents/*.md` 正文（去 frontmatter 与一级标题）直接成为 `personality`，并同步进主提示词技能；`roleDescription` 由「职业 + 正文第一句」拼成一句话，两者不能相等；
- **技能按角色分工**：`skills/<slug>/` 是全员可见的包级技能，但**只挂给用得到的人**——先看 `agents/*.md` frontmatter 的 `skills:`，没有就看正文点名了哪个技能，都没有才兜底全挂并在输出里标注「需人工确认分工」。主理人只挂自己的人设技能，靠派活而不是自己跑脚本；
- **脚本一律绝对路径**：迁移后会把 SKILL.md 里形如 `python` + 相对脚本的引用改写成 `python "<数据目录>/skills/<技能>/scripts/x.py"` 的绝对路径，并在人设末尾补「先跑脚本 / 不得自写算法」的硬规则。团队会话 cwd 不在技能目录，相对路径必然失效；
- **运行配置来自本机**：`providerProfileId`/`defaultModel` 从 `~/.office-claw/model.json` 取，`variant.provider` 固定 `relayclaw`；已迁移专家优先沿用现有配置，重跑不改变已验收的行为；
- **ID 幂等**：已有同名卡沿用原 `expertId`/`agentId`；新专家用 `expert-<name>-<sha8(name+version)>`；
- **头像必须落地且像样**：`avatar` 会原样进前端 `<img src>`，文件不存在时浏览器改显示 alt 文本，40px 圆形头像里塞进中文名就表现为「乱码」；指向纯色占位图则显示成一块色斑。脚本按 `members[].avatar` → `avatars/<角色名>.png` → 清单 `avatar`（均需 `avatar_quality` 判定合格）→ 应用内置图 的顺序取图并复制进应用头像目录；**禁止按专家名硬拼** `/avatars/experts/<name>.png`。源端没有可用图时，按职能生成正式头像后用 `set_avatar.py` 换上。


### Step 2 —— 参数确认（定目标身份）

这三个值**只在需要改时才给**；不给就沿用源包（入口会把沿用的结果显示出来，觉得不合适再传参覆盖）：

| 参数 | 说明 | 不给的后果 |
|---|---|---|
| `--name` | OfficeAce 内标识（kebab-case） | 回退源套件 name，可能带前缀不合适 |
| `--display-name` | 中文显示名 | 回退源 displayNameCn |
| `--nickname` | `@` 唤起的昵称（2-3 字，像个名字） | 回退显示名，`@` 起来很长且不像人名 |

昵称值得单独起：OfficeAce 的专家是「人」，`@顾方案` 比 `@售前解决方案专家` 自然。

### Step 3 —— 转换与输出格式（dry-run）

```bash
python <SKILL_DIR>/scripts/migrate_suite.py --source <套件目录> --staging <输出目录> \
  --display-name "中文名" --nickname "昵称" --category legal
```

产物：

```
<staging>/
├── experts/<name>.json        # 专家卡
├── skills/<name>/SKILL.md     # 专家主提示词（来自 agent.md 或合成）
├── skills/<slug>/...          # 业务技能（正文原样 + references/scripts/templates 全搬）
├── catalog.patch.json         # 注册条目补丁（专家卡/catalog/breeds+roster）
├── report.md                  # 给人看的迁移报告
└── migration-manifest.json    # 给机器看的迁移台账
```

看 `report.md` 里两栏：**丢弃**（搬不过去的）与**需人工确认**（搬过去但要人验的）。这两栏不空就不要直接 install。

### Step 4 —— 校验 staging

- 每个 `skills/*/SKILL.md` 的 frontmatter 是 `---` 开头、有 `name` 与 `description`。
- 专家卡的 `skills` 数组里每个 slug 都在 `skills/` 下有对应目录。
- `report.md` 的「需人工确认」已逐条处理或有明确接受理由。

### Step 5 —— 安装

```bash
python <SKILL_DIR>/scripts/migrate_suite.py --source <套件目录> --staging <输出目录> --install
```

安装动作（全部先备份，后缀为时间戳）：

1. `skills/<slug>/` → `~/.office-claw/skills/`（同名默认跳过，`--force` 才覆盖）
2. `experts/<name>.json` → `~/.office-claw/experts/`
3. `user-catalogs/catalog.json` 的 `experts[]` 按 name 幂等更新
4. 用户目录 json 的 `breeds[]` 与 `roster{}` 同步更新
5. **应用安装目录** `<OfficeAce 安装根>/.office-claw/`（custom 技能的**持久化源**，三件套缺一不可）：
   - `skills/<slug>/` 技能目录本体——**必须装在这里**；`~/.office-claw/skills/` 只写的话重启即失效
   - `installed-skills.json` 登记 `{"source":"local","installedAt":...,"name":<slug>}`（`~/.office-claw/.office-claw/` 下有同名镜像，一并登记）
   - `capabilities.json` 登记 `{"type":"skill","enabled":true,"source":"custom",...}`
   原理：capabilities.json 在应用**每次启动时再生**＝builtin + SkillHub + 上述存储，漏掉存储直接被刷；
   漏掉 capabilities 条目则当次会话报 `configured but not installed`。
   应用根自动探测（`~/.office-claw` 的兄弟目录 `OfficeAce/`），探测失败用 `--app-root` 指定。
6. **`~/.office-claw/users/<uid>/user-experts.json`**：追加/更新完整专家卡
   （含 `visibility/defaultModel/providerProfileId`，从该文件已有条目取模板）。
   这是 **UI 专家列表的真正数据源**——只写 experts/*.json 专家卡，重启后列表里也不会出现。
   **活跃用户只能取 `~/.office-claw/connector-owner.local.json` 的 `ownerUserId`**（目录名冒号转 `%3A`），
   不要按目录 mtime/条数猜——多账号机器上会写进别人的目录，界面始终看不到你装的东西。
   该文件不会被启动再生覆盖，写一次即持久。
7. **`user-teams.json`（团队专属）**：`teams[]` 写 `teamId/displayName/members[{expertId,role,displayName}]/leaderExpertId`，
   团队头像写 `teams[].avatar`；另须写全 OfficeAce 队级标量 `lifecycle / dispatchMode / spawnMode /
   enableSwarmflow / enablePermissions / maxIterations / completionTimeout`（省略会回退应用默认值，
   迁移前后行为不一致）。团队成员必须是已注册的 `expertId`，**且每个成员（含主理人）都要在
   `user-experts.json` 里有一条**——团队运行时的角色解析走的是那份专家目录。

`--officeace-home` 可改数据目录；`--user-catalog` 可指定用户目录文件（多账号时用）。

### Step 6 —— 验证方法

```bash
python <SKILL_DIR>/scripts/verify_install.py --name <name>     # 全量明细
python <SKILL_DIR>/scripts/verify_install.py -q                # 只留检查项汇总（专家多时用这个判通过与否）
python <SKILL_DIR>/scripts/verify_install.py -q --app-root ~/OfficeAce   # 自动探测不到安装目录时指定
```

十一项检查（前六项是"装上了"，后五项是"能用"）：

1. 专家卡可解析、字段齐全（含 `personality`）；
2. **人设真的迁移了**：`personality` < 200 字，或与 `roleDescription` 完全相同 → 判失败；
3. 引用的技能都有 `skills/<slug>/SKILL.md`；
4. `avatar` 指向的图片真实存在（占位图只告警）；
5. `catalog.json` 与专家卡一一对应；
6. 用户目录 `breeds`/`roster` 覆盖到该专家；
7. **运行配置合法**：`variant.provider == relayclaw`，`providerProfileId/defaultModel` 在本机 `model.json` 里存在，roster 条目同款字段齐全；
8. **`user-experts.json` 含每一个专家**（含团队主理人与成员），且 `personality`/运行配置与专家卡一致；
9. **团队结构完整**：`leaderExpertId` 可解析、`role=leader` 有且只有一个、队级标量齐全、成员有 `displayName`；
10. **脚本引用是绝对路径且文件存在**（相对路径必然失效）；
11. **资源引用可解析**：`SKILL.md` 点名的 `references/`、`scripts/`、`assets/`、`templates/` 文件必须真实存在——
    这一项查的是"读某份知识库"这类**引用**（第 10 项只查 `scripts/` 下脚本的**调用**形式）。
    技能资源整包丢失时文件全指空，专家能对话但读不到判据、跑不了脚本，而前九项全都绿。
    跨技能引用（引用同包另一技能的 `references/x.md`，且该专家同时挂载了那个技能）只告警不算失败。

静态全绿后，先问一次正在运行的应用（这一步能抓住"文件都对、应用就是不认"的情况）：

```bash
python <SKILL_DIR>/scripts/check_runtime.py            # 应用在跑时必须通过
python <SKILL_DIR>/scripts/check_runtime.py --team wb-team-xxx
```

它查两件事：每个迁移专家在 `/api/experts` 里都有；团队 `memberProfiles` 解析出的是中文名 + 完整人设
（不是回落成 `expertId`）。应用没启动时返回码 2，不算迁移失败。

最后是运行时对跑（静态检查查不出"模型有没有真的调用脚本"）：

```bash
# 在应用里对迁移来的专家/团队派一个真实任务，用源端同一份输入跑一遍
# 判定：关键数字逐项一致，且产物里能看到脚本调用（不是模型自己算的）
```

数字不一致时先查第 7、10 项——九成是运行配置不合法或脚本路径没改，模型退化成"自己写个计算器"。

每项的判定线与失败处置见 [references/verification-method.md](references/verification-method.md)，交付门槛见 [references/acceptance-criteria.md](references/acceptance-criteria.md)。

头像若只是纯色占位图（源端常给 8×8 单色 png），`verify_install.py` 会给出警告——这种图在
40px 圆框里就是一块色斑，等于没做视觉设计。处理顺序：

1. **源端有真图**：迁移时自动复制，无需干预。
2. **源端没有像样的图**：按「专家名 + 职能」生成一张 512×512 头像（见下方提示词模板），
   再用 `set_avatar.py` 一次性写进全部注册位置。
3. **暂时不想生成**：`repair_avatars.py --fix` 会退到应用内置头像，至少不出破图，
   但多位专家会共用同一批通用图，一眼仍能看出是迁移来的。

```bash
# 把一张新头像设为某专家（同步专家卡 / catalog / user-experts / breeds+variants）
python <SKILL_DIR>/scripts/set_avatar.py --name cost-auditor --image ./cost-auditor.png

# 专家团：写进 user-teams.json 的 teams[].avatar
python <SKILL_DIR>/scripts/set_avatar.py --name wb-team-team-xxx --team --file-name team-x --image ./team.png

# 批量修复：优先用预制头像目录，其次源包原图，最后内置图
python <SKILL_DIR>/scripts/repair_avatars.py --avatar-pack ./avatars --fix
```

头像生成提示词模板（保持风格统一的关键是一次只换人物描述，风格句原样复用）：

> 柔和手绘插画风格的专家头像，半身正面像。{年龄性别}的亚洲{职业}：{服饰}，{发型}，
> {手持道具/动作}，{神情}。{主题色}到{浅色}的柔和渐变背景，背景里隐约有{职能元素}的铅笔线稿点缀。
> 赛璐璐平涂上色，细腻铅笔线稿，暖调柔光，扁平插画质感，类似绘本人物。画面铺满整个正方形画布，
> 人物头部与肩膀居中，适合圆形裁切；不要圆形画布、不要外围白边或边框；不要任何文字、字母、数字、印章、水印。

历史安装的头像已破图（显示成乱码）时，用修复脚本批量补齐，不必重装：

```bash
python <SKILL_DIR>/scripts/repair_avatars.py            # 只诊断，列出坏头像
python <SKILL_DIR>/scripts/repair_avatars.py --fix      # 修：优先还原源包原图，其次用内置头像
```

报错按提示修，别急着重启应用。注册类写入（专家卡 / catalog / breeds+roster / user-experts / user-teams）
实测**改完即生效，不需要重启**；只有当界面里的技能列表没刷新时，才重启一次 OfficeAce。

### Step 7 —— 交付说明

给用户的交付话术固定四段：装了什么（专家名 + 技能数）、在哪（数据目录路径）、丢弃了什么（平台专有物）、还要人做什么（脚本依赖验证、昵称/头像调整、连接器重配）。

## 注意事项：常见故障与处置

> ⚠️ **生产环境警示**：`--install` 写入的是用户真实数据目录与应用安装目录（等价生产环境，
> 影响正在运行的专家会话与团队配置）。所有写操作（`--install`、`--force`、`set_avatar.py`、
> `--fix` 类）执行前必须已获用户确认；写入自带时间戳备份，出错可用备份回滚；
> 拿不准时先 dry-run 预演。**不要在用户未过目的场景下对已有专家做覆盖式重装。**

| 现象 | 原因 | 处置 |
|---|---|---|
| **用户只说了个名字，不知道用哪个脚本** | 源平台未知、路径未知 | `migrate.py --source "<名字>"` 自己路由；不要自己拼路径 |
| **`migrate.py` 报「可能对应多个套件」并以退出码 3 结束** | 名字命中了多个包（同名包在多个 marketplace、或关键词太宽） | 把它列出的候选交给用户选，选完用 `--source <包名>` 精确指定；**不要自己挑一个** |
| **`migrate.py` 报「找不到」** | 名字打错、包不在本机默认源根、或是纯技能包（默认不迁移） | `--list` 看清单；确认是技能包就加 `--all-kinds`；包在自定义目录就加 `--root <目录>` |
| **装完结论是「应用侧未确认」** | 应用没启动、或本机 `session.cookie` 失效（换用户/换机器） | 启动 OfficeAce 后跑 `check_runtime.py`；仍失败就重登一次再跑。此状态**不算通过** |
| 重启后专家列表没有 | 只写了专家卡，没写 `catalog.json`、用户目录，或没写 `users/<uid>/user-experts.json`（最常见） | 跑 `verify_install.py` 看是哪一处缺；补 `--install` 重跑 |
| 专家在，但技能报 Skill not found / configured but not installed | 技能没登记进应用安装目录的 `capabilities.json` | `--install` 重跑会自动登记；或手工加 `{"id":<slug>,"type":"skill","enabled":true,"source":"custom"}` |
| 专家在，但技能不加载 | 技能目录名与专家卡 `skills[]` 中的 slug 不一致 | 改目录名或改数组，二者必须逐字相同 |
| `@昵称` 唤不起 | 用户目录 `roster` 缺该 id，或 `mentionPatterns` 不一致 | 专家卡 / catalog / breeds / user-experts 四处的 id 与昵称统一（三处都要有 `mentionPatterns`） |
| 技能能唤起但行为不对 | 源技能正文依赖平台工具（如 `dws`、duMate 专用 skill） | 在技能开头加一段「本环境无 X 时改为 Y」的降级说明，或剥离该技能 |
| 带脚本的技能报错 | 路径分隔符、编码、依赖缺失 | 报告「需人工确认」栏会列出；先手工跑一次脚本再交付 |
| 迁移后重复出现两个同名专家 | 换了 nickname 重跑，但 name 不同 | `name` 是唯一键，重跑必须用同一个 `--name` |
| **专家名显示成 `{'zh': '…', 'en': '…'}`** | 千问 / 搭子清单的 `name`、`displayName`、`description` 允许是多语言对象，被整个当字符串用了 | 取值统一走 `pick_text()`（中文优先归一）；`migrate_suite.py` 已修，自写脚本时别直接 `str()` |
| **专家头像显示成乱码 / 破图** | 卡片 `avatar` 指向 `/avatars/experts/<name>.png`，应用里没有该文件；浏览器 `<img>` 加载失败改显示 alt 文本（中文名挤在 40px 圆里） | `python <SKILL_DIR>/scripts/repair_avatars.py --fix`；后续迁移由 `ensure_avatar()` 保证路径必有文件，不再硬拼 |
| **专家头像是一块纯色** | 源包头像是 8×8 单色占位图，被原样复制过来；`avatar_quality()` 判为 placeholder | 按职能生成正式头像后 `set_avatar.py` 换上；只想先止损就 `repair_avatars.py --fix` 退到内置图 |
| **多个单专家共用同一张通用头像** | `install()` 定版时没沿用预演解析出的源头像，退到了应用内置 `agent-avatar-*.png`（1.1.3 前的缺陷） | 升到 1.1.3 重装该包即可；已装的可跑 `repair_avatars.py --source-root <源包>` 还原 |
| **专家团一召唤就报「主理人出错」/ E-1105 类错误码** | 主理人没有进 `users/<uid>/user-experts.json`（1.1.x 的 `team_only` 逻辑会主动把它删掉），`/api/experts` 里查不到它 | 升到 1.2.0 重跑该包；或在 `user-experts.json` 补一条主理人条目（结构与成员一致） |
| **团队成员档案显示英文 id，不是中文名** | 同上：主理人/成员在专家目录里解析不到，`memberProfiles` 回落到 `expertId` | 同上。`user-teams.json` 的 `members[].displayName` 也要写 |
| **四位成员说话一模一样，没有分工** | `personality` 写的是团队 `displayDescription`（旧版 `build_experts` 的 `desc` 传递错误） | 升到 1.2.0 重跑；人设必须取 `agents/*.md` 全文，且 `personality != roleDescription` |
| **团队任务派发即失败，报 `E-1106`，日志含 `team.binding.create failed: template_id not found`** | 对话栏绑定团队时 `team.teamName` 传了裸 `teamId`（如 `wb-team-opc-team`）；应用要求 jiuwen 名必须带 `oc_team_` 前缀，否则 `jiuwenNameToTeamId` 解析为 null（1.7.2 实测发现） | 派发脚本 PATCH 载荷改为 `{"team":{"teamName":"oc_team_<teamId>"}}`；注册本身无需改动，重发任务即可 |
| **每个成员都会干全队的活，结论互相打架** | 技能挂成 `[自己] + 包级全部` | 升到 1.2.0 重跑，按 frontmatter / 正文点名绑定技能 |
| **数字和源端对不上（团队口径漂移）** | 成员没调用官方脚本，自己重写了计算器；`SKILL.md` 里还是 `python <SKILL_DIR>/scripts/x.py | 升到 1.2.0 重跑（绝对路径 + 人设里的执行纪律），再派同一任务比对数字 |
| **专家召唤即失败 / 团队全员失败** | `providerProfileId`/`defaultModel` 写的是 `modelarts-shared`/`glm-5` 这类本机不存在组合 | 升到 1.2.0 重跑；`verify_install.py` 会直接指出非法组合与可用组合 |
| **重启后专家从 `/api/agents` 整批消失** | `variant.provider` 不是 `relayclaw` | 修回 `relayclaw`（`runtime_contract.breed_variant()` 固定写这个值） |
| **写入的是用户真实数据目录（等价生产环境）** | install 直接写 `~/.office-claw` 与应用安装目录 | install 前必须人工确认；所有写操作先备份（时间戳后缀），出错用备份回滚；拿不准就再跑一次 dry-run |

## 最佳实践：交付前自检

- [ ] 用 `migrate.py` 定位过源包（或 `inspect_suite.py` 确认过源格式），不是猜的
- [ ] 技能正文与源文件逐字一致（除 frontmatter、运行约定块与末尾来源注释）
- [ ] `report.md` 的「丢弃」与「需人工确认」两栏已逐条处理
- [ ] `verify_install.py -q` 输出「通过」（十一项，含人设长度、运行配置、绝对路径、团队结构、资源引用）
- [ ] `check_runtime.py` 通过（应用在跑时必查；跳过要在交付里说明）
- [ ] 团队包的**主理人与每个成员**都在 `user-experts.json` 里，且 `role=leader` 只有一个
- [ ] 七处注册的 id、昵称、技能数组完全一致
- [ ] 真实任务跑一遍，关键数字与源端一致（不是"看起来差不多"）
- [ ] 备份已生成（时间戳后缀），且告知用户位置
- [ ] 交付说明四段齐全，没有一句「应该可以了」

## 参考文档

- [references/format-mapping.md](references/format-mapping.md) —— 三平台 ↔ OfficeAce 字段级映射
- [references/desktop-format.md](references/desktop-format.md) —— 桌面专家平台 专家包 / 专家团完整样例
- [references/qwenwork-format.md](references/qwenwork-format.md) —— 千问办公套件完整样例
- [references/dumate-format.md](references/dumate-format.md) —— 百度搭子套件完整样例
- [references/officeace-format.md](references/officeace-format.md) —— OfficeAce 专家卡 / 技能 / 团队格式
- [references/verification-method.md](references/verification-method.md) —— 十段验证法（V0 入口 / V0b 名称解析 / V1–V7）：每段的命令、期望输出与失败处置
- [references/acceptance-criteria.md](references/acceptance-criteria.md) —— 验收判据与放行门槛（P0/P1/P2）
- [references/iam-policies.md](references/iam-policies.md) —— 权限与授权说明：零云权限、触碰路径清单、数据敏感面

## 边界

- **多角色只在 桌面专家平台 侧成立**。`expertType: team` 的包由 `migrate_desktop.py` 展开成「主理人 + N 成员」并写 `user-teams.json`；千问/搭子包结构上没有多 agent，manifest `agents` 多于 1 个时只取入口 agent，其余转普通技能——这种降级必须在报告里写明。
- 不迁移浏览器依赖、登录态、平台私有 CLI 能力。这类技能搬过去会出现「说得好听但做不了」，宁可不迁。
- 不改源套件。所有写操作只发生在 staging 与 `~/.office-claw` 内。

## 1.7.4 修复记录（2026-12-04，应用开着时迁移导致本地服务退出）

旧的迁移流程要求"关闭 OfficeAce 再写注册文件"，但若迁移任务本身就在应用内执行，关应用会直接中断任务；不关应用又与内存态回写竞态。1.7.4 引入**运行中的应用 API 同步**，两者兼顾：

- 新增 `scripts/officeace_api.py`：复用 DPAPI 解 `session.cookie`，走应用本地 `POST/PATCH /api/experts`、`/api/teams` 写入；应用写入后自行刷新内存目录并原子落盘，无需关闭应用。
- 两个迁移器的 `install()` 在文件写入完成后追加 API 同步（按 expertId/teamId 幂等：存在则 PATCH，否则 POST，409 回退 PATCH）。文件写入全保留——API 不可用时静默跳过，应用下次启动仍从文件读到，**零回归**。
- 入口与两个迁移器均新增 `--no-api-sync` 开关，可显式关闭同步、退回纯文件模式（重启后生效）。
- 注册 JSON 已有 `write_json` 原子写（1.7.4 前序修复：`os.replace` + 写后回读 + 备份回滚），API 同步在此基础上让当前会话即时生效。

用法不变：在应用里直接跑迁移即可，不必先关应用；日志会报告 `API 同步 N 项（新建/更新/跳过）`。若看到"API 同步跳过"，说明应用未启动或会话失效——此时文件已写好，重启应用后仍会生效。

另修复：桌面专家平台 `agents/*.md` 用内联 frontmatter `displayName: {zh: 名称}` 时，手写解析器拿到的是字符串而非 dict，导致 @ 昵称写成 `@{zh: 名称}`。新增 `runtime_contract.flat_text()` 统一归一化（dict / 内联 `{zh:...}` / 纯字符串），四个 `mentionPatterns` 拼接点全部改用它，输出恒为纯 `@中文名`。

## 1.7.4 修复记录（2026-12-04，迁移后重启 OfficeAce 本地服务起不来）

用户报告迁移后重启应用时本地服务起不来。定位到两个写入层缺陷：

- **注册写入非原子（致命）**：`migrate_suite.write_json()` 直接 `write_text` 覆盖，而服务启动必读的 `capabilities.json`、`installed-skills.json`、`catalog.json`、`user-experts.json`、`user-teams.json`、`experts/*.json` 全部走它。写入被打断（UI 取消 / 超时 / 进程退出 / 文件被运行中的服务占用）即留下半截 JSON，重启时解析失败直接退出——迁移当场看不出来，重启才暴露。已改为同目录临时文件 + `fsync` + `os.replace` 原子替换，写前序列化自检、写后回读校验、失败从 `.bak-*` 回滚。
- **installed-skills.json 双结构不兼容（必现）**：应用安装目录是 `{"version":1,"skills":[...]}`（数组），数据目录镜像是 `{"skills":{slug:{...}}}`（对象）；旧实现只认对象，遇到应用目录必然 `raise SystemExit`。此时技能目录已复制进应用存储、但 capability/专家/团队注册全未写，重启后处于半装状态。新增 `register_installed_skills()` 兼容两种结构，非法结构拒绝写入而不是写一半。
- **多语言对象拦截**：写入前校验 `displayName`/`name`/`nickname`/`roleDescription`/`avatar`/`personality` 必须为字符串，i18n 对象漏进这些字段会导致前端白屏。
- **verify_install.py 数组兼容遗漏（1.7.4 连带缺陷）**：上一条双结构修复让 `installed-skills.json` 在应用目录变成 `skills` 数组（元素为 dict），但 `verify_install.py:277` 仍 `set(node)`，导致装后自检 `TypeError: unhashable type: 'dict'` 崩溃。新增 `_skill_ids()` 兼容 dict / list[str] / list[dict] 三种结构，自检恢复正常。
- 自测：原子写 9/9、双结构登记 13/13、`_skill_ids` 三结构 + 真实应用目录自检不再崩溃。

## 1.7.3 修复记录（2026-11-06，门户分发链路验证发现的技能资源丢失）

以「打包 → 上传门户 → 下载到本地新路径 → 迁移」的完整链路实测，发现两个会让**专家表面可用、内容残缺**的缺陷：

- **技能资源整包丢失（严重）**：`skills/SKILL.md` 直接躺在 `skills/` 下的扁平结构（资源在 `skills/references`、`skills/scripts`），`package_skills()` 只认 `skills/<slug>/SKILL.md`，返回空列表，于是只写了人设 SKILL.md，`references`、`scripts` 一个都没搬。实测 invest-risk-report：源 10 文件 → 目标仅 1 个 SKILL.md，且 SKILL.md 里 9 处资源引用全部指向不存在的路径，脚本调用必然失败。已补「扁平技能资源回填」步骤。
- **同名技能目录被占位跳过**：人设技能先 `mkdir` 出与技能同名的目录，随后 `copytree` 撞上 `dst.exists()` 被跳过——「专家名 == 技能目录名」是该 skill 自己写在格式约定里的常见形态。已调整写入顺序（先真实技能目录、后人设 SKILL.md），并对「只剩 SKILL.md 的残缺目录」自动补齐，存量数据重跑即可自愈，不必 `--force`。
- **伪成功告警**：有 `agents/` 但没有一个够格专家时（实测 a-share-analysis：7 个编排 agent + 20 个技能 → 0 专家），原先仍打印「迁移完成且可用」；现改为显式告警，说明只按技能包迁移。
- **验收盲区已补**：旧版 `verify_install.py` 只校验注册层，**不检查技能目录内的资源引用**，所以资源丢光时静态验收仍报「通过（41 项）」。现新增第 11 项检查「资源引用可解析」：解析各专家技能 `SKILL.md` 里的 `references/`、`scripts/`、`assets/`、`templates/` 引用，逐个核对是否落盘，缺失即判失败并列出文件。判定时排除文档示例占位符（`scripts/xxx.py`、`references/{name}.md`），并把「引用同包另一技能的资源、且该专家同时挂载了那个技能」识别为跨技能引用（告警而非失败）——例：dumate-test-rich 的 SKILL.md 让人先按 `references/<分类表>.md` 打标，文件实际在同包的 inspection-analytics 里，运行时能解析到，不能误判成丢失。

## 1.7.2 修复记录（2026-11-06，多源端全链路测试团队派发发现）

- **新故障入库**：团队任务派发即报 `E-1106 / template_id not found`——根因是派发侧 `team.teamName` 传了裸 teamId，应用要求 jiuwen 名带 `oc_team_` 前缀；已补故障表条目。注册数据无恙，修正派发载荷后团队任务真实跑通（主理人阶段判定 + 成员派单 + 7 人按阶段待命）。
- 本条与迁移安装本身无关（属调用方派发约定），记录于此供后续对接参考。

## 1.7.1 修复记录（2026-11-06，技能包瘦身）

- 移除技能包内的 `out/` 历史迁移产物存档（dumate-test-rich、qwen-test-pure 两次测试迁移的 staging 产物，52KB）——产物已归档至 桌面专家平台 工作区 `archive/migration-staging-out-20261106/`，技能包与镜像同步瘦身；
- 技能包只保留运行所需四件：SKILL.md、scripts/、references/、tests/；今后迁移产物默认落在调用方指定的 staging 目录，不再写入技能自身目录。

## 1.7.0 修复记录（2026-11-06，按华为命名规则重命名）

- 目录与技能 id 由 `expert-suite-migration` 改为 `huawei-cloud-officeace-expert-migration`（符合 huawei-cloud-{产品缩写}-{功能描述} 命名规范，A01 警告消除）；
- 联动同步：SKILL.md 全部自引用路径、installed-skills.json / capabilities.json 注册 id、应用镜像目录、每日巡检自动化路径；
- 旧 `out/` 存档随 1.7.1 移出技能包（见 1.7.1 记录）；
- 运行态统计（.skill_sleep call_counts、会话 active_skill）按旧 id 记录，属历史数据未迁移，计数自然重新累计。

## 1.6.3 修复记录（2026-11-05，M01–M10 人工确认项核对）

- 核心命令表全部脚本标注读写属性（只读优先；写操作均需显式参数）；
- 注意事项开头新增「生产环境警示」块（install 写真实数据目录，须确认+备份+回滚）；
- mirror_sync.py 补 `--check` 显式只报告参数（文档与实现原不一致，M05 抽查发现）；
- M04/M10 核实通过（无敏感凭证字面量、无跨 Skill 耦合）；M06–M09 不涉及（无仓库/PR/云 API 场景）。
- 核对结论全文：见审计目录 manual-confirmation.md。

## 1.6.2 修复记录（2026-11-05，华为 Skill 格式规范审计）

用 huawei-cloud-devtools-skill-format-audit（~40 项静态检查）审查后修复：
- 补「核心命令」章节标题（原「脚本清单」更名，内容不变）——消除唯一错误项；
- migrate.py / migration_gate.py / mirror_sync.py / runtime_contract.py 头注释前 15 行内补「用途/返回值」说明；
- 保留 1 条豁免警告：A01 目录命名（huawei-cloud-* 前缀仅约束华为产品技能，本 skill 非产品技能，kebab-case 命名合理）。
- 复审：0 错误 / 1 豁免警告，报告存 桌面专家平台 工作区 audit-reports/。

## 1.8.4 修复记录（2026-12-08，合并官方 1.7.7 + 纠正技能库探测错判）

对照官方 1.7.7 包（`huawei-cloud-officeace-expert-migration-1.7.7-20261208.zip`）后，发现 1.8.0~1.8.3 有一条**根子上的误判**，并合并了官方的一项实用工具。

**核心纠错——技能库目录选错**：
- 1.8.0~1.8.3 的 `probe()` 判定「`<app-root>/office-claw-skills` 存在 = 新版技能库」并优先命中。但实测（build 1.9.0）该目录是应用**内置只读技能**（420 个、随安装分发），迁移专家一个都不在里面。
- 应用真正读写的是 `<app-root>/.office-claw/skills`：证据链 = 启动日志 `EM.startWatchers` 监视该路径、`capabilities.json` + `installed-skills.json` 都在同级 `.office-claw`、已迁移的 7 个专家都在该 skills 目录。
- 修复：`probe()` 改以「注册文件（capabilities/installed-skills）所在的 `.office-claw`，其同级 `skills`」为强判据（`layout=app-data`）；仅当完全没有注册文件时才回退到内置目录并打「可疑/可能写错」告警（`layout=builtin-fallback`）。`app_skills()` / `describe()` 同步更新。所有迁移器与校验脚本本就统一走 `ec.app_skills()`，一处改全链路生效。
- 影响：这解释了两台机器为何表现不同——本机（1.7.6）一直在正确的 `.office-claw/skills` 写入故正常；而按 1.8.x 误判写入内置目录的机器会「迁移成功、应用读不到」。

**合并官方 1.7.7 的 repair_catalog.py**：已坏机器一次性急救脚本，默认只读体检、`--fix` 先备份再原子写补齐四键；改造为走 `env_config` 统一路径探测，能自动定位数据目录与安装根下的 user-catalogs（去重），不再依赖手工 `--home`。

**验证**：本机实测探测从错选 `office-claw-skills` 纠正为 `...\OfficeAce\.office-claw\skills`（含已迁移 7 专家的 78 个技能库）；三种布局场景（内置兜底告警 / 注册文件+skills / 无安装根）与显式 `--app-root` 覆盖均正确；repair_catalog 本机体检四键齐备、事故态精确点名 breeds 且 `--fix` 保留 experts 并生成备份；全脚本编译通过。

---

## 1.8.3 修复记录（2026-12-08，catalog.json 缺 breeds → 第四次重启失败）

拿到目标机崩溃堆栈（`2026-12-08T031317889Z-NativeServiceHostError.json`）：
`[api] Fatal error: TypeError: g.breeds is not iterable at Ko (chunk-7HOK4TII.js:13:124)`，
api pid=4976 exit=1 → `SERVICE_PROCESS_EXITED` → NativeServiceHost `exited before runtime state
became ready`。与 provider/model 判据无关，是 catalog 结构问题。

- **根因**：`migrate_desktop.py` 用 `{"experts": []}` 初始化 `user-catalogs/catalog.json`，只写
  experts、从不写 breeds。目标机该文件缺失时被写成 experts-only 残缺格式；应用启动主流程
  `Ko()` 遍历 `g.breeds`（undefined）抛 TypeError，未捕获，api 进程崩溃。本机（1.7.6 成功）该文件
  本就是完整结构（breeds=[] 等齐全），故不触发——又是"目标机初始状态不同"的分水岭。同一 bug 在
  迁移后运行时 `POST /api/experts` 触发过 7 次（请求级 500 被捕获、进程存活），重启时才致命。
- **修复**：`migrate_suite.py` 新增 `ensure_catalog_skeleton()`（新建用完整骨架 / 已坏文件就地补全 /
  坏类型归位）；`migrate_desktop.py` 与 `migrate_suite.py` 两处 catalog 写入都改走它。
  `cold_precheck.py` 增加 user-catalogs/*.json 的 breeds/roster 结构硬校验；`verify_install.py`
  第 3 步也校验 catalog.json 的 breeds 字段（此前第 4 步选主目录时明确排除了 catalog.json，
  是盲区）。
- **验证**：骨架函数三场景（残缺补全 / 坏类型归位 / 完整不变）通过；cold_precheck 事故态精确报
  1 条、补全后 0 条；本机正常数据 0 问题；全脚本编译通过。

## 1.8.2 修复记录（2026-12-08，1.8.1 运行配置判据回归 → 第三次重启失败）

用户给出关键对照：**本机用 1.7.6 迁移成功且一直正常（33 个专家卡全是 `huawei-maas`），
另一台纯 v3 机器用 1.8.1 迁移后重启失败**。据此定位到 1.8.1 的回归，而非继续追路径问题。

- **根因**：1.7.6 的 `model_catalog()` 只读 `~/.office-claw/model.json`（本机含 `huawei-maas`），
  1.8.1 改成优先读 v3 `provider-profiles.json` 的 `providers[]` **全表**并叠加 `model.json`。
  纯 v3 机器上 catalog 变成 6 个内置 provider（含 `claude`，其 `bootstrapBindings.anthropic`
  为 `enabled:false/mode:skip`），且**不含** `huawei-maas`；`detect_runtime_profile()` 的
  `valid()` 于是把 83 个预置专家在用的 `huawei-maas` 全判非法，落到 `next(iter(catalog))`
  = `claude` / `claude-opus-4-6[1m]` 写入 7 个新专家卡（对话记录第 76、90 行实证）。
- **为什么本机没事**：本机有 `model.json`（`huawei-maas`），1.8.1 的 catalog 里仍含该别名，
  FALLBACK 命中，选出的值与 1.7.6 一致。**有没有 `model.json` 就是两台机器的分水岭**。
- **修正**：
  1. `env_config.detect_model_catalog()` 按 `activeProfileId` / `bootstrapBindings.enabled`
     / `accountRef` / `api_key` 账号推导**启用 provider**；v3 命中时不再混入 `model.json`
     的历史别名（那条别名正是「手工造 model.json 把校验喂绿」的入口）。
  2. 新增 `disabled_providers()`（明确停用黑名单）与 `baseline_profile()`
     （存量专家里出现次数最多的组合，作为应用真正接受值的权威基准）。
  3. `runtime_contract.detect_runtime_profile()` 重排优先级：已迁移专家 → **存量专家基准**
     → v3 启用 provider（仅全新机器）→ FALLBACK（带告警）。不再用 catalog 白名单过滤存量配置。
  4. 新增 `scripts/cold_precheck.py`：**不依赖运行态 API**，直接按冷加载口径扫全部注册 JSON，
     硬拦 JSON 解析失败 / 停用 provider / 凭空 provider / model 与声明不符；把历史别名按
     兼容值放行。`migrate_desktop.py --install` 安装后自动调用。
  5. `env-resolved.json` schema 升到 `officeace-env/v2`，旧的（被手工 `--refresh-env` 刷过、
     含错误 catalog 的）回填自动失效、强制重探。
- **回归验证**：本机（1.7.6 成功案例）选 `huawei-maas/deepseek-v4.1-flash`、冷启动预检「通过」；
  模拟另一台（83 个 `huawei-maas` 预置专家、纯 v3 无 model.json）选 `huawei-maas/deepseek-v4.1-flash-1017`；
  全新纯 v3 机器选 `modelarts-shared/deepseek-v4.1-flash-1017`；事故态（7 个卡写成 claude）
  预检精确报出 8 个问题、修正后转「通过」。

## 1.8.1 修复记录（2026-12-07，消除剩余写死路径）

1.8.0 之后全量扫描脚本，补掉四处「换机器/换版本就露馅」的残留硬编码：

- **本地 API 地址**：`officeace_api.py` / `check_runtime.py` 原先写死 `https://127.0.0.1:3004`。现由 `env_config._detect_api_base()` 从环境变量 `OFFICEACE_API_BASE` > 启动日志监听地址 > 默认 3004 探测，写入 `env-resolved.json.apiBase`；`connect()` / `--base` 缺省时读取回填值。
- **预演 staging 目录**：`migrate.py:staging_for()` 原用 `Path.home()`，忽略 `--officeace-home`。现跟随传入的 home。
- **校验告警文案**：`verify_install.py` 镜像不同步告警里写死的 skill 路径改为 `<SKILL_DIR>` 占位符。
- **模型组合兜底**：`runtime_contract.detect_runtime_profile()` 在 catalog 完全读不到时仍返回写死的 `huawei-maas/deepseek-v4.1-flash`，现额外打 stderr 可见告警，不再是静默猜值。

保留不改（合理、非隐患）：各脚本 `--officeace-home` 默认值 `~/.office-claw`（可覆盖）、`find_app_root` 的兄弟目录兜底（探测失败才走）、`tests/` 里的固定测试结构、`references/` 里的文档路径示例。

## 1.8.0 修复记录（2026-12-07，迁移后重启 OfficeAce 仍失败——路径模型不匹配）

- **根因**：1.7.6 只修了「非原子写盘」，未修「写死路径与新版本 OfficeAce 不匹配」。实测新版（build 1.9.0）把技能库根目录从 `<app-root>/.office-claw/skills` 改成 `<app-root>/office-claw-skills`，把运行配置从 `~/.office-claw/model.json` 改成 `provider-profiles.json`(v3)；且安装根可能在 AppData 下，`find_app_root()` 旧探测（只看 `~/OfficeAce` 兄弟目录）找不到。1.7.x 的写入端和 `verify_install.py` 共用同一套写死旧路径，形成「自检自证闭环」——全绿但应用从新路径读不到，重启即崩。
- **修复**：新增 `scripts/env_config.py`——迁移前多源证据链探测（known-project-roots.json / 启动日志 projectRoot / 常见安装位 / 环境变量），识别安装根、技能库目录、配置来源与模型目录，原子回填到 `env-resolved.json`。`migrate.py` 入口自动调用（支持 `--app-root` / `--refresh-env`）；`migrate_desktop.py` / `migrate_suite.py` / `verify_install.py` / `mirror_sync.py` / `runtime_contract.py` 全部改走统一路径解析。
- **配置判据修正**：`model_catalog()` 兼容 v3；`KNOWN_BAD_PROFILES` 移除 `modelarts-shared`（新版合法），是否可用一律以本机 catalog 为准，不再手工造 model.json。
- **兼容与回退**：`env-resolved.json` 缺失/损坏时所有脚本回退 1.7.x 旧逻辑；探测失败只警告不阻断；JSON 输出协议保持不变。
- 回归：本机（新版结构）探测得布局=new、安装根=`~/OfficeAce`、技能库=`office-claw-skills`；纯 v3 环境（仅 modelarts-shared）能正确选出 `modelarts-shared/deepseek-v4.1-flash-1017`；全脚本 py_compile 通过。

## 1.7.6 修复记录（2026-12-04，重启打不开因素全面审计）

- **专家卡落盘非原子（唯一残留的注册类直写）**：migrate_suite 安装阶段专家卡先 `copy2` 直接覆盖再补写头像，中断会留下半截 JSON——服务重启加载 `experts/*.json` 解析失败即崩。修复：改为读 staging 卡 + 头像定版后一律走 `write_json` 原子写。
- **capabilities.json 空值防御**：键缺失或为 null 时 `caps["capabilities"].append` 抛 TypeError/KeyError，安装中途崩溃留下半装状态。migrate_suite 与 migrate_desktop 两处均已加 `setdefault` + isinstance 过滤。
- **技能目录复制窗口收敛**：数据目录与应用技能存储的 `rmtree → copytree` 之间应用启动扫描会撞上半目录。三处均改为「先复制到同目录 `.tmp-<pid>` 临时目录，再一次性改名」，窗口从逐文件复制缩为单次 rename。
- 审计确认安全项：全部注册 JSON 走 tmp+fsync+os.replace+回读校验+备份回滚；installed-skills.json 双结构兼容；validate_registry_payload 拦截 i18n dict 字段（防白屏）；API 同步幂等 upsert、409 回退、失败降级不写盘；mirror_sync 不碰注册表；check_runtime / verify_install 只读。回归测试 22 用例全过。

## 1.7.5 修复记录（2026-12-04，跨机器确认弹框消失）

- **弹框确认被闸门文案改没了（根因）**：拦截文案要求「本轮回复只输出这一个问题，不要调用任何工具」，把 OfficeAce 的 `ask_user_question` 弹框提问工具一并禁掉——Agent 被闸门拦截后只能输出纯文本并结束本轮，表现为「不弹框确认、直接中断对话等用户打字」。修复：文案改为要求**调用 ask_user_question 弹框提问**（选项：跨机器 / 不跨机器），仅当环境没有该工具时才退化为纯文本。
- **确认过一次后静默跳过确认（伴生 bug）**：confirmed 标记只看 10 分钟时间窗，不看进程——一次跨机器迁移确认后，10 分钟内任何新的独立 `--install` 直接静默放行，弹框整个被跳过。修复：标记绑定 `confirmedBy` 进程号，入口与子迁移器同进程（importlib 透传）才放行，新安装进程一律重新拦截弹框。
- **票据未消费（伴生 bug）**：文档声称「票据即告消费」但 nonce 仍留在票据文件里，旧票据可无限重放。修复：确认通过后删除 nonce，重放报「票据无效」。
- **回归测试增至 22 用例**：新增「其他进程的 confirmed 标记不得放行」「确认后票据被消费不可重放」两条锁定。

## 1.6.1 修复记录（2026-11-05，二次评审发现）


- **migrate_pkg 的 ID 复用查错目录**：原实现写死 `~/.office-claw`，多数据目录机器上用 `--officeace-home` 时幂等判断仍查默认目录。已改为跟随传入的 home（新增用例锁定）。
- **相对路径检查误伤文档举例**：技能自身无 `scripts/` 目录时，文档里的相对脚本引用降级为提示（警告）而非错误——文档性文字不应判死罪（新增用例锁定）。
- **回归测试增至 16 用例**；测试套件接入每日自动巡检（回归 + 镜像漂移 + 静态校验）。

## 1.6.0 修复记录（2026-11-05，全方位评审后落地）

- **闸门下沉，堵住旁路**：跨机器确认从 migrate.py 内联逻辑抽成公共模块 `scripts/migration_gate.py`，`migrate_desktop.py` / `migrate_suite.py` 直接调用 `--install` 同样被拦截（此前只拦入口，绕过入口即失守）。migrate.py 确认后写 10 分钟 confirmed 标记供子迁移器透传，过期重新拦截。
- **票据加会话标识**：nonce 由 sid（pid+毫秒）+ 日期派生，多会话并发覆盖票据文件时互不误用。
- **冷却可配置**：`--gate-cooldown <秒>` 或环境变量 `ESM_GATE_COOLDOWN`，默认仍为 90 秒。
- **镜像同步自动化（新脚本 `mirror_sync.py`）**：应用读取的是安装目录镜像，改了数据目录不同步＝改了没生效（实测排查三轮）。migrate.py 安装后自动同步；verify_install 对漂移发警告；可独立 `--check` / `--fix` 巡检。
- **回归测试套件（`tests/run_regression_tests.py`）**：14 个用例覆盖闸门七种路径、roster dict 契约、单包过滤不泄漏、七处注册完整性（真实跑一遍合成团队包）、镜像同步。
- **潜伏 bug 修复**：migrate_desktop 调用了不存在的 `log()`（新建用户专家目录时 NameError）；verify_install 遇到 roster 被压成 list 时显式报错而非 AttributeError 崩溃。
- **可移植性**：本文档全部脚本路径改为 `~/` 写法，不再硬编码本机绝对路径。

## 1.4.1 修复记录（2026-11-05，对话栏迁移实测发现）

- **verify_install 团队检查范围泄漏**：`--name` 单包模式下 `cards` 被过滤成 1 张卡，团队检查却拿它与全部注册团队成员比对，把无关团队成员全部误判「没有专家卡」（实测 13 条假 ✗）。修复：团队等全局一致性检查改用未过滤的 `all_card_ids`。
- **手写登记高危**：uid catalog 的 `roster` 是 **dict**（id → {family, roles, lead, available, evaluation, provider, providerProfileId, defaultModel}），用列表推导式追加会把 dict 压成 list 导致 verify 崩溃。登记新专家一律走 runtime_contract 构造器，不要手写 JSON 变换。
- breed variant 必须含 provider=relayclaw + providerProfileId + defaultModel，否则召唤鉴权失败。


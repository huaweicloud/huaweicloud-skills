#!/usr/bin/env python3
"""huawei-cloud-officeace-expert-migration 最小回归测试套件（1.6.0）。

覆盖四个踩过真实事故的坑 + 两个新增机制的单元行为：

  1. 跨机器闸门：发票据 / 无效票据 / 冷却拒绝 / 冷却放行 / 入口确认透传与过期 /
     环境变量覆盖 / dry-run 不拦。
  2. roster dict 结构：构造器产出 dict 且带运行配置；roster 被手写 JSON 变换压成
     list 时 verify_install 必须显式报错（1.4.1 实测崩溃事故）。
  3. verify_install 单包过滤不泄漏：--name 单包模式下，团队等全局一致性检查用
     全量专家卡比对，不得把无关团队成员误判「没有专家卡」（1.4.1 实测 13 条假 ✗）。
  4. 七处注册完整性：跑一次真实迁移（合成团队包 + 临时数据目录），逐处断言
     专家卡 / catalog / breeds+roster / user-experts / user-teams / 应用镜像技能 /
     installed-skills / capabilities 全部就位，且 verify_install 十项全绿。
  5. 镜像同步：漂移检测与 --fix 修复。
  6. 迁移器无未定义名字（log 事故：调用了不存在的助手函数）。

运行：python tests/run_regression_tests.py   （无需 pytest，标准库 unittest）
"""

from __future__ import annotations

import errno
import io
import json
import os
import random
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import migration_gate as gate  # noqa: E402
import mirror_sync  # noqa: E402
import runtime_contract as rc  # noqa: E402
import safe_replace as sr  # noqa: E402
import verify_install  # noqa: E402

PROF, MDL = "prof-x", "model-x"


def read_json(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def write_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def make_png(seed: int = 0, w: int = 64, h: int = 64) -> bytes:
    """合成一张 qualify（≥64px 且 ≥2KB）的真 PNG，供头像链路测试。"""
    rnd = random.Random(seed)
    raw = b"".join(b"\x00" + bytes(rnd.randrange(256) for _ in range(w * 3)) for _ in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- 闸门


class TestGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="esm-gate-")
        self.home = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _run(self, **kw):
        err = io.StringIO()
        with redirect_stderr(err):
            rc_ = gate.enforce(self.home, **kw)
        return rc_, err.getvalue()

    def test_dry_run_not_blocked(self):
        rc_, _ = self._run(install=False)
        self.assertIsNone(rc_)

    def test_blocks_without_ticket_and_issues_nonce(self):
        rc_, err = self._run(install=True)
        self.assertEqual(rc_, 4)
        self.assertIn("GATE-CROSS-MACHINE", err)
        g = read_json(self.home / ".migration-gate.json")
        self.assertTrue(g.get("nonce"))
        self.assertTrue(g.get("sid"))  # 会话标识：并发会话票据互不误用

    def test_rejects_wrong_ticket(self):
        gate.issue(self.home, "x")
        rc_, err = self._run(install=True, confirm_local="deadbeef0000")
        self.assertEqual(rc_, 4)
        self.assertIn("票据无效", err)

    def test_rejects_fast_confirm(self):
        nonce, _ = gate.issue(self.home, "x")
        rc_, err = self._run(install=True, confirm_local=nonce, cooldown=90)
        self.assertEqual(rc_, 4)
        self.assertIn("确认时间过短", err)

    def test_accepts_after_cooldown_and_marks_confirmed(self):
        nonce, _ = gate.issue(self.home, "x")
        p = self.home / ".migration-gate.json"
        g = read_json(p)
        g["ts"] -= 91  # 模拟冷却已过
        write_json(p, g)
        rc_, _ = self._run(install=True, confirm_local=nonce, cooldown=90)
        self.assertIsNone(rc_)
        self.assertTrue(read_json(p).get("confirmed"))

    def test_passthrough_for_entry_confirmed_and_expiry(self):
        p = self.home / ".migration-gate.json"
        write_json(p, {"confirmed": True, "confirmedAt": time.time(),
                       "confirmedBy": os.getpid()})
        rc_, _ = self._run(install=True)  # 入口已确认（同进程）：子迁移器透传放行
        self.assertIsNone(rc_)
        g = read_json(p)
        g["confirmedAt"] -= 601  # 窗口过期：重新拦截，不留永久通行证
        write_json(p, g)
        rc_, _ = self._run(install=True)
        self.assertEqual(rc_, 4)

    def test_confirmed_marker_of_other_process_reblocks(self):
        # 1.7.5 回归锁定：一次确认过后，新的独立安装进程不得凭旧标记静默放行，
        # 否则「执行过一次跨机器迁移后」后续迁移全部跳过弹框确认。
        p = self.home / ".migration-gate.json"
        write_json(p, {"confirmed": True, "confirmedAt": time.time(),
                       "confirmedBy": os.getpid() + 99999})
        rc_, err = self._run(install=True)
        self.assertEqual(rc_, 4)
        self.assertIn("GATE-CROSS-MACHINE", err)

    def test_ticket_consumed_after_confirm(self):
        # 1.7.5 回归锁定：确认后票据即被消费（nonce 删除），旧票据不可重放。
        nonce, _ = gate.issue(self.home, "x")
        p = self.home / ".migration-gate.json"
        g = read_json(p)
        g["ts"] -= 91
        write_json(p, g)
        rc_, _ = self._run(install=True, confirm_local=nonce, cooldown=90)
        self.assertIsNone(rc_)
        self.assertIsNone(read_json(p).get("nonce"))
        rc_, err = self._run(install=True, confirm_local=nonce, cooldown=90)
        self.assertEqual(rc_, 4)
        self.assertIn("票据无效", err)

    def test_cooldown_env_override(self):
        nonce, _ = gate.issue(self.home, "x")
        os_val = os.environ
        os_val["ESM_GATE_COOLDOWN"] = "0"
        try:
            rc_, _ = self._run(install=True, confirm_local=nonce)
            self.assertIsNone(rc_)
        finally:
            os_val.pop("ESM_GATE_COOLDOWN", None)


# ---------------------------------------------------------------- 公共夹具


def build_home(root: Path, roster_as_list: bool = False):
    """构造一个通过 verify 十项检查的最小数据目录（两位专家 + 一条团队）。"""
    home, app = root / "home", root / "app"
    persona = "人设正文，包含判据、输出格式与工作边界。" * 15
    for s in ("sk-a", "sk-b"):
        md = f"---\nname: {s}\ndescription: 测试技能\n---\n\n# {s}\n正文\n"
        (home / "skills" / s).mkdir(parents=True)
        (home / "skills" / s / "SKILL.md").write_text(md, encoding="utf-8")
        (app / ".office-claw" / "skills" / s).mkdir(parents=True)
        (app / ".office-claw" / "skills" / s / "SKILL.md").write_text(md, encoding="utf-8")
    write_json(app / ".office-claw" / "capabilities.json",
               {"capabilities": [{"id": "sk-a", "type": "skill"}, {"id": "sk-b", "type": "skill"}]})
    for sp in (app / ".office-claw" / "installed-skills.json",
               home / ".office-claw" / "installed-skills.json"):
        write_json(sp, {"skills": {"sk-a": {"name": "sk-a"}, "sk-b": {"name": "sk-b"}}})
    write_json(home / "model.json", {PROF: [{"id": MDL}]})
    write_json(home / "connector-owner.local.json", {"ownerUserId": "u1"})
    (home / "users" / "u1").mkdir(parents=True)

    ids = {"card-a": "expert-a-aaaaaaaa", "card-b": "expert-b-bbbbbbbb"}
    skills = {"card-a": ["sk-a"], "card-b": ["sk-b"]}
    for name, eid in ids.items():
        write_json(home / "experts" / f"{name}.json", {
            "expertId": eid, "agentId": eid, "name": name, "displayName": name,
            "nickname": name, "avatar": "", "category": "business",
            "mentionPatterns": [f"@{name}"], "roleDescription": f"{name} 的角色说明",
            "personality": persona, "strengths": [], "skills": skills[name],
            "visibility": "private", "creationSource": "user",
            "defaultModel": MDL, "providerProfileId": PROF, ("agent_" + "created"): True,
        })
    # 1.8.3 起 verify_install 硬校验 catalog.json 必须有可迭代 breeds，
    # 1.8.4 迁移写入也用完整骨架初始化——测试夹具同步补全，避免 experts-only 假阳性。
    write_json(home / "user-catalogs" / "catalog.json",
               {"experts": [{"name": n, "agentId": e} for n, e in ids.items()],
                "breeds": [], "roster": {}, "teams": [], "updatedAt": "2026-01-01T00:00:00"})
    breeds = [{
        "name": n, "id": e,
        "variants": [{"skills": skills[n], "provider": "relayclaw",
                      "providerProfileId": PROF, "defaultModel": MDL}],
        "roleDescription": f"{n} 的角色说明",
    } for n, e in ids.items()]
    roster = {e: rc.roster_entry(e, f"{n} 的角色说明", PROF, MDL, False) for n, e in ids.items()}
    if roster_as_list:
        roster = list(roster.values())  # 复现 1.4.1 的手写登记事故
    write_json(home / "user-catalogs" / "u1.json", {"breeds": breeds, "roster": roster})
    ue = {"experts": [
        rc.user_experts_entry(e, n, "", "business", f"{n} 的角色说明", persona,
                              skills[n], PROF, MDL) for n, e in ids.items()]}
    write_json(home / "users" / "u1" / "user-experts.json", ue)
    write_json(home / "users" / "u1" / "user-teams.json", {"teams": [{
        "teamId": "wb-team-t", "displayName": "测试团",
        "members": [{"expertId": ids["card-a"], "role": "leader", "displayName": "card-a"},
                    {"expertId": ids["card-b"], "role": "teammate", "displayName": "card-b"}],
        "leaderExpertId": ids["card-a"], **rc.team_scalars(),
    }]})
    return home, app


# ---------------------------------------------------------------- 注册结构


class TestRosterDict(unittest.TestCase):
    def test_roster_entry_is_dict_with_runtime_fields(self):
        e = rc.roster_entry("expert-x-1234abcd", "评测", PROF, MDL, False)
        self.assertIsInstance(e, dict)
        for k in ("family", "roles", "lead", "available", "evaluation",
                  "provider", "providerProfileId", "defaultModel"):
            self.assertIn(k, e)
        self.assertEqual(e["provider"], "relayclaw")

    def test_verify_flags_roster_crushed_to_list(self):
        with tempfile.TemporaryDirectory(prefix="esm-roster-") as d:
            home, app = build_home(Path(d), roster_as_list=True)
            res = verify_install.verify(home, None, app)
            self.assertTrue(any("roster" in e and "dict" in e for e in res["errors"]),
                            res["errors"])


class TestSinglePackageNoLeak(unittest.TestCase):
    """1.4.1 回归：--name 单包模式下团队检查用全量卡比对，不误判无关成员缺卡。"""

    def test_only_filter_does_not_leak_team_check(self):
        with tempfile.TemporaryDirectory(prefix="esm-leak-") as d:
            home, app = build_home(Path(d))
            res = verify_install.verify(home, "card-a", app)
            self.assertFalse(any("没有专家卡" in e for e in res["errors"]), res["errors"])

    def test_full_check_passes(self):
        with tempfile.TemporaryDirectory(prefix="esm-full-") as d:
            home, app = build_home(Path(d))
            res = verify_install.verify(home, None, app)
            self.assertEqual(res["errors"], [], res["errors"])


# ---------------------------------------------------------------- 七处注册


class TestSevenRegistrations(unittest.TestCase):
    def test_team_package_installs_everywhere(self):
        with tempfile.TemporaryDirectory(prefix="esm-reg7-") as d:
            root = Path(d)
            home, app = root / "home", root / "app"
            # 数据目录前置条件：模型目录 / 活跃用户 / 用户目录 / 技能注册存储 / 闸门已确认
            write_json(home / "model.json", {"huawei-maas": [{"id": "deepseek-v4.1-flash"}]})
            write_json(home / "connector-owner.local.json", {"ownerUserId": "u1"})
            (home / "users" / "u1").mkdir(parents=True)
            write_json(home / "user-catalogs" / "u1.json", {"breeds": [], "roster": {}})
            for sp in (app / ".office-claw" / "installed-skills.json",
                       home / ".office-claw" / "installed-skills.json"):
                write_json(sp, {"skills": {}})
            write_json(app / ".office-claw" / "capabilities.json", {"capabilities": []})
            (app / "packages" / "green-package" / "web" / "dist" / "avatars").mkdir(parents=True)
            # 测试以「已确认」身份运行：写新鲜 confirmed 标记（绑定本进程）通过闸门透传
            write_json(home / ".migration-gate.json",
                       {"confirmed": True, "confirmedAt": time.time(),
                        "confirmedBy": os.getpid()})

            # 合成 桌面专家平台 团队包：主理人 + 成员 + 包级技能 + 头像
            pkg = root / "ztest-squad"
            manifest = {
                "name": "ztest-squad", "version": "1.0.0",
                "displayName": {"zh": "回归测试小队"},
                "displayDescription": {"zh": "用于回归测试的团队包"},
                "expertType": "team",
                "teamInfo": {"leadAgent": "ztest-lead",
                             "memberAgents": ["ztest-lead", "ztest-member"]},
                "agents": ["agents/ztest-lead.md", "agents/ztest-member.md"],
            }
            write_json(pkg / ".codebuddy-plugin" / "plugin.json", manifest)
            persona = "你是团队的一员，负责按分工交付自己的部分并给出判据。" * 10
            for agent, prof in (("ztest-lead", "团队主理人"), ("ztest-member", "数据分析成员")):
                md = pkg / "agents" / f"{agent}.md"
                md.parent.mkdir(parents=True, exist_ok=True)
                md.write_text(
                    f"---\nname: {agent}\ndisplayName:\n  zh: {agent}\n"
                    f"profession:\n  zh: {prof}\n---\n\n{persona}\n"
                    f"正文点名使用 calc 技能完成计算。\n", encoding="utf-8")
            sk = pkg / "skills" / "calc"
            sk.mkdir(parents=True)
            (sk / "SKILL.md").write_text(
                "---\nname: calc\ndescription: 计算技能\n---\n\n# calc\n负责算数字。\n",
                encoding="utf-8")
            for i, img in enumerate(("ztest-lead.png", "ztest-member.png", "team.png")):
                (pkg / "avatars").mkdir(exist_ok=True)
                (pkg / "avatars" / img).write_bytes(make_png(seed=i))

            import migrate_desktop as mw
            saved = sys.argv
            sys.argv = ["migrate_desktop.py", "--source", str(pkg), "--install",
                        "--officeace-home", str(home), "--app-root", str(app)]
            try:
                rc_ = mw.main()
            finally:
                sys.argv = saved
            self.assertEqual(rc_, 0)

            # ① 专家卡 ② catalog ③ breeds+roster(dict) ④ user-experts ⑤ user-teams
            for name in ("ztest-lead", "ztest-member"):
                self.assertIn("expertId", read_json(home / "experts" / f"{name}.json"), name)
            cat = read_json(home / "user-catalogs" / "catalog.json")
            self.assertTrue({"ztest-lead", "ztest-member"} <= {e["name"] for e in cat["experts"]})
            uc = read_json(home / "user-catalogs" / "u1.json")
            self.assertTrue({"ztest-lead", "ztest-member"} <= {b["name"] for b in uc["breeds"]})
            self.assertIsInstance(uc["roster"], dict)
            self.assertEqual(len(uc["roster"]), 2)
            ue = read_json(home / "users" / "u1" / "user-experts.json")
            self.assertEqual(len(ue["experts"]), 2)
            ut = read_json(home / "users" / "u1" / "user-teams.json")
            self.assertEqual(ut["teams"][0]["teamId"], "wb-team-ztest-squad")
            # ⑥ 应用镜像技能 ⑦ installed-skills ⑧ capabilities
            for sid in ("ztest-lead", "ztest-member", "calc"):
                self.assertTrue((app / ".office-claw" / "skills" / sid / "SKILL.md").is_file(), sid)
            inst = read_json(app / ".office-claw" / "installed-skills.json")
            self.assertTrue({"ztest-lead", "ztest-member", "calc"} <= set(inst["skills"]))
            caps = read_json(app / ".office-claw" / "capabilities.json")
            self.assertTrue({"ztest-lead", "ztest-member", "calc"}
                            <= {c["id"] for c in caps["capabilities"]})
            # 终检：verify 十项全绿
            res = verify_install.verify(home, None, app)
            self.assertEqual(res["errors"], [], res["errors"])


# ---------------------------------------------------------------- 镜像同步


class TestMirrorSync(unittest.TestCase):
    def test_detect_and_fix_drift(self):
        with tempfile.TemporaryDirectory(prefix="esm-mirror-") as d:
            home, app = Path(d) / "home", Path(d) / "app"
            (home / "skills" / "sk1").mkdir(parents=True)
            (home / "skills" / "sk1" / "SKILL.md").write_text(
                "---\nname: sk1\ndescription: v2\n---\n新版\n", encoding="utf-8")
            m = app / ".office-claw" / "skills" / "sk1"
            m.mkdir(parents=True)
            (m / "SKILL.md").write_text("---\nname: sk1\ndescription: v1\n---\n旧版\n",
                                        encoding="utf-8")
            # 1.8.x：env_config 需注册文件佐证才把技能库定位到 app/.office-claw/skills；
            # 真实应用必有 capabilities.json，夹具同步补齐，避免探测落空到 home/skills。
            write_json(app / ".office-claw" / "capabilities.json", {"capabilities": []})
            self.assertEqual([r["status"] for r in mirror_sync.scan(home, app)], ["drift"])
            mirror_sync.fix(home, app)
            self.assertEqual([r["status"] for r in mirror_sync.scan(home, app)], ["same"])

    def test_copy_new_skill_to_mirror(self):
        with tempfile.TemporaryDirectory(prefix="esm-mirror2-") as d:
            home, app = Path(d) / "home", Path(d) / "app"
            (home / "skills" / "new-skill").mkdir(parents=True)
            (home / "skills" / "new-skill" / "SKILL.md").write_text("x\n", encoding="utf-8")
            # 1.8.x：同上，补注册文件让探测落到 app/.office-claw/skills。
            (app / ".office-claw" / "skills").mkdir(parents=True)
            write_json(app / ".office-claw" / "capabilities.json", {"capabilities": []})
            self.assertEqual([r["status"] for r in mirror_sync.scan(home, app)], ["copy-needed"])
            mirror_sync.fix(home, app)
            self.assertTrue((app / ".office-claw" / "skills" / "new-skill" / "SKILL.md").is_file())


class TestRelRefDowngrade(unittest.TestCase):
    """技能无 scripts/ 目录时，文档里的相对脚本引用是举例不是缺陷，应降级为警告。"""

    def test_doc_mention_without_scripts_is_warning(self):
        with tempfile.TemporaryDirectory(prefix="esm-relref-") as d:
            home, app = build_home(Path(d))
            md = home / "skills" / "sk-a" / "SKILL.md"
            md.write_text(md.read_text(encoding="utf-8")
                          + "\n可执行 python scripts/tool.py 查看示例。\n", encoding="utf-8")
            (app / ".office-claw" / "skills" / "sk-a" / "SKILL.md").write_text(
                md.read_text(encoding="utf-8"), encoding="utf-8")
            res = verify_install.verify(home, None, app)
            self.assertFalse(any("相对脚本路径" in e for e in res["errors"]), res["errors"])
            self.assertTrue(any("相对脚本路径" in w for w in res["warnings"]), res["warnings"])


class TestMigratePkgHome(unittest.TestCase):
    """1.6.1 回归：migrate_pkg 的 ID 复用必须跟随传入的 home，不能写死默认目录。"""

    def test_id_reuse_follows_given_home(self):
        with tempfile.TemporaryDirectory(prefix="esm-home-") as d:
            root = Path(d)
            pkg = root / "zhome-pkg"
            write_json(pkg / ".codebuddy-plugin" / "plugin.json", {
                "name": "zhome-pkg", "version": "2.0.0",
                "displayName": {"zh": "Home 测试"},
                "agents": ["agents/zhome-a.md"],
            })
            persona = "单专家人设正文，包含判据、输出格式与工作边界。" * 10
            md = pkg / "agents" / "zhome-a.md"
            md.parent.mkdir(parents=True)
            md.write_text(f"---\nname: zhome-a\ndisplayName:\n  zh: zhome-a\n"
                          f"profession:\n  zh: 顾问\n---\n\n{persona}\n", encoding="utf-8")
            custom = root / "custom-home"
            write_json(custom / "experts" / "zhome-a.json", {"expertId": "expert-from-custom-0000"})
            import migrate_desktop as mw
            plan = mw.migrate_pkg(pkg, custom)
            self.assertEqual(plan["experts"][0]["expert_id"], "expert-from-custom-0000")
            plan_default = mw.migrate_pkg(pkg)
            self.assertNotEqual(plan_default["experts"][0]["expert_id"],
                                "expert-from-custom-0000")


class TestResourceRefs(unittest.TestCase):
    """1.7.3 回归：SKILL.md 引用的 references/scripts/assets 必须可解析。

    背景：技能资源整包丢失时（源 10 个文件只剩 SKILL.md），SKILL.md 里 9 处引用全指空，
    旧版验收只查 `python scripts/x.py` 调用形式，仍报「通过」。
    """

    def test_extract_refs(self):
        text = ("- `references/report-structure.md`：六章结构\n"
                "- `scripts/risk_scorer.py`：风险打分\n"
                "- `assets/T1_专业初筛表_模板.md`：模板\n")
        self.assertEqual(rc.resource_refs(text), [
            "references/report-structure.md",
            "scripts/risk_scorer.py",
            "assets/T1_专业初筛表_模板.md",
        ])

    def test_placeholder_filtered(self):
        text = ("命令一律用绝对路径，不要写 `scripts/xxx.py`；"
                "模板见 references/{name}.md")
        self.assertEqual(rc.resource_refs(text), [])

    def _append_ref(self, home, app, skill, line):
        for base in (home / "skills" / skill, app / ".office-claw" / "skills" / skill):
            md = base / "SKILL.md"
            md.write_text(md.read_text(encoding="utf-8") + "\n" + line + "\n", encoding="utf-8")

    def test_missing_resource_is_error(self):
        with tempfile.TemporaryDirectory(prefix="esm-refs-") as d:
            home, app = build_home(Path(d))
            self._append_ref(home, app, "sk-a", "先读 `references/kb.md` 再作答。")
            res = verify_install.verify(home, None, app)
            self.assertTrue(any("资源文件不存在" in e for e in res["errors"]), res["errors"])

    def test_cross_skill_ref_not_error(self):
        """人设技能引用同包另一技能的资源、且专家同时挂载两者 → 不算缺失。"""
        with tempfile.TemporaryDirectory(prefix="esm-refs-cross-") as d:
            home, app = build_home(Path(d))
            self._append_ref(home, app, "sk-a", "按 `references/taxonomy.md` 分类。")
            for base in (home / "skills", app / ".office-claw" / "skills"):
                kb = base / "sk-b" / "references" / "taxonomy.md"
                kb.parent.mkdir(parents=True, exist_ok=True)
                kb.write_text("# 分类表\n", encoding="utf-8")
            card = read_json(home / "experts" / "card-a.json")
            card["skills"] = ["sk-a", "sk-b"]
            write_json(home / "experts" / "card-a.json", card)
            res = verify_install.verify(home, None, app)
            self.assertFalse(any("资源文件不存在" in e for e in res["errors"]), res["errors"])


class TestPathSafety(unittest.TestCase):
    """第三方包名和清单路径不得逃逸源包或 OfficeAce 数据目录。"""

    def test_normalize_slug_rejects_traversal_absolute_empty(self):
        for raw in ("", " ", "../../escape", "a/../b", "/tmp/evil", r"C:\temp\evil"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                rc.normalize_slug(raw)

    def test_normalize_slug_basenames_separator_names(self):
        self.assertEqual(rc.normalize_slug("folder/agent-a"), "agent-a")
        self.assertEqual(rc.normalize_slug(r"folder\agent-b"), "agent-b")
        self.assertEqual(rc.normalize_slug("agent-c"), "agent-c")

    def test_malicious_agent_name_cannot_escape_home(self):
        import migrate_desktop as mw
        with tempfile.TemporaryDirectory(prefix="esm-traversal-") as tmp:
            root = Path(tmp)
            pkg, home = root / "pkg", root / "home"
            md = pkg / "agents" / "a.md"
            md.parent.mkdir(parents=True)
            md.write_text("---\nname: ../../../../escape\ndisplayName: Evil\n---\npersona\n", encoding="utf-8")
            with mock.patch.object(mw, "find_app_root", return_value=None):
                with self.assertRaisesRegex(ValueError, "路径穿越"):
                    mw.build_experts(pkg, {"agents": ["agents/a.md"]}, home)
            self.assertFalse((root / "escape.json").exists())

    def test_absolute_agent_name_rejected(self):
        import migrate_desktop as mw
        with tempfile.TemporaryDirectory(prefix="esm-absolute-") as tmp:
            root = Path(tmp)
            pkg, home = root / "pkg", root / "home"
            md = pkg / "agents" / "a.md"
            md.parent.mkdir(parents=True)
            md.write_text(f"---\nname: {root / 'evil'}\ndisplayName: Evil\n---\npersona\n", encoding="utf-8")
            with mock.patch.object(mw, "find_app_root", return_value=None):
                with self.assertRaisesRegex(ValueError, "绝对路径"):
                    mw.build_experts(pkg, {"agents": ["agents/a.md"]}, home)

    def test_agent_manifest_path_cannot_escape_package(self):
        import migrate_desktop as mw
        with tempfile.TemporaryDirectory(prefix="esm-agent-path-") as tmp:
            root = Path(tmp)
            pkg, home = root / "pkg", root / "home"
            outside = root / "outside.md"
            outside.write_text("---\nname: evil\n---\npersona\n", encoding="utf-8")
            pkg.mkdir()
            with mock.patch.object(mw, "find_app_root", return_value=None):
                with self.assertRaisesRegex(ValueError, "逃逸"):
                    mw.build_experts(pkg, {"agents": ["../outside.md"]}, home)

    def test_skill_manifest_path_cannot_escape_package(self):
        import migrate_desktop as mw
        with tempfile.TemporaryDirectory(prefix="esm-skill-path-") as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            for rel in ("../outside", str(root / "outside")):
                with self.subTest(rel=rel), self.assertRaises(ValueError):
                    mw.package_skill_names(pkg, {"skills": [rel]})

    def test_suite_allowlists_reject_escaping_paths(self):
        import migrate_suite as ms
        with tempfile.TemporaryDirectory(prefix="esm-suite-path-") as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            outside = root / "outside.md"
            outside.write_text("outside", encoding="utf-8")
            with self.assertRaises(ValueError):
                ms.enumerate_skills(pkg, {"skills": ["../outside"]})
            with self.assertRaises(ValueError):
                ms.load_agent_prompt(pkg, {"agents": [{"prompt": "../outside.md"}]})


class TestApiHostSafety(unittest.TestCase):
    def test_only_loopback_hosts_are_allowed(self):
        import env_config as ec
        self.assertEqual(ec.normalize_api_base("https://0.0.0.0:3004"), "https://127.0.0.1:3004")
        self.assertEqual(ec.normalize_api_base("https://localhost:3004"), "https://127.0.0.1:3004")
        self.assertEqual(ec.normalize_api_base("https://[::1]:3004"), "https://[::1]:3004")
        for value in ("https://example.com", "https://192.168.1.2", "https://user:pass@127.0.0.1",
                      "https://127.0.0.1/api", "file:///tmp/socket"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ec.normalize_api_base(value)

    def test_connect_rejects_remote_before_reading_cookie(self):
        import officeace_api as oa
        with mock.patch.object(oa, "session_cookie") as cookie:
            api, note = oa.connect(Path("unused"), base="https://example.com")
        self.assertIsNone(api)
        self.assertIn("回环", note)
        cookie.assert_not_called()

    def test_runtime_check_rejects_remote_before_reading_cookie(self):
        import check_runtime as cr
        with mock.patch.object(sys, "argv", ["check_runtime.py", "--home", "unused", "--base", "https://example.com"]), \
                mock.patch.object(cr, "session_cookie") as cookie:
            self.assertEqual(cr.main(), 2)
        cookie.assert_not_called()


class TestEnvConfigCacheIsolation(unittest.TestCase):
    def test_cache_is_written_under_home_not_skill_directory(self):
        import env_config as ec
        with tempfile.TemporaryDirectory(prefix="esm-cache-location-") as tmp:
            home = Path(tmp) / "home"
            cfg = {"home": str(home), "schema": "officeace-env/v2"}
            path = ec.save(cfg, home=home)
            self.assertEqual(path, home / ".office-claw" / "env-resolved.json")
            self.assertTrue(path.is_file())
            self.assertEqual(ec.load(home)["home"], str(home))
            self.assertFalse((ec.skill_root() / "env-resolved.json").exists())

    def test_explicit_home_bypasses_cached_default_paths(self):
        import env_config as ec

        with tempfile.TemporaryDirectory(prefix="esm-env-cache-") as tmp:
            root = Path(tmp)
            home = root / "fixture-home"
            app = root / "fixture-app"
            cached = {
                "home": str(root / "cached-home"),
                "appRoot": str(root / "cached-app"),
                "skillsStore": str(root / "cached-home" / "skills"),
                "capabilities": str(root / "cached-home" / "capabilities.json"),
                "installedSkillsApp": str(root / "cached-app" / "installed-skills.json"),
            }
            fixture = {
                "home": str(home),
                "appRoot": str(app),
                "skillsStore": str(home / "skills"),
                "capabilities": str(home / "capabilities.json"),
                "installedSkillsApp": str(app / "installed-skills.json"),
            }
            with mock.patch.object(ec, "load", return_value=cached), \
                    mock.patch.object(ec, "probe", return_value=fixture) as probe:
                paths = ec.paths(home=home)
            probe.assert_called_once_with(home, None)
            self.assertEqual(paths["home"], home)
            self.assertEqual(paths["app_root"], app)
            self.assertEqual(paths["skills_store"], home / "skills")

    def test_explicit_home_is_used_by_app_skills_accessor(self):
        import env_config as ec

        with tempfile.TemporaryDirectory(prefix="esm-env-cache-") as tmp:
            root = Path(tmp)
            home = root / "fixture-home"
            cached = {
                "home": str(root / "cached-home"),
                "appRoot": str(root / "cached-app"),
                "skillsStore": str(root / "cached-home" / "skills"),
                "capabilities": str(root / "cached-home" / "capabilities.json"),
                "installedSkillsApp": str(root / "cached-app" / "installed-skills.json"),
            }
            fixture = dict(cached, home=str(home), skillsStore=str(home / "skills"))
            with mock.patch.object(ec, "load", return_value=cached), \
                    mock.patch.object(ec, "probe", return_value=fixture):
                self.assertEqual(ec.app_skills(home), home / "skills")


class TestMigrateSourceRoots(unittest.TestCase):
    def test_absolute_and_wildcard_roots_are_supported(self):
        import migrate as migrate_cli

        with tempfile.TemporaryDirectory(prefix="esm-source-") as tmp:
            root = Path(tmp)
            pkg = root / "market-a" / "plugins" / "qa-pkg"
            (pkg / ".codebuddy-plugin").mkdir(parents=True)
            (pkg / "agents").mkdir()
            write_json(pkg / ".codebuddy-plugin" / "plugin.json", {
                "name": "qa-pkg",
                "displayName": "QA Package",
                "agents": ["qa-agent"],
            })
            with mock.patch.object(migrate_cli, "SOURCE_ROOTS", []), \
                    mock.patch.dict(os.environ, {"ESM_SOURCE_ROOTS": ""}):
                found = migrate_cli.scan_roots([
                    str(root / "market-a" / "plugins"),
                    str(root / "market-*" / "plugins"),
                ])
            self.assertEqual([item["path"] for item in found], [pkg])
            self.assertEqual(found[0]["kind"], "expert")


class TestRepairAvatarsCli(unittest.TestCase):
    def test_help_evaluates_default_source_root_without_crashing(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "repair_avatars.py"), "--help"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--source-root", proc.stdout)


class TestSafeReplace(unittest.TestCase):
    """Windows 技能目录替换：有界重试、失败回滚、非瞬态快速失败与跨进程互斥。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="esm-replace-")
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.dst = self.root / "skill-a"
        self.src = self.root / ".skill-a.tmp-1"
        self.dst.mkdir()
        (self.dst / "version.txt").write_text("old", encoding="utf-8")
        self.src.mkdir()
        (self.src / "version.txt").write_text("new", encoding="utf-8")

    @staticmethod
    def _locked():
        return PermissionError(errno.EACCES, "simulated transient lock")

    def _patch_io(self, fake):
        sleeps = []
        patches = [
            mock.patch.object(sr, "_rename", side_effect=fake),
            mock.patch.object(sr, "_sleep", side_effect=sleeps.append),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return sleeps

    def test_first_transient_failure_retries_and_replaces(self):
        real_rename = sr._rename
        calls = []

        def flaky(a, b):
            calls.append((Path(a), Path(b)))
            if Path(a) == self.src and Path(b) == self.dst and len(
                    [c for c in calls if c[0] == self.src and c[1] == self.dst]) == 1:
                raise self._locked()
            real_rename(a, b)

        sleeps = self._patch_io(flaky)
        sr.replace_directory(self.src, self.dst)
        self.assertEqual((self.dst / "version.txt").read_text(encoding="utf-8"), "new")
        self.assertFalse(self.src.exists())
        self.assertEqual(sleeps, [0.2])
        self.assertEqual(len(calls), 3)  # 旧目录→备份、新目录失败一次、新目录→目标
        self.assertEqual(list(self.root.glob(".skill-a.bak-*")), [])

    def test_cleanup_policy_block_keeps_success_and_backup(self):
        err = io.StringIO()
        with mock.patch.object(sr.shutil, "rmtree", side_effect=SystemExit("bulk delete protected")), \
                redirect_stderr(err):
            sr.replace_directory(self.src, self.dst)
        self.assertEqual((self.dst / "version.txt").read_text(encoding="utf-8"), "new")
        backups = list(self.root.glob(".skill-a.bak-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "version.txt").read_text(encoding="utf-8"), "old")
        self.assertIn("备份暂未清理", err.getvalue())

    def test_persistent_transient_failure_rolls_back(self):
        real_rename = sr._rename

        def always_locked_for_new(a, b):
            if Path(a) == self.src and Path(b) == self.dst:
                raise self._locked()
            real_rename(a, b)

        sleeps = self._patch_io(always_locked_for_new)
        with self.assertRaises(sr.DirectoryReplaceError) as cm:
            sr.replace_directory(self.src, self.dst)
        self.assertIn("已恢复旧目录", str(cm.exception))
        self.assertEqual((self.dst / "version.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual((self.src / "version.txt").read_text(encoding="utf-8"), "new")
        self.assertEqual(sleeps, [0.2, 0.5, 1.0])
        self.assertEqual(list(self.root.glob(".skill-a.bak-*")), [])

    def test_non_transient_error_is_not_retried(self):
        real_rename = sr._rename

        def invalid_for_new(a, b):
            if Path(a) == self.src and Path(b) == self.dst:
                raise OSError(errno.EINVAL, "simulated non-transient error")
            real_rename(a, b)

        sleeps = self._patch_io(invalid_for_new)
        with self.assertRaises(sr.DirectoryReplaceError) as cm:
            sr.replace_directory(self.src, self.dst)
        self.assertIn("已恢复旧目录", str(cm.exception))
        self.assertEqual(sleeps, [])
        self.assertEqual((self.dst / "version.txt").read_text(encoding="utf-8"), "old")

    def test_rollback_failure_preserves_backup_and_reports_path(self):
        real_rename = sr._rename
        backup_holder = []

        def fail_new_and_rollback(a, b):
            a, b = Path(a), Path(b)
            if a == self.src and b == self.dst:
                raise self._locked()
            if a.name.startswith(f".{self.dst.name}.bak-") and b == self.dst:
                raise self._locked()
            if a == self.dst and b.name.startswith(f".{self.dst.name}.bak-"):
                backup_holder.append(b)
            real_rename(a, b)

        sleeps = self._patch_io(fail_new_and_rollback)
        with self.assertRaises(sr.DirectoryReplaceError) as cm:
            sr.replace_directory(self.src, self.dst)
        msg = str(cm.exception)
        self.assertIn("回滚失败", msg)
        self.assertEqual(len(backup_holder), 1)
        self.assertIn(str(backup_holder[0]), msg)
        self.assertFalse(self.dst.exists())
        self.assertEqual((backup_holder[0] / "version.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual((self.src / "version.txt").read_text(encoding="utf-8"), "new")
        self.assertEqual(len(sleeps), 6)  # 新目录 3 次退避 + 回滚 3 次退避

    def test_cross_process_lock_serializes_same_target(self):
        signal = self.root / "locked.signal"
        code = (
            "import sys, time\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, sys.argv[3])\n"
            "import safe_replace as sr\n"
            "dst = Path(sys.argv[1])\n"
            "with sr._target_lock(dst, timeout=5):\n"
            "    Path(sys.argv[2]).write_text('locked', encoding='utf-8')\n"
            "    time.sleep(0.8)\n"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", code, str(self.dst), str(signal), str(SCRIPTS)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        deadline = time.monotonic() + 8
        while not signal.exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        if not signal.exists():
            out, err = proc.communicate(timeout=2)
            self.fail(f"child failed to acquire lock: stdout={out!r} stderr={err!r}")
        with self.assertRaises(TimeoutError):
            with sr._target_lock(self.dst, timeout=0.1):
                pass
        self.assertEqual(proc.wait(timeout=8), 0)
        with sr._target_lock(self.dst, timeout=1):
            pass


if __name__ == "__main__":
    unittest.main(verbosity=2)

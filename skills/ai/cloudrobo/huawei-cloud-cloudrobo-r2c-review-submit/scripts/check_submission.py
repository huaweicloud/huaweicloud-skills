"""Check candidate Git mergeability before a requested GitHub PR."""

import argparse
import json
import re
import subprocess
from pathlib import Path


TARGET = "huaweicloud/cloudrobo-sdk-client"
TARGET_URL = re.compile(
    r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
    + re.escape(TARGET) + r"(?:\.git)?/?",
    re.I,
)


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, timeout=120,
    )


def commit_at(repo, ref, explanation):
    result = git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    if result.returncode:
        raise ValueError(explanation)
    return result.stdout.decode("ascii").strip()


def run_checks(args, report):
    target_ref = f"refs/remotes/{args.upstream}/{args.target_branch}"
    if git(args.repo, "check-ref-format", target_ref).returncode:
        raise ValueError("目标分支或上游名称无效")
    if git(args.repo, "check-ref-format", f"refs/heads/{args.target_branch}").returncode:
        raise ValueError("目标分支名称无效")
    remote = git(args.repo, "remote", "get-url", "--all", "--", args.upstream)
    urls = remote.stdout.decode("utf-8", errors="replace").splitlines()
    if remote.returncode or len(urls) != 1 or not TARGET_URL.fullmatch(urls[0]):
        raise ValueError("上游 URL 应指向已确认的 CloudRobo Client 公开仓库")

    candidate = commit_at(args.repo, args.candidate, "无法在本地解析候选 commit")
    report["candidate_commit"] = candidate
    target = commit_at(args.repo, target_ref, "找不到目标远端跟踪引用，请先同步目标分支")
    report["target_commit"] = target
    version = git(args.repo, "--version")
    number = re.match(rb"git version (\d+)\.(\d+)", version.stdout)
    if version.returncode or number is None:
        raise ValueError("无法读取 Git 版本")
    if tuple(map(int, number.groups())) < (2, 38):
        raise ValueError("合并预检需要 Git 2.38 或更新版本，请升级后重试")

    merge = git(args.repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", target, candidate)
    parts = merge.stdout.rstrip(b"\0\n").split(b"\0")
    tree = parts[0].decode("ascii", errors="replace")
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", tree):
        raise ValueError("无法计算合并结果，请检查共同基线和 Git 的 merge-tree 支持")
    if merge.returncode == 1 and len(parts) > 1:
        report["mergeability"] = "冲突"
        report["conflict_paths"] = [path.decode("utf-8", errors="replace") for path in parts[1:]]
        raise ValueError("候选与目标分支冲突，请由提交人员解决")
    if merge.returncode != 0:
        raise ValueError("Git 合并预检失败")
    report["mergeability"] = "可合并"
    report["merged_tree"] = tree
    if tree == git(args.repo, "rev-parse", target + "^{tree}").stdout.decode("ascii").strip():
        raise ValueError("合并结果与目标分支相同，请先核对已有 PR 或合入记录")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--upstream", required=True)
    parser.add_argument("--target-branch", required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args()
    report = {
        "repository": TARGET,
        "target_branch": args.target_branch,
        "mergeability": "未检查",
        "review_reminder": "请联系华为云 CloudRobo 研发人员进行人工审核，并与其确认联调视频安排。",
    }
    try:
        run_checks(args, report)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        report["preflight"] = "需处理"
        report["reason"] = str(error)
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 1
    report["preflight"] = "Git 合并预检通过"
    report["scope_note"] = "本脚本未运行型号测试和仓库门禁，请另行核对结果。"
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

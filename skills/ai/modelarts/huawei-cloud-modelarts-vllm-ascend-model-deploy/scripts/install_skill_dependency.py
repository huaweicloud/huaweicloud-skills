#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代为安装本 skill 依赖的华为云 skill(官方 Skills 门户)。

背景: SKILL.md 4.1 / references/model-image-warmup-guide.md §2 要求"依赖 skill 缺失时
先代为安装,装不上才把地址给用户"。门户是 SPA,不能只靠 curl 首页拿安装命令;本脚本
走门户同源的官方接口:

  1. GET  {DETAIL_API}/{skill_name}                     -> skill_id
  2. POST {DOWNLOAD_API} {"skill_id": "..."}            -> download_url(zip)
  3. 下载 zip -> 校验路径 -> 解压到 <repo>/.cac/skills/<skill_name>/
  4. 校验 SKILL.md 存在

用法:
  python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management
  python -B scripts/install_skill_dependency.py huawei-cloud-modelarts-infer2-management --check
  python -B scripts/install_skill_dependency.py <name> --skills-root /path/to/.cac/skills

退出码: 0=已安装/安装成功; 1=安装失败(网络/HTTP/解析/校验); 2=参数错误。
"""

import argparse
import json
import os
import re
import ssl
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile

DETAIL_API = "https://skills-dataset.developer.huaweicloud.com/rest/developer/servlet/hdskillservice/v1/skills"
DOWNLOAD_API = DETAIL_API + "/package/download-url"
ALLOWED_HOSTS = {"skills-dataset.developer.huaweicloud.com", "skills.developer.huaweicloud.com"}
SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
DEFAULT_SKILLS_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
)


def _ssl_context():
    # 企业代理对白名单站点做 TLS 中间人替换证书,与 SKILL.md 的 curl -k 约定一致
    return ssl._create_unverified_context()


def _check_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"URL 不在白名单内: {url}")
    return url


def _request_json(url, payload=None):
    _check_url(url)
    data = None
    headers = {"Accept": "application/json", "User-Agent": "codeagent-skill-installer"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, context=_ssl_context(), timeout=60) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        if resp.status >= 300:
            raise RuntimeError(f"HTTP {resp.status}: {body[:300]}")
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"响应不是合法 JSON: {e}; body={body[:300]}")


def _download(url, dest):
    _check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "codeagent-skill-installer"})
    with urllib.request.urlopen(req, context=_ssl_context(), timeout=120) as resp, open(dest, "wb") as f:
        if resp.status >= 300:
            raise RuntimeError(f"下载失败 HTTP {resp.status}")
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
    if os.path.getsize(dest) <= 0:
        raise RuntimeError("下载文件为空")
    return dest


def _safe_extract(zip_path, dest):
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if not names:
            raise RuntimeError("zip 为空")
        for info in z.infolist():
            name = info.filename
            if name.startswith("/") or ".." in name.split("/"):
                raise RuntimeError(f"zip 含非法路径: {name}")
            # 拒绝符号链接(Unix 模式位 S_IFLNK)
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise RuntimeError(f"zip 含符号链接: {name}")
        os.makedirs(dest, exist_ok=True)
        z.extractall(dest)
    return names


def _installed(skills_root, skill_name):
    return os.path.isfile(os.path.join(skills_root, skill_name, "SKILL.md"))


def main():
    parser = argparse.ArgumentParser(description="代为安装本 skill 依赖的华为云 skill")
    parser.add_argument("skill_name", help="skill 名称,如 huawei-cloud-modelarts-infer2-management")
    parser.add_argument("--check", action="store_true", help="只检查本地是否已安装")
    parser.add_argument("--skills-root", default=DEFAULT_SKILLS_ROOT,
                        help=".cac/skills 目录(默认按脚本位置推导)")
    parser.add_argument("--force", action="store_true", help="已安装时仍重新下载覆盖")
    args = parser.parse_args()

    name = args.skill_name.strip()
    if not SKILL_NAME_RE.match(name):
        print(f"[ERROR] 非法 skill 名称: {name!r}", file=sys.stderr)
        return 2
    skills_root = os.path.abspath(args.skills_root)
    dest = os.path.join(skills_root, name)

    if _installed(skills_root, name):
        if not args.force:
            print(f"[OK] 已安装: {dest}")
            return 0
        print(f"[INFO] --force: 覆盖已安装目录 {dest}")

    if args.check:
        print(f"[MISSING] 未安装: {dest}")
        return 1

    try:
        print(f"[1/4] 查询 skill_id: {name}")
        detail = _request_json(f"{DETAIL_API}/{urllib.parse.quote(name)}")
        skill_id = detail.get("skill_id")
        if not skill_id:
            raise RuntimeError(f"详情响应缺少 skill_id: {detail}")

        print(f"[2/4] 获取下载地址: {skill_id}")
        pkg = _request_json(DOWNLOAD_API, {"skill_id": skill_id})
        download_url = pkg.get("download_url")
        if not download_url:
            raise RuntimeError(f"下载响应缺少 download_url: {pkg}")

        print(f"[3/4] 下载并解压到 {dest}")
        tmp_zip = os.path.join(tempfile.gettempdir(), f"{name}.zip")
        _download(download_url, tmp_zip)
        _safe_extract(tmp_zip, dest)
        try:
            os.remove(tmp_zip)
        except OSError:
            pass

        print("[4/4] 校验 SKILL.md")
        if not _installed(skills_root, name):
            raise RuntimeError(f"解压后未找到 {os.path.join(dest, 'SKILL.md')}")
    except Exception as e:
        print(f"[ERROR] 代为安装失败: {e}", file=sys.stderr)
        print(f"        请改为把门户地址交给用户自行安装: "
              f"https://skills.developer.huaweicloud.com/detail/{name}", file=sys.stderr)
        return 1

    print(f"[OK] 安装完成: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

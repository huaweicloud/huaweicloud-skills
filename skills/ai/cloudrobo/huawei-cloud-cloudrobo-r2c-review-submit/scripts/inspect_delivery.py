"""Inventory a vendor ZIP or directory without extracting or executing it."""

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile


VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi", ".wmv"}
TEXT_EXTENSIONS = {".md", ".txt", ".rst", ".json", ".yaml", ".yml", ".csv", ".url"}
MAX_TEXT = 1024 * 1024
MAX_HASH_BYTES = 256 * 1024 * 1024
VIDEO_LABEL = re.compile(r"视频|录像|录屏|\bvideo\b|screen[\s_-]*recording", re.I)
URL = re.compile(r"https?://[^\s<>()\[\]\"'|，。；、]+", re.I)
HASH_LINE = re.compile(r"([0-9a-fA-F]{64})[ \t]+\*?(.+)")
READ_ERRORS = (OSError, ValueError, RuntimeError, BadZipFile, NotImplementedError)


def relative_name(name):
    path = PurePosixPath(name)
    if (
        not path.parts or path.is_absolute() or ".." in path.parts
        or "\\" in name or "\0" in name or re.match(r"^[a-zA-Z]:", name)
    ):
        raise ValueError("expected a safe relative path")
    return path.as_posix()


def zip_entries(archive):
    entries, unsafe, seen = {}, [], set()
    for member in archive.infolist():
        try:
            name = relative_name(member.orig_filename)
            kind = stat.S_IFMT(member.external_attr >> 16)
            if name in seen or kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError("duplicate or special ZIP entry")
        except ValueError:
            unsafe.append(member.orig_filename)
            continue
        seen.add(name)
        if not member.is_dir() and kind != stat.S_IFDIR:
            entries[name] = (member.file_size, member)
    return entries, unsafe


def directory_entries(root):
    entries, unsafe, skipped = {}, [], []
    def onerror(error):
        skipped.append(str(error.filename or root))

    for parent, dirs, files in os.walk(root, followlinks=False, onerror=onerror):
        for name in list(dirs) + files:
            path = Path(parent) / name
            relative = path.relative_to(root).as_posix()
            try:
                info = path.lstat()
            except OSError:
                skipped.append(relative)
                continue
            if stat.S_ISREG(info.st_mode):
                entries[relative] = (info.st_size, path)
            elif not stat.S_ISDIR(info.st_mode):
                unsafe.append(relative)
                if name in dirs:
                    dirs.remove(name)
    return entries, unsafe, skipped


def hash_manifest(name, text, entries, open_file):
    result = {
        "path": name, "checked": 0, "matched": 0,
        "mismatches": [], "missing": [], "skipped": [], "invalid_lines": [],
    }
    bytes_left = MAX_HASH_BYTES
    seen = set()
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        match = HASH_LINE.fullmatch(line.strip())
        try:
            if not match:
                raise ValueError("invalid checksum line")
            expected, reference = match.groups()
            target = (PurePosixPath(name).parent / relative_name(reference)).as_posix()
            if target in seen:
                raise ValueError("duplicate checksum entry")
        except ValueError:
            result["invalid_lines"].append(number)
            continue
        seen.add(target)
        if target not in entries:
            result["missing"].append(target)
            continue
        size, entry = entries[target]
        if size > bytes_left:
            result["skipped"].append(target)
            continue
        bytes_left -= size
        digest = hashlib.sha256()
        try:
            with open_file(entry) as source:
                for block in iter(lambda: source.read(65536), b""):
                    digest.update(block)
        except READ_ERRORS:
            result["skipped"].append(target)
            continue
        result["checked"] += 1
        if digest.hexdigest() == expected.lower():
            result["matched"] += 1
        else:
            result["mismatches"].append(target)
    return result


def video_host(url, labelled):
    try:
        parsed = urlsplit(url)
        if labelled or PurePosixPath(parsed.path).suffix.lower() in VIDEO_EXTENSIONS:
            return parsed.hostname
    except ValueError:
        return None
    return None


def inspect(entries, open_file, unsafe, skipped, supplied_links):
    code = {"robot_config": [], "cloud_example": [], "hardware_adapter": []}
    hardware_adapter_groups = {}
    video_files, video_links, baselines, checksums, evidence = [], [], [], [], []
    for name, (size, entry) in sorted(entries.items()):
        path = PurePosixPath(name)
        stem, suffix = path.stem.lower(), path.suffix.lower()
        if suffix in {".yaml", ".yml"} and (stem.startswith("robot_") or "config" in path.parts):
            code["robot_config"].append(name)
        is_cloud_example = stem.endswith("_cloud_adapter") or stem == "cloud_adapter"
        if suffix == ".py" and is_cloud_example:
            code["cloud_example"].append(name)
        is_hardware_entry = stem in {"adapter", "factory"} or stem.endswith(("_adapter", "_factory"))
        if suffix == ".py" and not is_cloud_example and is_hardware_entry:
            code["hardware_adapter"].append(name)
            if "robots" in path.parts:
                robots_index = max(index for index, part in enumerate(path.parts) if part == "robots")
                group_depth = min(robots_index + 2, len(path.parts) - 1)
                group = PurePosixPath(*path.parts[:group_depth]).as_posix()
            else:
                group = path.parent.as_posix()
            hardware_adapter_groups.setdefault(group, []).append(name)
        if suffix in VIDEO_EXTENSIONS and size:
            video_files.append(name)
        if "evidence" in path.parts:
            evidence.append(name)
        if suffix not in TEXT_EXTENSIONS and path.name.lower() not in {"readme", "sha256sums"}:
            continue
        if size > MAX_TEXT:
            skipped.append(name)
            continue
        try:
            with open_file(entry) as source:
                text = source.read(MAX_TEXT + 1).decode("utf-8-sig")
            if len(text) > MAX_TEXT:
                skipped.append(name)
                continue
        except READ_ERRORS:
            skipped.append(name)
            continue
        if path.name.lower() in {"sha256sums.txt", "sha256sums"}:
            checksums.append(hash_manifest(name, text, entries, open_file))
        if path.name.lower() == "sdk_baseline.json":
            try:
                record = json.loads(text)
                if isinstance(record, dict):
                    baselines.append({
                        "path": name, "sdk_name": record.get("sdk_name"),
                        "sdk_version": record.get("sdk_version"),
                    })
            except ValueError:
                skipped.append(name)
        for number, line in enumerate(text.splitlines(), 1):
            for url in URL.findall(line):
                host = video_host(url, bool(VIDEO_LABEL.search(line)))
                if host:
                    video_links.append({"path": name, "line": number, "host": host})
    for url in supplied_links:
        host = video_host(url, True)
        if urlsplit(url).scheme.lower() not in {"http", "https"} or not host:
            raise ValueError("--video-link requires a valid HTTP(S) URL")
        video_links.append({"source": "user", "host": host})

    return {
        "file_count": len(entries),
        "code_candidates": code,
        "package_metadata_paths": sorted(name for name in entries if PurePosixPath(name).name == "pyproject.toml"),
        "hardware_adapter_groups": hardware_adapter_groups,
        "sdk_baselines": baselines,
        "checksum_manifests": checksums,
        "evidence_paths": evidence,
        "video_candidates": {"files": video_files, "links": video_links},
        "r06_hint": "待人工确认" if video_files or video_links or skipped or unsafe else "包内未定位，核对交付说明与外部入口",
        "skipped_paths": sorted(set(skipped)),
        "unsafe_entries": sorted(set(unsafe)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("--video-link", action="append", default=[])
    args = parser.parse_args()
    try:
        if args.delivery.is_dir():
            entries, unsafe, skipped = directory_entries(args.delivery)
            report = inspect(entries, lambda path: path.open("rb"), unsafe, skipped, args.video_link)
        else:
            with args.delivery.open("rb") as package:
                with ZipFile(package) as archive:
                    entries, unsafe = zip_entries(archive)
                    report = inspect(entries, archive.open, unsafe, [], args.video_link)
                package.seek(0)
                digest = hashlib.sha256()
                for block in iter(lambda: package.read(65536), b""):
                    digest.update(block)
                report["delivery_sha256"] = digest.hexdigest()
    except READ_ERRORS as error:
        parser.exit(2, f"无法读取交付材料：{error}\n")
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()

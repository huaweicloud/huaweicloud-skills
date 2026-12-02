#!/usr/bin/env python3
"""Static validation for the huawei-cloud-rds-supabase skill package.

Checks the SKILL.md frontmatter and body against the Huawei Cloud skill
spec: required English sections in order, line limit, description length,
tag limit, external-link ban, allowed file extensions, package file count,
reference targets and secret-like strings. Exits non-zero on the first
failure.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_SKILL_DIR = Path(__file__).resolve().parents[1]

REQUIRED_SECTIONS = [
    "Overview",
    "Safety and Authority Boundaries",
    "Prerequisites",
    "Workflow",
    "Core Commands",
    "Parameter Confirmation",
    "Output Format",
    "Verification",
    "Best Practices",
    "References",
    "Notes",
]

REQUIRED_FRONTMATTER_KEYS = ("name", "description")
FORBIDDEN_FRONTMATTER_KEYS = ("metadata",)

MAX_SKILL_MD_LINES = 500
MAX_DESCRIPTION_CHARS = 1024
MAX_TAGS = 5
MAX_PACKAGE_FILES = 30

ALLOWED_EXTENSIONS = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".py",
    ".sh",
    ".ps1",
    ".csv",
    ".sql",
    ".html",
    ".xml",
}

SECRET_PATTERN = re.compile(
    r"(ey[A-Za-z0-9_-]{20,}|[A-Fa-f0-9]{32,}|HUAWEICLOUD_MCP_RDS_SUPABASE_SERVICE_ROLE_KEY\s*=\s*\S+)"
)

EXTERNAL_LINK_PATTERN = re.compile(r"https?://\S+")

REFERENCE_PATTERN = re.compile(r"references/([a-z0-9-]+\.md)")


def fail(message: str) -> int:
    print(f"validate-skill: {message}")
    return 1


def strip_code_fences(text: str) -> str:
    """Drop fenced code blocks so heading scans only see real headings."""
    prose_lines: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            prose_lines.append(line)
    return "\n".join(prose_lines)


def parse_frontmatter_naive(frontmatter_text: str) -> dict[str, Any]:
    """Minimal line-based parser used when PyYAML is unavailable.

    Supports the flat ``key: value``, inline ``key: [a, b]`` and block list
    forms the spec allows; quoted scalars may span multiple lines.
    """
    data: dict[str, Any] = {}
    lines = frontmatter_text.splitlines()
    index = 0
    list_key: str | None = None
    while index < len(lines):
        line = lines[index]
        index += 1
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and list_key is not None:
            if not isinstance(data.get(list_key), list):
                data[list_key] = []
            data[list_key].append(stripped[2:].strip().strip("'\""))
            continue
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line.rstrip())
        if match is None:
            continue
        key, value = match.group(1), match.group(2).strip()
        list_key = None
        if not value:
            data[key] = None
            list_key = key
            continue
        if value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            data[key] = (
                [item.strip().strip("'\"") for item in inner.split(",") if item.strip()]
                if inner
                else []
            )
            continue
        if value[:1] in ("'", '"') and not value.endswith(value[0]):
            # Quoted scalar spanning multiple lines: join until closing quote.
            parts = [value[1:]]
            while index < len(lines):
                nxt = lines[index].rstrip()
                index += 1
                parts.append(nxt.strip())
                if nxt.endswith(value[0]):
                    break
            joined = " ".join(part for part in parts if part)
            if joined.endswith(value[0]):
                joined = joined[:-1]
            data[key] = joined
            continue
        data[key] = value.strip("'\"")
    return data


def validate(skill_dir: Path) -> int:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return fail("SKILL.md missing")
    text = skill_md.read_text(encoding="utf-8")

    if not text.startswith("---"):
        return fail("frontmatter missing")
    frontmatter_text = text.split("---", 2)[1]

    # Parse the frontmatter as real YAML when available so quoting errors
    # (for example an unquoted value containing ": ") are caught here
    # instead of at load time.
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        yaml = None  # type: ignore[assignment]
    if yaml is not None:
        try:
            data = yaml.safe_load(frontmatter_text)
        except yaml.YAMLError as exc:
            return fail(f"frontmatter YAML is invalid: {exc}")
        if not isinstance(data, dict):
            return fail("frontmatter must be a YAML mapping")
    else:
        # PyYAML unavailable: fall back to a naive line-based parser.
        data = parse_frontmatter_naive(frontmatter_text)

    for key in REQUIRED_FRONTMATTER_KEYS:
        if key not in data:
            return fail(f"frontmatter key missing: {key}")
    for key in FORBIDDEN_FRONTMATTER_KEYS:
        if key in data:
            return fail(f"frontmatter must not contain a metadata block: {key}")

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return fail("frontmatter key missing or empty: name")
    if name != skill_dir.name:
        return fail(
            f"frontmatter name does not match package directory: {name!r} != {skill_dir.name!r}"
        )

    # The repository gate (huawei-cloud-skill-creator yaml-check-frontmatter)
    # requires the version field to be absent.
    if "version" in data:
        return fail("frontmatter must not contain a version field (repository convention)")

    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        return fail("frontmatter key missing or empty: description")
    if len(description) > MAX_DESCRIPTION_CHARS:
        return fail(
            f"description exceeds {MAX_DESCRIPTION_CHARS} characters: {len(description)}"
        )

    tags = data.get("tags")
    if tags is not None:
        if not isinstance(tags, list):
            return fail("frontmatter tags must be a list")
        if len(tags) > MAX_TAGS:
            return fail(f"frontmatter tags exceed {MAX_TAGS} entries: {len(tags)}")

    # Heading scans skip fenced code blocks so example markdown that shows
    # "## ..." inside a fence is not mistaken for a real section heading.
    prose = strip_code_fences(text)
    headings = [
        m.group(1).strip()
        for m in re.finditer(r"^##[ \t]+(.+?)[ \t]*$", prose, flags=re.MULTILINE)
    ]
    positions: list[int] = []
    for section in REQUIRED_SECTIONS:
        if section not in headings:
            return fail(f"section missing: ## {section}")
        positions.append(headings.index(section))
    if positions != sorted(positions):
        return fail("required sections are out of order")

    line_count = len(text.splitlines())
    if line_count >= MAX_SKILL_MD_LINES:
        return fail(f"SKILL.md must stay under {MAX_SKILL_MD_LINES} lines: {line_count}")

    link = EXTERNAL_LINK_PATTERN.search(text)
    if link:
        return fail(f"external link found in SKILL.md: {link.group(0)}")

    match = SECRET_PATTERN.search(text)
    if match:
        return fail("secret-like string found in SKILL.md")

    package_files = [path for path in skill_dir.rglob("*") if path.is_file()]
    if len(package_files) > MAX_PACKAGE_FILES:
        return fail(f"package exceeds {MAX_PACKAGE_FILES} files: {len(package_files)}")
    for path in sorted(package_files):
        if path.suffix.lower() not in ALLOWED_EXTENSIONS:
            return fail(f"file extension not allowed: {path.relative_to(skill_dir)}")

    for reference in REFERENCE_PATTERN.findall(text):
        if not (skill_dir / "references" / reference).is_file():
            return fail(f"broken reference link: {reference}")

    print("validate-skill: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate the skill package against the Huawei Cloud skill spec."
    )
    parser.add_argument(
        "--skill-dir",
        type=Path,
        default=DEFAULT_SKILL_DIR,
        help="skill package directory to validate (default: this script's parent directory)",
    )
    args = parser.parse_args(argv)
    return validate(args.skill_dir.resolve())


if __name__ == "__main__":
    sys.exit(main())

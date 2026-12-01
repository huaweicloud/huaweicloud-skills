#!/usr/bin/env python3
"""Validate this self-contained Skill.

No arguments are required. Return 0 when structure, links, metadata, size, and
credential checks pass. Otherwise print each issue and return 1.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

SKILL_NAME = "huawei-cloud-gaussdb-manage"
REQUIRED_SECTIONS = (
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
)
REQUIRED_REFERENCES = ("iam-policies.md", "verification-method.md", "acceptance-criteria.md")
SECRET_PATTERN = re.compile(
    r"(?i)(?:ak|sk|access[_-]?key|secret[_-]?key|securitytoken)"
    r"\s*[:=]\s*[A-Za-z0-9/+_-]{12,}"
)


def frontmatter(text: str) -> str | None:
    """Extract YAML frontmatter without requiring a YAML parser."""
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    return None if end < 0 else text[4:end]


def _check_frontmatter(text: str, errors: list[str]) -> None:
    meta = frontmatter(text)
    if meta is None:
        errors.append("SKILL.md must start with YAML frontmatter")
        return
    if not re.search(rf"(?m)^name:\s*{re.escape(SKILL_NAME)}\s*$", meta):
        errors.append("The frontmatter name must match the Skill directory name")
    description = re.search(r"(?m)^description:[ \t]*[|>][-+]?[ \t]*\n((?:[ \t]+[^\n]*\n?)+)", meta)
    if not description or not 1 <= len(description.group(1).strip()) <= 1024:
        errors.append("Frontmatter description must be a multiline string of 1 to 1024 characters")
    tags_match = re.search(r"(?m)^tags:[ \t]*\[([^]]*)\][ \t]*$", meta)
    if not tags_match:
        errors.append("The top-level tags list is missing")
    elif len([tag for tag in tags_match.group(1).split(",") if tag.strip()]) > 5:
        errors.append("tags must contain at most five entries")


def _check_documents(root: Path, text: str, errors: list[str]) -> None:
    headings = re.findall(r"(?m)^## (.+)$", text)
    positions = []
    for section in REQUIRED_SECTIONS:
        if section not in headings:
            errors.append(f"Required section is missing: {section}")
        else:
            positions.append(headings.index(section))
    if positions != sorted(positions):
        errors.append("Required sections in SKILL.md are out of order")

    if len(text.splitlines()) >= 500:
        errors.append("SKILL.md must have fewer than 500 lines")

    files = [path for path in root.rglob("*") if path.is_file()]
    if len(files) > 30:
        errors.append("The Skill must contain at most 30 files")
    if sum(path.stat().st_size for path in files) > 40 * 1024 * 1024:
        errors.append("The Skill must not exceed 40 MiB")

    for link in re.findall(r"\]\(([^)]+)\)", text):
        if link.startswith("#"):
            continue
        path = (root / link.split("#", 1)[0]).resolve()
        if "://" in link or not path.is_relative_to(root) or not path.is_file():
            errors.append(f"Link must point to a file within the Skill: {link}")

    for name in REQUIRED_REFERENCES:
        if not (root / "references" / name).is_file():
            errors.append(f"Required reference is missing: {name}")
    for reference in sorted((root / "references").glob("*.md")):
        reference_text = reference.read_text(encoding="utf-8")
        if not reference_text.startswith("# "):
            errors.append(f"Reference must start with a level-one heading: {reference.name}")


def _check_smoke_script(root: Path, errors: list[str]) -> None:
    smoke_script = root / "scripts" / "smoke.py"
    if not smoke_script.is_file():
        errors.append("scripts/smoke.py is missing")
        return
    try:
        ast.parse(smoke_script.read_text(encoding="utf-8"), filename=str(smoke_script))
    except SyntaxError as exc:
        errors.append(f"Python syntax error in scripts/smoke.py: {exc}")
    if not (smoke_script.stat().st_mode & 0o111):
        errors.append("scripts/smoke.py must be executable")


def _check_embedded_secrets(root: Path, errors: list[str]) -> None:
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in {".md", ".py", ".json", ".yaml", ".yml"}:
            continue
        content = path.read_text(encoding="utf-8")
        if SECRET_PATTERN.search(content):
            errors.append(f"Possible plaintext credential in: {path.relative_to(root)}")


def main() -> int:
    """Run static checks and return an exit code."""
    root = Path(__file__).resolve().parents[1]
    skill_file = root / "SKILL.md"
    errors: list[str] = []

    if root.name != SKILL_NAME:
        errors.append(f"The Skill directory must be named {SKILL_NAME}")
    if not skill_file.is_file():
        errors.append("SKILL.md is missing")
        return report(errors)

    text = skill_file.read_text(encoding="utf-8")
    _check_frontmatter(text, errors)
    _check_documents(root, text, errors)
    _check_smoke_script(root, errors)
    _check_embedded_secrets(root, errors)
    return report(errors)


def report(errors: list[str]) -> int:
    """Print the check results and return an exit code."""
    if errors:
        for error in errors:
            print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print("PASS: Huawei Cloud GaussDB Skill validation passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError as exc:
        print(f"FAIL: Cannot read the Skill: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

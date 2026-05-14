from __future__ import annotations

import re
from pathlib import Path

from .contracts import SkillFile, SkillPackage

FORBIDDEN_SKILL_FILES = {
    "README.md",
    "CHANGELOG.md",
    "INSTALLATION_GUIDE.md",
    "QUICK_REFERENCE.md",
}


class SkillValidationError(ValueError):
    pass


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        raise SkillValidationError("SKILL.md must start with YAML frontmatter")
    end = text.find("\n---", 4)
    if end == -1:
        raise SkillValidationError("SKILL.md frontmatter must close with ---")
    raw = text[4:end].strip()
    body = text[end + 4 :].lstrip("\n")
    data: dict[str, str] = {}
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise SkillValidationError(f"Invalid frontmatter line: {line}")
        key, value = line.split(":", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data, body


def _kind_for(path: Path, root: Path) -> str | None:
    rel = path.relative_to(root)
    if rel.as_posix() == "SKILL.md":
        return "skill"
    if rel.parts[0] == "references":
        return "reference"
    if rel.parts[0] == "scripts":
        return "script"
    if rel.parts[0] == "assets":
        return "asset"
    if rel.as_posix() == "agents/openai.yaml":
        return "agent_metadata"
    return None


def load_skill_package(root: str | Path) -> SkillPackage:
    root = Path(root)
    skill_md = root / "SKILL.md"
    if not skill_md.exists():
        raise SkillValidationError(f"Missing {skill_md}")

    for forbidden in FORBIDDEN_SKILL_FILES:
        if (root / forbidden).exists():
            raise SkillValidationError(f"Forbidden clutter file in skill package: {forbidden}")

    text = skill_md.read_text()
    frontmatter, body = _parse_frontmatter(text)
    name = frontmatter.get("name", "")
    description = frontmatter.get("description", "")
    if not name or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name):
        raise SkillValidationError("Skill name must be lowercase hyphen-case and under 64 chars")
    if not description:
        raise SkillValidationError("Skill description is required")
    if not description.startswith("Load when"):
        raise SkillValidationError("Skill description should start with 'Load when'")
    if len(description.split()) > 70:
        raise SkillValidationError("Skill description is too long for reliable routing")

    files: list[SkillFile] = [
        SkillFile(path="SKILL.md", kind="skill", text=body),
    ]
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name == "SKILL.md":
            continue
        kind = _kind_for(path, root)
        if kind is None:
            raise SkillValidationError(f"Unexpected file in skill package: {path.relative_to(root)}")
        rel = path.relative_to(root).as_posix()
        if kind in {"reference", "script", "agent_metadata"}:
            content = path.read_text(errors="replace")
        else:
            content = None
        files.append(SkillFile(path=rel, kind=kind, text=content))

    return SkillPackage(
        name=name,
        description=description,
        root=str(root),
        skill_md=body,
        files=files,
    )


def validate_skill_package(root: str | Path) -> None:
    load_skill_package(root)


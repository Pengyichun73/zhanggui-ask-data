"""Unified prompt template registry & loader backed by backend/resources/prompts/.

All LLM system/task prompts live as versioned UTF-8 Markdown files under
`backend/resources/prompts/<domain>/<name>.md` instead of being hardcoded inline
in Python business logic.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re
from typing import Any

PROMPTS_ROOT = Path(__file__).resolve().parents[3] / "resources" / "prompts"

_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n.*?\r?\n---\s*(?:\r?\n|$)", re.DOTALL)


def _resolve_prompt_path(prompt_id: str) -> Path:
    normalized = prompt_id.strip().lstrip("/").replace("\\", "/")
    if normalized.endswith(".md"):
        normalized = normalized[:-3]
    if not normalized or ".." in normalized.split("/"):
        raise ValueError(f"Invalid prompt_id: {prompt_id!r}")
    path = (PROMPTS_ROOT / f"{normalized}.md").resolve()
    root_resolved = PROMPTS_ROOT.resolve()
    if root_resolved not in path.parents:
        raise ValueError(f"Prompt path escapes prompts root: {prompt_id!r}")
    if not path.is_file():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    return path


@lru_cache(maxsize=128)
def load_prompt(prompt_id: str) -> str:
    """Load a prompt template by relative id (e.g. 'workspace/input_prefill_system').

    Strips optional leading YAML frontmatter (`--- ... ---`) and caches in-process.
    """
    raw = _resolve_prompt_path(prompt_id).read_text(encoding="utf-8")
    cleaned = _FRONTMATTER_RE.sub("", raw, count=1).strip()
    return cleaned


def render_prompt(prompt_id: str, **variables: Any) -> str:
    """Render a prompt template using safe `{{key}}` replacement.

    Avoids `str.format()` brace collisions with JSON schemas embedded in prompts.
    """
    template = load_prompt(prompt_id)
    for key, value in variables.items():
        template = template.replace(f"{{{{{key}}}}}", "" if value is None else str(value))
    return template


def list_prompts() -> list[str]:
    """Return all registered prompt IDs under backend/resources/prompts/."""
    if not PROMPTS_ROOT.is_dir():
        return []
    result: list[str] = []
    for path in sorted(PROMPTS_ROOT.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        rel = path.relative_to(PROMPTS_ROOT).as_posix()
        result.append(rel[:-3])
    return result


def clear_prompt_cache() -> None:
    load_prompt.cache_clear()

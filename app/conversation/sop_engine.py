"""SOP (Standard Operating Procedure) engine for store AI conversations.

Loads category-specific SOP definitions from prompts/sop/<category>.json (or .yaml).
Each SOP defines ordered steps the AI should follow in a conversation (e.g. for
restaurant booking: collect date, time, number of people, name, phone).

Provides two main functions:

- load_sop(category: str) -> dict
- inject_sop_into_prompt(base_prompt: str, sop: dict) -> str
"""

import json
import logging
from pathlib import Path
from typing import Any, Optional

import yaml


logger = logging.getLogger(__name__)

# ── Default SOPs directory relative to the project root ──────────────────────

_DEFAULT_SOP_DIR: str = "prompts/sop"

# SOP file extensions we support (ordered by preference)
_SOP_EXTENSIONS: tuple[str, ...] = (".json", ".yaml", ".yml")


# ── Public API ───────────────────────────────────────────────────────────────


def load_sop(
    category: str,
    *,
    sop_dir: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Load an SOP definition for a given store category.

    Looks for a file named ``<category>.json`` or ``<category>.yaml`` inside the
    SOP directory (defaults to ``prompts/sop/`` relative to the project root).

    Args:
        category:   Category key (e.g. ``"餐饮"``, ``"酒店"``). Case-sensitive.
        sop_dir:    Override the SOP directory.  When *None*, the directory is
                    resolved relative to the project root (auto-detected from
                    this file's location).

    Returns:
        Parsed SOP definition dict with at minimum a ``"steps"`` key containing
        an ordered list of step dicts.

    Raises:
        FileNotFoundError: No SOP file found for the given *category*.
        ValueError:       The file exists but cannot be parsed (bad JSON/YAML)
                          or has no ``"steps"`` key.

    Example
    -------
    >>> sop = load_sop("餐饮")
    >>> sop["category"]
    '餐饮'
    >>> sop["steps"][0]["field"]
    'date'
    """
    directory: Path = _resolve_sop_dir(sop_dir)
    file_path: Optional[Path] = _find_sop_file(directory, category)

    if file_path is None:
        available = sorted(
            p.stem for p in directory.glob("*") if p.suffix in _SOP_EXTENSIONS
        ) if directory.exists() else []
        msg = f"No SOP file found for category '{category}' in {directory}"
        if available:
            msg += f". Available categories: {available}"
        raise FileNotFoundError(msg)

    logger.info("Loading SOP from %s", file_path)
    data: dict[str, Any] = _parse_sop_file(file_path)
    _validate_sop(data, category)
    return data


def inject_sop_into_prompt(base_prompt: str, sop: dict[str, Any]) -> str:
    """Inject SOP steps into a base system prompt.

    Formats the SOP definition as human-readable instructions and appends them
    to *base_prompt*.  The result is a self-contained prompt string suitable for
    passing directly to an LLM.

    Args:
        base_prompt:  Original system/instructions prompt.
        sop:          SOP dict as returned by :func:`load_sop`.

    Returns:
        Combined prompt string with formatted SOP steps.

    Example
    -------
    >>> inject_sop_into_prompt(
    ...     "You are a helpful restaurant booking assistant.",
    ...     {"category": "餐饮", "name": "Restaurant", "steps": [
    ...         {"order": 1, "field": "date", "prompt": "请问日期？", "required": True}
    ...     ]}
    ... )
    'You are a helpful ...\\n\\n## 业务流程（SOP）\\n...'
    """
    sop_section: str = _format_sop_section(sop)
    return f"{base_prompt.rstrip()}\n\n{sop_section}"


# ── Internal helpers ─────────────────────────────────────────────────────────


def _resolve_sop_dir(override: Optional[str | Path]) -> Path:
    """Resolve the SOP directory path.

    If *override* is given, use it directly.  Otherwise derive from the project
    root (two levels up from this file: ``app/conversation/ -> app/ -> root``).
    """
    if override is not None:
        return Path(override)

    # Auto-detect project root relative to *this* source file.
    project_root: Path = Path(__file__).resolve().parent.parent
    return project_root / _DEFAULT_SOP_DIR


def _find_sop_file(directory: Path, category: str) -> Optional[Path]:
    """Return the first existing SOP file for *category* in *directory*.

    Checks extensions in order: ``.json``, ``.yaml``, ``.yml``.
    """
    if not directory.is_dir():
        return None

    for ext in _SOP_EXTENSIONS:
        candidate: Path = directory / f"{category}{ext}"
        if candidate.is_file():
            return candidate
    return None


def _parse_sop_file(file_path: Path) -> dict[str, Any]:
    """Parse a JSON or YAML SOP file into a dict."""
    suffix: str = file_path.suffix.lower()

    try:
        with open(file_path, "r", encoding="utf-8") as fh:
            if suffix in (".yaml", ".yml"):
                data: Any = yaml.safe_load(fh)
            else:
                data = json.load(fh)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ValueError(f"Failed to parse {file_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(
            f"SOP file {file_path} must contain a JSON/YAML object (dict), "
            f"got {type(data).__name__}"
        )
    return data


def _validate_sop(data: dict[str, Any], expected_category: str) -> None:
    """Validate that *data* looks like a proper SOP definition."""
    # Category consistency check (soft warning — file name takes precedence)
    file_category: Optional[str] = data.get("category")
    if file_category is not None and file_category != expected_category:
        logger.warning(
            "SOP category mismatch: file named '%s' but declares category '%s'",
            expected_category,
            file_category,
        )

    if "steps" not in data:
        raise ValueError(
            f"SOP definition must contain a 'steps' key with an ordered list of steps"
        )

    steps: Any = data["steps"]
    if not isinstance(steps, list):
        raise ValueError(
            f"SOP 'steps' must be a list, got {type(steps).__name__}"
        )

    if len(steps) == 0:
        raise ValueError("SOP 'steps' list must not be empty")

    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(
                f"SOP step #{i} must be a dict, got {type(step).__name__}"
            )
        if "field" not in step:
            raise ValueError(
                f"SOP step #{i} is missing required 'field' key"
            )


def _format_sop_section(sop: dict[str, Any]) -> str:
    """Format the SOP into a prompt-ready section string."""
    lines: list[str] = []

    lines.append("## 业务流程（SOP）")

    category: str = sop.get("category", "")
    name: str = sop.get("name", "")
    description: str = sop.get("description", "")

    if category:
        lines.append(f"- **业务类型**：{category}")
    if name:
        lines.append(f"- **流程名称**：{name}")
    if description:
        lines.append(f"- **说明**：{description}")

    lines.append("")
    lines.append("请按照以下步骤依次收集信息：")
    lines.append("")

    steps: list[dict[str, Any]] = sop.get("steps", [])

    for step in steps:
        order: int | str = step.get("order", "?")
        field: str = step.get("field", "?")
        prompt: str = step.get("prompt", "")
        required: bool = step.get("required", False)
        note: str = step.get("note", "")

        req_tag: str = "【必填】" if required else "【可选】"
        line_parts: list[str] = [f"{order}. [{field}] {req_tag}"]

        if prompt:
            line_parts.append(f" → {prompt}")

        lines.append("".join(line_parts))

        if note:
            lines.append(f"   _({note})_")

    lines.append("")
    lines.append(
        "**重要**：每次只询问一个字段，等待用户回答后再推进到下一步。"
        "如果用户一次性提供了多个信息，请全部记录并跳过相应步骤。"
    )

    return "\n".join(lines)

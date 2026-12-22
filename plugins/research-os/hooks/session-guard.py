#!/usr/bin/env python3
"""
Session Guard Hook -- PreToolUse

Enforces session-scoped guards:
- freeze: blocks Edit/Write outside allowed directories
- careful: blocks destructive Bash and PowerShell commands

Reads guard configuration from .claude/state/session-guards.json (project-local
runtime state, not shipped by the plugin).
If the file doesn't exist or no guard is active, passes through immediately.

Fail-closed: if the file exists but cannot be read, or the hook crashes, the call
is denied. Only edits to the guards file itself stay allowed, so it can be repaired.

Hook Event: PreToolUse
"""

import json
import os
import re
import sys
from pathlib import Path


class GuardsUnreadableError(Exception):
    """The guards file exists but its content cannot be trusted."""


def guards_path() -> Path | None:
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not project_dir:
        return None
    return Path(project_dir) / ".claude" / "state" / "session-guards.json"


def load_guards() -> dict:
    """Load active guards. No file means no guards; a broken file raises."""
    guards_file = guards_path()
    if guards_file is None or not guards_file.exists():
        return {}

    try:
        guards = json.loads(guards_file.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError) as exc:
        raise GuardsUnreadableError(str(exc)) from exc
    if not isinstance(guards, dict):
        raise GuardsUnreadableError("expected a JSON object")
    return guards


def normalise(path: str, base: str = "") -> str:
    """Absolute, `..`-free, and case- and separator-insensitive on Windows."""
    return os.path.normcase(os.path.abspath(os.path.join(base, path)))


def is_within(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def is_guards_file(tool_name: str, tool_input: dict) -> bool:
    guards_file = guards_path()
    file_path = tool_input.get("file_path")
    if tool_name not in ("Edit", "Write") or not file_path or guards_file is None:
        return False
    return normalise(file_path) == normalise(str(guards_file))


def check_freeze(tool_name: str, tool_input: dict, guards: dict) -> tuple:
    """Check if the edit/write is allowed by freeze guard."""
    freeze = guards.get("freeze", {})
    if not freeze.get("active", False):
        return True, ""

    if tool_name not in ("Edit", "Write"):
        return True, ""

    file_path = tool_input.get("file_path", "")
    if not file_path:
        return True, ""

    project_dir = os.environ.get("CLAUDE_PROJECT_DIR", "")
    target = normalise(file_path, project_dir)

    # .claude/ is always editable
    if ".claude" in Path(target).parts:
        return True, ""

    # Check against allowed paths (numbered scheme: 00_admin, 01_literature,
    # 02_data, 03_analysis, 04_paper, 05_outreach, explorations, ARCHIVE)
    allowed = freeze.get("allowed_paths", [])
    if any(is_within(target, normalise(p, project_dir)) for p in allowed):
        return True, ""

    return False, (
        f"FREEZE ACTIVE: Edit blocked. File '{os.path.basename(file_path)}' "
        f"is outside allowed paths: {allowed}. Run /freeze off to deactivate."
    )


DESTRUCTIVE_PATTERNS = [
    (r"\brm\s+-(r|f|rf|fr)", "rm with recursive/force flags"),
    (r"\b(Remove-Item|ri|rd|rmdir|del|erase)\b[^;|\n]*\s-(r|fo)", "Remove-Item -Recurse/-Force"),
    (r"\bgit\s+reset\s+--hard\b", "git reset --hard"),
    (r"\bgit\s+push\s+--force\b", "git push --force"),
    (r"\bgit\s+push\s+-f\b", "git push -f"),
    (r"\bgit\s+clean\s+-f\b", "git clean -f"),
    (r"\bgit\s+checkout\s+--\s+\.", "git checkout -- ."),
    (r"\bgit\s+branch\s+-D\b", "git branch -D"),
    (r"\bDROP\s+TABLE\b", "DROP TABLE"),
    (r"\bDROP\s+DATABASE\b", "DROP DATABASE"),
    (r"\bchmod\s+777\b", "chmod 777"),
]


def check_careful(tool_name: str, tool_input: dict, guards: dict) -> tuple:
    """Check if the shell command is allowed by careful guard."""
    careful = guards.get("careful", {})
    if not careful.get("active", False):
        return True, ""

    if tool_name not in ("Bash", "PowerShell"):
        return True, ""

    command = tool_input.get("command", "")
    if not command:
        return True, ""

    for pattern, description in DESTRUCTIVE_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return False, (
                f"CAREFUL MODE: Blocked '{description}'. "
                f"Run /careful off to deactivate, or rephrase the command."
            )

    return True, ""


def deny(reason: str) -> None:
    """Emit the PreToolUse deny decision."""
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))


def main() -> int:
    """Main hook entry point."""
    try:
        hook_input = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (ValueError, OSError):
        hook_input = None
    is_readable = isinstance(hook_input, dict)
    tool_name = hook_input.get("tool_name", "") if is_readable else ""
    tool_input = (hook_input.get("tool_input") or {}) if is_readable else {}

    try:
        guards = load_guards()
    except GuardsUnreadableError as exc:
        if not is_guards_file(tool_name, tool_input):
            deny(f"{guards_path()} cannot be read ({exc}), so /freeze and /careful cannot "
                 f"be checked. Repair or delete that file.")
        return 0

    if not any(isinstance(g, dict) and g.get("active") for g in guards.values()):
        return 0  # No guards active, pass through

    if not is_readable:
        deny("session-guard.py could not read the hook payload while a guard is active.")
        return 0

    # Check freeze
    allowed, message = check_freeze(tool_name, tool_input, guards)
    if not allowed:
        deny(message)
        return 0

    # Check careful
    allowed, message = check_careful(tool_name, tool_input, guards)
    if not allowed:
        deny(message)
        return 0

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - a broken guard must block, not vanish
        deny(f"session-guard.py crashed ({type(exc).__name__}: {exc}), so it blocked the call.")
        sys.exit(0)

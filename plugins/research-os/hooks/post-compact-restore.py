#!/usr/bin/env python3
"""
Post-Compact Context Restoration Hook

Restores context after compaction or on resume. Prints the saved state from the
session directory so Claude knows where it left off.

SessionStart hooks receive the trigger in `source` (startup, resume, clear,
compact). An earlier version read `type`, which is never sent, so the hook
silently did nothing.

Hook Event: SessionStart (matcher: "compact|resume")
Returns: Exit code 0 (plain text on stdout, added to Claude's context)
"""

import json
import os
import re
import sys
from pathlib import Path

RESTORE_SOURCES = frozenset({"compact", "resume"})
PLANS_TO_CHECK = 3  # newest plans to look through for one that is still open


def read_text(path: Path) -> str:
    """Read as UTF-8 whatever the console codepage; never raise on bad bytes."""
    return path.read_text(encoding="utf-8", errors="replace")


def get_session_dir() -> Path:
    """Get the session directory for storing state files."""
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not project_dir:
        return Path.home() / ".claude" / "sessions" / "default"

    # Use a hash of the project dir for the session subdir
    import hashlib
    project_hash = hashlib.md5(project_dir.encode()).hexdigest()[:8]
    session_dir = Path.home() / ".claude" / "sessions" / project_hash
    session_dir.mkdir(parents=True, exist_ok=True)
    return session_dir


def read_pre_compact_state() -> dict | None:
    """Read and delete the pre-compact state file."""
    session_dir = get_session_dir()
    state_file = session_dir / "pre-compact-state.json"

    if not state_file.exists():
        return None

    try:
        state = json.loads(read_text(state_file))
        state_file.unlink()  # Clean up after restore
        return state
    except (json.JSONDecodeError, IOError):
        return None


def read_passport_stage(project_dir: str) -> str | None:
    """Read the current pipeline stage from passport.yaml (regex, no PyYAML dep)."""
    passport_file = Path(project_dir) / "passport.yaml"
    if not passport_file.exists():
        return None
    try:
        content = read_text(passport_file)
        match = re.search(r"current_stage:\s*[\"']?(\w+)[\"']?", content)
        return match.group(1) if match else None
    except IOError:
        return None


def is_completed(plan_text: str) -> bool:
    """A plan is done when its status line says so, not when the word appears in prose."""
    return re.search(r"^\W*status\W+completed\b", plan_text, re.IGNORECASE | re.MULTILINE) is not None


def find_active_plan(project_dir: str) -> dict | None:
    """Find the newest plan that is not completed and extract its status."""
    plans_dir = Path(project_dir) / "00_admin" / "process" / "plans"
    if not plans_dir.exists():
        return None

    plan_files = sorted(plans_dir.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    candidates = ((path, read_text(path)) for path in plan_files[:PLANS_TO_CHECK])
    open_plan = next(((path, body) for path, body in candidates if not is_completed(body)), None)
    if open_plan is None:
        return None

    latest_plan, content = open_plan
    status = "unknown"
    if "APPROVED" in content.upper():
        status = "in_progress"
    elif "DRAFT" in content.upper():
        status = "draft"

    # Extract current task if present
    current_task = None
    for line in content.split("\n"):
        if "- [ ]" in line:  # First unchecked task
            current_task = line.replace("- [ ]", "").strip()
            break

    return {
        "plan_path": str(latest_plan),
        "plan_name": latest_plan.name,
        "status": status,
        "current_task": current_task
    }


def find_recent_session_log(project_dir: str) -> dict | None:
    """Find the most recent session log."""
    logs_dir = Path(project_dir) / "00_admin" / "process" / "sessions"
    if not logs_dir.exists():
        return None

    log_files = sorted(logs_dir.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not log_files:
        return None

    return {
        "log_path": str(log_files[0]),
        "log_name": log_files[0].name
    }


def format_restoration_message(
    pre_compact_state: dict | None,
    plan_info: dict | None,
    session_log: dict | None,
    passport_stage: str | None,
) -> str:
    """Format the context restoration message for Claude."""
    lines = []
    lines.append("\n[Context Restored]")
    lines.append("")

    if passport_stage:
        lines.append(f"passport.yaml pipeline stage: {passport_stage}")
        lines.append("")

    if pre_compact_state:
        lines.append("Pre-Compaction State:")
        if pre_compact_state.get("plan_path"):
            lines.append(f"  Plan: {pre_compact_state['plan_path']}")
        if pre_compact_state.get("current_task"):
            lines.append(f"  Task: {pre_compact_state['current_task']}")
        if pre_compact_state.get("decisions"):
            lines.append("  Recent decisions:")
            for decision in pre_compact_state["decisions"][-3:]:
                lines.append(f"    - {decision}")
        lines.append("")

    if plan_info:
        lines.append("Active Plan:")
        lines.append(f"  File: {plan_info['plan_name']}")
        lines.append(f"  Status: {plan_info['status']}")
        if plan_info.get("current_task"):
            lines.append(f"  Next task: {plan_info['current_task']}")
        lines.append("")

    if session_log:
        lines.append("Session Log:")
        lines.append(f"  {session_log['log_name']}")
        lines.append("")

    lines.append("Recovery Actions:")
    lines.append("  1. Run /research-os-help — it reads passport.yaml and names the next step")
    lines.append("  2. Check git status/diff for uncommitted changes")
    lines.append("  3. Continue from where you left off")
    lines.append("")

    return "\n".join(lines)


def main() -> int:
    """Main hook entry point."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    try:
        hook_input = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError, ValueError):
        return 0

    if not isinstance(hook_input, dict) or hook_input.get("source") not in RESTORE_SOURCES:
        return 0

    project_dir = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not project_dir:
        return 0

    # Gather context
    pre_compact_state = read_pre_compact_state()
    plan_info = find_active_plan(project_dir)
    session_log = find_recent_session_log(project_dir)
    passport_stage = read_passport_stage(project_dir)

    # If we have any context to restore, print it
    if pre_compact_state or plan_info or session_log or passport_stage:
        message = format_restoration_message(pre_compact_state, plan_info, session_log, passport_stage)
        print(message)

    return 0


if __name__ == "__main__":
    sys.exit(main())

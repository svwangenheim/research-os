"""
Read a project's plans and session logs under `00_admin/process/`.

Shared by `pre-compact.py` and `post-compact-restore.py`, which have to agree on
which plan is active. Everything is read as UTF-8: without an explicit encoding
Windows uses the ANSI code page, and one curly quote was enough to stop the
pre-compact hook before it saved anything.

Reading the plan's Status field, and the decision markers, follow `pre-compact.py`
in Pedro H. C. Sant'Anna's claude-code-my-workflow (MIT, (c) 2026 Pedro H. C.
Sant'Anna).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

PLANS_TO_CHECK = 3  # newest plans to look through for one that is still open
LOG_LINES_TO_SCAN = 50
MIN_DECISION_CHARS = 10
MAX_DECISION_CHARS = 100

# The field, not the word: a draft whose body mentions "COMPLETED" is still a draft.
STATUS_RE = re.compile(
    r"^\W*status\W+(draft|approved|completed|implemented|in[ -]?progress)\b",
    re.IGNORECASE | re.MULTILINE,
)
FINISHED = frozenset({"completed", "implemented"})
DECISION_RE = re.compile(r"^[-*+\s]*(?:Decision|Decided|Chose)\W*:\W*(.+)", re.IGNORECASE)


class Plan(NamedTuple):
    path: Path
    status: str
    current_task: str | None


def read_text(path: Path) -> str:
    """Read as UTF-8 whatever the console code page; never raise on bad bytes."""
    return path.read_text(encoding="utf-8", errors="replace")


def newest_first(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(folder.glob("*.md"), key=lambda path: path.stat().st_mtime, reverse=True)


def plan_status(text: str) -> str:
    match = STATUS_RE.search(text)
    if not match:
        return "in_progress"
    return re.sub(r"in[ -]?progress", "in_progress", match.group(1).lower())


def first_open_task(text: str) -> str | None:
    match = re.search(r"- \[ \]\s*(.+)", text)
    return match.group(1).strip() if match else None


def find_active_plan(project_dir: str) -> Plan | None:
    """The newest plan that is not finished."""
    folder = Path(project_dir) / "00_admin" / "process" / "plans"
    for path in newest_first(folder)[:PLANS_TO_CHECK]:
        text = read_text(path)
        status = plan_status(text)
        if status not in FINISHED:
            return Plan(path, status, first_open_task(text))
    return None


def find_session_log(project_dir: str) -> Path | None:
    """The newest hand-written log. `*_auto.md` comes from session-journal.py and
    lists changed files, never decisions."""
    folder = Path(project_dir) / "00_admin" / "process" / "sessions"
    written = (path for path in newest_first(folder) if not path.name.endswith("_auto.md"))
    return next(written, None)


def recent_decisions(log_text: str, limit: int) -> list[str]:
    """The last `limit` decisions marked `Decision:`, `Decided:` or `Chose:`."""
    lines = log_text.splitlines()[-LOG_LINES_TO_SCAN:]
    matches = (DECISION_RE.match(line) for line in lines)
    found = [match.group(1).strip().rstrip("*").rstrip() for match in matches if match]
    return [text[:MAX_DECISION_CHARS] for text in found if len(text) > MIN_DECISION_CHARS][-limit:]

#!/usr/bin/env python3
"""
PostToolUse hook - flag manuscript claims that just went stale.

The integrity gate (rules/quality.md 3) traces every claim in `passport.yaml`
`claim_manifest` back to a real evidence origin. But it only runs at
`/peer-review` and `/submit`. So between those two points you can edit the
script that produced Table 2 and carry on writing against a number that no
longer exists, and nothing says a word until the gate fires days later.

This hook closes that window. The moment an analysis script or an output
artifact changes, it reports how many claims depend on it and are therefore
potentially STALE, and points at `/peer-review --replicate`.

It does the same from the other side. A claim can list where it is shown in
`appears_in` (a table, a section, a slide). When one of those files is edited,
the hook names the claims shown there, so a number changed in one place is
checked in the others. (Idea from claude-code-my-workflow, Pedro H. C. Sant'Anna.)

It is a notifier, not a writer: it never edits `passport.yaml`. Recording a
status is the verifier's job, and the passport is a single-writer artifact
(see hooks/protect-files.py). Telling you early costs nothing and cannot be
wrong in a damaging way; silently rewriting state from a hook can.

Matching is on the project-relative path, ignoring case. A bare file name in the
passport matches by name; a path never matches by substring - otherwise
`scripts/R/clean.R` and `scripts/py/clean.py` reconcile each other, and
`clean.R` spuriously matches `data_clean.R`.

Hook Event: PostToolUse (matcher: Write|Edit|MultiEdit)
Output: exit 0 + JSON with `systemMessage` and `additionalContext`.
Fail-open: any error exits 0, silently.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import NamedTuple

# Analysis inputs and outputs. A claim can go stale because the code changed or
# because the output it reads changed.
WATCHED = re.compile(
    r"(^|/)03_analysis/scripts/.*\.(R|r|py|jl|do)$"
    r"|(^|/)03_analysis/output/"
    r"|(^|/)02_data/cleaned/"
)

THROTTLE_SECONDS = 300
MAX_CLAIMS_SHOWN = 6

# A line-based scan avoids a PyYAML dependency, which the other stdlib-only
# scripts in this plugin also deliberately avoid.
ID_RE = re.compile(r"^\s*-\s+id:\s*[\"']?([^\"'\s]+)")
ORIGIN_RE = re.compile(r"^\s*evidence_origin:\s*[\"']?([^\"'\n]+?)[\"']?\s*(?:#.*)?$")
# `path:` is used only by `appears_in` entries.
DISPLAY_RE = re.compile(r"^\s*(?:-\s+)?path:\s*[\"']?([^\"'\n#]+?)[\"']?\s*(?:#.*)?$")
TOP_LEVEL_RE = re.compile(r"^(\w+):")


class ClaimHits(NamedTuple):
    by_origin: list[str]
    by_display: list[str]


def state_dir() -> Path:
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR", "")
    digest = hashlib.md5(project_dir.encode()).hexdigest()[:8] if project_dir else "default"
    path = Path.home() / ".claude" / "sessions" / digest
    path.mkdir(parents=True, exist_ok=True)
    return path


def find_passport(start: Path) -> Path | None:
    """Walk up for a project passport, the way the other hooks find wiki-links.md."""
    current = start.resolve()
    for _ in range(6):
        candidate = current / "passport.yaml"
        if candidate.is_file():
            return candidate
        if current == current.parent:
            break
        current = current.parent
    return None


def relative_to_project(file_path: str, project_dir: str) -> str:
    """Project-relative POSIX path, falling back to the basename."""
    try:
        rel = Path(file_path).resolve().relative_to(Path(project_dir).resolve())
        return rel.as_posix()
    except (ValueError, OSError):
        return Path(file_path).name


def refers_to(reference: str, changed: str) -> bool:
    """Whether a passport reference names the changed file.

    `analysis:03_analysis/scripts/R/03_analyze.R:142` names that file, a folder
    names everything in it, and a shorter form matches on whole path parts.
    """
    target = "/" + changed.casefold()
    # The whole reference first: a path may contain spaces.
    for token in (reference, *re.split(r"[\s,;]+|->|\u2192", reference)):
        name = re.sub(r"^(analysis|data):", "", token.replace("\\", "/"))
        name = re.sub(r"(#.*|:L?\d+(-\d+)?)$", "", name).casefold()
        name = re.sub(r"^(\./)+", "", name)
        if not name:
            continue
        if target.endswith("/" + name) or ("/" in name and target.startswith(f"/{name.rstrip('/')}/")):
            return True
    return False


def dependent_claims(passport: Path, changed: str) -> ClaimHits:
    """Claims computed from the changed file, and claims shown in it."""
    try:
        text = passport.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ClaimHits([], [])

    by_origin: list[str] = []
    by_display: list[str] = []
    section = ""
    claim_id = ""
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue  # the template's commented-out example is not a real claim
        top = TOP_LEVEL_RE.match(line)
        if top:
            section, claim_id = top.group(1), ""
        if section != "claim_manifest":
            continue
        found_id = ID_RE.match(line)
        if found_id:
            claim_id = found_id.group(1)
            continue
        for pattern, hits in ((ORIGIN_RE, by_origin), (DISPLAY_RE, by_display)):
            match = pattern.match(line)
            if match and claim_id and claim_id not in hits and refers_to(match.group(1), changed):
                hits.append(claim_id)
    return ClaimHits(by_origin, by_display)


def listed(claims: list[str]) -> str:
    return ", ".join(claims[:MAX_CLAIMS_SHOWN]) + ("..." if len(claims) > MAX_CLAIMS_SHOWN else "")


def stale_message(changed: str, claims: list[str]) -> tuple[str, str]:
    shown = listed(claims)
    return (
        f"{changed} changed - {len(claims)} claim(s) may be STALE [{shown}]. "
        f"Re-verify with /peer-review --replicate.",
        f"A tracked analysis input ({changed}) was just modified. "
        f"{len(claims)} claim(s) in passport.yaml claim_manifest depend on it "
        f"and are now potentially stale: {shown}. Before presenting, citing, or "
        f"committing those numbers, re-run /peer-review --replicate so the "
        f"integrity gate re-traces them. Do not assume the manuscript is correct "
        f"and the code stale, or the reverse - one of the two must change, and "
        f"which one is an empirical question.",
    )


def display_message(changed: str, claims: list[str]) -> tuple[str, str]:
    shown = listed(claims)
    return (
        f"{changed} shows {len(claims)} tracked claim(s) [{shown}]. "
        f"If a number changed, check the other places it appears.",
        f"{changed} was just edited and is listed under appears_in for claim(s) {shown}. If one of "
        f"their numbers changed, check it against evidence_origin and every other appears_in entry. "
        f"Two displays agree when they match at the coarser display_precision.",
    )


def throttled(key: str) -> bool:
    path = state_dir() / "claim-reconcile-state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    now = time.time()
    if now - state.get(key, 0) < THROTTLE_SECONDS:
        return True
    state[key] = now
    try:
        path.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass
    return False


def main() -> int:
    try:
        hook_input = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (json.JSONDecodeError, ValueError, OSError):
        return 0

    tool_input = hook_input.get("tool_input") or {}
    file_path = tool_input.get("file_path")
    if not isinstance(file_path, str) or not file_path:
        return 0
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or hook_input.get("cwd") or ""
    if not project_dir:
        return 0

    passport = find_passport(Path(project_dir))
    if passport is None:
        return 0  # not a research-os project, or no ledger yet

    changed = relative_to_project(file_path, project_dir)
    hits = dependent_claims(passport, changed)
    if WATCHED.search(file_path.replace("\\", "/")) and hits.by_origin:
        user_text, context = stale_message(changed, hits.by_origin)
    elif hits.by_display:
        user_text, context = display_message(changed, hits.by_display)
    else:
        return 0
    if throttled(changed):
        return 0

    json.dump(
        {
            "systemMessage": user_text,
            "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context},
        },
        sys.stdout,
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)  # fail open

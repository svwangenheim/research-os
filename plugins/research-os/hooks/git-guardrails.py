#!/usr/bin/env python3
"""
PreToolUse hook - always-on guardrails for destructive git and hardcoded paths.

Complements `session-guard.py`, which enforces `/careful` and `/freeze`. Those
are opt-in and session-scoped: you have to remember to turn them on. This hook
is unconditional, and deliberately covers a narrower set - only operations that
destroy work irrecoverably, plus one convention (blanket staging) that is how
raw data and credentials usually end up in a commit.

Two checks, by tool:

  Bash/PowerShell - deny destructive git:
    git reset --hard          discards uncommitted work with no recovery
    git clean -f / -fd / -fdx deletes UNTRACKED files, including data not yet committed
    git push --force, +ref    rewrites remote history (--force-with-lease is allowed)
    git add -A / --all / .    blanket staging; how data and secrets get committed
    git checkout|restore .    mass discard of working-tree changes, also `checkout -f`
    git merge|pull|rebase     only while tracked files have uncommitted changes, which
                              would be mixed into the result. Resume steps, --ff-only and
                              --autostash are allowed, and so is a line that commits or
                              stashes first. ALLOW_DIRTY_MERGE=1 in the session
                              environment turns this one check off.

  The command is split the way the shell splits it (lib/shell_commands.py), so a
  commit message that mentions one of these is not blocked. The uncommitted-changes
  check is adapted from dirty-tree-guard.py in claude-code-my-workflow (MIT,
  (c) 2026 Pedro H. C. Sant'Anna).

  Write/Edit/MultiEdit - hardcoded machine paths in analysis code:
    An absolute home path (/Users/x, /home/x, C:\\Users\\x) written into a
    .R/.py/.jl/.do/.Rmd/.qmd file breaks the replication package. This is
    INV-16 in rules/content-invariants.md, which until now was only enforced
    after the fact as a coder-critic deduction. Warn by default; set
    RESEARCH_OS_STRICT_PATHS=1 to deny outright (recommended while working in
    restricted-data directories - see rules/confidential-data.md).

Bypass: run the command yourself in a terminal outside Claude Code. That is
deliberate - the guard should cost a deliberate action, not a flag.

Hook Event: PreToolUse (matcher: Bash|PowerShell|Write|Edit|MultiEdit)
Protocol: exit 0 + a `permissionDecision` object on stdout.
Fail-open: any error exits 0 with no decision, i.e. allow.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from lib.shell_commands import GitCall, git_calls

SHELL_TOOLS = {"Bash", "PowerShell"}

# Pathspecs that mean "everything here".
WHOLE_TREE = {".", "./", ".\\", ":/", "*"}
HISTORY_COMMANDS = {"merge", "pull", "rebase"}
# Resume steps run mid-conflict, when the tree is dirty by definition. The last two
# cannot mix uncommitted work into a commit.
SAFE_ON_DIRTY_TREE = {
    "--abort", "--continue", "--skip", "--quit", "--edit-todo", "--ff-only", "--autostash",
}
GIT_STATUS = ("git", "status", "--porcelain", "--untracked-files=no")
GIT_STATUS_TIMEOUT = 3  # below the 5 s hook timeout in hooks.json
MAX_FILES_SHOWN = 5

HARDCODED_PATH = re.compile(
    r"(/Users/[^/\s'\")]+|/home/[^/\s'\")]+|[A-Za-z]:\\{1,2}Users\\{1,2}[^\\\s'\"]+)"
)

# Analysis-code extensions only. Plugin code, docs and notebooks are out of scope:
# a hardcoded path in a hook is a machine detail, in an analysis script it is a
# replication failure.
CODE_SUFFIXES = {".R", ".r", ".py", ".jl", ".do", ".Rmd", ".qmd"}

FILE_TOOLS = {"Write", "Edit", "MultiEdit"}


def deny(reason: str) -> None:
    """Emit the PreToolUse deny decision."""
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )


def written_strings(tool_input: dict) -> list[str]:
    """Every string this call would turn into file content.

    Write carries `content`, Edit carries `new_string`, and MultiEdit carries a
    list of edits each with its own `new_string`. Checking only the first two
    silently misses every MultiEdit.
    """
    out: list[str] = []
    for key in ("content", "new_string"):
        value = tool_input.get(key)
        if isinstance(value, str):
            out.append(value)
    for edit in tool_input.get("edits") or []:
        value = (edit or {}).get("new_string")
        if isinstance(value, str):
            out.append(value)
    return out


def options(args: tuple[str, ...]) -> tuple[str, ...]:
    """Everything before `--`, where git stops reading options."""
    return args[: args.index("--")] if "--" in args else args


def has_flag(args: tuple[str, ...], long: str, short: str = "") -> bool:
    """`--long`, or the short letter alone or in a cluster such as `-fd`."""
    opts = options(args)
    if long in opts:
        return True
    return bool(short) and any(re.fullmatch(rf"-[A-Za-z]*{short}[A-Za-z]*", opt) for opt in opts)


def destructive_reason(call: GitCall) -> str | None:
    """Why this git call is blocked and what to do instead, or None."""
    name, args = call.subcommand, call.args
    is_whole_tree = bool(WHOLE_TREE & set(args))

    if name == "reset" and has_flag(args, "--hard"):
        return ("git reset --hard discards uncommitted work irrecoverably. "
                "Use `git stash` (recoverable), or reset specific paths.")
    if name == "clean" and has_flag(args, "--force", "f") and not has_flag(args, "--dry-run", "n"):
        return ("git clean -f deletes UNTRACKED files - including data and outputs not yet "
                "committed. Inspect with `git clean -n` first, then delete specific paths by hand.")
    if name == "push" and (has_flag(args, "--force", "f") or any(a.startswith("+") for a in args)):
        return ("git push --force clobbers remote history. "
                "Use `git push --force-with-lease` if you genuinely must rewrite a branch.")
    if name == "add" and (is_whole_tree or has_flag(args, "--all", "A")):
        return ("Blanket staging (git add -A / . / :/) can stage raw data, credentials, or local "
                "settings. Stage specific files: `git add path/to/file ...`.")
    # Not has_flag with "f": in `checkout -bfix` the f belongs to a branch name.
    is_forced = bool({"-f", "--force"} & set(options(args)))
    only_unstages = has_flag(args, "--staged", "S") and not has_flag(args, "--worktree", "W")
    if (
        (name == "checkout" and (is_whole_tree or is_forced))
        or (name == "restore" and is_whole_tree and not only_unstages)
        or (name == "switch" and (is_forced or has_flag(args, "--discard-changes")))
    ):
        return ("Mass discard of working-tree changes is irreversible. "
                "Discard specific files, or `git stash` to keep them recoverable.")
    return None


def dirty_files(directory: str) -> list[str]:
    """Tracked files with uncommitted changes; empty when git cannot answer."""
    # A parent git process may export GIT_DIR and friends, which would point this elsewhere.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k == "GIT_EXEC_PATH"}
    try:
        result = subprocess.run(
            GIT_STATUS, cwd=directory, env=env, capture_output=True, timeout=GIT_STATUS_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []
    lines = result.stdout.decode("utf-8", "replace").splitlines()
    return [line[3:] for line in lines if line.strip()]


def dirty_tree_reason(call: GitCall) -> str | None:
    if call.subcommand not in HISTORY_COMMANDS or call.directory is None:
        return None
    if SAFE_ON_DIRTY_TREE & set(call.args) or os.environ.get("ALLOW_DIRTY_MERGE") == "1":
        return None
    files = dirty_files(call.directory)
    if not files:
        return None
    extra = len(files) - MAX_FILES_SHOWN
    shown = ", ".join(files[:MAX_FILES_SHOWN]) + (f" and {extra} more" if extra > 0 else "")
    return (f"Tracked files have uncommitted changes, so this git {call.subcommand} could mix them "
            f"into its result. Commit or stash them first. Changed: {shown}.")


def check_command(command: str, cwd: str, powershell: bool) -> bool:
    """Deny destructive git. Returns True when a decision was emitted."""
    has_saved_first = False
    for call in git_calls(command, cwd, powershell):
        reason = destructive_reason(call) or (None if has_saved_first else dirty_tree_reason(call))
        if reason:
            deny(
                f"Blocked by git-guardrails: {reason} "
                f"(To override, run it yourself in a terminal outside Claude Code.)"
            )
            return True
        has_saved_first = has_saved_first or call.subcommand in ("commit", "stash")
    return False


def check_write(tool_input: dict) -> bool:
    """Warn or deny on hardcoded machine paths. True when a decision was emitted."""
    file_path = tool_input.get("file_path")
    if not isinstance(file_path, str) or Path(file_path).suffix not in CODE_SUFFIXES:
        return False

    for content in written_strings(tool_input):
        match = HARDCODED_PATH.search(content)
        if not match:
            continue
        message = (
            f"Hardcoded machine path '{match.group(0)}' in {Path(file_path).name} "
            f"breaks the replication package (INV-16). Use here() in R, "
            f"pathlib.Path in Python, joinpath(@__DIR__, ...) in Julia, or a "
            f"config variable."
        )
        if os.environ.get("RESEARCH_OS_STRICT_PATHS") == "1":
            deny(f"Blocked (RESEARCH_OS_STRICT_PATHS=1): {message}")
            return True
        sys.stderr.write(f"[git-guardrails] WARNING: {message}\n")
        return False  # one finding per call is enough
    return False


def main() -> int:
    try:
        hook_input = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (json.JSONDecodeError, ValueError, OSError):
        return 0

    tool = hook_input.get("tool_name", "")
    tool_input = hook_input.get("tool_input") or {}

    if tool in SHELL_TOOLS:
        command = tool_input.get("command")
        if isinstance(command, str) and command:
            cwd = str(hook_input.get("cwd") or os.getcwd())
            check_command(command, cwd, powershell=tool == "PowerShell")
        return 0

    if tool in FILE_TOOLS:
        check_write(tool_input)
        return 0

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)  # fail open

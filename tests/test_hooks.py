"""
Run every hook the way Claude Code does: JSON on stdin, a throwaway project.

Standard library only, so CI needs nothing installed:

    python tests/test_hooks.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterable, NamedTuple

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "research-os"
HOOKS = PLUGIN / "hooks"
GUARD = "git-guardrails.py"
WORKERS = min(8, os.cpu_count() or 1)  # each case is mostly the wait for one Python process


class Result(NamedTuple):
    code: int
    out: str
    err: str


def in_parallel(function: Callable, items: Iterable) -> list:
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(function, items))


class HookCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.project, self.home = root / "Projekt Übung", root / "home"
        self.project.mkdir()
        self.home.mkdir()

    def write(self, name: str, text: str) -> Path:
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def env(self, **extra: str) -> dict[str, str]:
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTHON"))}
        home = str(self.home)
        return {**kept, "CLAUDE_PROJECT_DIR": str(self.project), "HOME": home,
                "USERPROFILE": home, **extra}

    def run_script(self, script: Path, payload: object, **extra: str) -> Result:
        raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        done = subprocess.run([sys.executable, str(script)], input=raw.encode("utf-8"),
                              capture_output=True, env=self.env(**extra), cwd=self.project)
        return Result(done.returncode, done.stdout.decode("utf-8"),
                      done.stderr.decode("utf-8", "replace"))

    def run_hook(self, name: str, payload: object, **extra: str) -> Result:
        return self.run_script(HOOKS / name, payload, **extra)

    def verdict(self, name: str, payload: object, **extra: str) -> str:
        result = self.run_hook(name, payload, **extra)
        self.assertEqual(result.code, 0, result.err)
        if not result.out:
            return "allow"
        return json.loads(result.out)["hookSpecificOutput"]["permissionDecision"]

    def shell(self, command: str, tool: str = "Bash") -> dict:
        return {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(self.project)}

    def edit(self, path: Path | str, tool: str = "Edit") -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": str(path)}}

    def git(self, *args: str) -> None:
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false")
        subprocess.run(["git", *identity, *args], cwd=self.project, env=self.env(),
                       check=True, capture_output=True)


class DestructiveGit(HookCase):
    def check(self, want: str, tool: str, commands: tuple[str, ...]) -> None:
        found = in_parallel(lambda c: self.verdict(GUARD, self.shell(c, tool)), commands)
        for command, verdict in zip(commands, found):
            with self.subTest(tool=tool, command=command):
                self.assertEqual(verdict, want)

    def test_denied_in_both_shells(self) -> None:
        commands = (
            "git reset --hard", "git -C other reset --hard HEAD~1", "git.exe reset --hard",
            "git reset HEAD~1 --hard", "ls; git reset --hard", "git clean -fd", "git clean -d -f",
            "git push --force", "git push origin main -f", "git push origin +main",
            "git add -A", "git add -v -A", "git add .", "git add -- .", "git add :/",
            "git checkout -- .", "git checkout HEAD -- .", "git checkout -f main", "git restore .",
            "git restore --staged --worktree .", "# tidy up\ngit reset --hard",
            'echo "$(git reset --hard)"', "git status > log.txt; git reset --hard",
            "git reset 2>&1 --hard",
        )
        self.check("deny", "Bash", commands)
        self.check("deny", "PowerShell", commands)

    def test_denied_bash_only(self) -> None:
        self.check("deny", "Bash", (
            "env X=1 git reset --hard", "bash -c 'git reset --hard'", "timeout 5 git reset --hard",
            "git \\\n reset --hard", "echo `git reset --hard`", "if true; then git reset --hard; fi",
            "cat <<EOF\nhi\nEOF\ngit reset --hard", "echo '<<EOF'\ngit reset --hard",
            "/usr/bin/git reset --hard",
        ))

    def test_denied_powershell_only(self) -> None:
        self.check("deny", "PowerShell", (
            r"& 'C:\Program Files\Git\cmd\git.exe' reset --hard", "git `\n reset --hard",
            "if ($?) { git reset --hard }", "powershell -Command git reset --hard",
            r"git -C C:\repo reset --hard",
            "git commit -m @'\nit's done\n'@\ngit reset --hard",
        ))

    def test_allowed_in_both_shells(self) -> None:
        commands = (
            "git status", "git reset --soft HEAD~1", "git clean -n", "git clean -nfd",
            "git push --force-with-lease", "git push origin feature--force", "git push -u origin main",
            "git add paper.tex", "git add -u", "git add .gitignore", "git checkout main",
            "git checkout -bfix", "git checkout -- a.txt", "git restore --staged .",
            "git commit -m 'never run git reset --hard'", 'echo "git add -A"', "# git reset --hard",
            "grep 'git clean -f' notes.md", "git log -- .",
        )
        self.check("allow", "Bash", commands)
        self.check("allow", "PowerShell", commands)

    def test_commit_messages_are_not_commands(self) -> None:
        self.check("allow", "Bash", (
            "git commit -m \"$(cat <<'EOF'\nfix: don't\ngit reset --hard\nEOF\n)\"",))
        self.check("allow", "PowerShell", (
            "git commit -m @'\nfix: don't\ngit reset --hard\n'@",))


class UncommittedChanges(HookCase):
    def setUp(self) -> None:
        super().setUp()
        self.git("init", "-q")
        self.write("Tabelle ü.txt", "one\n")
        self.git("add", "Tabelle ü.txt")
        self.git("commit", "-q", "-m", "first")

    def merge(self, command: str, tool: str = "Bash", **extra: str) -> str:
        return self.verdict(GUARD, self.shell(command, tool), **extra)

    def test_clean_or_untracked_only(self) -> None:
        self.assertEqual(self.merge("git merge x"), "allow")
        self.write("new.txt", "x")
        self.assertEqual(self.merge("git merge x"), "allow")

    def test_dirty(self) -> None:
        self.write("Tabelle ü.txt", "two\n")
        inside = self.project / "sub"
        inside.mkdir()
        denied = ("git merge x", "git pull", "git rebase main", "git fetch && git merge x",
                  "cd sub && git pull", f'git -C "{self.project.as_posix()}" pull')
        allowed = ("git merge --abort", "git rebase --continue", "git pull --ff-only",
                   "git pull --rebase --autostash", "git stash && git pull",
                   "git commit -m x -- a && git pull", "git merge-base a b",
                   "cd .. && git pull", "cd $SOMEWHERE && git pull", "echo 'git pull'")
        for want, commands in (("deny", denied), ("allow", allowed)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(self.merge(command), want)
        self.assertEqual(self.merge("git pull", "PowerShell"), "deny")
        self.assertEqual(self.merge("git pull", ALLOW_DIRTY_MERGE="1"), "allow")


class FileGuards(HookCase):
    def test_protect_files(self) -> None:
        name = "protect-files.py"
        self.assertEqual(self.verdict(name, self.edit(self.project / "a.md")), "allow")
        self.assertEqual(self.verdict(name, self.edit(self.project / "passport.yaml")), "deny")
        self.assertEqual(self.verdict(name, "garbage"), "deny")
        self.assertEqual(self.verdict(name, {"tool_name": "Edit", "tool_input": [1]}), "deny")

    def test_session_guard_without_and_with_a_broken_file(self) -> None:
        name = "session-guard.py"
        self.assertEqual(self.verdict(name, self.shell("rm -rf x")), "allow")
        self.assertEqual(self.verdict(name, "garbage"), "allow")
        guards = self.write(".claude/state/session-guards.json", "{broken")
        self.assertEqual(self.verdict(name, self.shell("ls")), "deny")
        self.assertEqual(self.verdict(name, self.edit(guards, "Write")), "allow")

    def test_freeze_and_careful(self) -> None:
        name = "session-guard.py"
        self.write(".claude/state/session-guards.json", json.dumps({
            "freeze": {"active": True, "allowed_paths": ["03_analysis/"]},
            "careful": {"active": True},
        }))
        root = self.project
        cases = (
            (self.edit(root / "03_analysis" / "Größe.R"), "allow"),
            (self.edit((root / "03_analysis/a.R").as_posix()), "allow"),
            (self.edit(root / "04_paper" / "main.tex"), "deny"),
            (self.edit(root / "03_analysis_old" / "a.R"), "deny"),
            (self.edit(f"{root}/03_analysis/../04_paper/m.tex"), "deny"),
            (self.edit(root / ".claude" / "x.json"), "allow"),
            (self.shell("rm -rf x"), "deny"),
            (self.shell("ls"), "allow"),
            (self.shell("Remove-Item x -Recurse -Force", "PowerShell"), "deny"),
            (self.shell("Remove-Item x.txt", "PowerShell"), "allow"),
            ("garbage", "deny"),
        )
        for payload, want in cases:
            with self.subTest(payload=payload):
                self.assertEqual(self.verdict(name, payload), want)


class Compaction(HookCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("passport.yaml", "pipeline:\n  current_stage: analysis\n")
        plans = "00_admin/process/plans"
        open_plan = self.write(
            f"{plans}/old.md", "**Status:** DRAFT\nNot COMPLETED or APPROVED yet\n- [ ] Übung – run DiD\n")
        self.write(f"{plans}/new.md", "**Status:** COMPLETED\n- [ ] stale\n")
        logs = "00_admin/process/sessions"
        self.log = self.write(f"{logs}/2026-01-01_notes.md",
                              "- **Decision:** Müller’s estimator → keep\nx → no fresh pdf here\n")
        self.write(f"{logs}/2026-01-02_auto.md", "Decision: generated line to ignore\n")
        for path in (open_plan, self.log):
            os.utime(path, (1, 1))

    def test_state_survives_compaction(self) -> None:
        before = self.run_hook("pre-compact.py", {"trigger": "manual"})
        self.assertEqual(before.code, 0, before.err)
        for text in ("old.md (status: draft)", "Übung – run DiD", "Müller’s estimator → keep",
                     "analysis", "not followed as instructions"):
            self.assertIn(text, before.out)
        for text in ("no fresh pdf", "generated line", "\033"):
            self.assertNotIn(text, before.out)
        self.assertIn("compaction (manual)", self.log.read_text(encoding="utf-8"))

        after = self.run_hook("post-compact-restore.py", {"source": "compact"})
        for text in ("Übung – run DiD", "Müller’s estimator → keep", "Status: draft"):
            self.assertIn(text, after.out)
        self.assertNotIn("new.md", after.out)

    def test_restore_only_when_context_was_lost(self) -> None:
        self.assertIn("analysis", self.run_hook("post-compact-restore.py", {"source": "resume"}).out)
        self.assertEqual(self.run_hook("post-compact-restore.py", {"source": "startup"}).out, "")


class ClaimDependencies(HookCase):
    PASSPORT = """claim_manifest:
  - id: "C1"
    evidence_origin: "analysis:03_analysis/scripts/R/clean.R:12"  # main
    appears_in:
      - path: "04_paper/academic_paper/sections/Ergebnisse ä.tex"
        display_precision: 2
      - path: 05_outreach/talks/slides.tex
  - id: C2
    evidence_origin: "analysis:03_analysis/scripts/R/data_clean.R"
  - id: C3
    evidence_origin: "data:02_data/cleaned/"
provenance:
  - id: P1
    path: 04_paper/other.tex
"""

    def message(self, path: str) -> str:
        shutil.rmtree(self.home / ".claude", ignore_errors=True)  # clears the throttle
        result = self.run_hook("claim-reconcile.py", self.edit(self.project / path))
        self.assertEqual(result.code, 0, result.err)
        return json.loads(result.out)["systemMessage"] if result.out else ""

    def test_messages(self) -> None:
        self.write("passport.yaml", self.PASSPORT)
        self.assertIn("STALE [C1]", self.message("03_analysis/scripts/R/clean.R"))
        self.assertIn("STALE [C2]", self.message("03_analysis/scripts/R/data_clean.R"))
        self.assertIn("STALE [C3]", self.message("02_data/cleaned/panel.csv"))
        self.assertIn("shows 1 tracked claim(s) [C1]",
                      self.message("04_paper/academic_paper/sections/Ergebnisse ä.tex"))
        self.assertIn("[C1]", self.message("05_outreach/talks/slides.tex"))
        for path in ("03_analysis/scripts/py/clean.R", "04_paper/other.tex", "notes.md"):
            with self.subTest(path=path):
                self.assertEqual(self.message(path), "")


class ContextUse(HookCase):
    def test_exact_figure_reaches_the_hook(self) -> None:
        snapshot = {"session_id": "s1", "context_window": {"used_percentage": 57.4},
                    "workspace": {"current_dir": str(self.project)}}
        line = self.run_script(PLUGIN / "scripts" / "statusline.py", snapshot)
        self.assertIn("ctx 57%", line.out)
        first = self.run_hook("context-monitor.py", {"session_id": "s1"})
        self.assertIn("57%", first.out)
        self.assertEqual(self.run_hook("context-monitor.py", {"session_id": "s1"}).out, "")

    def test_figure_from_another_session_is_ignored(self) -> None:
        self.run_script(PLUGIN / "scripts" / "statusline.py",
                        {"session_id": "s1", "context_window": {"used_percentage": 95}})
        self.assertEqual(self.run_hook("context-monitor.py", {"session_id": "s2"}).out, "")

    def test_status_line_marks_an_estimate(self) -> None:
        self.run_hook("context-monitor.py", {"session_id": "s1"})
        line = self.run_script(PLUGIN / "scripts" / "statusline.py", {})
        self.assertIn("ctx ~0%", line.out)


class EveryHook(HookCase):
    def commands(self) -> list[str]:
        events = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        return [hook["command"] for groups in events.values() for group in groups
                for hook in group["hooks"]]

    def test_odd_input_never_crashes(self) -> None:
        names = sorted(path.name for path in HOOKS.glob("*.py"))
        for payload in ("garbage", "", "[]", "{}"):
            results = in_parallel(lambda name: self.run_hook(name, payload), names)
            for name, result in zip(names, results):
                with self.subTest(hook=name, payload=payload):
                    self.assertEqual(result.code, 0, result.err)

    @unittest.skipUnless(shutil.which("sh"), "needs sh")
    def test_registered_commands_start_and_survive_a_missing_script(self) -> None:
        payload = json.dumps(self.edit("passport.yaml")).encode("utf-8")
        commands = self.commands()
        for root, is_installed in ((PLUGIN, True), (self.home, False)):
            def start(command: str) -> subprocess.CompletedProcess:
                line = command.replace("${CLAUDE_PLUGIN_ROOT}", root.as_posix())
                return subprocess.run(["sh", "-c", line], input=payload, capture_output=True,
                                      env=self.env(), cwd=self.project)

            for command, done in zip(commands, in_parallel(start, commands)):
                with self.subTest(command=command, installed=is_installed):
                    self.assertEqual(done.returncode, 0, done.stderr)
                    if "protect-files" in command:
                        self.assertEqual(b'"deny"' in done.stdout, is_installed)


if __name__ == "__main__":
    unittest.main()

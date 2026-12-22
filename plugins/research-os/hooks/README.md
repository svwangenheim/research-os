# hooks/

`hooks.json` plus the hook scripts. The originals were ported from clo-author (protect-files, session-guard, post-edit-lint, pre-compact / post-compact-restore) and rewired to the numbered folder scheme; several have since been rewritten or replaced, and the harness layer was extended with patterns adapted from Pedro Sant'Anna's academic Claude Code workflow (see `docs/PROVENANCE.md`).

**Design principle.** Rules live in context and can be compressed away. Hooks fire every time, regardless of context state. So hooks are reserved for enforcement that *must* survive compaction — anything needing nuanced judgement belongs in `rules/` instead. Hooks fail open — a bug in a hook must never block the session — except the two guards, `protect-files.py` and `session-guard.py`. Those fail closed: a guard that goes quiet when it breaks looks exactly like a guard that found nothing. The one exception, for all hooks, is a missing script: `hooks.json` checks that the file exists and otherwise lets the call through. Without that check, removing a hook blocks every matching call in sessions that are already open.

## Every script in this directory

Twelve are registered in `hooks.json`; the last two are not Claude Code hooks at all and are listed here because they live in this directory.

<!-- surface-sync-table: hooks -->

| Script | Event | Matcher | What it does |
|---|---|---|---|
| `protect-files.py` | PreToolUse | `Edit\|Write\|MultiEdit` | Denies writes to single-writer artifacts by basename (`settings.json`, `passport.yaml`, `strategy-memo-*.md`, `referee-report-*.md`, `quality-score-*.json`). |
| `git-guardrails.py` | PreToolUse | `Bash\|PowerShell\|Write\|Edit\|MultiEdit` | Always-on. Denies destructive git (`reset --hard`, `clean -f`, `push --force`, blanket `add -A/.`, `checkout -- .`), and a merge, pull, or rebase while tracked files have uncommitted changes (`ALLOW_DIRTY_MERGE=1` turns that one off). Splits the command the way the shell does, so a commit message that mentions one of these is not blocked; warns on absolute machine paths written into analysis code (INV-16), or denies them under `RESEARCH_OS_STRICT_PATHS=1`. |
| `session-guard.py` | PreToolUse | `Edit\|Write\|Bash\|PowerShell` | Opt-in `/freeze` and `/careful`, driven by `.claude/state/session-guards.json`. Pass-through when that file is absent; if it exists but cannot be read, the guard blocks until it is repaired or deleted. |
| `pre-compact.py` | PreCompact | — | Captures active plan, current task, recent decisions and pipeline stage before compaction, and hands the same facts to the compaction summary. |
| `post-compact-restore.py` | SessionStart | `compact\|resume` | Reads and clears the pre-compact state, re-injecting it so the session knows where it left off. |
| `wiki-context.py` | SessionStart | `startup\|resume\|clear` | Injects a bounded, stage-aware digest of the resolved thematic wiki, so the first fact about a session is what is already known. Read-only, line-capped, silent when no wiki resolves. |
| `session-journal.py` | Stop | — | Writes a structured change-set entry to `00_admin/process/sessions/YYYY-MM-DD_auto.md` (files touched, pipeline stage, integrity state, active plan, unpushed wiki items). Throttled on the `git status` hash. |
| `post-edit-lint.py` | PostToolUse | `Write\|Edit\|MultiEdit` | Mechanical lint of R/Python/Julia under `03_analysis/scripts/` against INV-14 .. INV-19. Throttled per file per 2 min. |
| `claim-reconcile.py` | PostToolUse | `Write\|Edit\|MultiEdit` | On a write to a tracked analysis input, reports how many `passport.yaml` `claim_manifest` claims now depend on stale evidence, and points at `/peer-review --replicate`. On an edit to a file listed under `appears_in`, names the claims shown there. Notifier only — never writes the passport. |
| `dialogue-triggers.py` | PostToolUse | `Write\|Edit\|MultiEdit` | Ambient offers at natural moments (stage transitions, new analysis code) — never a block, never a research judgment. Stage transitions ask `graph/pipeline.json` what is actually ready rather than carrying a hardcoded next-step map, and fall back to one only if the graph itself is unreachable. Budgeted at 2 offers/session with a 24h snooze after dismissal. Registry: `../state/dialogue-triggers.json` (see `../rules/dialogue-triggers.md`). |
| `context-monitor.py` | PostToolUse | `Bash\|PowerShell\|Agent\|Task` | Progressive context nudges (40/55/65% → `/checkpoint` or `/wiki-push`; 80% info; 90% finish-at-quality). Uses the exact figure when the status line has saved it, otherwise an estimate, which it persists in `context-pct.txt`. |
| `data-consent.py` | PreToolUse, PostToolUse | `Read\|Glob\|Grep` | R2 — "ask before reading unfamiliar data, remember the ruling." A real gate, not a nudge: a data-file extension not yet in `_brain/read-consent.yaml` returns `permissionDecision: "ask"` (a genuine permission prompt); a path already on the project's own AD-5-style deny-list is `"deny"`, unconditionally, never `"ask"` — approving past a hard deny would defeat the deny-list. PostToolUse records the grant only after the call actually succeeded. Code/docs are never gated. |
| `lint-scripts.sh` | not a hook | — | The grep-based linter library `post-edit-lint.py` calls. Also runnable standalone (`/tools lint`). |
| `post-merge.sh` | not a hook | — | A **git** hook, not a Claude Code hook: prints a `/checkpoint` reminder after a merge. |

Shared code is in `lib/`: `shell_commands.py` splits Bash and PowerShell command lines, `process_notes.py` reads plans and session logs.

## Related, outside this directory

- `../scripts/statusline.py` — renders permission mode, model, branch, pipeline stage, integrity gate state, and context use. Wire it via `statusLine` in `~/.claude/settings.json`.

## Rewrites and replacements worth knowing about

- **`post-edit-lint.py`** replaced `post-edit-lint.sh`, which read `$CLAUDE_TOOL_ARG_FILE_PATH` — a legacy variable Claude Code no longer sets. The old hook silently never ran, so the code invariants had no write-time enforcement at all.
- **`protect-files.py`** replaced `protect-files.sh`, which shelled out to `jq` — not present by default on Windows, so the guard failed silently on a fresh machine. It also now uses the modern PreToolUse decision protocol (exit 0 + a `permissionDecision` object) rather than `exit 2` + stderr.
- **`session-journal.py`** replaced `stop-push-nudge.py`, which only printed a reminder to run `/wiki-push`. Bookkeeping that depends on remembering to type a command happens on the sessions that went smoothly and not on the ones that didn't. The replacement writes the record and keeps the nudge as one section of it.

## Testing a hook

`tests/test_hooks.py` at the repo root runs every hook the way Claude Code does, against a throwaway project: blocked and allowed commands in both shells, paths with spaces and umlauts, malformed input, and a missing script. CI runs it too. Run it after any change here:

```bash
python tests/test_hooks.py
```

To exercise one hook directly, pipe JSON to it. Expect a decision object for a blocked operation and silence (exit 0) otherwise:

```bash
echo '{"tool_name":"Bash","tool_input":{"command":"git reset --hard"}}' \
  | python hooks/git-guardrails.py
```

Read stdin with `json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))`, not `json.load(sys.stdin)`: Claude Code writes UTF-8, but on Windows Python decodes stdin with the ANSI code page, which garbles every umlaut in a path.

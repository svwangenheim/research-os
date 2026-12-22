# Scheduled agents

Three hand-authored routines keep the second brain, the wikis, and the projects' numeric claims
current without manual prompting. They follow the plan's automation principle:
**detection is autonomous; mutation is bounded and supervised.** A scheduled run
never canonicalizes a wiki, never creates calendar events, and never writes into
`_brain/` beyond what the named skill already does deterministically —
anything needing judgment is drafted or flagged for a human confirm.

## Two findings from 2026-08-11, still load-bearing

**Reach.** Every routine grants every tracked project via `--add-dir`, derived
from `working_directory:` in `vault/_brain/projects/*.md` by
`scripts/resolve_project_paths.py`. Before this the tasks only ever saw the
vault, so unattended runs reported "no indication of work" while project
repos sat busy and uncommitted. Never hardcode a project path in a routine —
add `working_directory:` to the project note instead.

**Scan, don't explore.** Project state is gathered by
`scripts/project_state_scan.py` *before* `claude` is invoked. The project
repos are on OneDrive with Files-On-Demand, where directory traversal runs
~20x slower than local (measured: `git status` 0.7s vs. a depth-2 `find` 3.8s
for 68 files) — letting a routine's prompt explore project directories
itself is slow enough to look hung. A routine prompt must say not to explore
and must supply the scan instead.

## How this is actually wired up

All hand-authored routines run **locally**, as Windows Scheduled Tasks that
invoke the `claude` CLI in non-interactive (`-p`/print) mode — not cloud
routines. Cloud routines (`/schedule`) were tried first, but a cloud run only
sees a single cloned GitHub repo, not this machine, so it can't see local
project folders, can't commit to local project repos, and would have required
pushing every project (and the vault) to GitHub just to make that work. A
local Scheduled Task has the same access this machine's interactive Claude
Code sessions have — full filesystem, full git — so every routine runs
at full fidelity, and nothing has to leave this machine.

**The pieces:**
- `plugins/research-os/scripts/scheduled/*.ps1` — one PowerShell wrapper
  script per routine. Each sets the working directory to the vault root,
  builds the routine's prompt, and calls `claude -p` with a scoped
  `--allowedTools` list and `--permission-mode acceptEdits` (never
  `--dangerously-skip-permissions` — the allowlist is the actual safety
  boundary: no routine's allowlist contains `git push`, so none can push).
  Output is logged to `vault/_brain/scheduled-logs/<date>/<routine>_<time>.log`
  (gitignored in the vault's own repo) so every unattended run leaves a
  reviewable trail.
- `plugins/research-os/scripts/scheduled/_common.ps1` — dot-sourced by each
  wrapper. It supplies `$VaultRoot`, `$PluginRoot`, a probed Python
  interpreter, `Get-LogFile`, and `Get-ProjectAddDirArgs`, which derives the
  `--add-dir` grants from `vault/_brain/projects/*.md` frontmatter so no script
  hardcodes a project path. New routines dot-source it rather than repeating
  the setup.
- `--model sonnet` is pinned explicitly in every script — the default model
  hit a usage-credits requirement in headless/print mode when tested
  un-pinned; `sonnet` did not.
- Register each script as a Windows Scheduled Task with `schtasks /create`
  (suggested names: `ResearchOS-NightlyReproCheck`,
  `ResearchOS-WeeklyVaultHealthAudit`, `ResearchOS-WeeklyLiteratureDelta`);
  inspect or remove them with `schtasks /query /tn <name> /fo LIST /v` and
  `schtasks /delete /tn <name> /f`.
- The detection routines deliberately do *not* call `/peer-review` or
  `/discover lit`, since those skills mutate project state and a detection run
  must not.

## The three routines

### 1. Weekly vault-health audit — Fridays 15:00 — READ-ONLY

`ResearchOS-WeeklyVaultHealthAudit` / `scripts/scheduled/weekly-vault-health-audit.ps1`

> Read-only audit. Run:
> `python "${CLAUDE_PLUGIN_ROOT}/scripts/wiki_quality_check.py" --root "<vault root>"`
> (covers every wiki + the `_brain/` personal layer) and report the findings
> grouped by wiki and for `_brain/`. Also surface any `WIKI-PENDING`
> sources. Do not remediate and do not invoke `/wiki-maintain`
> automatically — this is a report I act on by hand.

### 2. Nightly reproducibility check — daily 03:00 — READ-ONLY, SILENT ON PASS

`ResearchOS-NightlyReproCheck` / `scripts/scheduled/nightly-repro-check.ps1`

> Read-only. For each active project, re-verify every numeric claim in
> `passport.yaml` `claim_manifest` against the artifact its `evidence_origin`
> points at, applying the tolerances in
> `skills/analyze/config/replication-tolerances.json`. Assign each claim PASS,
> EXPLAINED, FAIL, STALE, or UNMATCHED. **If everything is PASS or EXPLAINED,
> output the single line `REPRO OK` and nothing else.** Otherwise output a
> `REPRO DRIFT` report with the affected claim ids, recorded versus current
> values, and the specific next step. Write nothing back into `passport.yaml` —
> a supervised run decides dispositions.

Two rules carried over from the replication protocol matter here. A gap
explained by a **concrete, named** alternative specification is EXPLAINED and is
not reported; a blank or vague note never downgrades a FAIL. And a mismatch
means one of {paper, code} must change — the routine says which artifacts
disagree and never concludes that the code should be reverted to match the
paper, since a refactor may have fixed a real bug the paper still reflects.

This routine detects the drift that `claim-reconcile.py` flags at write time but
that nobody acts on, and it does it while you are not looking. It does **not**
call `/peer-review --replicate` — that skill mutates project state.

### 3. Weekly literature delta — Mondays 08:00 — SEARCH + DIFF, SILENT ON NOTHING-NEW

`ResearchOS-WeeklyLiteratureDelta` / `scripts/scheduled/weekly-literature-delta.ps1`

> Resolve watch topics (`_brain/lit-watch.md` if present, else each active
> project's `passport.yaml` `research.question` / `research.methodology` and the
> registered wiki themes), sweep NBER, CEPR, SSRN, RePEc, arXiv econ, and the
> field journals in each `00_admin/domain-profile.md` for work from the past
> week, then diff against the seen-list, the projects' `literature_corpus`, and
> the wikis' `10_sources/` and `20_summaries/`. Filter the remainder for
> **direct** relevance: a paper qualifies only if it would change the
> identification strategy, the estimator, the data source, the positioning, or a
> claim in a draft, and only if that sentence can actually be written. **If
> nothing survives, output the single line `LIT DELTA: none`.** Otherwise list
> each survivor with its relevance sentence and the project it affects. Nothing
> is ingested automatically.

Its one write is the seen-list at
`_brain/scheduled-logs/weekly-literature-delta/seen.md`, and the allowlist is
scoped to that single path rather than granting `Write` outright. Every hit it
evaluated goes on the list, kept and dropped alike, so the same paper is not
re-surfaced next week. Nothing enters `bibliography.bib` or a wiki without
`/wiki-ingest`, which stays command-invoked.

## Notification discipline: push on failure, silence on success

**A routine reports only when there is something to do. Silence is the
success signal.**

This is a design rule, not a preference. A job that reports "all good" every
night trains you to stop reading it, and the one night it says something
different you will skim past that too. The value of an unattended check is
entirely in the reader's attention, and a daily digest spends that attention
down to zero within a fortnight.

| Routine | Fires when | Silent when |
|---|---|---|
| Nightly repro check | any claim is FAIL, STALE, or UNMATCHED | every claim is PASS or EXPLAINED — prints `REPRO OK` only |
| Weekly literature delta | a genuinely new, directly-relevant paper survives the filter | nothing survives — prints `LIT DELTA: none` only |

If a detection routine starts producing output most runs, the filter is too
loose — tighten the filter, do not learn to ignore the output.

Both write a full log to `vault/_brain/scheduled-logs/<date>/` regardless.
Silence in the notification is not silence in the record: the detail is there
when you go looking for it, which is the only time it is worth reading.

## Guardrails (all routines)

- No autonomous wiki canonicalization, merging, or synthesis — that stays
  command-invoked and verifier-gated.
- No pushes or PRs — no allowlist contains `git push`.
- The vault-health audit and the repro check make no writes at all (no
  `Write`/`Edit` in their allowlists). The literature delta's `Write` is scoped
  to the single seen-list path.
- No routine ingests a source, edits `bibliography.bib`, or writes a
  disposition into `passport.yaml`. Detection is autonomous; the corpus and the
  ledger stay command-invoked.
- Reports and drafts are the output; the human decides what to act on.
- Detection routines are silent on success — see the notification-discipline
  section above.
- Every run is logged to `vault/_brain/scheduled-logs/<date>/` for
  after-the-fact review.

## Why these stay local: the cloud-Routine guardrail

Cloud Routines (`/schedule`) look like the natural upgrade path for anything
here. They are not, and the reason is worth stating so this design is not
casually "modernized" later.

**A cloud Routine attaches its connectors by default, with write access, and
runs without approval prompts.** The run inherits whatever the account has
connected — mail, calendar, drive, repository access — and no one is present to
decline anything. The default posture is therefore the opposite of the one
every routine above is built on: broad authority, granted implicitly, exercised
unattended.

The local design inverts each of those three properties deliberately:

| | Cloud Routine default | These routines |
|---|---|---|
| Authority | every attached connector, write-enabled | the explicit `--allowedTools` list and nothing else |
| Granting | implicit, at attach time | explicit, per script, visible in one line of PowerShell |
| Blast radius | whatever the account can reach | this machine, this working directory, this allowlist |

The allowlist is the actual safety boundary, not the prompt. The repro check cannot
write to `passport.yaml` because it has no `Write` at all. Prompt instructions
are advice; an omitted tool is a wall.

**Before moving any routine to a cloud Routine**, least-privilege its connector
list first, and check that the capability it needs is actually reachable from a
cloud run — the local design exists in the first place because a cloud run sees
one cloned repo rather than this machine's project folders and vault. If a
routine does move, it loses the allowlist boundary and needs an equivalent one
put back by hand. Treat that as a redesign, not a migration.

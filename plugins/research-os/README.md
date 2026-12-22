# research-os (plugin)

This document covers the `plugins/research-os/` folder within the [research-os](../../README.md) repository — the plugin itself. It mirrors the guide in the repository root README so this folder remains self-contained when viewed through a plugin marketplace listing rather than the repository. A short **[Plugin internals](#plugin-internals)** section at the end adds install and technical details specific to this folder that don't belong in the general-audience version above it.

## Contents

- [Motivation](#motivation)
- [The two layers](#the-two-layers)
- [Getting started](#getting-started)
- [Common workflows](#common-workflows)
- [Skills vs. agents](#skills-vs-agents)
- [Every skill and agent](#every-skill-and-agent)
  - [Research workflow](#research-workflow-the-academic-pipeline)
  - [Wiki & knowledge](#wiki--knowledge)
  - [Session & maintenance](#session--maintenance)
  - [Code review & documentation agents](#code-review--documentation-agents)
- [Layout](#layout)
- [Acknowledgments](#acknowledgments)
- [Scheduled routines](#scheduled-routines)
- [Privacy](#privacy)
- [Plugin internals](#plugin-internals)

## Motivation

research-os is a single AI research assistant setup that works across every research project you run. It organizes your work and assists you through the entire empirical research process — from an initial idea to a submitted paper — while retaining context across all of your projects, not just within one conversation. It doubles as a second brain and knowledge wiki for researchers: literature, methods, datasets, and your own thinking accumulate in one place instead of evaporating at the end of each session.

Every AI conversation otherwise starts from a blank slate: you re-explain your project each time, ideas raised mid-conversation are lost, and your notes never reach your AI assistant. At the same time, research work involves a lot of repetitive scaffolding — folder structures, literature reviews, citation formatting, replication packages — that a disciplined process can largely handle for you, provided something actually enforces that process. research-os is built to solve both: a system that retains context, and a system that does not skip steps.

## The two layers

**1. A research pipeline — a declared graph, not a waterfall.** Discover a question → design the strategy → analyze the data → write the paper → get it peer-reviewed → revise → submit. Each phase has a specialist "worker" agent and, in most phases, a paired "critic" agent whose sole job is to find problems in the worker's output — critics cannot edit files, and workers cannot grade their own work. This part is built on [clo-author](https://github.com/hugosantanna/clo-author), with [ARS](https://github.com/Imbad0202/academic-research-skills)'s integrity checks incorporated (see [Acknowledgments](#acknowledgments)).

The dependency structure between phases is machine-readable (`graph/pipeline.json`) rather than implied by prose, and nothing in it stores state — a node's status (ready, blocked, done, stale) is recomputed on every call from the graph plus the filesystem plus `passport.yaml`, so it cannot silently drift from reality. `python3 scripts/graph.py next` returns the true *ready frontier* — often more than one node at once, since real work fans out and a waterfall model would hide that — and a project that already has data can enter straight at `/strategize` instead of always starting at `/discover`. `graph.py dot --mermaid` renders the current graph as a diagram on demand.

**2. A two-layer knowledge base.** `_brain/` is your personal space — profile, project journals, your own synthesis. Alongside it sit one or more **thematic wikis** — Claude-maintained knowledge bases, one per research theme, that absorb every paper, dataset, and method you feed them and continuously rewrite themselves to stay current rather than simply accumulating notes. You read the wikis; you do not edit them directly.

## Getting started

**Prerequisites:**
- **Claude Code** — install the CLI first if you haven't already, from [claude.com/claude-code](https://claude.com/claude-code), and sign in with an Anthropic/Claude account that has Claude Code access (it will prompt you to log in on first run).
- **Git** — installed and available on your `PATH` (check with `git --version`; install from [git-scm.com](https://git-scm.com) if missing). Claude Code clones this repo when you register it as a plugin marketplace source, so it needs a working `git` command.
- **No GitHub login needed** — this repo is public, so nothing beyond git itself is required to add it as a marketplace source.

Four steps, in order. The first two are required; the remainder depend on what you need.

**1. Install** the plugin (not just source in this repo — a real install):
```
claude plugin marketplace add <path-to-this-repo>
claude plugin install research-os@research-os
```

**2. Set up the knowledge base — `/wiki-setup`.** Run this before anything else; every other capability assumes it exists. It is conversational: it asks whether you already have a wiki or vault somewhere (point it there), or whether you are starting fresh (it builds everything — folder structure, Obsidian config, the registry — in one pass), then runs a short profile interview. You will come out the other side with a real `_brain/profile.md` and, if you provided one, at least one registered thematic wiki.

**3. Get oriented — `/research-os-help`.** New to this system? Run `/research-os-help eli5` for a plain-language walkthrough. Already in a project and unsure what's next? Plain `/research-os-help` reads that project's state and tells you exactly where you are and what to do next. Return to this command any time you're unsure — it's the front door, not a one-time onboarding step.

**4. Do something.** Pick whichever matches what's in front of you:
- Have a research question? → `/create-project "does X affect Y"`
- Have a paper or dataset worth preserving? → `/wiki-ingest paper.pdf`
- Want the full inventory? → the tables below, or `/research-os-help list`

## Common workflows

**Starting a new project** — `/create-project "does X affect Y"` runs a short interview, identifies (or asks about) which thematic wiki the project belongs to, and scaffolds the full folder tree, a project config, and a starter dashboard. Nothing is inferred silently; every step is confirmed.

**Ingesting a paper** — `/wiki-ingest paper.pdf` extracts the source, writes a proper summary page, updates or creates the relevant concept, method, and dataset pages in the wiki, and links everything together. The next time this topic comes up in any project, `/wiki-pull` retrieves it automatically.

**Closing a work session** — `/checkpoint` records what happened and what comes next in that project's journal note, so the next session — yours or a future Claude's — does not start from zero.

## Skills vs. agents

A **skill** is something you invoke directly — a slash command like `/checkpoint`, a procedure Claude follows step by step. An **agent** is a specialized worker that a skill dispatches to complete one bounded piece of work and report back (for example, `/analyze` dispatches the `coder` agent to write analysis code, and the `coder-critic` agent to review it). You will use skills constantly; you will rarely invoke an agent by name yourself — they operate behind the scenes.

## Every skill and agent

Grouped by function. One line each, in plain language — see each skill's own file for the full technical description.

### Research workflow (the academic pipeline)

| Skill | What it's for |
|---|---|
| `/create-project` | Scaffold a new research project — folders, config, dashboard. |
| `/discover` | Start a project: literature search, data search, brainstorming, or a guided interview to land on a research question. |
| `/strategize` | Design the empirical strategy — identification approach, pre-analysis plan, or formal theory. |
| `/analyze` | Turn the strategy into code and results (R, Python, or Julia). |
| `/write` | Draft the paper itself, section by section, in an academic voice. |
| `/peer-review` | Simulate a journal's peer review — an editor and referees who can disagree with you. |
| `/revise` | Respond to referee comments: classify, draft the response, then audit the response letter itself. |
| `/submit` | Prepare for submission — journal targeting, replication package, AI-use disclosure, final checks. |
| `/talk` | Turn the paper into a presentation — Beamer or a modern web deck. |
| `/dashboard` | Generate a single-page HTML overview of the project. |
| `/tools` | Project utilities: commit, compile, check the bibliography, deploy. |
| `/diagnose` | A result is wrong or won't run: reproduce it, shrink it, name the cause, then fix — never a guessed fix that makes the symptom disappear. |
| `/coauthor-brief` | Write a handoff brief so a coauthor can take over part of the project — what changed, what state it's in, how to reproduce it locally. |
| `/freeze` | Lock a set of folders against accidental edits while you focus elsewhere. |
| `/careful` | Block dangerous shell commands (`rm -rf`, force-push, etc.) for the rest of the session. |

Agents dispatched by the above (not called directly):

| Agent(s) | Dispatched by | What they do |
|---|---|---|
| `librarian` / `librarian-critic` | `/discover` | Find related papers and build a literature review; the critic checks for coverage gaps. |
| `explorer` / `explorer-critic` | `/discover` | Find and evaluate datasets; the critic checks measurement validity and identification fit. |
| `strategist` / `strategist-critic` | `/strategize` | Design the empirical strategy; the critic serves as gatekeeper and must sign off. |
| `theorist` / `theorist-critic` | `/strategize` | Write formal theory and proofs; the critic checks logical validity. |
| `coder` / `data-engineer` / `coder-critic` | `/analyze` | Write the analysis code and cleaning scripts; the critic reviews both. |
| `writer` / `writer-critic` | `/write` | Draft paper sections; the critic checks the draft against the evidence. |
| `storyteller` / `storyteller-critic` | `/talk` | Build the presentation; the critic checks narrative flow and whether it compiles. |
| `domain-referee` / `methods-referee` / `editor` | `/peer-review` | Referee field substance and methods separately; the editor makes the final call. |
| `claim-verifier` | `/discover`, `/write`, `/peer-review`, others | Checks factual claims in a forked context that never sees the draft, so it cannot confirm its own side. |
| `orchestrator` | (infrastructure) | Coordinates execution across the pipeline — determines what runs next and enforces quality gates. |
| `verifier` | (infrastructure) | Confirms everything compiles, runs, and replicates before a commit, PR, or submission, and owns the integrity gate. |

### Wiki & knowledge

| Skill | What it's for |
|---|---|
| `/wiki-setup` | Set up or repair the two-layer knowledge system — run this first on a new machine. |
| `/add-thematic-wiki` | Register a new thematic wiki — adopt an existing one or start a new, empty one. |
| `/wiki-ingest` | Feed in a source (PDF, document, citation) and have it properly filed — summary, linked concept/method/dataset pages. |
| `/wiki-pull` | At the start of work, retrieve what is already known about the topic. |
| `/wiki-push` | At the end of work, write new knowledge back into the wikis and your personal brain. |
| `/wiki-maintain` | Audit and clean up a wiki — deduplicate, fix broken links, tidy summaries. |
| `/connect` | Ask what connects two themes and surface non-obvious links (read-only, never writes). |

| Agent | Dispatched by | What it does |
|---|---|---|
| `wiki-librarian` | all of the above | Enforces the two-layer knowledge model's standards behind the scenes. |
| `wiki-promotion-council` | `/wiki-push`, `/wiki-ingest`, `/wiki-maintain` | Five independent critics vote on whether a note may enter the wiki. The gate that licenses writing without being asked. |

### Session & maintenance

| Skill | What it's for |
|---|---|
| `/checkpoint` | End-of-session save: what happened and what's next, into the project's journal. |
| `/pending` | Clear the backlog across every project — uncommitted work, unpushed commits, unpushed wiki knowledge — grouped by project, asked once and remembered. |
| `/check-update-upstream-repos` | Checks whether the open-source projects this system is built on have changed since last reviewed. |
| `/research-os-help` | The front door — "what's next," "what can this do," or a full plain-language walkthrough of the system. |

No dedicated agents in this group — these skills operate directly, without dispatching a named worker.

### Code review & documentation agents

| Agent | Dispatched by | What it does |
|---|---|---|
| `python-reviewer` | after Python edits | PEP 8, security, and performance review. |
| `code-reviewer` | after any code change | A senior-engineer-style review pass. |
| `guide-writer` | on request | Writes documentation and guide pages in a pedagogical, tutorial voice. |

## Layout

**The plugin** (this folder):

| Dir | Contents |
|---|---|
| `skills/` | All the slash commands above. |
| `agents/` | All the worker/critic agents above. |
| `hooks/` | Small scripts that fire on session start/stop/compact — guardrails and nudges (such as unpushed wiki knowledge). |
| `rules/` | The governance rules agents follow (permissions, quality gates, wiki conventions). |
| `graph/` | `pipeline.json` — the pipeline as a declared, executable dependency graph — plus its `schema.md`. Evaluated by `scripts/graph.py`; kept consistent with `rules/permissions.md` by `graph.py selftest`. |
| `scripts/` | The status line, the wiki map generator, the dashboard renderer, the graph evaluator, the plugin's own consistency checkers, and the scheduled routines. |
| `output-styles/` | Response styles for academic writing and for refereeing, selectable via `outputStyle`. |
| `templates/` | Every scaffold the plugin installs — vault root docs, `.obsidian` config, `_brain/` folder READMEs and placeholders, wiki-note and brain-note templates, the eight generic wiki-folder READMEs. Nothing scaffolded exists only as skill prose — see [Plugin internals](#plugin-internals). |
| `state/` | Tracks the upstream repos this is built on, so drift can be flagged. |
| `references/` | Reference material such as the [scheduled-agent specs](references/scheduled-agents.md). |

**The vault** (lives outside this plugin — see [Privacy](#privacy)):

| Dir | Contents |
|---|---|
| `_brain/` | Your personal space — profile, thoughts, project journals, personal and cross-theme synthesis. |
| `<theme>/` (e.g. `cognitive-load/`) | One thematic wiki per research area, each with the same numbered layout: `00_inbox` → `90_synthesis`. |
| `_templates/` | Shared note templates used by every wiki and `_brain/`. |
| `index.md` | Cross-wiki catalog. |

## Acknowledgments

- [clo-author](https://github.com/hugosantanna/clo-author) — the base research pipeline (skills, agents, hooks, rules), ported in and adapted.
- [academic-research-skills (ARS)](https://github.com/Imbad0202/academic-research-skills) — the integrity layer merged into the ported pipeline: citation triangulation, anachronism checks, PRISMA systematic-review support, multi-style citations, AI-use disclosure.
- [obsidian-second-brain](https://github.com/eugeniughelbur/obsidian-second-brain) — not integrated directly, but monitored for design ideas worth adopting: the freshness/confidence note conventions, the MOC/index approach, and the original scheduled-agent design (see below) all draw on patterns from here.

## Scheduled routines

Three optional routines can run unattended, entirely **locally** — no cloud, nothing pushed anywhere: a nightly reproducibility check of the project's recorded claims, a weekly vault-health audit, and a weekly literature sweep diffed against the previous week. Each is a small PowerShell script (`scripts/scheduled/*.ps1`) meant to be registered as a Windows Scheduled Task, calling `claude -p` with a permission allowlist scoped to exactly what that routine needs. The nightly check and the literature sweep report only when there is something to do. Every run logs to `vault/_brain/scheduled-logs/<date>/`.

See [scheduled-agents.md](references/scheduled-agents.md) for the schedule, prompts, and design rationale. Dry-run any of them by hand before trusting the schedule.

## Privacy

`vault/` — your notes, profile, and everything the thematic wikis have learned — is **gitignored** in the repo this plugin ships from and lives in its own independent local git repo instead (`vault/.git`, no remote). It is never part of that repo's history, including past commits, so the repo can be shared or made public without exposing any personal research content. The scheduled routines above do not change this — they are local processes with the same filesystem access as an interactive session, not a reason to push anything anywhere. This plugin folder itself ships **no personal data** — vaults, the `_brain/` second brain, and projects all live in the user's own data directories, never here.

## Plugin internals

Technical details specific to this plugin folder — not needed for day-to-day use of research-os, but useful when modifying the plugin itself.

### Installed as

Registered as a local marketplace and installed as a real Claude Code plugin (not just source in this repo):
```
claude plugin marketplace add <path-to-this-repo>
claude plugin install research-os@research-os
```
After editing anything under `plugins/research-os/`, run `claude plugin marketplace update research-os` to pick up the change. `claude plugin details research-os@research-os` shows the live component inventory and token-cost estimate.

### Every scaffold is a reviewable file, not skill prose

Every piece of content the plugin writes into a fresh vault or wiki ships as its own file under `templates/`, never embedded only in a skill's instructions:

| What | Lives at |
|---|---|
| Vault root docs (`CLAUDE.md`, `README.md`, `index.md`, `log.md`) | `templates/vault-root/` |
| `.obsidian/` config (5 files) | `templates/obsidian/` |
| `_brain/` folder READMEs (thoughts, projects, synthesis, learning) | `templates/brain/folder-readmes/` |
| `_brain/profile.md` placeholder, empty `_brain/wikis-index.md` | `templates/brain/` |
| The 8 generic wiki-folder READMEs (`00_inbox` → `90_synthesis`) | `templates/wiki-folder-readmes/` |
| Wiki note templates (concept, method, dataset, entity, synthesis, source summary) | `templates/wiki-notes/` |
| Brain note templates (thought, learning, project) | `templates/brain-notes/` |
| Project scaffolds (`CLAUDE.md`, `passport.yaml`, `wiki-links.md`) | `templates/project-CLAUDE.md`, `templates/passport.yaml`, `templates/wiki-links.md` |

`/wiki-setup` and `/add-thematic-wiki` both copy from this same set — nothing is re-derived or duplicated between them.

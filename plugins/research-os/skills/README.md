# skills/

Slash-command skills for research-os. Each is a directory with a `SKILL.md` carrying YAML frontmatter (`name`, `description`, `argument-hint`, `allowed-tools`).

Run `claude plugin details research-os@research-os` for the live roster and token-cost inventory. The table below is checked against disk by `scripts/check_surface_sync.py`, so a skill added or retired without editing this file fails the commit.

## Every skill

<!-- surface-sync-table: skills -->

| Skill | Group | What it does |
|---|---|---|
| `add-thematic-wiki` | Knowledge | Register a research theme — adopt a vault already on disk, or scaffold a new one in the numbered layout. |
| `analyze` | Pipeline | Analysis phase. Dispatches `coder` and `data-engineer` under `coder-critic` review; R, Python, Julia. Reads `50_datasets/` before writing loading code. |
| `careful` | Session | Blocks destructive shell commands for the rest of the session. Layered on top of the always-on `git-guardrails.py` hook. |
| `check-update-upstream-repos` | Maintenance | Diffs the tracked upstream repos against their current state and recommends what to adopt. |
| `checkpoint` | Routine | Session handoff into `passport.yaml`, the research journal, and the personal brain. Records dead ends under "discarded as noise" so a later session does not quote them as conclusions. |
| `coauthor-brief` | Pipeline | Handoff brief so a coauthor can take over a piece of the project: git delta by area, pipeline and integrity roll-up, reproduce-locally steps, open questions. Access process only, never restricted data. |
| `connect` | Knowledge | Read-only cross-theme bridge-finder between wikis and the personal brain. |
| `create-project` | Project | Scaffolds a project — folder tree, `passport.yaml`, `CLAUDE.md`, `wiki-links.md`, dashboard seed, and a main thematic wiki. |
| `dashboard` | Pipeline | Generates or refreshes the project dashboard HTML from the passport, literature, data, analysis, results, reviews, and git history. |
| `diagnose` | Pipeline | Root-causes a wrong or failing empirical result: reproduce, minimise, hypothesise, instrument, fix. Will not edit before it can reproduce, or fix before it can explain. |
| `discover` | Pipeline | Discovery phase — research interview, literature search (narrative or PRISMA), data discovery, ideation. Post-flight verification runs on the literature and ideation outputs. |
| `freeze` | Session | Blocks edits outside the named directories for the rest of the session. |
| `peer-review` | Pipeline | Review phase. Routes to referees and the editor, owns the blocking integrity gate, and runs the post-judge hallucination gate over anything the editor added that no referee raised. |
| `pending` | Routine | Clears the backlog across every project — uncommitted work, unpushed commits, unpushed wiki knowledge. Grouped by project; asks once per project, then remembers. |
| `research-os-help` | Project | The front door. Inside a project it reports the pipeline stage and the exact next step; outside one it routes to the right skill. Has a catalog mode and an ELI5 mode. |
| `revise` | Pipeline | R&R cycle — classify referee comments, route them, draft the response letter, then audit the letter before it goes back. |
| `strategize` | Pipeline | Identification strategy, pre-analysis plan, or formal theory. Reads the wiki's `40_methods/` page for the chosen design first. |
| `submit` | Pipeline | Submission phase — journal targeting, replication package, `environment` capture, audit, citation conversion, AI-use disclosure, final gate. |
| `talk` | Pipeline | Beamer or Quarto RevealJS presentations, with visual audit and compilation. |
| `tools` | Pipeline | Project utilities: commit, compile, validate-bib, lint, journal, context, dashboard, deploy, learn, upgrade, permission-check. |
| `wiki-ingest` | Knowledge | Ingests a source into a thematic wiki — placement, summary, concept/method/dataset updates, log entry. |
| `wiki-maintain` | Knowledge | Audits and remediates registered wikis to the established standards. `--review-auto` surfaces every auto-written change for human review. |
| `wiki-pull` | Knowledge | Retrieves prior knowledge from the brain and the relevant wiki before substantial work. |
| `wiki-push` | Knowledge | Routes durable knowledge from the session — personal synthesis up into `_brain/`, objective knowledge down into the wiki, through the promotion council. |
| `wiki-setup` | Knowledge | Structural setup and health check for the two-layer knowledge model and its Obsidian vault. |
| `write` | Pipeline | Drafts paper sections using paragraph-level argument moves, then strips AI patterns. Reads `20_summaries/` and `30_concepts/` for motivation and mechanism paragraphs. |

## Where they came from

The pipeline skills were ported from clo-author and rewired to the numbered folder scheme, with ARS's integrity checks merged in. The wiki skills were vendored here when research-os itself became the global plugin install, retiring a separate sync mechanism. See `docs/PROVENANCE.md` for the full adoption log.

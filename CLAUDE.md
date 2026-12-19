# CLAUDE.md

Instructions for Claude Code when working in this repo.

## Prodtools usage

Before answering any question about running the prodtools commands
(`json2jobdef`, `jobfcl`, `fcldump`, `runmu2e`, `jobdef`,
`jobquery`, `famtree`, `logparser`,
`genFilterEff`, `datasetFileList`, `listNewDatasets`,
`copy_to_stash`), read `EXAMPLES.md` at the repo
root. It is the authoritative reference for CLI flags, JSON config
shapes, and canonical invocations. Do not guess flags or copy patterns
from memory — consult the current doc.

### Before writing your own script

Look up the question in this table before any hand-rolled grep, find,
curl, `samweb_client` or `/pnfs` scan. If no row fits, check
`EXAMPLES.md` §11 and `bin/`. A hand-rolled path is a last resort: say
which tool you checked and why it did not fit. A PreToolUse hook
(`.claude/hooks/prodtools-tool-guard.py`) denies bulk `/pnfs` scans,
inline `samweb_client`, SHA-256 path building and direct SAM web API
calls unless the command carries `# no-prodtools-tool: <reason>`.

| question | tool |
|---|---|
| CPU, memory or wall time of a production step | MCP `log_metrics(dataset="log.mu2e.<desc>.<dsconf>.log")` (sampled; returns `total_cpu_hours`); CLI `logparser <log dataset> -n 500` |
| datasets matching a name or campaign | MCP `find_datasets`; `latestDatasets` for the newest dsconf per series |
| file count, events, size of a dataset | MCP `dataset_details` |
| /pnfs paths of a dataset's files | MCP `dataset_files`; `datasetFileList` |
| where one file lives | MCP `locate_file` |
| parents, children, lineage | MCP `trace_provenance`; `famtree` |
| recently produced datasets, completeness | `listNewDatasets --days N --completeness`; `/check-completeness` |
| campaign progress | MCP `campaign_status`, `list_campaigns` |
| a `--once` or `run_local` run | MCP `run_status` |
| filter efficiency | `genFilterEff` |
| what a cnf runs (njobs, inputs, outputs, fcl) | `jobquery`, `fcldump` |
| inputs readable or staged before launch | `check_inputs`; `/prestage` |

`EXAMPLES.md` is a derived artifact, regenerated from source by the
`/refresh-examples` slash command. The source of truth for its shape
and tribal knowledge is `docs/EXAMPLES_schema.md`. If `EXAMPLES.md`
needs a structural change, edit the schema and run `/refresh-examples`
— do not hand-edit `EXAMPLES.md`.

If `EXAMPLES.md` looks out of date relative to the code (new flag in
`argparse`, new tool in `bin/` not covered), run `/refresh-examples`
before proceeding.

## Running prodtools commands

- `/mu2e-run` — run as the current user. Use for local testing,
  debugging, dry runs, and any command that does not register outputs
  in production SAM.
- `/mu2epro-run` — run as the `mu2epro` account (via `ksu`) in a
  `/tmp` workdir, for production commands other than pushes and ticks.
  The skill warns before executing `--pushout`/`--prod` and asks for
  explicit confirmation.

Production campaigns are created with one call to the `prodtools-write`
MCP server (below): `push_cnf(..., slice_size=N, run_as="mu2epro",
confirm=true)` builds the cnf, pushes it to SAM, and registers the
campaign in the production ledger. A wrong
setting on a live campaign is fixed with
`submissions set-entry <ID> <key> <value> [--include-open-rows]` — the
flag is what reaches recoveries.

Campaigns do NOT advance on their own — no cron is installed. Each
slice, verification and recovery needs a tick:
`run_submissions(campaign_id=ID, run_as="mu2epro", confirm=true)`. A row stays `active` while ANY of its jobs is still in
the queue, held included, so a tick fired before the cluster drains
recovers nothing.

**Never wrap `submissions run` in `timeout`.** The kill lands after
jobsub has submitted but before the ledger records the cluster,
orphaning it: it runs and nothing tracks it. Its row stays
`submitting` and blocks those indices or files until a human checks
jobsub_q and runs `submissions reconcile <row>`.

## MCP server

A read-only MCP server at `mcp/` exposes campaign status and dataset
discovery as typed tools (`campaign_status`, `list_campaigns`,
`find_datasets`, `dataset_details`, `locate_file`, `dataset_files`,
`trace_provenance`, `run_status`, `log_metrics`, `get_server_info`). Prefer it over shelling the CLI
for status questions — it returns structured JSON and costs less
context.

It performs **no writes**. Submission goes through the separate
`prodtools-write` server described below.

A queue or outputs block with `state: "unknown"` has **no count keys**.
Never read a missing count as zero: the query failed and the campaign
may still be running. Do not start a recovery pass on an `unknown`.

`campaign_status` and `list_campaigns` read PRODUCTION by default. For a
campaign you submitted yourself (`run_as="self"`), pass `mine=true` — it
switches both the ledger and the grid queue to your account. Omitting it
against a personal campaign returns an empty result that looks exactly
like "no campaigns". `user="<login>"` does the same for any account and
works under either transport. Every reply names the ledger (`db_path`)
and the queue account (`queue.owner`); check them when a count surprises
you. A ledger outside `/exp/mu2e/data/users/<login>/prodtools/` is not
reachable here — use `submissions --db <path> status`.

The read-only server can also run as a shared HTTP endpoint (none is
deployed yet)
(`start_mcp.sh --transport streamable-http --host 0.0.0.0 --port 8008`,
systemd unit in `mcp/deploy/`). There the process account is the host,
not the caller, so `mine=true` is refused and `user=` is the way to read
a personal ledger. `prodtools-write` stays stdio.

Setup: `bash mcp/scripts/install.sh`. Health check:
`bash mcp/scripts/start_mcp.sh --check`.

MCP servers can disconnect mid-session. Do not improvise a CLI
fallback — ask the user to run `/mcp` and reconnect.

A second, write-capable server (`prodtools-write`) exposes submission:
`push_cnf`, `run_submissions`. A campaign takes two
calls — `push_cnf(..., slice_size=N)` (builds the cnf, registers it,
creates the campaign, returns `campaign_id`) then `run_submissions`.
Every tool takes a required `run_as`:

- `run_as="self"` needs no privilege and writes only your own scratch,
  datasets and ledger (`/exp/mu2e/data/users/$USER/prodtools/`). No
  prompt.
- `run_as="mu2epro"` registers artifacts in production SAM and submits
  production grid jobs. It is refused unless `confirm=true`, AND a
  PreToolUse hook prompts. Both gates are deliberate: a hook can be
  un-armed by a settings reload.

A third write tool, `submit_once`, is the one path that declares
nothing: every output to outstage, no SAM record (the cnf included), no
ledger, no recovery, `run_as="self"` only. `run_status(name, user=)` on
the read-only server is the only thing that can see such a run; neither
`campaign_status` nor any dataset tool can. `utils/submit.py` enforces
the line both ways: ledger-tracked if and only if the outputs are
declared. The one exception is `submit_once(to_tape=true)`
(`json2jobdef --once --to-tape`): every outloc `tape`, the cnf pushed to
SAM after the input check, outputs declared on tape and logs on scratch,
still no ledger and no recovery, never production
(`SubmitOptions.declared_untracked`). `run_status` lists its tape paths
and, under `logs`, each job's log. It also takes code-tarball entries (`code`, no `simjob_setup`),
built in the tarball's own environment (`utils/code_cache.py`);
`push_cnf` takes them for `run_as="self"` and refuses them for mu2epro.
A fourth, `run_local`, runs an entry (Musing or
code tarball) on this node instead: `runlocal` started detached under
the same receipt; `kill <pid>` stops it, jobs included.

The read-only `prodtools` server still performs NO writes. Keep it that
way — that claim is why its tools are called without deliberation.

## Memory discipline

Save a memory immediately when you learn something non-obvious about
this project (investigation techniques, dataset-naming conventions,
SAM query patterns, campaign facts with dates, workflow gotchas). Use
the per-project memory at `~/.claude/projects/*/memory/` with its four
types — `reference`, `project`, `feedback`, `user` — and update
`MEMORY.md` with a one-line pointer. Do not save things derivable from
the current code.

## Operational wiki

Durable operational/tribal knowledge lives in `wiki/` following
Karpathy's LLM Wiki pattern (local adaptation of `kfchou/wiki-skills`).
Use it for: campaigns (MDC2020xx, Run1Bxx specifics), incidents
(production issues + root cause), decisions (ADR-style with rationale
and alternatives considered), notable runs, and ingested external
sources (meeting notes, docdb PDFs, Slack exports).

Skills: `/wiki-init`, `/wiki-ingest <source>`, `/wiki-query <question>`,
`/wiki-update <page>`, `/wiki-lint`. `wiki/SCHEMA.md` holds the
conventions and category taxonomy; `wiki/raw/` holds immutable source
documents; `wiki/pages/` holds the LLM-maintained pages (flat,
slug-named).

Scope separation:
- **Short facts and behavioral preferences** → `memory/`
  (auto-loaded every session)
- **Command-line usage** → `EXAMPLES.md` (regenerated from code)
- **Durable operational knowledge** → `wiki/` (ingested sources,
  synthesized pages, cross-references)

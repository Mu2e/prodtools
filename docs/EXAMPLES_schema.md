# EXAMPLES.md schema

This file is the source of truth for `EXAMPLES.md`. The `/refresh-examples`
slash command reads this schema + the current code and regenerates
`EXAMPLES.md` from scratch. Edit this file to change the shape, tone, or
preserved caveats of the generated doc. Do not hand-edit `EXAMPLES.md` —
changes will be overwritten on the next refresh.

## Purpose

`EXAMPLES.md` is a usage reference for the Python-based Mu2e production
tools. A reader with an active Mu2e environment should be able to copy any
command from it and have it run.

## Audience

Mu2e collaborators running production workflows — mix of experts and
newcomers. Assume familiarity with `art`, `FCL`, `SAM`, and the
`mu2e` executable. Do not assume familiarity with this repo's internals.

## Tone

Terse and example-first. Every command block is a real invocation the
reader can paste. Explanations follow the commands, not the other way
around. No marketing language, no "powerful", no emojis.

## Sources of truth

When regenerating, read in this order:

1. **This schema** (sections, caveats, anti-patterns below).
2. **CLI surface** — `argparse` definitions in `utils/*.py` and
   `bin/*` entry points. Every documented flag must exist in the current
   code. Every command must be runnable as written.
3. **Module docstrings** in `utils/*.py` and `bin/*`. Treat docstrings as
   canonical for tool purpose.
4. **JSON config schemas** under `data/` — enumerate the keys actually
   consumed by `utils/config_utils.py`, `utils/mixing_utils.py`,
   `utils/prod_utils.py`. Do not invent keys.
5. **Existing tests** under `test/` for working examples.
6. **Recent git log** — `git log --oneline -20` for context on new
   features that may not yet have examples.

## Required sections (in order)

1. **Environment Setup** — cvmfs source line, `muse setup ops`, optional
   `bin/setup.sh`, what becomes available.
2. **Overview** — two bullet lists: core production tools, analysis /
   diagnostic tools. One line each.
3. **Creating Job Definitions (`json2jobdef`, `jobdef`)** — JSON-based
   (recommended) and direct `jobdef` invocations. Cover stage-1, resampler,
   mixing shapes, and the optional per-entry resource keys `"memory"` /
   `"disk"` / `"expected_lifetime"` (jobsub-format strings) — mention that
   `json2jobdef` copies them from the JSON config into the submission
   entry verbatim, and cross-reference the `submissions` subsection for
   how a live campaign's resource keys are retuned after creation
   (`set-memory`, `set-entry`) and how an unset key earns a recovery a
   floor. There is no operator-facing CLI flag for these keys — the
   entry (JSON config, or a live-campaign edit) is the only way to set
   them. Cover `--enqueue` and `--slice-size N` (default 1000):
   `--enqueue` pushes the cnf to SAM and registers a sliced-submission
   campaign directly in the submission ledger. `--prod` REQUIRES
   `--enqueue`, and `--enqueue` requires `--prod`. There is no
   `--jobdefs` flag: `json2jobdef` writes no file recording the
   campaign at all.

   **`--prodtools-dir` (requires `--enqueue`)** — which prodtools the
   campaign's workers run, recorded on the entry as `prodtools_dir`.
   Default: `/cvmfs/mu2e.opensciencegrid.org/bin/prodtools/current`,
   resolved to its concrete version dir. A path OUTSIDE that cvmfs root
   is a dev **checkout** (explicit opt-in, never a fallback): its
   `bin/` + `utils/` are tarred once at enqueue into
   `/exp/mu2e/data/users/$USER/prodtools/prodtools-tarballs/prodtools-<sha12>.tar`,
   the digest recorded as `prodtools_ref`, and the tar shipped to every
   job via `-f dropbox://` (`MU2EGRID_PRODTOOLS_TAR` replaces
   `MU2EGRID_PRODTOOLS_DIR`; `runjob.sh` extracts it under
   `$_CONDOR_SCRATCH_DIR`). Every later submit — slice, direct, recovery
   — re-hashes the tar and refuses a mismatch. Refused for `mu2epro`:
   production runs a published release only. Show the canonical dev
   smoke: `json2jobdef --json data/g4bl/g4bl.json --desc X --dsconf Y --prod
   --enqueue --slice-size N --prodtools-dir $PWD` run as yourself.

   **Code-tarball builds (`code` vs `simjob_setup`)** — a JSON config
   entry's top-level `simjob_setup` (a `/cvmfs` Musing `setup.sh`) and
   `code` (an absolute path to a `muse tarball` `Code.tar.bz2`) are
   mutually exclusive: `json2jobdef` requires exactly one. `code` must
   point at a tarball containing `Code/setup.sh` — a plain Muse work
   directory has no such file; only `muse tarball` generates one, and
   `json2jobdef`/`jobdef --code` refuse a tarball missing it (or
   unreadable, or not bzip2). The resulting cnf's `jobpars.json` never
   embeds the build: `code_ref` (`sha256`/`size`/`source_path`) is
   recorded instead, and the entry keeps the tarball path (read back via
   `utils.jobdesc.code_of`) so a later slice or recovery can still find
   it and `check_inputs` can re-verify the digest still matches before
   jobs launch. Direct `jobdef` invocation takes the same choice as
   `--setup SCRIPT` / `--code TARBALL` on one mutually-exclusive group.
   Nothing else about the entry changes — grid submission adds the
   `--tar_file_name dropbox://` sidecar automatically from the entry's
   `code` key (see the Production Execution section for the worker
   side). For a local smoke run without touching the grid, `bin/runlocal
   --code <tarball>` unpacks the build once per content into prodtools'
   code cache (`/exp/mu2e/data/users/$USER/prodtools/code/<sha256>`),
   and every job reuses that tree instead of re-extracting it. The MCP
   `push_cnf` tool builds a code-mode campaign for `run_as="self"` only,
   in the tarball's own environment; for mu2epro it refuses an entry
   carrying `code`, so a production code-mode campaign goes through the
   `json2jobdef --prod --enqueue` CLI path, with `code` set in the JSON
   entry (`json2jobdef` has no `--code` flag of its own; it passes the
   entry's value down to `jobdef`).
   **Campaign-wide defaults (`common.json`)** — a campaign directory
   may hold a `common.json` beside its stage configs; `json2jobdef`
   applies it to every entry the listed stage files contribute.
   Document its three keys: `applies_to` (stage filenames it covers —
   a stage whose FCL configures no such service is deliberately left
   out), `dsconf_prefix` (optional filter, so a directory holding two
   campaigns' entries only defaults the matching ones), and
   `fcl_overrides`. Inside `fcl_overrides`, an `#include` list is
   PREPENDED to the entry's own includes and a plain key is applied
   with setdefault — either way an entry that states the value keeps
   it. Note the trap the file itself records: including a FCL that
   does not exist in the Musing aborts every build in `fhicl-get`, and
   an entry-level override cannot suppress an include, so state the
   keys inline until the FCL ships.

   **g4bl entries (`"runner": "g4bl"`)** — g4bl (Geant4 Beamline) is a
   direct-backend entry type independent of the Offline chain: no fcl,
   no Musing, no SAM inputs. Cover the JSON keys: `runner` (must be the
   literal string `"g4bl"`), `g4bl_dir` (local directory holding the
   deck and its support files — copied wholesale into the cnf's
   `work/`; must exist), `main_input` (deck filename relative to
   `g4bl_dir`; must exist inside it), `events_per_job` and `njobs`
   (positive integers), `outloc` (the standard dataset-glob ->
   location map, e.g. `{"nts.*.root": "scratch"}`), and the optional
   `g4bl_params` (dict of g4bl parameter name -> string or number; each
   pair is appended to the g4bl command line as `key=value`, overriding
   the deck's `param -unset` defaults, so e.g. `{"READ_Beam_File": 1}`
   selects a deck mode without editing the `.in`; names must be
   identifiers, values never bool, and `First_Event`, `Num_Events`,
   `histoFile`, `viewer` are the worker's own and are refused).
   `jobquery --recipe` prints them. `desc`, `dsconf`,
   and `owner` are the same top-level keys every entry uses. Forbidden
   alongside `runner: "g4bl"`: `fcl`, `simjob_setup`, `code`,
   `input_data`, `resampler_name`, `pbeam`, `generic_tarball`,
   `input_pattern`, `firstjob`, `inloc` — any of these is a validation
   error, not a silently-ignored key. `json2jobdef` packs a
   self-describing cnf (`work/` + `jobpars.json`) instead of calling
   `mu2ejobdef`; a bare `muse setup ops` env is enough to build one — no
   SimJob Musing needs to be sourced. Canonical invocation:

   The checked-in config is `data/g4bl/g4bl.json` (one `G4blSmoke`
   entry; bump `dsconf` per campaign — a dsconf is used once).

   ```bash
   json2jobdef --json data/g4bl/g4bl.json --desc G4blSmoke --dsconf MCPTest005
   json2jobdef --json data/g4bl/g4bl.json --desc G4blSmoke --dsconf MCPTest005 \
               --prod --enqueue --slice-size 100
   ```

   Output/log names are owner-aware
   (`nts.<owner>.<desc>.<dsconf>.<seq>.root`), where `<owner>` is
   parsed from the cnf tarball name — never a literal `mu2e`. Note that
   grid execution needs the g4bl worker code, which is in prodtools
   `>= v3.3.1` on cvmfs; before that release lands, a self-owned smoke
   can pin the checkout with `--prodtools-dir $PWD` (dev tarball, see
   the `--prodtools-dir` paragraph above).

4. **Random sampling in input data** — the `{"count": N, "random": true}`
   form and its deterministic-seed guarantee. Mention the optional
   `"max_nfiles": M` cap inside the same nested-dict value (positive int;
   non-random branch slices `sorted(files)[:M]`; random branch bounds
   `total_needed`; `njobs` is NOT auto-recomputed), and the optional
   `"offset": K` (non-random only: `sorted(files)[K:K+M]`, so two entries
   read disjoint ranges of one dataset; an offset leaving no file, or
   fewer than M, errors; SAM datasets only, refused with `split_lines`,
   `chunk_lines` and a `dir:` inloc), and the optional `"match": "<glob>"`
   (an fnmatch glob on the file name, applied to the listed files before
   offset, max_nfiles or random, so one step reads one point's files out
   of a shared dataset; a match selecting no file errors, naming the
   glob; SAM datasets only, refused with the same three shapes).
5. **FCL Generation (`jobfcl`, `fcldump`)** — from jobdef tarball, from
   dataset name, from target output filename. Include `--local-jobdef`.
   Cover the generic ({desc}-templated) cnf case: it defers desc and
   sequencer to runtime, so the FCL needs one concrete file. `fcldump
   --dataset <output dataset>` supplies it on its own — it samples one
   file of that dataset (sorted by name, `--index` selects which) and
   prints which file it used; `--target` / `--fname` override the pick,
   and the guidance message still prints when the dataset has no files
   to sample.
6. **Mixing Jobs** — JSON schema with `pileup_datasets` list-of-dict form,
   automatic mixer mapping. Do not use the legacy `*_dataset` / `*_count`
   split form.
7. **Production Execution (`runmu2e`)** — direct-worker-only entry
   point: it refuses to run without `MU2EGRID_JOBDEF`, resolves its job
   index from `$PROCESS` via the ops JSON's `jobs` table, and carries
   that index internally in a synthesized `fname` (sequencer field).
   Cover the dry-run flag. Do not document a `fname=...` invocation —
   the POMS `--jobdesc` mode was removed 2026-08. For a code-mode cnf,
   note that `runmu2e` reads the Offline build from `$INPUT_TAR_DIR_LOCAL`
   (the directory jobsub itself populates from `--tar_file_name` on the
   worker) rather than from a `/cvmfs` Musing path; an unset value there
   on a failed job means `--tar_file_name` never reached the worker, and
   `bin/runjob.sh`'s diagnostic echo block reports it for exactly that
   reason.

   Say that every runner (mu2e and g4bl) ends in the same push tail: the
   SAM-named log is created from `$JSB_TMP/JOBSUB_LOG_FILE`, then the
   SHA256 `mu2egrid manifest` block is printed into the worker log
   (which OfflineOps pushOutput's `writeLog` copies into the SAM log,
   since `writeLog` rebuilds every pushOutput-bound log from that same
   jobsub log and would otherwise discard a plain file append) and also
   appended to the file directly, which is what carries it on the
   `outstage` path (ifdh copy, no pushOutput). Then data is pushed on
   success and the log always. Note that direct-backend art logs before
   prodtools v3.3.2 carry NO manifest (the log was created after the
   manifest step — fixed 2026-09), and that a g4bl SAM log is the full
   worker log, not just g4bl's own output.
8. **Sequential vs. pseudo-random auxiliary input selection** — the
   `tbs.sequential_aux` flag.
9. **FCL overrides** — `fcl_overrides` dict, how template + `--embed`
    works, that base FCL stays unexpanded. Also `stage_norm_bootstrap`
    (bool, resampler entries): sum the pool's `dh.gencount` and event
    totals from SAM and append them as
    `physics.filters.<resampler>.mu2e.products.stageNormMixer.poolGenCount`
    / `.poolEventCount` / `.srOutInstance`, for a pool carrying no
    StageNormalization of its own. Opt-in because a release without
    `stageNormMixer` rejects the keys; refused for a `dir:` inloc entry
    or one resampling more than one dataset. Refused
    for a pool that was itself made by resampling: SAM's `dh.gencount`
    is reset by a resampling stage, so only a pool whose every step up
    to a parentless file is 1:1 carries the origin's generated count.
    That is decided from SAM parentage per file, not asserted by the
    entry. A deeper pool needs the chain composed, which this does not
    do.
10. **Parity Tests** — `test/parity_test.sh` usage.
11. **Additional Tools** — one subsection per script in `bin/` that has
    user-facing CLI: `famtree`,
    `logparser`, `genFilterEff`, `datasetFileList`, `listNewDatasets`,
    `latestDatasets`, `jobquery`,
    `submissions`, `check_inputs`, `copy_to_stash`, `runlocal`, `jobwait`,
    `push_file`.
    Ops scripts
    (`install_prodtools.sh`, `submissions_cron`)
    get a one-line mention. Each subsection: one-line purpose, 1–3 example invocations,
    key flags. Enumerate from the current `bin/` directory — add any new
    script found there, remove any that no longer exist. (`runjob.sh` is
    a worker bootstrap, not user-facing — omit.)

    - `submissions` — name, one-line role ("direct-submission subsystem
      CLI — status/run/pause/resume/cancel/complete/reconcile/resubmit"),
      the verb table
      (`status` is the default/read-only verb; `run` with `--dry-run`/
      `--row`/`--max-attempts`/`--max-queued`; `pause CAMP_ID [--note
      TEXT]`; `resume CAMP_ID`; `cancel CAMP_ID [--note TEXT]
      [--close-rows]` — bare cancel closes the campaign only and its
      already-submitted rows keep being recovered, while `--close-rows`
      additionally moves every open row on the campaign's tarball to
      `exhausted` so the next tick recovers nothing (for a round being
      abandoned after its clusters were removed; works on a `cancelled`
      or `complete` campaign too, closing rows only); `complete CAMP_ID
      [--note TEXT]` — the operator close-out for a draining campaign;
      `set-slice CAMP_ID N` and `set-memory CAMP_ID MEM` — retune a live
      campaign's slice size / memory request for its remaining slices;
      `set-entry CAMP_ID KEY VALUE [--include-open-rows]` — set one of
      inloc/memory/disk/expected_lifetime on a live campaign. Without
      the flag it reaches future slices only; with it, also the
      not-yet-closed rows, which is what makes RECOVERIES use the new
      value; `reconcile ROW_ID [--note TEXT]` — close a ledger row stuck
      in `failed`/`submitting` after the operator has checked jobsub_q
      by hand and confirmed the window is genuinely free, so it stops
      blocking a campaign slice; `resubmit ROW_ID (--indices SPEC |
      --indices-file F | --files F) [--dry-run]` — hand re-fire a named
      set of indices or input files from an existing ledger row as a
      child submission (attempt+1); the entry comes from the row, so
      there is nothing to hand-edit. REFUSES when an unsettled row for
      the same tarball already covers part of the selection, naming the
      blocking row and pointing at `reconcile`; `--files` is only valid
      against a draining (file-keyed) row and `--indices`/
      `--indices-file` only against an index row — using the wrong one
      is refused by name), the global `--db` flag, the read-only guarantees (`status` and
      `run --dry-run` take no lock and submit nothing), and the
      extended exit-2 list for `run`: held,
      exhausted, child-missing, campaign paused (submit failure),
      campaign paused (crash-window overlap), queue-count failure,
      lingering paused campaign (repeats every tick until a human
      resumes or cancels it).
    - `check_inputs` — one-line role ("pre-flight check that a
      campaign's input files are readable before jobs launch: resilient
      pileup present and correctly sized vs SAM, tape inputs staged /
      not NEARLINE"). Cover: it is read-only and exits 2 on any problem
      (never remediates — points at `/prestage` for NEARLINE inputs);
      the `--inloc` flag (default `resilient`); accepts one or more cnf
      tarballs; and that `json2jobdef --enqueue` runs it automatically
      as a gate (a failing entry blocks with no campaign created). Note
      it needs no mu2epro — it is a status check, safe to run as
      yourself.
    - `jobquery` — cover `--codesize` returning `0` unconditionally
      (code ships as a jobsub sidecar, never embedded in the cnf — 0 is
      the honest answer, not a placeholder) and that `--recipe` prints
      `code:` / `code sha256:` lines from the cnf's `code_ref` for a
      code-mode cnf (nothing printed for an ordinary Musing cnf). Do
      NOT document `--extract-code` — it was removed (it extracted any
      tar member ending in `.tar`, which under sidecar delivery is not
      code at all). Cover that the positional argument may also be a
      dataset, a file of one, or a cnf name instead of a local tarball:
      `jobquery --setup nts.mu2e.CosmicSignalOffSpill-LH.MDC2025au_best_v1_1.root`
      answers "which Musing made this dataset" in one command. The cnf
      comes from SAM (the cnf parent of one output file, else a match by
      name, shared with `fcldump` through `jobdef_lookup.cnf_for_dataset`),
      its path goes to stderr so stdout stays the answer, and no token is
      needed. A name with no files in SAM that only a generic cnf matches
      is refused instead of answered.
    - `jobwait` — one-line role ("block until a submitted cluster
      leaves the queue, then record how every job ended"). Cover:
      `--jobdef` and `--cluster` (required; the cluster id ideally
      carries its schedd, `NNNN@jobsub0X.fnal.gov`), `--njobs`
      (default: the cnf's own, required for an open-ended cnf),
      `--first` (cnf index of proc 0, for firstjob windows),
      `--poll-s` (default 300), `--outstage`, and `--json PATH` (the
      same summary shape `runlocal --json` writes, written on failure
      too). Say that it consults NO filesystem — exit codes are the
      record, because the copy runs inside the job — that an empty
      condor history is reported as `unknown` and never inferred
      complete, and that it has no timeout and no acceptance threshold
      by design (wrap it in `timeout`, and read `ok`/`failed` from the
      JSON for a partial-success policy). Note condor history fades in
      ~2 weeks, so the JSON written at drain time is the durable
      record.

    - `runlocal` — mention `--code <tarball>` as an alternative to a cnf
      built from `simjob_setup`: before any job runs it unpacks the build
      once per content into prodtools' code cache
      (`/exp/mu2e/data/users/$USER/prodtools/code/<sha256>`, the same
      cache json2jobdef and the write MCP server use), and every job
      reuses that tree rather than re-extracting it. A later run of the
      same tarball unpacks nothing. `--code-root` is internal (driver to
      job) and not documented.
    - `runlocal` — document how a run is stopped: SIGTERM (`kill
      <pid>`), SIGINT (Ctrl-C) or SIGHUP (the terminal closing) to the
      driver ends every running job's process group the same way as a
      timeout (SIGTERM, then SIGKILL 10 s later) and exits `128+signal`
      (143, 130, 129) WITHOUT writing the `--json` summary, so a missing
      summary means the run was stopped or died. A SIGINT or SIGHUP the
      driver started with ignored (`nohup`) stays ignored.
    - `runlocal` — document `--json PATH` as the machine-readable half of
      the end-of-run summary, for a caller driving `runlocal` from a
      script. Say three things the printed table cannot: it lists each
      output as an ABSOLUTE path (the table prints only a count), it
      names the FAILED indices (the single exit code cannot distinguish
      7-of-8 from 3-of-8, and a caller measuring a rate must divide by
      the jobs that produced output), and it is written whatever the exit
      code. Note the contract on the reader's side — a MISSING file means
      `runlocal` was stopped or died before reporting, never that zero
      jobs ran — and that this `--json` is an OUTPUT path, unlike
      `json2jobdef --json`, which reads a config.
    - `runlocal` — document `--timeout SECONDS`, default 86400 (24h, the
      grid's default lease), `0` to disable. Say that a job over the
      limit has its whole process GROUP signalled (SIGTERM, then SIGKILL
      after 10s) — not just the launcher, because `mu2e` is a grandchild
      and killing only the child orphans it — and that the job is
      reported as `rc=124` with `timed_out: true` in the `--json`
      summary while the rest of the window keeps running. Note that a
      timed-out job's output files are listed but may be partial.
12. **Troubleshooting** — only entries that correspond to real error
    messages produced by current code. Remove stale ones.

    - The duplicate-campaign entry (`active`/`paused` campaign already
      exists for `<tarball>`) must recommend `submissions cancel <ID>`
      ONLY — never "pause then re-enqueue" (pausing does not free the
      tarball; a paused campaign is refused exactly like an active one,
      and even if it weren't, two campaigns feeding the same index space
      is the double-submit bug this guard exists to prevent). It must
      also warn that re-enqueueing the same tarball after `submissions
      cancel <ID>` starts the new campaign's cursor at 0 — it has no
      memory of what the cancelled campaign already fed — so the
      operator should check `submissions status` / the ledger for that
      tarball first, to avoid re-submitting already-covered indices.

    - `submissions resubmit` error catalog: `no ledger row <N> in
      <db>` (bad row id); `refusing — row <N> (state=...) already
      covers part of this selection` (an unsettled row for the same
      tarball overlaps the requested indices/files — point at
      `submissions reconcile <N>` after the operator confirms via
      jobsub_q); `row <N> is a draining (file-keyed) row — use
      --files, not --indices` and the inverse, `row <N> is an index
      row — use --indices, not --files` (selector must match the
      row's kind).

## Tribal knowledge to preserve (non-derivable from code)

Include these verbatim or equivalent — they are NOT derivable from
reading the code:

- `muse setup SimJob` is optional for most tools; only `muse setup ops`
  is required.
- The `etc.mu2e.index.000.NNNNNNN.txt` filename in `fname` encodes the
  job index — the seventh-field `NNNNNNN` (the **sequencer**) is the
  job index, zero-padded to 7 digits. The `000` field is a fixed
  description placeholder, not the index. Since the POMS backend was
  removed (2026-08) `fname` is no longer an operator-set env var: the
  worker synthesizes it from the `$PROCESS`-resolved index, and the
  same sequencer-carries-the-index rule still applies internally.
- `inloc` accepts `disk`, `tape`, `scratch`, `resilient`, `stash`,
  `none`, or `dir:<path>` (locally-mounted FS, e.g. cvmfs). There is no
  `auto`. `resilient` reads via xrootd, `stash` reads via CVMFS, and
  `dir:` forces the `file:` protocol ONLY for a path a worker can
  actually POSIX-read — a `dir:` under `/pnfs` is dCache, never mounted
  on a grid worker, so it streams via xrootd like any other dCache
  location. A `dir:` entry also keys `input_data` by bare file
  basenames rather than SAM dataset names (no SAM lookup happens), and
  a `dir:` resampler therefore computes no `MaxEventsToSkip` — the
  base FCL's or the entry's own value stands. A `dir:` key may instead
  be an absolute path (it must lie under the `dir:` path; rendered per
  protocol like a basename, so under `/pnfs` it streams via xrootd) or
  a URL (passed verbatim); sequencers come from the basename.
- `fcl_embed` (bool, default false): embed the entry's `fcl`, an
  absolute path to a local self-contained file, in place of its
  `#include`. Without it the base FCL is `#include`d (unexpanded) as
  always.
- `events` on an entry whose FCL reads art files (RootInput): the
  per-job `source.maxEvents` (`--events-per-job`). Without it such a job
  gets `source.maxEvents: 2147483647`, appended after the FCL, so a cap
  must go here rather than in the FCL.
- `outloc` values accept `tape`, `disk`, `scratch`, `outstage`. The
  first three are pushOutput actions — each copies the file to its
  dataset path AND declares it to SAM. pushOutput has no
  copy-without-declare mode (`dosam` is set unconditionally), and its
  `scratch` action is a fully declared dataset that merely lives on
  scratch. `outstage` is prodtools' own: the worker copies the file to
  `$MU2EGRID_WFOUTSTAGE/$CLUSTER/$PROCESS` via ifdh and declares
  nothing — for test and study runs whose output should stay out of
  SAM. The log follows the data there (a declared log would name
  undeclared parents). An outstage entry CANNOT be enqueued as a
  campaign: verify_row is fail-closed against SAM, so with nothing
  declared every index reads as missing and each tick would recover the
  whole row forever. Submit it with `json2jobdef --once` (every job in one
  jobsub_submit, a receipt, nothing in SAM), or run it on this node with
  `json2jobdef --once --local` (runlocal started detached, the same
  receipt; `--parallel N` jobs at once, default 4, at most 16);
  `run_status` on the read-only MCP server reports on either.
  `json2jobdef --once --to-tape` (MCP `submit_once(to_tape=true)`) is the
  declared variant: every outloc must be `tape` instead (disk is refused,
  a user token has no `/mu2e/persistent/datasets` scope). After the
  input check the cnf is pushed to SAM, and the worker declares the
  outputs on tape with the cnf as parent and the logs on scratch. Still
  no ledger and no recovery; a cnf name SAM already has is refused, so a
  failed run is rerun under a new desc or dsconf. `--to-tape` requires
  `--once`, excludes `--local` and refuses an entry with `firstjob`
  (run_status reports a --once run from cnf index 0). `run_status` reports such a run's
  outputs at their tape paths and, under `logs`, each job's log, found in
  SAM (pushOutput stamps every log name with its run time).
  `--local --site eaf` (MCP `run_local(site="eaf")`) runs that runlocal
  on the user's Fermilab EAF CPU server instead (8 cores guaranteed,
  64 GiB), started through the hub API with the token in
  `/exp/mu2e/app/users/<you>/.eaf_token` (mode 600, made at
  https://analytics-hub.fnal.gov/hub/token). EAF mounts /exp read-write,
  so the run directory is shared and nothing is copied; it has no grid
  token, so only `inloc` `none` or `dir:/exp/...` is accepted. One EAF
  run at a time; `--parallel` defaults to 8; the server stops itself
  when the run ends; `python -m utils.eaf stop <run>` stops a run.
- `runlocal` runs cnf jobs on the current node, several at a time, and
  pushes NOTHING: no pushOutput, no SAM declare, no manifest. It shares
  the worker's own prep (`runmu2e.process_jobdef`), so a local run
  exercises the same tarball fetch, inloc handling and `--copy-input`
  staging the grid will; only the push tail is absent. Each job runs as
  a child process in its own `job_<index>/` directory — `process_jobdef`
  works in cwd and its copy-input branch runs `mkdir indir; mv *.art
  indir/`, so jobs sharing a directory would move each other's files.
  Its `--first`/`--num` are cnf indices directly (`baseSeed = 1 + index`,
  `firstSubRun = index`); there is no `firstjob` second index space.
  `--indices 0,3,7-9` names those indices one by one instead of a window
  — for rerunning exactly the jobs a grid pass lost, which are rarely
  contiguous. Ranges are inclusive at both ends, and the two forms are
  alternatives: passing `--indices` together with `--first`/`--num` is
  refused rather than silently clipped.
- Random sampling seed is derived from `(owner, desc, dsconf, dataset,
  count, njobs)` — same inputs always produce the same file selection.
- The per-job seed is `baseSeed = 1 + cnf index` (flat — no version, run,
  or dsconf term). To extend a dataset's statistics, reuse the existing
  tarball at fresh indices via a `firstjob` window: a JSON config entry
  with `"firstjob": F, "njobs": M` runs cnf indices `[F, F+M)` (fresh seeds
  `F+1..`, fresh sequencers). Do NOT bump `version`/`run` for a
  same-input expansion — that restarts the cnf index at 0 and duplicates
  physics. Only open-ended cnfs (no `tbs.njobs` cap) can be windowed past
  their original count; closed cnfs are capacity-checked.
- Parity tests validate byte-for-byte equivalence against the Perl
  `mu2ejobdef` reference implementation.
- `genFilterEff` output is Proditions-compatible (`TABLE
  SimEfficiencies2`).
- `famtree` auto-excludes `etc*.txt` files from diagrams.
- Every successful direct-backend submission (`json2jobdef --enqueue`,
  a cron-fed slice, or a `submissions resubmit`) is recorded in the
  submission ledger (default
  `/exp/mu2e/data/users/mu2epro/prodtools/submissions.db`,
  env `MU2E_SUBMISSION_DB`); `submissions run` drain-checks via jobsub_q
  (a cluster missing from the `jobsub_q --user` table counts as drained
  only once `condor_q -name <its schedd>` confirms nothing is left: the
  table silently omits a schedd that did not answer),
  verifies outputs against SAM, and resubmits only missing indices
  (attempt cap, then `exhausted` for a human). Legacy POMS-launched
  entries are never in the ledger — a POMS-launched job (or one
  submitted via the upstream `mu2ejobsub`/`mu2eg4bl` CLIs) simply never
  passed through the direct backend; the POMS backend was removed
  2026-08 (legacy stages recover from the `pre-poms-removal` git tag).
- `direct_input` entries are not index-submittable — they run as
  draining batches (`submissions resubmit ROW_ID --files LIST.txt`). The
  `template` runner mode was deleted with the POMS backend (2026-08, tag
  `pre-poms-removal`). The POMS-era `g4bl` runner was deleted then too,
  but g4bl came back 2026-09 as a first-class direct-backend entry type
  (`"runner": "g4bl"`, section 3) — fully ledger-tracked. The upstream
  `mu2eg4bl` CLI remains only for one-off beamline studies that should
  stay out of SAM and the ledger; HPC submission still goes through the
  upstream `mu2ejobsub`.
- `json2jobdef` writes NO file recording the campaign and has no
  `--jobdefs` flag. Never show one, and never show
  `/exp/mu2e/app/users/mu2epro/production_manager/{poms_map,direct_maps}/`
  — those directories have no consumer. A production campaign is one
  command: `json2jobdef --prod --enqueue [--slice-size N]`.
- `--prod` requires `--enqueue`, and `--enqueue` requires `--prod`: the
  campaign's cnf must be in SAM, because enqueue resolves the tarball
  from there. A bare `--prod` would push the cnf and register nothing.
- The campaign's `origin` column (ledger `campaigns` table) records
  free-text provenance — for a `json2jobdef --enqueue` campaign, the
  config path plus desc/dsconf (`<config>.json#<desc>@<dsconf>`); for a
  `submissions resubmit`, `recovery of row <N>`. Nothing dispatches
  from it; the MCP status tools and `submissions status` just echo it
  back.
- Bulk `json2jobdef --dsconf X --prod --enqueue` (no `--desc`) processes
  every matching entry in one loop, and every refusal inside
  `enqueue_entry` is a `sys.exit`, so a failure partway through leaves
  campaigns registered for the entries before it and nothing for the
  entries after — bulk mode is not resumable as a whole. Re-running the
  identical bulk command then dies immediately on the FIRST entry's
  duplicate-live-campaign guard ("active campaign already exists" —
  this is the double-submit guard working correctly, not ledger
  corruption). Recovery is per-entry: re-run the failed and remaining
  entries individually with `--desc <D> --dsconf <C> --prod --enqueue`.
- `set-entry --include-open-rows` is OFF by default because an UNSET
  `memory` is what earns a recovery the 4000MB floor; cascading a memory
  value forfeits it. An `inloc` fix normally wants the flag ON.
- Optional per-entry resource keys `"memory"` / `"disk"` /
  `"expected_lifetime"` (jobsub-format strings, e.g. `4000MB` / `50GB` /
  `48h`) live in the jobdef JSON config entry — `json2jobdef` copies
  them into the ledger entry verbatim on `--enqueue`. There is no
  operator-facing CLI flag for these; the entry key (set in the JSON
  config, or retuned on a live campaign via `submissions set-memory` /
  `set-entry`) is the only way to set them, and it always wins over the
  `2500MB` / `30GB` / `24h` built-in default. The *effective*
  values are frozen into the ledger row / campaign row snapshot at
  submission time, so a later recovery or cron-fed slice reproduces
  exactly what the jobs originally ran with.
  The memory default sits above mu2egrid's `2000MB` on purpose: Mu2e
  primaries measure just over that line (VmHWM 2266 MB for
  `PiTargetStops`, 2377 MB for the RPC primaries), so entries that named
  no memory key were OOMing. Note the trade: naming the key at all
  forfeits the `4000MB` recovery floor, which applies only when the key
  is absent — so prefer leaving it unset unless the entry genuinely
  needs more than the default.
- Every grid job, on every site, runs `mu2e --no-timing`
  (`jobsub_argv.GRID_MU2E_OPTIONS`); there is no entry key for it. The
  Production configs turn on art's TimeTracker, which keeps a row per
  module per event in a temporary file on the worker's disk, and jobs
  with many events x modules sat for hours at shutdown on it (5M-event
  STM photon line jobs: ~4 h of physics, ~10 h of waiting). Grid logs
  therefore have no per-module timing table; `TimeReport` and
  `MemReport`, which `logparser` reads, are still there. For the table,
  run the job locally: `runlocal` does not add the flag.
- Optional per-entry `"site"` key sends a campaign's jobs to a named
  grid site instead of FermiGrid. The table is `jobdesc.SITES`; today it
  holds `NERSC-Perlmutter-CPU` (Perlmutter through HEPCloud), and
  `fermigrid` names the default. Show a config entry with
  `"site": "NERSC-Perlmutter-CPU"`. For that site the submit command
  gets `--site`, `--OS=EL9` and `usage_model=OFFSITE`, drops
  `--singularity-image`, and defaults to `10GB` disk and a `23h`
  lifetime (the queue limit is under 24 h). It is
  refused for anyone but `mu2epro` (only the Production role matches
  there), for a `code` tarball entry (no RCDS at NERSC) and for
  `runner: g4bl`. A recovery of a site row keeps the site's lifetime
  instead of the 48h floor; the 4000MB memory floor still applies.
  A HEPCloud glidein is five whole nodes, so a handful of recovery jobs
  wastes most of it: send the tail back with
  `submissions set-entry CAMP_ID site fermigrid --include-open-rows`.
  Recipe source: https://mu2ewiki.fnal.gov/wiki/HPC (2025 and 2026
  notes).
  A checkout older than this key accepts the entry, ignores `site` and
  submits to FermiGrid with no warning, so a `site` entry is pushed only
  from a checkout that has `jobdesc.SITES`.
  The table also holds `osg`: FermiGrid AND the Open Science Grid. It
  adds `OFFSITE` to FermiGrid's usage models
  (`usage_model=OPPORTUNISTIC,DEDICATED,OFFSITE`), so a job takes
  whichever slot frees first. Unlike NERSC it keeps the FermiGrid
  container and passes no `--site` or `--OS` (the recipe's
  `keeps_container`). It defaults to `10GB` disk and an `8h` lifetime,
  because few OSG pilots offer 30GB a slot or live 24h. Show moving a
  live campaign there with `submissions set-entry CAMP_ID site osg`.
  Offsite jobs read their input over the WAN from Fermilab dCache, so a
  resampler that reads one input event per draw can wait on I/O there;
  check CPU/wall time of the first offsite jobs per site.
- `inloc` and the resource keys are validated at EVERY door into the
  ledger — `json2jobdef --enqueue` (where a campaign is born) and
  `submissions set-entry` (editing a live campaign) — by one shared
  validator, `jobdesc.validate_entry_value`.
  Document the refusals in the troubleshooting catalog: a misspelled
  `inloc` does NOT fail at runtime, it silently falls through to SAM,
  which is why it is refused at the boundary instead.
- A bulk `json2jobdef --dsconf X --prod --enqueue` that SKIPS any entry
  (invalid value, missing required field) exits 2 and lists what was
  skipped. Entries that already processed are left alone — they are in
  SAM and in the ledger.
- Sliced campaigns: `json2jobdef --enqueue` snapshots the entry into
  the campaigns table and submits nothing; `submissions run`'s top-up
  phase (runs after its recovery pass, inside the same hourly cron tick)
  then feeds whole slices to active campaigns, round-robin oldest-first,
  while total mu2epro idle+running jobs stay under a cap resolved as
  `--max-queued` flag > `MU2E_MAX_QUEUED` env > `5000` built-in
  default. A submit failure during top-up pauses the campaign rather
  than blind-retrying; an operator investigates and issues `submissions
  resume <ID>`. `--enqueue` refuses a second campaign for the same
  tarball while an `active` OR `paused` one exists — a paused campaign
  still owns its index space, so "pause then enqueue" is not a
  workaround (only `submissions cancel <ID>` frees the tarball, and
  re-enqueueing after cancel restarts the cursor at 0 — see the
  troubleshooting entry). Before every slice, top-up also checks the
  ledger for indices already covering the slice's window (any state —
  proves a submission happened even if the campaign row's cursor advance
  was lost to a crash); an overlap pauses the campaign with a
  crash-window note instead of resubmitting.
- Every submission attempt — manual, cron-fed slice, or recovery
  resubmit — appends a block to `submit-YYYYMMDD.log` beside the ledger
  DB (one file per UTC day, plain appends, no rotation).
- Draining campaigns: a JSON config entry with `input_pattern` (a
  5-field dataset pattern, `%` wildcards) and NO `njobs` drains a
  growing dataset 1:1 through a generic cnf, rather than a fixed index
  range; enqueue with the same `json2jobdef --desc D --dsconf C --prod
  --enqueue --slice-size N` path as an indexed campaign —
  `enqueue_entry` detects the draining shape from `input_pattern` and
  registers a file-keyed campaign instead of an index-keyed one.
  Optional entry keys: `exclude_desc` (a list of exact desc matches to
  skip; the one config list that is a value, not an axis to expand),
  `min_age_minutes` (default 60, SAM `create_date` age gate before
  a file is eligible), `prestage` (default false, opt-in tape recall
  for tape-only candidates).
- `submissions resubmit ROW_ID --files LIST.txt` submits one
  direct-input job per filename listed against a draining ROW (pick a
  row id for the campaign's tarball from `submissions status`, e.g. an
  `exhausted` one) — the file is written by the `submissions run` tick
  (parked files) and this is the operator path for re-dispatching them.
  Mutually exclusive with `--indices`/`--indices-file`, and refused
  against an index-keyed row (row kind — index vs draining — is fixed
  by whether the row's entry carries `input_pattern`).
- `submissions complete <id>` is the operator close-out for a draining
  campaign — it never auto-completes, because the input set keeps
  growing until the upstream production finishes, and only the
  operator knows when that point has been reached.
- Draining campaigns track pending work in SAM, not a cursor: pending
  = inputs whose expected outputs (computed per-file from the cnf's
  own `job_outputs` mapping) don't exist yet, minus files already
  in-flight or parked, and minus files of a row whose submit was never
  confirmed (`submitting` or `failed`: a killed tick or a failed
  jobsub_submit can still have made a cluster). Those are held, and the
  tick exits 2, until `submissions reconcile <row>` says the jobs are
  absent. Nothing counts as done until its output exists.
- A draining entry's `outputs[].dataset` globs must be tier-specific
  (`mcs.*.art`, never `*.art`): a glob that matches the input pattern
  is refused at enqueue, because the worker's push manifest would
  otherwise have declared the fetched input copy as an output —
  pushOutput then tries to delete the production input at its own
  dataset path (2026-08-02 smoke incident; the worker also excludes
  its inputs as the authoritative defense).
- RCDS publication of a `--tar_file_name` sidecar is not instant —
  jobsub_submit's own `--skip-check rcds` flag must NOT be used with a
  code tarball. It exists to let a submission through before the RCDS
  check would otherwise block it, and using it here is exactly how jobs
  land on a worker before their code has actually propagated: the job
  starts, finds no build, and fails in a way that looks unrelated to
  code delivery.
- A code tarball is not in SAM — sidecar delivery means the bytes never
  pass through `pushOutput`/SAM at all. Delete the tarball a `--prod`
  campaign's `code` entry key points at and the campaign becomes
  unreproducible even though its cnf (and the cnf's `code_ref` digest)
  survives in SAM forever: the digest proves what the build WAS, it
  cannot regenerate it. A `--prod` code tarball must therefore live on
  a durable, mu2epro-readable path for the campaign's lifetime — not a
  personal scratch area that can be cleaned up, and not `/tmp`.
- A plain Muse work directory has no `setup.sh` — only `muse tarball`
  packages one (`Code/setup.sh`). Pointing `code`/`--code` at a Muse
  work directory tarred up by hand fails `validate_code_tarball`'s
  `Code/setup.sh` check; the fix is to run `muse tarball`, not to
  reshape the archive by hand.
- Workers stream inputs via xroot by default (POMS-era parity). A JSON
  config entry sets `"copy_input": true` to stage inputs locally via mdh
  instead — worth it only for descs with fat runtime tails, where a
  mid-job xroot drop wastes the most CPU. The entry key wins over the
  worker's `--copy-input` CLI flag; `stash`/`resilient`/`dir:` inlocs
  always stream regardless.

If any of the above stops being true, update this list — do not leave a
stale caveat in the regenerated doc.

## Rules for examples

- Every JSON config snippet must round-trip through the current
  `json2jobdef` loader without error. If unsure, shell out and verify.
- Every CLI flag shown must appear in the current `argparse` for that
  tool. When in doubt, read the source — do not guess.
- Prefer campaign names that appear in current files under `data/` (as
  of the regen). Do not use a campaign name if no JSON under `data/`
  references it.
- File paths in examples must follow the current Mu2e naming convention:
  `tier.owner.description.dsconf.sequencer.extension`.
- Keep one canonical example per feature. Do not show five variants of
  the same invocation.

## Anti-patterns (do not include)

- Speculative future features ("coming soon", "planned").
- Commands that were true for a past release but not the current code.
- Internal implementation details unless they affect the user (e.g.,
  "uses ThreadPoolExecutor" — only mention if the user sees the effect).
- Benchmarks or performance numbers (these rot fastest).
- References to `mu2e_poms_util` (old package name). The current package
  is `utils/` under `prodtools/`.

## Output constraints

- File goes to `EXAMPLES.md` at repo root. Overwrite entirely.
- Use GitHub-flavored markdown. Code blocks must carry a language tag
  (`bash`, `json`, `python`, `fcl`).
- Section numbering must be contiguous — no gaps (the current
  `EXAMPLES.md` jumps from 5 to 7; the regen must fix this).
- No footer claiming what commit produced this file — git already tracks
  that.

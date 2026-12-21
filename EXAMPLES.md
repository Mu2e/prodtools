# Mu2e Production Tools — Usage Examples

Python-based tools for building, submitting, and running Mu2e production
jobs. Every command below is a real invocation you can paste into a shell
with an active Mu2e environment.

## Quick Navigation

- [1. Environment Setup](#1-environment-setup)
- [2. Overview](#2-overview)
- [3. Creating Job Definitions](#3-creating-job-definitions-json2jobdef-jobdef)
- [4. Random Sampling in Input Data](#4-random-sampling-in-input-data)
- [5. FCL Generation](#5-fcl-generation-jobfcl-fcldump)
- [6. Mixing Jobs](#6-mixing-jobs)
- [7. Production Execution](#7-production-execution-runmu2e)
- [8. Sequential vs. Pseudo-Random Auxiliary Input Selection](#8-sequential-vs-pseudo-random-auxiliary-input-selection)
- [9. FCL Overrides](#9-fcl-overrides)
- [10. Parity Tests](#10-parity-tests)
- [11. Additional Tools](#11-additional-tools)
- [12. Troubleshooting](#12-troubleshooting)

## 1. Environment Setup

```bash
source /cvmfs/mu2e.opensciencegrid.org/setupmu2e-art.sh
muse setup ops
```

Optional helper:

```bash
source bin/setup.sh   # adds prodtools bin/ to PATH, repo root to PYTHONPATH
```

`muse setup ops` provides Python 3, `samweb`, `mdh`, and `fhicl-get`.
`muse setup SimJob <tag>` is optional for most tools; only `muse setup
ops` is required. Building job definitions (`json2jobdef`, `jobdef`)
needs an Offline environment for `fhicl-get`, so source the SimJob
Musing that the entry's `simjob_setup` names — or, for a cnf built
against a `muse tarball` instead of a Musing (section 3), no `muse
setup SimJob` is needed at all; the build travels with the cnf. A g4bl
entry (section 3) needs no Musing either — a bare `muse setup ops`
environment builds its cnf.

No tool in this repo needs SQLAlchemy or a `pyenv ana` shell — the
submission ledger and the completeness check read plain sqlite3 from the
standard library.

## 2. Overview

Core production tools:

- `json2jobdef` — build cnf jobdef tarballs from JSON configs (recommended path); `--prod --enqueue` also registers a production campaign
- `jobdef` — build a single jobdef directly from CLI flags
- `jobfcl` — generate the per-index FCL from a jobdef tarball
- `fcldump` — resolve a dataset/target to its producing cnf and dump the FCL
- `runmu2e` — worker entry point: FCL generation, `mu2e` execution, pushOutput
- `runlocal` — run cnf jobs on this node, several at a time; nothing is pushed or declared
- `jobwait` — block until a submitted cluster drains, then record how every job ended
- `submissions` — status/run/pause/resume/cancel/complete/reconcile/resubmit
  CLI for the submission ledger (verify-and-resubmit recovery +
  sliced-campaign top-up + hand re-firing)
- `check_inputs` — pre-flight readability check on a campaign's inputs
- `push_file` — publish one already-built file to SAM with its parents, through the same `pushOutput` call a grid job makes

Analysis / diagnostic tools:

- `jobquery` — inspect a cnf tarball (njobs, inputs, outputs, setup, recipe)
- `famtree` — dataset ancestry as a Mermaid diagram
- `logparser` — aggregate metrics from production log files
- `genFilterEff` — filter efficiencies in Proditions table format
- `datasetFileList` — physical file paths for a dataset or SAM definition
- `listNewDatasets` — recently produced datasets, with completeness
- `latestDatasets` — latest dsconf per description; chain-emit configs
- `copy_to_stash` — copy a dataset into stash (CVMFS) or resilient dCache

## 3. Creating Job Definitions (`json2jobdef`, `jobdef`)

### JSON-based (recommended)

```bash
# One entry, selected by desc + dsconf
json2jobdef --json data/Run1B/stage1.json --desc POT_Run1_a --dsconf MDC2025ac

# Bulk: every entry at a dsconf
json2jobdef --json data/Run1B/mix.json --dsconf Run1Ban_best_v1_5-000

# By index into the flattened entry expansion
json2jobdef --json data/Run1B/primary_muon.json --index 0

# Production push + campaign registration -- the whole flow, one command
json2jobdef --json data/mdc2025/evntuple.json --desc evnt \
    --dsconf MDC2025au_best_v1_5 --prod --enqueue --slice-size 1000
```

Flags: `--json` (required), `--desc`, `--dsconf`, `--index`, `--pushout`,
`--prod`, `--enqueue`, `--slice-size N` (default 1000), `--prodtools-dir
DIR`, `--extend`, `--ignore-empty`, `--event-count-positive`,
`--no-cleanup`, `--verbose`.

Notes:

- `--index N` indexes the *flattened* (entry × list-field) expansion, not
  the JSON array position. Prefer `--dsconf` (bulk) or `--desc --dsconf`.
- `--prod` implies `--pushout`. Re-running `--prod` is idempotent — use
  it to finish a partially-failed push.
- **`json2jobdef` writes no file recording the campaign.** There is no
  `--jobdefs` flag: a production campaign lives only in the submission
  ledger, created directly by `--enqueue`. There is no map file anywhere
  in this codebase.
- `--prod` requires `--enqueue` — a bare `--prod` is refused, since
  otherwise the cnf would push to SAM and register no campaign, a silent
  no-op. `--enqueue` requires `--prod` in turn, because enqueue resolves
  the tarball from SAM.
- `inloc` and any `memory`/`disk`/`expected_lifetime`/`code`/`site` in
  the config are validated before anything is built, by the same validator
  (`jobdesc.validate_entry_value`) that guards `submissions set-entry`.
  A misspelled `inloc` does not fail at runtime — `file_resolver`
  probes the declared area, then `disk`, `resilient`, `tape`, `stash`,
  `scratch` in that order, and reads from the first that holds the
  dataset (announcing the substitution on the worker's stderr), so the
  jobs run to completion reading from a place nobody chose. That is why
  it is refused at the boundary.
- `--enqueue` records the **prodtools release the campaign's jobs run**:
  `/cvmfs/mu2e.opensciencegrid.org/bin/prodtools/current` resolved to its
  concrete version dir (e.g. `.../v3.3.0`), stored on the entry as
  `prodtools_dir`, printed as `Campaign will run prodtools from ...`.
  `--prodtools-dir DIR` pins a different release (a pre-release
  installed with `install_prodtools.sh --no-current`, section 11).
  Every slice and every recovery of the campaign runs that one release;
  nothing from the submitting checkout reaches a worker (section 7). The
  value must be a release tree whose `bin/runjob.sh` reads
  `MU2EGRID_PRODTOOLS_DIR` — older releases (v3.2.0 and before) are
  refused at enqueue, since their `runjob.sh` untars a tarball no
  submission ships any more.
- **`--prodtools-dir` with a path OUTSIDE
  `/cvmfs/mu2e.opensciencegrid.org/bin/prodtools/` is a dev checkout** —
  an explicit opt-in, never a fallback. Its `bin/` + `utils/` are tarred
  once, at enqueue, into
  `/exp/mu2e/data/users/$USER/prodtools/prodtools-tarballs/prodtools-<sha12>.tar`
  (content-addressed, `__pycache__` excluded); the entry records
  `prodtools_tar` and `prodtools_ref = {sha256, size, source_path}`, and
  the tar ships to every job via `-f dropbox://` with
  `MU2EGRID_PRODTOOLS_TAR` replacing `MU2EGRID_PRODTOOLS_DIR`
  (`runjob.sh` extracts it under `$_CONDOR_SCRATCH_DIR`, section 7).
  Every later submit — slice, direct, recovery — re-hashes the tar and
  refuses a mismatch, the same gate `code_ref` applies to an Offline
  build. Refused for `mu2epro`: production runs a published release
  only. The canonical use is a self-owned grid smoke of unreleased
  worker code, run from the checkout as yourself:

  ```bash
  json2jobdef --json data/g4bl/g4bl.json --desc G4blSmoke --dsconf MCPTest006 \
      --prod --enqueue --slice-size 100 --prodtools-dir $PWD
  ```
- A bulk `--dsconf X --prod --enqueue` that skips any entry exits **2**
  and lists what it skipped. Entries that already processed are left
  alone — they are in SAM and in the ledger.
- `--enqueue` pushes the cnf to SAM, verifies its inputs are readable
  (`check_inputs`) and — for a code-mode entry — that the code tarball
  still matches the cnf's `code_ref`, then registers the entry directly
  as a sliced-submission campaign in the ledger — no file is written or
  needed. The campaign's `origin` column records provenance as `<json
  path>#<desc>@<dsconf>` — that column is never dispatched from, only
  echoed back by status tooling. `--slice-size` (default 1000, only
  meaningful with `--enqueue`) is frozen into the campaign row.
- Bulk `--dsconf X --prod --enqueue` (no `--desc`) loops over every
  matching entry, pushing and enqueueing each one in turn. A failure
  partway through (e.g. entry 7 of 22) leaves campaigns registered for
  the entries before it and nothing for the rest — the bulk run as a
  whole is **not resumable**. Re-running the identical command then
  dies immediately on the first entry's `active campaign N already
  exists for <tarball>` refusal (section 12) — that message is the
  double-submit guard working correctly, not ledger damage. Recover
  per-entry: re-run just the failed and remaining entries with
  `--desc <D> --dsconf <C> --prod --enqueue`.
- `--extend` excludes input files already consumed by the previous version
  of the same jobdef and auto-increments the tarball version.
- List-valued fields expand combinatorially: an entry with two `dsconf`
  values and three `desc` values yields six jobs.

Required JSON fields per entry: exactly one of `simjob_setup` or `code`,
plus `fcl`, `dsconf`, `outloc`. `desc` is derived from `input_data` when
omitted; `owner` defaults to the current user (mapped to `mu2e` for
mu2epro); `inloc` defaults to `none`; `njobs: -1` means "derive from the
input file list". (`"runner": "g4bl"` entries have a different required
set — see the g4bl subsection below.)

Stage-1 (generator) entry:

```json
{
  "desc": "POT_Run1_a",
  "dsconf": "MDC2025ac",
  "fcl": "Production/JobConfig/beam/POT.fcl",
  "fcl_overrides": {
    "services.GeometryService.inputFile": "Offline/Mu2eG4/geom/geom_run1_a.txt"
  },
  "njobs": 20000,
  "events": 5000,
  "run": 1430,
  "outloc": { "*.art": "disk" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/MDC2025ac/setup.sh",
  "owner": "mu2e"
}
```

Resampler entry (`resampler_name` + `input_data`; `MaxEventsToSkip` is
computed automatically from the dataset's event count):

```json
{
  "desc": "STMBeamToVDEle",
  "dsconf": "Run1Ban-001",
  "fcl": "Production/JobConfig/pileup/STM/BeamTo2VD.fcl",
  "resampler_name": "beamResampler",
  "input_data": { "sim.mu2e.EleBeamCat.Run1Bai.art": 1 },
  "njobs": 5000,
  "events": 200000,
  "run": 1470,
  "inloc": "tape",
  "outloc": { "*.art": "disk" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/Run1Ban/setup.sh",
  "owner": "mu2e",
  "sequential_aux": true
}
```

Merge entry: `input_data` maps a dataset to its merge factor
(`{"dts.mu2e.NoPrimary.Run1Ban-001.art": 10}` = 10 input files per job).
The dict value form accepts `count`/`merge_factor`, plus `random`,
`max_nfiles` and `offset` (section 4); `split_lines` splits a local text file into
per-job chunks, and `chunk_lines` hands each job one N-line slice of a
single local file (no `inputs.txt` — the per-job slice is materialized
on the grid worker at runtime).

`inloc` accepts `disk`, `tape`, `scratch`, `resilient`, `stash`, `none`,
or `dir:<path>` (locally-mounted FS, e.g. cvmfs). There is no `auto`.
`resilient` reads via xrootd and `stash` reads via CVMFS. `dir:` forces
the `file` protocol only for a path a worker can really POSIX-read: a
`dir:` under `/pnfs` is dCache, never mounted on a grid worker, so it
streams via xrootd like any other dCache location. A `dir:` entry also
keys `input_data` by bare file basenames instead of SAM dataset names —
no SAM lookup happens at all — so a `dir:` resampler computes no
`MaxEventsToSkip` and whatever the base FCL (or the entry's own
`fcl_overrides`) says stands.

A `dir:` key may also name its file explicitly: an absolute path under
the `dir:` path, or a URL (read as given). This gives an explicit file
list that spans a dataset's hashed subdirectories, still without SAM;
the sequencer comes from the basename:

```json
{
  "inloc": "dir:/pnfs/",
  "input_data": {
    "/pnfs/mu2e/tape/phy-sim/dig/mu2e/<desc>/<dsconf>/art/3f/a1/dig.mu2e.<desc>.<dsconf>.001430_00000012.art": 1,
    "/pnfs/mu2e/tape/phy-sim/dig/mu2e/<desc>/<dsconf>/art/0c/77/dig.mu2e.<desc>.<dsconf>.001430_00000013.art": 1
  }
}
```

A per-study FCL that no Musing or code tarball carries is embedded with
`"fcl_embed": true`: `fcl` must then be an absolute path to a local,
self-contained file (e.g. `fhicl-dump` output), whose content replaces
the `#include` of the base. `fcl_overrides` still follow it.

An entry that reads art files (RootInput) may cap each job with
`"events": N` (`--events-per-job`), which sets `source.maxEvents`, e.g.
to run over part of a file. A cap written in the FCL does not work:
without `events` the job gets `source.maxEvents: 2147483647` appended
after the FCL.

A local text file chunked per job, with globally unique event numbers
across the chunks (`chunk_lines` + `event_id_per_index`, evaluated as
`offset + index * step` for any integer-valued FCL key):

```json
{
  "desc": "PBINormal_33344",
  "dsconf": "MDC2025aj",
  "fcl": "Production/JobConfig/primary/NoPrimaryPBISequence.fcl",
  "input_data": {
    "/cvmfs/mu2e.opensciencegrid.org/DataFiles/PBI/PBI_Normal_33344.txt": {
      "chunk_lines": 1000
    }
  },
  "run": 1430,
  "owner": "mu2e",
  "inloc": "none",
  "outloc": { "*.art": "tape" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/MDC2025aj/setup.sh",
  "event_id_per_index": {
    "source.firstSubRunNumber": { "offset": 0, "step": 1 },
    "source.firstEventNumber": { "offset": 0, "step": 1000 }
  },
  "fcl_overrides": {
    "outputs.PrimaryOutput.fileName": "dts.owner.PBINormal_33344.version.sequencer.art"
  }
}
```

`event_id_per_index` entries are applied last, so they override a fixed
`event_id` value on the same key.

`outloc` values accept `tape`, `disk`, `scratch`, `outstage`, and are
validated when the config is read. The first three are pushOutput
actions: each copies the file to its dataset path **and** declares it to
SAM. pushOutput has no copy-without-declare mode (`dosam` is set
unconditionally), and its `scratch` action is a fully declared dataset
that merely lives on scratch.

`outstage` is this repo's own, for test and study runs whose output
should stay out of SAM. The worker copies matching files to
`$MU2EGRID_WFOUTSTAGE/$CLUSTER/$PROCESS` with `ifdh` and declares
nothing; the log follows the data there, because a declared log would
otherwise name parents SAM has never heard of.

```json
{
  "desc": "STMBeamToVDEle",
  "dsconf": "Run1Ban-001",
  "fcl": "Production/JobConfig/pileup/STM/BeamTo2VD.fcl",
  "resampler_name": "beamResampler",
  "input_data": { "sim.mu2e.EleBeamCat.Run1Bai.art": 1 },
  "njobs": 20,
  "events": 200000,
  "run": 1470,
  "inloc": "tape",
  "outloc": { "*.art": "outstage" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/Run1Ban/setup.sh"
}
```

An outstage entry **cannot be enqueued as a campaign**: campaign
verification is fail-closed against SAM, so with nothing declared every
index reads as missing and each tick would recover the whole row,
forever. Submit it with `json2jobdef --once` (every job in one
jobsub_submit, a receipt, nothing in SAM), or run it on this node with
`json2jobdef --once --local`, which starts `runlocal` (section 11)
detached under the same receipt (`--parallel N` jobs at once, default 4,
at most 16). Neither pushes anything to SAM.

`--once --to-tape` is the declared variant, for a personal run whose
outputs should live on tape: every `outloc` value must be `"tape"`
instead of `"outstage"` (disk is refused: a user token cannot write
`/mu2e/persistent/datasets`). After the build and the input check, the
cnf is pushed to SAM; the worker then declares each output on tape with
the cnf as its parent, and each log on scratch. There is still no ledger
and no recovery. A cnf name SAM already has is refused, so a failed run
is rerun under a new `desc` or `dsconf`. `--to-tape` requires `--once`,
excludes `--local` and refuses an entry with `firstjob` (`run_status`
reports a `--once` run from cnf index 0); the write MCP tool takes it as
`submit_once(..., to_tape=true)`.

```bash
# my_tape.json: an entry with "outloc": {"*.art": "tape"}
json2jobdef --json my_tape.json --desc MyStudy --dsconf v1 --once --to-tape
```

`run_status` reports such a run's outputs at their tape paths and, under
`logs`, each job's log on scratch. Log names are found in SAM, not
computed: pushOutput appends the run time to every log's sequencer.

`--local --site eaf` runs that `runlocal` on your Fermilab EAF CPU
server instead of this node (8 cores guaranteed, 64 GiB; `--parallel`
defaults to 8). It starts the server through the hub API with your
token, which you make once at https://analytics-hub.fnal.gov/hub/token
and save with mode 600 to `/exp/mu2e/app/users/$USER/.eaf_token` (or
`$PRODTOOLS_EAF_TOKEN_FILE`). EAF mounts `/exp` read-write, so the run
directory is the same one a gpvm run uses and `run_status` reads it
from any gpvm; EAF has no grid token, so the entry's `inloc` must be
`none` or `dir:/exp/...`. One EAF run goes at a time, and the server
stops itself when the run ends:

```bash
# my_outstage.json: an entry like the one above, with "inloc": "none"
json2jobdef --json my_outstage.json --desc POT_Run1_a \
            --dsconf MDC2025bb --once --local --site eaf
python -m utils.eaf status                                  # the server, as the hub sees it
python -m utils.eaf stop cnf.$USER.POT_Run1_a.MDC2025bb.0   # SIGTERM to that run's runlocal
```

The write MCP server's `run_local(..., site="eaf")` does the same.

Other consumed keys: `sequencer_from_index` (default true: output
sequencer = run + job index; set `false` to inherit the input file's
sequencer), `sequencer_suffix` (a label, `[A-Za-z0-9_-]+`, appended to
every output sequencer: outputs keep the sequencer's first two `_`
fields, run and subrun, and end `_<label>`, so `001430_00000003` becomes
`001430_00000003_R85` and an inherited label is replaced, never doubled;
refused with `runner: g4bl`; a grid submit (`--once`, `--enqueue`) is
refused when the worker prodtools release has no suffix rule, because an
older prodtools ignores the key silently) and `generic_tarball` (build a
reusable direct-input cnf with `{desc}` deferred to runtime):

```json
{
  "dsconf": "MDC2025af_best_v1_3",
  "desc": "OnSpillTriggeredReco",
  "generic_tarball": true,
  "fcl": "Production/JobConfig/recoMC/OnSpill.fcl",
  "fcl_overrides": {
    "outputs.LoopHelixOutput.fileName": "mcs.owner.{desc}.version.sequencer.art",
    "services.DbService.purpose": "Sim_best",
    "services.DbService.version": "v1_3"
  },
  "inloc": "tape",
  "outloc": { "*.art": "disk" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/MDC2025af/setup.sh"
}
```

Optional per-entry resource requests — `"memory"`, `"disk"`,
`"expected_lifetime"` (jobsub-format strings, e.g. `"4000MB"`,
`"50GB"`, `"48h"`):

```json
{
  "desc": "MuStopPileup",
  "dsconf": "Run1Ban-001",
  "fcl": "Production/JobConfig/pileup/MuStopPileup.fcl",
  "njobs": 5000,
  "memory": "4000MB",
  "outloc": { "*.art": "tape" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/Run1Ban/setup.sh",
  "owner": "mu2e"
}
```

`json2jobdef` copies any of the three keys present in the config into
the ledger entry verbatim on `--enqueue`. There is no operator-facing
CLI flag for these — the entry key (set here, or retuned on a live
campaign with `submissions set-memory`/`set-entry`, section 11) is the
only way to set them, and it always wins over the built-in default
(`2500MB` / `30GB` / `24h`). The *effective* values are frozen into the
ledger row and campaign snapshot at submission time, so a later recovery
or cron-fed slice reproduces exactly what the jobs originally ran with.

Optional per-entry `"site"` key sends a campaign's jobs to a named grid
site instead of FermiGrid. The table is `jobdesc.SITES`; today it holds
`NERSC-Perlmutter-CPU` (Perlmutter through HEPCloud), and `fermigrid`
names the default:

```json
{
  "desc": "STMNeutralsToVD",
  "dsconf": "MDC2025av",
  "fcl": "Production/JobConfig/pileup/STM/NeutralsTo2VD.fcl",
  "njobs": 20000,
  "site": "NERSC-Perlmutter-CPU",
  "inloc": "tape",
  "outloc": { "*.art": "disk" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/MDC2025av/setup.sh",
  "owner": "mu2e"
}
```

For that site the submit command gets `--site NERSC-Perlmutter-CPU`,
`--OS EL9` and `usage_model=OFFSITE`, drops `--singularity-image`, and
defaults to `10GB` disk and a `23h` lifetime (the queue limit is under
24 h). An entry's own `disk` or `expected_lifetime` still wins. Recipe
source: https://mu2ewiki.fnal.gov/wiki/HPC (2025 and 2026 notes).

- Refused for anyone but `mu2epro`: only the Production role matches
  there, so a `site` campaign cannot be tested under your own account.
- Refused for a `code` tarball entry (no RCDS at NERSC) and for
  `runner: g4bl`.
- A recovery of a site row keeps the site's lifetime instead of the 48h
  floor; the 4000MB memory floor still applies.
- A HEPCloud glidein is five whole nodes, so a handful of recovery jobs
  wastes most of it. Send the tail back with
  `submissions set-entry CAMP_ID site fermigrid --include-open-rows`.
- A prodtools checkout older than this key accepts the entry, ignores
  `site` and submits to FermiGrid. Push a `site` entry only from a
  checkout that has `jobdesc.SITES`.

Every grid job, on every site, runs `mu2e --no-timing`; there is no
entry key for it. The Production configs turn on art's TimeTracker,
which keeps a row per module per event in a temporary file on the
worker's disk, and jobs with many events x modules sat for hours at
shutdown on it (5M-event STM photon line jobs: ~4 h of physics, ~10 h of
waiting). Grid logs therefore have no per-module timing table;
`TimeReport` and `MemReport`, which `logparser` reads, are still there.
For the table, run the job locally: `runlocal` does not add the flag.

The memory default sits above mu2egrid's `2000MB` deliberately: Mu2e
primaries measure just over that line (VmHWM 2266 MB for
`PiTargetStops`, 2377 MB for the RPC primaries), so entries naming no
memory key were being OOM-held. Prefer leaving the key unset — naming it
forfeits the `4000MB` recovery floor, which applies only when the key is
absent.

The draining keys `input_pattern`, `prestage`, `exclude_desc` and
`min_age_minutes` also pass straight through to the submission entry,
so a draining campaign is enqueued directly from its config — same
`--enqueue` path as an indexed campaign, no hand-edit:

```json
{
  "dsconf": "MDC2025au_best_v1_5",
  "desc": "evnt",
  "generic_tarball": true,
  "input_pattern": "mcs.mu2e.%OnSpill.MDC2025au_best_v1_5.art",
  "prestage": true,
  "fcl": "EventNtuple/fcl/from_mcs-mockdata.fcl",
  "fcl_overrides": {
    "services.TFileService.fileName": "nts.owner.{desc}.version.sequencer.root"
  },
  "inloc": "tape",
  "outloc": { "nts.*.root": "tape" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/AnalysisMDC2025/v02_00_00/setup.sh"
}
```

```bash
json2jobdef --json data/mdc2025/evntuple.json --desc evnt \
    --dsconf MDC2025au_best_v1_5 --prod --enqueue --slice-size 500
```

A draining entry names a 5-field dataset pattern (`%` wildcards) and NO
`njobs`: it drains a growing dataset 1:1 through a generic cnf instead
of a fixed index range. `input_pattern` requires `generic_tarball: true`
— an entry cannot claim both an input pattern and a fixed index window.
`enqueue_entry` (the code behind `--enqueue`) detects the draining shape
from `input_pattern` and registers a file-keyed campaign instead of an
index-keyed one. Optional draining keys: `exclude_desc` (a list of exact
desc matches to skip, e.g. `["NoPrimaryMix1BB-KL"]`; unlike every other
list in a config it is one value, not an axis to expand),
`min_age_minutes` (default 60 — a SAM `create_date` age gate before a
file is eligible), `prestage` (default false, opt-in tape recall for
tape-only candidates).

A draining entry's `outloc` globs must be tier-specific (`nts.*.root`,
`mcs.*.art` — never `*.art`): a glob that also matches the input pattern
is refused at enqueue, because the worker's push manifest would
otherwise declare the fetched input copy as an output, and pushOutput
would then try to delete the production input at its own dataset path.

### Campaign-wide defaults (`common.json`)

A campaign directory may hold a `common.json` beside its stage configs.
`json2jobdef` applies it to every entry contributed by the stage files
it lists:

```json
{
  "applies_to": [
    "digi.json", "mix.json", "primary_muon.json", "reco.json",
    "resampler_beam.json", "resampler_stm.json", "stage1.json"
  ],
  "dsconf_prefix": "Run1B",
  "fcl_overrides": {
    "services.GeometryService.inputFile": "Offline/Mu2eG4/geom/geom_run1_b_v40.txt",
    "services.GeometryService.bFieldFile": "Offline/Mu2eG4/geom/bfgeom_DSOff.txt"
  }
}
```

- `applies_to` is the stage-file whitelist. Leave out stages whose FCL
  configures no such service — a geometry default on `artcat.fcl` or an
  ntuple stage would construct a `GeometryService` the job never uses.
- `dsconf_prefix` filters by dsconf, for a directory holding more than
  one campaign's entries: `data/Run1B` also carries `MDC2025*` entries,
  which must not take a Run1B detector configuration. An entry whose
  dsconf does not start with the prefix is skipped entirely. That makes
  the dsconf name load-bearing — a sample built on an `MDC2025av`
  Musing but named `Run1Bav_best_v1_5` takes the Run1B defaults, and
  the same sample named `MDC2025av_best_v1_5` does not.
- Inside `fcl_overrides`, an `#include` list is **prepended** to the
  entry's own includes, and a plain key is applied with `setdefault`.
  Either way an entry that states the value keeps its own — the default
  is only ever a fallback.
- Watch the include trap the Run1B file records: including a FCL that
  is not in the Musing aborts every build in `fhicl-get` with a
  search_path error, and an entry-level override cannot suppress an
  include. State the keys inline until the FCL actually ships.

### g4bl entries (`"runner": "g4bl"`)

g4bl (Geant4 Beamline) is a direct-backend entry type independent of
the Offline chain: no fcl, no Musing, no SAM inputs. The worker runs
the spack `g4beamline` on a native AL9 environment and pushes the
histogram file and log through the same pushOutput path as any other
entry.

```json
{
  "runner": "g4bl",
  "desc": "G4blSmoke",
  "dsconf": "MCPTest005",
  "owner": "oksuzian",
  "g4bl_dir": "/exp/mu2e/app/users/oksuzian/G4BeamlineScripts",
  "main_input": "Mu2E.in",
  "events_per_job": 10,
  "njobs": 1,
  "outloc": { "nts.*.root": "scratch" }
}
```

The checked-in config is `data/g4bl/g4bl.json` (one `G4blSmoke` entry;
bump `dsconf` per campaign — a dsconf is used once).

```bash
json2jobdef --json data/g4bl/g4bl.json --desc G4blSmoke --dsconf MCPTest005
json2jobdef --json data/g4bl/g4bl.json --desc G4blSmoke --dsconf MCPTest005 \
            --prod --enqueue --slice-size 100
```

- `runner` must be the literal string `"g4bl"`.
- `g4bl_dir` is a local directory holding the deck and its support
  files; it is copied wholesale into the cnf as `work/` and must exist.
  `main_input` is the deck filename relative to `g4bl_dir` and must
  exist inside it. `events_per_job` and `njobs` are positive integers.
  `outloc` is the standard dataset-glob → location map. `desc`,
  `dsconf`, and `owner` are the same top-level keys every entry uses.
- `g4bl_params` (optional) is a dict of g4bl parameter name → string or
  number. Each pair is appended to the g4bl command line as `key=value`,
  after the worker's own `First_Event`/`Num_Events`/`histoFile`, and
  overrides the deck's `param -unset` default of that name — so
  `{"READ_Beam_File": 1}` selects a deck mode from the JSON instead of an
  edited `.in`. Names must be identifiers, values are never booleans
  (g4bl reads 0/1), and `First_Event`, `Num_Events`, `histoFile`,
  `viewer` are refused because the worker sets them. They ride in
  `jobpars.json` verbatim and `jobquery --recipe` prints them.
- Forbidden alongside `runner: "g4bl"`: `fcl`, `simjob_setup`, `code`,
  `input_data`, `resampler_name`, `pbeam`, `generic_tarball`,
  `input_pattern`, `firstjob`, `inloc` — any of these is a validation
  error, not a silently-ignored key.
- `json2jobdef` packs a self-describing cnf (`work/` + `jobpars.json`)
  instead of calling `mu2ejobdef`; a bare `muse setup ops` environment
  is enough to build one — no SimJob Musing needs to be sourced.
- Output and log names are owner-aware
  (`nts.<owner>.<desc>.<dsconf>.<seq>.root`), with `<owner>` parsed
  from the cnf tarball name — never a literal `mu2e`.
- Grid execution needs the g4bl worker code, which is in prodtools
  `>= v3.3.1` on cvmfs (workers run their ledger entry's pinned
  `prodtools_dir`, section 7). Before that release lands, a self-owned
  smoke can pin the checkout with `--prodtools-dir $PWD` — the dev
  tarball described under the `json2jobdef` notes above.
- `--extend` is refused for g4bl entries — there are no SAM inputs to
  exclude.

### Running against a code tarball instead of a Musing

`simjob_setup` (a `/cvmfs` Musing `setup.sh`) and `code` (an absolute
path to a `muse tarball` build) are mutually exclusive entry keys —
`json2jobdef` requires exactly one:

```json
{
  "desc": "POT_Run1_a",
  "dsconf": "MDC2025ac",
  "fcl": "Production/JobConfig/beam/POT.fcl",
  "njobs": 20,
  "events": 5000,
  "run": 1430,
  "outloc": { "*.art": "disk" },
  "code": "/exp/mu2e/data/users/mu2epro/code_tarballs/Code.tar.bz2",
  "owner": "mu2e"
}
```

```bash
# Direct jobdef invocation takes the same choice as one flag
jobdef --code /exp/mu2e/data/users/$USER/code_tarballs/Code.tar.bz2 \
    --dsconf MDC2025ac --desc CustomBuild --dsowner mu2e \
    --run-number 1430 --events-per-job 5000 --embed template.fcl
```

- `code` must be a `muse tarball` output: a bzip2-compressed tar
  containing `Code/setup.sh`. A plain Muse work directory has no
  `setup.sh` — only `muse tarball` packages one. `json2jobdef` and
  `jobdef --code` refuse a tarball that is unreadable, not
  bzip2-compressed, or missing `Code/setup.sh` at build time, before
  any jobs are created.
- Nothing is embedded in the cnf: this repo ships an Offline build as a
  jobsub sidecar (`--tar_file_name`), never inside the tarball. The
  cnf's `jobpars.json` instead carries `code_ref`
  (`sha256`/`size`/`source_path`) as provenance, and the entry keeps
  the tarball's own path (`code`) so the digest gate
  (`check_code_tarball`) can find the same file and re-hash it. That
  gate runs at `--enqueue` AND again immediately before every submit —
  every cron-fed slice, every direct `--first`/`--num` submit, and
  every `submissions resubmit` recovery — so a tarball rebuilt or
  replaced after the first slice is caught before the new bytes ship,
  not just at campaign creation.
- The grid path needs nothing beyond the entry key — submission adds
  jobsub's `--tar_file_name dropbox://<tarball>` automatically from
  `code`; see section 7 for how the worker reads it back.
- For a local smoke run with no grid involved, `bin/runlocal --code
  <tarball>` unpacks the build once per content into prodtools' code
  cache before any job runs (section 11); every job reuses that tree.
- `code` is one of the keys `submissions set-entry` can retune on a live
  campaign (`submissions set-entry CAMP_ID code /new/path/Code.tar.bz2`)
  — useful for pointing an existing campaign at the same build after
  moving it to its durable home.
- A code-mode campaign cannot be built through the write-MCP `push_cnf`
  tool — it requires a `simjob_setup` field and rejects an entry
  carrying `code`. Use the `json2jobdef --prod --enqueue` CLI path
  (above) for those campaigns instead, with `code` set in the JSON
  entry — `json2jobdef` has no `--code` flag of its own, it reads the
  key and passes it down to `jobdef`.
- **A `--prod` code tarball is not in SAM.** Sidecar delivery means the
  bytes never pass through `pushOutput`; only the cnf (and its
  `code_ref` digest) reaches SAM. Delete the tarball a `--prod`
  campaign's `code` key points at and the campaign becomes
  unreproducible even though the cnf survives — the digest proves what
  the build *was*, it cannot regenerate it. Keep a `--prod` code
  tarball on a durable, mu2epro-readable path for the campaign's whole
  lifetime — never personal scratch, never `/tmp`.
- **Do not pass jobsub_submit's `--skip-check rcds` for a code-mode
  submission.** RCDS publication of the sidecar is not instant;
  `--skip-check rcds` lets a submission through before that check would
  otherwise block it — exactly how a job lands on a worker before its
  code has actually propagated. The job starts, finds no build, and
  fails in a way that looks unrelated to code delivery.

### Direct `jobdef` invocation

```bash
# Generator (EmptyEvent)
jobdef --setup /cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/Run1Ban/setup.sh \
    --dsconf Run1Ban --desc NoPrimary --dsowner mu2e \
    --run-number 1470 --events-per-job 50000 \
    --embed template.fcl

# Merge (RootInput)
jobdef --setup /cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/Run1Ban/setup.sh \
    --dsconf Run1Ban --desc NoPrimaryCat --dsowner mu2e \
    --inputs inputs.txt --merge-factor 10 \
    --embed template.fcl

# Resampler auxinput
jobdef --setup /cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/Run1Ban/setup.sh \
    --dsconf Run1Ban-001 --desc STMBeamToVDEle --dsowner mu2e \
    --run-number 1470 --events-per-job 200000 \
    --auxinput "1:physics.filters.beamResampler.fileNames:inputs.txt" \
    --embed template.fcl
```

Flags: `--setup` or `--code` (one required), `--dsconf` and `--dsowner`
(required), `--desc` or `--auto-description`, `--embed FCL` or
`--include FCL` (one required), `--run-number`, `--events-per-job`,
`--inputs FILE`, `--merge-factor N`, `--auxinput SPEC` (repeatable),
`--samplinginput SPEC` (repeatable, `count:dsname:filelist`),
`--output-dir DIR`, `--verbose`.

## 4. Random Sampling in Input Data

Select a deterministic pseudo-random subset of a dataset instead of the
full sorted list:

```json
{
  "desc": "NeutralsFlashCat",
  "dsconf": "MDC2025ad",
  "fcl": "Production/JobConfig/common/artcat.fcl",
  "input_data": {
    "dts.mu2e.NeutralsFlash.MDC2025ac.art": { "count": 5000, "random": true }
  },
  "njobs": 1000,
  "inloc": "disk",
  "outloc": { "*.art": "tape" },
  "simjob_setup": "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/MDC2025ad/setup.sh",
  "owner": "mu2e"
}
```

- The seed is derived from `(owner, desc, dsconf, dataset, count, njobs)`
  — the same inputs always produce the same file selection.
- Optional `"max_nfiles": M` inside the same dict caps the list (positive
  int). The non-random branch slices `sorted(files)[:M]`; the random
  branch bounds `total_needed`. `njobs` is NOT auto-recomputed — set it
  consistently yourself.
- Optional `"offset": K` (non-negative int, non-random only; refused with
  `random`) skips the first K files of the sorted list before `max_nfiles`
  applies, so two entries read disjoint ranges of one dataset: e.g. a main
  stream `{"count": 1, "max_nfiles": 400}` on files 0-399 and a decay
  stream `{"count": 1, "offset": 400, "max_nfiles": 45}` on files 400-444,
  the same files whatever the entry's `dsconf`. An offset that leaves no
  file, or fewer than `max_nfiles`, is an error (a short range would make
  sequential readers reuse files). SAM datasets only: refused with
  `split_lines`, `chunk_lines` and a `dir:` inloc.
- Optional `"match": "<glob>"` (an fnmatch glob on the file name, case
  sensitive) keeps only the matching files of the dataset, before
  `offset`, `max_nfiles` or `random` apply, so one step can read one
  point's files out of a dataset several points share:
  `{"dts.oksuzian.Study.v1.art": {"count": 1, "match": "*_R03.art"}}`. A
  match that selects no file is an error naming the glob, never an empty
  input list. SAM datasets only: refused with `split_lines`, `chunk_lines`
  and a `dir:` inloc.

## 5. FCL Generation (`jobfcl`, `fcldump`)

From a jobdef tarball:

```bash
jobfcl --jobdef cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar --index 0
jobfcl --jobdef cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar \
    --target dig.mu2e.NoPrimaryMix1BBTriggered.Run1Ban_best_v1_5-000.001470_00000042.art
jobfcl --jobdef cnf.mu2e.NoPrimaryCat.Run1Ban.0.tar \
    --source dts.mu2e.NoPrimary.Run1Ban-001.001470_00000000.art
```

Flags: `--jobdef` (required), one of `--index N` / `--target FILE` /
`--source FILE`, `--default-location` (alias `--default-loc`, default
`tape`), `--default-protocol` (alias `--default-proto`, default `file`;
use `root` for xrootd URLs).

`fcldump` resolves the producing cnf for you and writes the FCL to a
file (defaults: `--loc tape --proto root`):

```bash
# From a local cnf tarball (preferred for smoke tests)
fcldump --local-jobdef cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar

# From an output dataset name (finds the cnf in SAM)
fcldump --dataset dig.mu2e.NoPrimaryMix1BBTriggered.Run1Ban_best_v1_5-000.art

# From a specific target output file
fcldump --target dig.mu2e.NoPrimaryMix1BBTriggered.Run1Ban_best_v1_5-000.001470_00000042.art

# Generic (direct-input) cnf: supply the input file explicitly
fcldump --local-jobdef cnf.mu2e.OnSpillTriggeredReco.MDC2025af_best_v1_3.0.tar \
    --fname dig.mu2e.NoPrimaryMix1BBTriggered.MDC2025af_best_v1_1.001430_00000042.art

# Generic cnf via the output dataset: fcldump samples a file of it for you
fcldump --dataset nts.mu2e.MuCap1809keVCaloOnSpill.MDC2025au_best_v1_5.root

# List all cnfs at a dsconf
fcldump --list-dsconf Run1Ban_best_v1_5-000
```

Flags: `--dataset`, `--target`, `--local-jobdef`, `--fname`,
`--list-dsconf`, `--index N` (default 0), `--loc` (default `tape`),
`--proto` (default `root`).

A generic ({desc}-templated) cnf defers both the output description and
the sequencer to runtime, so the FCL needs one concrete file to resolve
them. `--dataset` alone is enough: fcldump lists that dataset's files,
sorts them by name, takes `--index` (default 0), and prints the file it
picked. `--target` or `--fname` overrides the pick; if the dataset has no
files yet there is nothing to sample and fcldump says so instead of
guessing.

Note: one cnf often produces outputs whose descriptions carry suffixes
glued onto the cnf desc (`Triggered`/`Triggerable` at digi/mix, `-LH`/
`-CH`/`-KL` at reco). `fcldump --dataset` handles the resolution; when it
cannot, strip the suffix to find the parent cnf or use `--local-jobdef`.

## 6. Mixing Jobs

Mixing entries add `pbeam` and `pileup_datasets` (list-of-dict form):

```json
{
  "input_data": [ { "dts.mu2e.NoPrimary.Run1Ban-001.art": 10 } ],
  "pileup_datasets": [ {
    "dts.mu2e.MuBeamFlashCat.Run1Ban.art": 1,
    "dts.mu2e.EleBeamFlashCat.Run1Ban.art": 25,
    "dts.mu2e.NeutralsFlashCat.Run1Ban.art": 1,
    "dts.mu2e.MuStopPileupCat.Run1Ban.art": 2
  } ],
  "pbeam": [ "Mix1BB" ],
  "dsconf": [ "Run1Ban_best_v1_5-000" ],
  "fcl": [ "Production/JobConfig/mixing/Mix.fcl" ],
  "inloc": [ "resilient" ],
  "outloc": [ { "dig.mu2e.*.art": "tape" } ],
  "simjob_setup": [ "/cvmfs/mu2e.opensciencegrid.org/Musings/SimJob/Run1Ban/setup.sh" ],
  "owner": [ "mu2e" ]
}
```

- Each pileup dataset maps to its mixer automatically, by
  case-insensitive substring of the dataset name: `mubeam`/`muonbeam` →
  `MuBeamFlashMixer`, `elebeam`/`electronbeam` → `EleBeamFlashMixer`,
  `neutral` → `NeutralsFlashMixer`, `mustop`/`muonstop` →
  `MuStopPileupMixer`. The value is the per-job file count for that
  mixer.
- `pbeam` selects the intensity include (`Mix1BB` → `mixing/OneBB.fcl`,
  `Mix2BB` → `TwoBB.fcl`, `MixLow` → `LowIntensity.fcl`, `MixSeq` →
  `NoPrimaryPBISequence.fcl`, `MixFlat` → `FlatPBI.fcl`) and is appended
  to the desc (`NoPrimary` → `NoPrimaryMix1BB`).
- The include is emitted *before* `fcl_overrides`, so overrides still win
  over the intensity settings.
- `MaxEventsToSkip` per mixer is computed from the first dataset's event
  count and written before `fcl_overrides`, so overrides can still adjust
  it.
- `input_data` merge factor > 1 is supported (e.g. 10 primaries per job).

```bash
json2jobdef --json data/Run1B/mix.json --dsconf Run1Ban_best_v1_5-000
```

Mixing pileup is read from `resilient` dCache, so both the `inloc` and
the staged pileup `*Cat` datasets have to be there before submission —
`check_inputs` (section 11) is the pre-flight that proves it.

## 7. Production Execution (`runmu2e`)

`runmu2e` is the grid worker entry point, and it runs only under the
direct backend: it exits immediately unless `MU2EGRID_JOBDEF` is set by
the `jobsub_submit` argv the direct backend builds
(`utils/jobsub_argv.py`, invoked from `utils/submit.py`). There is no
operator-facing invocation — the submission ships the cnf tarball plus
an "ops JSON" via dropbox, both landing under `$CONDOR_DIR_INPUT`, and
the worker resolves its own job index from `$PROCESS` through the ops
JSON's `jobs` lookup table.

For a release entry the code itself is not shipped. The job executable
is `bin/runjob.sh` of the cvmfs prodtools release recorded on the
campaign (`prodtools_dir`, section 3), and `MU2EGRID_PRODTOOLS_DIR`
names that release for it — jobsub copies the executable into the
sandbox, so the script cannot find its own tree. `runjob.sh` sources the
Mu2e environment, `muse setup ops`, OfflineOps, then the release's
`bin/setup.sh`, and execs its `utils/runmu2e.py`. It refuses to run
(exit 1, before any setup) when the directory is not a release on that
worker — a version published within the hour may not have reached every
cvmfs catalog yet, and that failure is what lets the recovery pass
re-fire the index elsewhere later.

The one other way for worker code to reach a job is the dev-checkout
opt-in (section 3): the entry carries `prodtools_tar`, the submission
ships that tar via `-f dropbox://`, and `MU2EGRID_PRODTOOLS_TAR` names
it INSTEAD of `MU2EGRID_PRODTOOLS_DIR`. `runjob.sh` then extracts it
under `$_CONDOR_SCRATCH_DIR/prodtools` and continues through the same
release check, setup and exec. Both variables set, or neither, is an
exit 1 — never a guess. Production campaigns (mu2epro) cannot use it: a
fix to `runmu2e.py` or `file_resolver.py` reaches production only
through a release (`install_prodtools.sh`, section 11).

To simply run a cnf's jobs on this node — one index or a few dozen, with
no ops JSON and no ledger row — use `runlocal` (section 11); it shares
this worker's prep and stops before the push.

For a local smoke test *of the worker itself*, reuse the ops JSON a
dry-run submission already writes. Since there is no standalone submit
CLI any more, that means dry-running against an existing ledger row —
either a row already on the campaign (`submissions status` lists row
ids), or a fresh one from `json2jobdef --enqueue` (section 3):

```bash
submissions resubmit 4231 --indices 0 --dry-run   # prints "Wrote ops JSON: /tmp/ops-...json"

cd /tmp && MU2EGRID_JOBDEF=cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar \
    MU2EGRID_OPSJSON=ops-$USER-NoPrimaryMix1BB-12345.json PROCESS=0 \
    runmu2e --dry-run --nevts 10
```

Flags: `--dry-run` (print pushOutput commands without running them),
`--nevts N` (default -1 = all), `--mu2e-options "..."` (extra `mu2e`
arguments), `--copy-input` (stage inputs locally with `mdh` instead of
streaming), `--no-validate` (skip the output read-back below).

- The resolved index is carried internally as an `fname` whose sequencer
  field holds it: `etc.mu2e.index.000.NNNNNNN.txt`, seventh field
  `NNNNNNN` zero-padded to 7 digits. `000` is a fixed description
  placeholder, not the index. Nothing sets `fname` from outside any
  more — the worker synthesizes it.
- Inputs stream via xroot by default. A JSON config entry sets
  `"copy_input": true` to stage inputs locally with `mdh` instead —
  worth it only for descs with fat runtime tails, where a mid-job
  xroot drop wastes the most CPU. The entry key wins over the
  `--copy-input` CLI flag; `stash`/`resilient`/`dir:` inlocs always
  stream regardless.
- Outputs are pushed only when `mu2e` exits 0 **and every `.art`/`.root`
  output reads back**: `utils/validate_root_outputs.py` runs under the
  job's own setup and calls `GetEntry` on every entry of every TTree,
  which decompresses every basket. It is the only gate that looks at the
  payload — the exit code says art closed the file, the SHA256 manifest
  and pushOutput's CRC certify the bytes as they sit on the worker's
  disk, and dCache checks its copy against that CRC — so bytes that went
  wrong between art's write and the disk pass all of them (2026-08-20:
  two digs each with one displaced ~256 KiB block, declared with matching
  checksums, caught by reco a week later). A failure logs
  `=== output validation FAILED ... ===` with ROOT's own diagnostics,
  marks the job failed (no data push, log pushed), and the recovery pass
  re-runs the index elsewhere. Cost is ~15 s per GB, CPU-bound. The JSON
  entry key `"validate_outputs": false` opts one entry out and wins over
  the `--no-validate` flag; anything but a JSON boolean is refused.
- Every runner (mu2e and g4bl) ends in the same push tail: the SAM-named
  log is created from `$JSB_TMP/JOBSUB_LOG_FILE`, then the SHA256
  `mu2egrid manifest` block is printed into the worker log — which
  OfflineOps pushOutput's `writeLog` copies into the SAM log; `writeLog`
  rebuilds every pushOutput-bound log from that same jobsub log and
  would discard a plain file append — and also appended to the file
  directly, which is what carries it on the `outstage` path (ifdh copy,
  no pushOutput). Then data is pushed on success and the log always —
  including when the data push itself raises. Art logs from releases
  before prodtools v3.3.2 carry NO manifest (the log was created after
  the manifest step, and the append would not have survived `writeLog`
  anyway; fixed 2026-09). A g4bl SAM log is the full worker log, not
  just g4bl's own output.
- Outputs are partitioned by their entry's `outloc` location. Anything
  bound for `outstage` (section 3) is copied to
  `$MU2EGRID_WFOUTSTAGE/$CLUSTER/$PROCESS` with `ifdh` and never reaches
  pushOutput; `parents_list.txt` is written only when something is
  actually declared.
- `direct_input` entries are not index-submittable — they run as
  draining batches (`submissions resubmit ROW_ID --files LIST.txt`).
- For a code-mode cnf (section 3), `runmu2e` reads the Offline build
  from `$INPUT_TAR_DIR_LOCAL` — the directory jobsub itself populates
  on the worker when `--tar_file_name` was passed — instead of sourcing
  a `/cvmfs` Musing path. `bin/runjob.sh`'s startup diagnostics echo
  `INPUT_TAR_DIR_LOCAL` alongside `CONDOR_DIR_INPUT` and
  `MU2EGRID_PRODTOOLS_DIR`: an `unset` value
  there on a failed job is the first thing to check, and it means
  `--tar_file_name` never reached the worker — the RCDS caveat in
  section 3 is the usual reason.

## 8. Sequential vs. Pseudo-Random Auxiliary Input Selection

By default, auxiliary input files (resampler/mixer `fileNames`) are
selected pseudo-randomly per job index. Setting `"sequential_aux": true`
in the entry stores `tbs.sequential_aux` in the cnf and switches to
deterministic sequential slices with rollover — job *i* takes the next
`count` files in list order. Use it when resampled statistics must not
repeat across neighboring jobs (see the STM resampler entry in section 3).

## 9. FCL Overrides

`fcl_overrides` becomes the embedded `template.fcl`: an `#include` of the
base FCL followed by one line per override. The base FCL is never
expanded — workers resolve it from the SimJob release at run time.

```json
"fcl_overrides": {
  "#include": [ "Production/JobConfig/mixing/OneBB.fcl" ],
  "services.DbService.purpose": "Sim_best",
  "services.DbService.version": "v1_5",
  "physics.filters.CaloDtsClusterFilter.NullFilter": false,
  "outputs.Output.fileName": "dig.owner.{desc}.version.sequencer.art"
}
```

- Values are serialized as JSON, which is valid FHiCL for strings, lists,
  numbers, and booleans (`false`, not `False`).
- `tier.owner.{desc}.version.sequencer.ext` placeholders in output
  fileNames are substituted at build time; outputs whose upstream defaults
  glue a suffix onto the desc token (e.g. `description-CH`) need an
  explicit per-output override or the build-time guard rejects the cnf.
- Overrides are emitted in dict order and FHiCL is last-definition-wins,
  so an `#include` listed after a key overrides that key. Put `#include`
  first when the entry's own values must win over the included file.
- The template is embedded with `--embed`, so the cnf carries the
  override text verbatim.

### Stage normalization for a resampled pool

`"stage_norm_bootstrap": true` on a resampler entry makes `json2jobdef`
read the pool's generated and event totals from SAM and append them to
the cnf, so a job resampling a pool that carries no `StageNormalization`
of its own can still record what its events represent:

```
physics.filters.<resampler>.mu2e.products.stageNormMixer.poolGenCount: N
physics.filters.<resampler>.mu2e.products.stageNormMixer.poolEventCount: M
physics.filters.<resampler>.mu2e.products.stageNormMixer.srOutInstance: "resampled"
physics.filters.<resampler>.mu2e.products.stageNormMixer.poolStages: 1
physics.filters.<resampler>.mu2e.products.stageNormMixer.poolFromOrigin: true
```

- Opt-in, and deliberately not automatic: FHiCL rejects a parameter the
  Offline release does not define, so a cnf built against a release
  without `stageNormMixer` would fail outright.
- **Refused for a pool that was itself made by resampling.** SAM's
  `dh.gencount` is reset by a resampling stage to that stage's draw
  count, so only a pool whose every step up to a parentless file is 1:1
  carries the origin's generated count. Bootstrapping from a stops
  sample would overstate the chain by the beam stage's efficiency, about
  78 for Run1B. This is decided from SAM parentage per file, not taken
  on trust from the entry — and it cannot be decided per dataset, since
  a campaign may size a resampler to the same round number as the stage
  above it (Run1Ban reads 2e9 at every level).
- Also refused for a `dir:` inloc entry, which has no SAM dataset to
  query, and for an entry resampling more than one dataset.
- A pool that already carries a `StageNormalization` needs none of this:
  the mixer reads it and the chain composes itself.

## 10. Parity Tests

Validate byte-for-byte equivalence against the Perl `mu2ejobdef`
reference implementation:

```bash
test/parity_test.sh          # index-0 configuration only
test/parity_test.sh --all    # all configurations
```

Unit tests: `python3 test/test_unit.py`. Tarball comparison helper:
`test/compare_tarballs.sh <a.tar> <b.tar>`.

## 11. Additional Tools

### `famtree`

Dataset ancestry as a Mermaid diagram (auto-excludes `etc*.txt` files):

```bash
famtree dts.mu2e.MuStopPileupCat.Run1Ban.art
famtree mcs.mu2e.NoPrimaryMix1BBTriggered.MDC2025an_best_v1_3.art --stats --max-files 20
```

Flags: `--png`, `--svg` (require `mmdc`), `--stats`, `--max-files N`
(default 10).

### `logparser`

Aggregate metrics (CPU, memory, throughput) from production logs:

```bash
logparser log.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.log
logparser log.mu2e.POT_Run1_a.MDC2025ac.log -n 50
```

Flags: one or more dataset names (positional), `-n/--max-logs N`
(default: all logs in the dataset).

### `genFilterEff`

Filter efficiencies in Proditions format (`TABLE SimEfficiencies2`):

```bash
genFilterEff sim.mu2e.PiTargetStops.MDC2025ac.art --out SimEfficiencies2_MDC2025.txt
```

Flags: one or more dataset names (positional), `--out`/`--outfile`
(required), `--firstLine` (default `TABLE SimEfficiencies2`),
`--writeFullDatasetName`, `--chunksize N` (default 100),
`--maxFilesToProcess N`, `--verbosity N` (default 2).

### `datasetFileList`

Physical /pnfs paths for a dataset or SAM definition:

```bash
datasetFileList dts.mu2e.NoPrimary.Run1Ban-001.art
datasetFileList dts.mu2e.NoPrimary.Run1Ban-001.art --tape --basename
datasetFileList some_sam_definition --defname
```

Flags: `--basename`, `--disk`, `--tape`, `--scratch`, `--defname`.

### `listNewDatasets`

Recently produced datasets, optionally with a completeness column
computed against the submission ledger:

```bash
listNewDatasets --days 1 --completeness
listNewDatasets --query "dh.dataset like '%.Run1Ban_best_v1_5-000.%'"
```

Flags: `--filetype` (default `art`), `--days N` (default 7), `--user`
(default `mu2epro`), `--size`, `--query`, `--completeness`,
`--ledger-db PATH` (default
`/exp/mu2e/data/users/mu2epro/prodtools/submissions.db`, env
`MU2E_SUBMISSION_DB`), `--color {auto,always,never}`.

`--completeness` compares each dataset's SAM file count against the
expected job count recorded in the ledger, so only datasets that went
through the direct backend get a verdict. Legacy POMS-launched datasets
are never in the ledger — the POMS backend was removed 2026-08 (legacy
stages recover from the `pre-poms-removal` git tag).

### `latestDatasets`

Latest dsconf per dataset series — the name minus the dsconf, i.e. unique
`tier.owner.description.extension`. Tiers never compete: a dig remake does
not supersede the latest mcs of the same description. Also emits
ready-to-run json2jobdef configs for the next chain stage from
`templates/<campaign>/<stage>.json`:

```bash
latestDatasets --defname 'dig.mu2e.%.MDC2025%.art' --show-count
latestDatasets --emit reco --campaign MDC2025ap --skip-produced

# Datasets replaced by a newer dsconf, instead of the latest
latestDatasets --defname 'nts.mu2e.%.MDC2025%.root' --superseded

# Order within a description by SAM creation date instead of dsconf lex order
latestDatasets --defname 'nts.mu2e.CeEndpointMix1BBTriggered.MDC2020%.root' --latest-by time
```

Flags: `--defname`, `--user`, `--stdin`, `--show-count`, `--superseded`,
`--latest-by {dsconf,time}`, `--emit {digi,reco,ntuple,mix}`,
`--campaign`, `--templates-dir` (default `<repo>/templates`), `--dsconf`,
`--complete-only`, `--skip-produced`, `-v/--verbose`.

- `--superseded` prints the inverse of the default listing: every
  non-latest version per series (the datasets a newer dsconf replaced),
  honoring `--show-count` and `--complete-only`. Because grouping is
  per-series, a cross-tier pattern like `%MDC2025%art` is safe: an mcs
  dataset is only ever superseded by a newer mcs of the same
  description, never by its dig sibling. It cannot be combined with
  `--emit` or `--skip-produced`.
- `--latest-by` picks how "latest" is decided within a series.
  `dsconf` (the default) sorts the dsconf field lexicographically —
  correct within a single naming series, and issues zero SAM queries, so
  it is what `--emit` relies on for a fast chain hop. `time` sorts by
  each dataset's SAM definition creation date instead — use it when a
  description spans naming series, where lex order is meaningless (the
  ntuple series `MDC2020-001` sorts BELOW
  `MDC2020aw_best_v1_3_v06_06_00` lexicographically, because `-` < `a`,
  even though it was created six months later). `time` mode queries SAM
  only for contended series (2+ versions).
- `--latest-by time` does NOT apply identically everywhere. `--emit
  ntuple` and lister `--campaign` first narrow the discovered inputs to
  the single latest release (max campaign tag, a dsconf-lexicographic
  operation) before picking latest-per-description; that narrowing is
  dsconf-order logic, so it runs only under `dsconf` mode — under `time`
  mode it would delete newer-by-date datasets before the creation-date
  key ever saw them, silently defeating `--latest-by time`. It is
  therefore skipped in `time` mode for those two call sites.
  `--emit digi`/`mix`/`reco` (family-wide discovery) and plain
  `--defname`/`--stdin` lister mode (including `--superseded` fed from
  either) have no release-narrowing step, so `time` mode there behaves
  as the paragraph above describes with no caveat.

### `jobquery`

Inspect a cnf tarball:

```bash
jobquery --njobs cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar
jobquery --input-datasets --output-datasets cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar
jobquery --recipe cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar
```

Flags: `--jobname`, `--njobs`, `--input-datasets`, `--input-files`,
`--output-datasets`, `--output-files DATASET[:size]`, `--codesize`,
`--setup`, `--recipe`, and the positional `.tar`.

- `--njobs` reports the cnf's own capacity from `tbs.njobs`; `0` means
  open-ended (the ledger entry is authoritative).
- `--recipe` reconstructs the build config — setup, njobs, output
  patterns, and the embedded `mu2e.fcl` (the json2jobdef `fcl` plus its
  `fcl_overrides`). For a code-mode cnf it also prints `code:` and
  `code sha256:` lines sourced from `code_ref`, since a generic
  direct-input tarball has no embedded `mu2e.fcl` to show; an ordinary
  Musing cnf prints neither line.
- `--codesize` always prints `0` — this repo ships an Offline build as
  a jobsub sidecar (section 3), never embedded in the cnf, so `0` is
  the honest answer rather than a placeholder. There is no
  `--extract-code`: it used to pull out any tar member ending in
  `.tar`, which under sidecar delivery is not code at all, and it was
  removed.

### `submissions`

Direct-submission subsystem CLI: read-only status (default verb — no
verb needed), the hourly verify/resubmit/top-up tick (`run`), campaign
management (`pause`/`resume`/`cancel`/`complete`, plus the two retune
verbs), a stuck-row unblock (`reconcile`), and hand re-firing
(`resubmit`). Reads the submission ledger — the same sqlite3 DB
`json2jobdef --enqueue`, a cron-fed slice, or a `resubmit` writes rows
to.

```bash
submissions                        # read-only ledger + campaigns + cap (any account)
submissions status                 # same, explicit form
submissions --mine status          # your own ledger instead of production
submissions run --dry-run          # verify + top-up report, no submissions
submissions run                    # full pass (mu2epro; cron entry point)
submissions run --row 42 --max-attempts 5
submissions run --max-queued 5000  # override the top-up cap for this pass
submissions run --campaign 7       # top up only campaign 7 (recovery pass still runs)
submissions pause 7 --note "investigating OOM"
submissions resume 7               # paused -> active; preserves the pause note
submissions cancel 7               # close; already-submitted rows still recovered
submissions cancel 7 --close-rows --note "clusters removed; not recovering"
submissions complete 7 --note "upstream production finished"
submissions set-slice 7 500        # retune the batch size from the next tick
submissions set-memory 7 3000MB    # retune the memory request from the next tick
submissions set-entry 7 inloc resilient --include-open-rows  # also fix open rows' recoveries
submissions set-entry 7 code /exp/mu2e/data/users/mu2epro/code_tarballs/Code.tar.bz2
submissions set-entry 7 prodtools_dir /cvmfs/mu2e.opensciencegrid.org/bin/prodtools/v3.3.0 --include-open-rows
submissions reconcile 123 --note "checked jobsub_q, window free"
submissions resubmit 4231 --indices 4000,4001,4055             # named indices
submissions resubmit 4231 --indices-file gaps.txt --dry-run   # preview first
submissions resubmit 4198 --files parked.txt                  # draining row
```

Global flags (before the verb): `--db PATH` — the ledger to act on
(default: the production ledger
`/exp/mu2e/data/users/mu2epro/prodtools/submissions.db` for `status`,
your own ledger for every mutating verb; env `MU2E_SUBMISSION_DB`
overrides the production default) — and `--mine`, a shorthand for your
own ledger at `/exp/mu2e/data/users/$USER/prodtools/submissions.db`
instead of the per-verb default.

Verbs:

- `status` (the default when no verb is given) — print the ledger
  table, the campaigns table, and the resolved top-up queue cap, then
  exit. Read-only: takes no lock, makes no submissions.
- `run` — the tick: a recovery pass over active ledger rows (drain-check
  via `jobsub_q`; report and skip held jobs — the loop never runs
  `condor_rm`/`condor_release`; SAM-verify the row's cnf indices using
  the cnf's own expected output filenames; then close `complete`,
  resubmit the missing indices as a child row (`attempt`+1, in-process
  via `submit.submit_entry`), or mark `exhausted` at the attempt cap),
  followed by campaign top-up (counts total mu2epro idle+running jobs,
  then round-robins whole slices to active campaigns, oldest first,
  while `count + slice <= cap`; skipped entirely when there is no
  active campaign, and for `--row`) and the draining tick (file-keyed
  batches sharing the same cap). Flags: `--dry-run` (report would-*
  actions only; no submissions, no state changes; also takes no lock),
  `--row N` (process only this ledger row id, skips top-up),
  `--max-attempts N` (default 3; a row closes `exhausted` once its
  attempt count reaches this cap), `--max-queued N` (top-up cap for
  this pass; default: env `MU2E_MAX_QUEUED`, then `5000`),
  `--campaign ID` (top up only this campaign; the recovery pass still
  runs over all rows; omit for the cron behavior of ticking every
  active campaign).
- `pause CAMP_ID [--note TEXT]` — pause an active campaign (default
  note: `"operator pause"`).
- `resume CAMP_ID` — reactivate a paused campaign; the note recorded
  when it was paused is preserved, not cleared.
- `cancel CAMP_ID [--note TEXT] [--close-rows]` — cancel a campaign.
  Bare, it closes the campaign only: already-submitted ledger rows keep
  being verified and recovered, because cancelling means "stop
  expanding", not "abandon the jobs in flight". `--close-rows` states
  the other intent — the round is being abandoned, its clusters have
  been removed, and the indices are deliberately not wanted: every open
  row on the campaign's tarball moves to `exhausted` (terminal, "no
  more attempts") so the next tick recovers nothing, and each closed
  row id is printed. It is not the default, because closing rows
  discards the ledger's ability to finish partially-run work. Two
  behaviours worth knowing: a row still in `submitting` refuses the
  whole operation and writes nothing at all (its `jobsub_submit` may be
  in flight, and closing under it orphans the cluster — `submissions
  reconcile` it first), and the flag works on an already-cancelled or a
  `complete` campaign, closing rows only — in practice the open rows
  become a problem after the cancel, and a one-slice campaign is
  `complete` from its first tick with its rows still verifying
  (`complete -> cancelled` is not a ledger transition, so the campaign
  state is left alone). Bare `cancel` still errors on an
  already-cancelled or complete campaign.
- `complete CAMP_ID [--note TEXT]` — the operator close-out for a
  draining campaign (default note: `"operator complete"`).
  Already-submitted rows still get verified and recovered. A draining
  campaign never auto-completes: its input set keeps growing until the
  upstream production finishes, and only the operator knows when that
  point has been reached.
- `set-slice CAMP_ID N` / `set-memory CAMP_ID MEM` — retune a live
  campaign's slice size or memory request. Both take effect on the next
  tick and reach only future slices, never already-submitted rows.
- `set-entry CAMP_ID KEY VALUE [--include-open-rows]` — the general form
  of the two retune verbs above: set one of `inloc`/`memory`/`disk`/
  `expected_lifetime`/`code`/`prodtools_dir`/`site` on a live campaign's
  entry.
  `prodtools_dir` is the cvmfs release the jobs run (section 3); a row
  created before releases were recorded has none and its recovery is
  refused until this is set **with** `--include-open-rows`. Give it a
  cvmfs release: `set-entry` bundles nothing, so a checkout path here
  is invisible to the worker (dev tarballs exist only through
  `json2jobdef --enqueue --prodtools-dir`). Without
  `--include-open-rows` the change reaches future slices only (same as
  `set-slice`/`set-memory`) — a resubmit builds its options from the
  row's own frozen entry snapshot, not the campaign's current one, so an
  already-submitted row keeps what it was submitted with. With the flag,
  every not-yet-closed row on the campaign's tarball is rewritten too,
  which is what makes an in-flight RECOVERY pick up the new value. The
  flag defaults off because an *unset* `memory` is what earns a recovery
  the `4000MB` floor (section 3) — cascading a memory value would
  forfeit it; an `inloc` fix, which has no floor to lose, normally wants
  the flag on. The value goes through the same validator
  `json2jobdef --enqueue` uses, so a spelling you cannot enqueue is also
  one you cannot set here — a `code` value in particular must be an
  absolute path.
- `reconcile ROW_ID [--note TEXT]` — close a ledger row stuck in
  `failed` or `submitting` so its index window stops blocking a
  campaign's slice progress, marking it `reconciled` (kept for audit,
  never revisited by the recovery pass). By running this you assert you
  have checked `jobsub_q` yourself and the jobs for this window are
  genuinely absent — a `jobsub_submit` that exits non-zero can still
  have created a cluster, and reconciling a window that is actually
  running duplicates physics (deterministic payloads). Never touches a
  campaign's cursor — run `submissions resume <ID>` afterward to
  restart it.
- `resubmit ROW_ID (--indices SPEC | --indices-file F | --files F)
  [--dry-run]` — hand re-fire a named set of indices or input files
  from an *existing* ledger row, as a child submission (attempt+1). The
  entry comes from the row itself — nothing to hand-edit, no file to
  write. `--indices` is a comma/space-separated list of absolute cnf
  indices (`4000,4001,4055`) — integers only, no `N-M` range syntax;
  for a large or scattered set use `--indices-file` instead (same
  grammar, one entry per line, `#`-comments ignored); `--files` is a
  file of input art filenames, one per line, for a draining row (the
  parked-file list a `submissions run` tick writes). `--files` only
  works against a draining (file-keyed) row, and `--indices`/
  `--indices-file` only against an index row — the CLI refuses the
  mismatch by name. REFUSES when any named index/file is still covered
  by an unsettled row for the same tarball: payloads are deterministic,
  so re-sending live work duplicates physics; the refusal names the
  blocking row and points at `submissions reconcile`. The reconstructed
  entry drops any `firstjob` window — `--indices`/`--files` values are
  absolute (cnf index or input filename), not window-relative.

Notes:

- `status` and `run --dry-run` are the only read-only invocations —
  safe under any account, no lock, no grid writes. `resubmit --dry-run`
  also takes no lock and submits nothing.
- `run` (without `--dry-run`), `resubmit` (without `--dry-run`), and
  the mutating verbs all take the same per-DB lock (`submissions.lock`
  beside the DB); an overlapping mutating run exits with "another
  submissions run holds ... — exiting" instead of racing.
- `run` exits 2 when anything this pass needed human attention — a
  cron-visible "needs a look" signal — and 0 otherwise. The
  needs-attention set: a row with **held** jobs; a row that went (or,
  under `--dry-run`, would go) **exhausted** at the attempt cap; a
  **child-missing** row (a resubmit succeeded but no child ledger row
  was recorded); a campaign **paused** this tick by a submit failure or
  the crash-window overlap guard (or would be, under `--dry-run`); a
  **queue-count failure** (the queue query itself unreadable — top-up is
  skipped, not just under-counted); a **drain error**; or a **lingering
  paused campaign** — any campaign still `paused` when `run` executes,
  not just the tick that paused it, so the signal repeats every tick
  until a human `resume`s or `cancel`s it. `status` never exits 2 — it
  is a display, not a monitor.
- Deterministic cnf payloads re-run identical events, so a systematic
  failure re-fails every attempt; `exhausted` is where a human takes
  over, not something blind retry fixes.
- Every submission attempt — a `json2jobdef --enqueue`, a cron-fed
  slice, or a `resubmit` — appends a block to `submit-YYYYMMDD.log`
  beside the ledger DB (one file per UTC day, plain appends, no
  rotation).
- Campaign states: `active` (loop feeds it) → `complete` (fully
  submitted, or operator-closed; jobs may still be running —
  verification continues per ledger row), `paused` (submit failure,
  crash-window overlap, or `pause`; a human clears it with `resume` or
  `cancel`), or `cancelled` (`cancel`; already-submitted rows still get
  recovered unless the cancel carried `--close-rows`).
- `--enqueue` refuses a second campaign for the same tarball while an
  `active` OR `paused` one exists. A paused campaign still owns its
  index space, so "pause then enqueue" is not a workaround — only
  `submissions cancel <ID>` frees the tarball (section 12).
- Before every slice, top-up also checks the ledger for indices already
  covering the slice's window, in any state — evidence that a submission
  happened even if the campaign row's cursor advance was lost to a
  crash. An overlap pauses the campaign with a crash-window note instead
  of resubmitting.
- Draining campaigns track pending work in SAM, not a cursor: pending =
  inputs whose expected outputs (computed per-file from the cnf's own
  `job_outputs` mapping) don't exist yet, minus files already in-flight
  or parked, and minus files of a row whose submit was never confirmed
  (`submitting` or `failed`: a killed tick or a failed jobsub_submit can
  still have made a cluster). Those are held, and the tick exits 2, until
  `submissions reconcile <row>` says the jobs are absent. Nothing counts
  as done until its output exists.
- Cap resolution is `--max-queued` flag > `MU2E_MAX_QUEUED` env >
  `5000`, resolved once per invocation; nothing persists between runs
  — the effective cap is always readable off the crontab line via
  `submissions status`.

### `check_inputs`

Pre-flight check that a campaign's input files are readable before jobs
launch. Reads the frozen input list from the cnf tarball and verifies
each group at its real read location: resilient pileup (`tbs.auxin`) is
present and byte-size-matches SAM; tape/persistent inputs (`tbs.inputs`)
are staged (not `NEARLINE`). Read-only — it never remediates; a
`NEARLINE` tape input is reported with the `/prestage <dataset>` command
to run. Exits 0 when every input is readable, 2 when any is missing,
truncated, or unstaged.

```bash
check_inputs cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar
check_inputs --inloc resilient cnf.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_5-000.0.tar
```

Flags: `--inloc LOC` (input location the jobs read from, default
`resilient` — the mixing default), and one or more positional
`cnf.*.tar` tarballs. Needs no mu2epro — it is a status check, safe to
run as yourself. `json2jobdef --enqueue` runs this same check
automatically as a gate, so a campaign is never created with unreadable
inputs; run it by hand before launching, or when a monthly resilient
purge is suspected mid-campaign (this input-residency gate only fires
at campaign creation, not per slice).

For a code-mode entry there is a second, separate gate
(`check_code_tarball`) that re-hashes the entry's `code` tarball
against the cnf's `code_ref`. Unlike the input-residency check above,
this one is NOT enqueue-only: it runs at `--enqueue` and again
immediately before every submit — every cron-fed slice, every direct
`--first`/`--num` submit, and every `submissions resubmit` recovery —
so a tarball rebuilt or replaced mid-campaign is caught before the new
bytes ship, not just at campaign creation.

### `copy_to_stash`

Copy a dataset into stash (CVMFS-readable) or resilient dCache:

```bash
copy_to_stash --dataset dts.mu2e.MuBeamFlashCat.Run1Ban.art --dest resilient
copy_to_stash --dataset dts.mu2e.CeEndpoint.MDC2025ac.art --source disk --limit 10 --dry-run
copy_to_stash --dataset dts.mu2e.MuBeamFlashCat.Run1Ban.art --dest resilient --skip-existing
copy_to_stash --list dts.mu2e.CeEndpoint.MDC2025ac.art
```

Flags: `--dataset`, `--dest {stash,resilient}` (default `stash`),
`--source {disk,tape}` (default `disk`), `--limit N`, `--dry-run`,
`--list DATASET`, `--quiet`, `--skip-existing`. Writing under resilient
requires production (mu2epro) permissions for new dsconf directories.

`--skip-existing` resumes a partial staging: files already at the
destination with the SAM-recorded size are left alone, so a re-run
neither re-copies them nor opens a good file for a truncating write.

### `runlocal`

Run cnf jobs on the current node, several at a time. Outputs stay on
local disk — no pushOutput, no SAM declare, no manifest:

```bash
# Smoke three indices before submitting, 10 events each
runlocal --jobdef cnf.mu2e.STMBeamToVDTarget.MDC2025au.0.tar \
         --inloc tape --first 0 --num 3 -j 3 --nevts 10 \
         --workdir /exp/mu2e/data/users/$USER/localrun

# Produce full-length output for indices 100..107, four at a time
runlocal --jobdef /path/to/cnf.mu2e.CeEndpoint.MDC2025au.0.tar \
         --inloc tape --first 100 --num 8 -j 4 --json /tmp/run.json

# Rerun exactly the indices a grid pass lost
runlocal --jobdef /path/to/cnf.mu2e.CeEndpoint.MDC2025au.0.tar \
         --inloc tape --indices 0,3,7-9 -j 3

# Smoke a code-mode cnf: unpack the build once, run three indices against it
runlocal --jobdef cnf.mu2e.Custom.MDC2025ac.0.tar \
         --code /exp/mu2e/data/users/$USER/code_tarballs/Code.tar.bz2 \
         --inloc tape --first 0 --num 3 -j 3 --nevts 10
```

Flags: `--jobdef` (required; a path, or a SAM name to fetch once),
`--inloc` (default `tape`), `--first` / `--num` (default `0` / `1`),
`--indices SPEC`, `-j/--parallel` (default 4), `--workdir` (default
`.`), `--nevts` (default `-1` = whatever the FCL says),
`--mu2e-options`, `--copy-input`, `--timeout SECONDS` (default 86400),
`--json PATH`, `--no-validate` (skip the worker's output read-back,
section 7), `--code TARBALL` (a `muse tarball` build to run against
instead of the cnf's own `/cvmfs` setup, unpacked once per content into
`/exp/mu2e/data/users/$USER/prodtools/code/<sha256>`).

Job prep is the worker's own `process_jobdef`, so a local run exercises
the same tarball fetch, inloc handling and `--copy-input` staging the
grid will — only the push tail is missing. Each job runs as a child
process in `<workdir>/job_<index>/` holding its FCL, art outputs, art
log and `stdout.log`; the separate directories are required, because
`process_jobdef` works in cwd and its copy-input branch runs `mkdir
indir; mv *.art indir/`. A `--code` tarball is unpacked before any job
starts, into prodtools' code cache
(`/exp/mu2e/data/users/$USER/prodtools/code/<sha256>`, shared with
`json2jobdef --once --local` and the write MCP server), and every job
reuses that tree rather than re-extracting several GB. A later run of
the same tarball unpacks nothing.

`--first`/`--num` are cnf indices directly — `baseSeed = 1 + index` and
`firstSubRun = index`, with no `firstjob` second index space to confuse
them with. `--indices` names those same indices one at a time instead
of a window: a comma-separated list of `N` and inclusive `A-B` ranges
(`0,3,7-9` = five jobs), for reruns of the exact indices a grid pass
lost, which are rarely contiguous. The two forms are alternatives —
`--indices` together with `--first`/`--num` is refused rather than
silently clipped to the window — and a malformed spec is rejected
before any job starts, since a typo there would quietly run the wrong
jobs. A failing index does not stop the others; the summary lists
every job's exit code and prints a paste-ready rerun command for each
failure, and the process exits 1 if any job failed. Four concurrent
mu2e processes is roughly 10 GB resident — the driver prints that
arithmetic for the `-j` you chose.

`--timeout SECONDS` (default `86400` = 24 h, the grid's default lease;
`0` disables it) bounds each job's wall clock. A job over the limit has
its whole process **group** signalled — SIGTERM, then SIGKILL 10 s
later — because `mu2e` is a grandchild of the launcher and killing only
the child orphans it. The job is reported as `rc=124` with
`timed_out: true`, and the rest of the window keeps running. A
timed-out job's output files are still listed, but they are whatever
art had written when it died, so treat them as partial.

Stopping a run: SIGTERM (`kill <pid>`), SIGINT (Ctrl-C) or SIGHUP (the
terminal closing) to the driver ends every running job's process group
the same way — SIGTERM, then SIGKILL 10 s later — and the driver exits
`128+signal` (143, 130, 129) **without** writing the `--json` summary.
A SIGINT or SIGHUP the driver started with ignored (`nohup`) stays
ignored.

`--json PATH` writes the machine-readable half of the end-of-run
summary — note this `--json` is an OUTPUT path, unlike `json2jobdef
--json`, which reads a config. It says three things the printed table
cannot: each output is an **absolute** path (the table prints only a
count), the FAILED indices are **named** (one exit code cannot
distinguish 7-of-8 from 3-of-8, and a caller measuring a rate must
divide by the jobs that actually produced output), and it is written
whatever the exit code. On the reader's side the contract is that a
MISSING file means `runlocal` was stopped or died before it could
report — never that zero jobs ran.

### `jobwait`

Block until a submitted cluster leaves the queue, then record how every
job ended — the grid twin of `runlocal`, writing the same `--json`
summary shape:

```bash
jobwait --jobdef cnf.mu2e.STMNeutralsToVD.MDC2025av.0.tar \
        --cluster 29496724@jobsub01.fnal.gov --json /tmp/wait.json

# Open-ended cnf, and a window submitted with a firstjob offset
jobwait --jobdef cnf.mu2e.NoPrimary.Run1Baq.0.tar \
        --cluster 29838670@jobsub02.fnal.gov --njobs 1000 --first 4000
```

Flags: `--jobdef` and `--cluster` (both required; give the cluster with
its schedd, `NNNN@jobsub0X.fnal.gov` — a bare number makes history
search every schedd), `--njobs` (default: the cnf's own count; required
for an open-ended cnf), `--first` (cnf index of proc 0, for a firstjob
window), `--poll-s` (default 300), `--outstage` (the submission's
`$MU2EGRID_WFOUTSTAGE`; with it, summary output paths are absolute),
`--json PATH` (written atomically, and on failure too).

- It consults **no filesystem**. Under the direct backend the output
  copy runs inside the job, so a job can only exit 0 after its copies
  landed — the exit code is the complete success record. Checking
  files before the drain would race condor's evict-and-rerun, and
  counting them after is guessing: an empty condor history is reported
  as `unknown`, never inferred complete.
- No timeout and no acceptance threshold, both deliberate. A held
  cluster is waited on — patience is the caller's policy (`timeout 24h
  jobwait ...`) — and exit 0 means every job succeeded; a caller happy
  with 95% reads `ok`/`failed` out of the JSON, exactly as with
  `runlocal`.
- Condor history fades — jobs from ~2 weeks back are already gone from
  the mu2e schedds — so the JSON written at drain time is the durable
  per-job outcome record, not a cache of one.

### `push_file`

Publish one file that was built off the grid — a beam file assembled
from a run's ntuples, a hand-made auxiliary — to SAM with its parents,
through the same `pushOutput` call `runmu2e` makes for a job's outputs:
the file lands in the dataset path its name implies and is declared
with its parentage. Needs the ops environment plus `setup OfflineOps`
(that is what puts `pushOutput` on PATH); the `prodtools-write` MCP tool
`push_file(path, location, parents, run_as, confirm)` supplies both and
runs this as the requested identity.

```bash
muse setup ops && setup OfflineOps
push_file --file /exp/mu2e/data/users/$USER/beamkit/beamfiles/etc.oksuzian.G4blBeamBeam-bm.e470313.0.txt \
          --location scratch \
          --parent nts.oksuzian.G4blBeam.e470313.00000000.root \
          --parent nts.oksuzian.G4blBeam.e470313.00000001.root

# No parents (nothing in SAM produced it): third column becomes `none`
push_file --file ./etc.mu2e.SomeTable.MDC2025au.0.txt --location disk
```

Flags: `--file` (required; the basename IS the SAM name), `--location`
(required; `tape`, `disk` or `scratch` — the `pushOutput` actions;
`outstage` is a worker-side copy with no declare and is refused),
`--parent SAM_FILE` (repeat once per parent).

- Refused before anything is written, exit 2: a missing file; a name
  that is not a **six-field** Mu2e file name (five fields is a dataset
  name — `pushOutput` needs the sequencer); an owner in the name other
  than this identity's (`$USER`, with `mu2epro` publishing as `mu2e`);
  a parent that is not itself a file name; a name already in SAM (a
  file name is never reused). Everything else is `pushOutput`'s own
  exit code.
- It writes `output.txt` (one line: `<location> <abs path> <parents>`)
  and, when parents were given, `parents_list.txt`, in the current
  directory — run it in a scratch dir, not a checkout. The MCP tool does
  that for you and keeps the dir on failure so `pushOutput`'s log can be
  read.
- The source file is left in place after a successful push.

### `install_prodtools.sh` / `submissions_cron`

Operations scripts. `install_prodtools.sh` installs a versioned prodtools
release under `/cvmfs/mu2e.opensciencegrid.org/bin/prodtools/vX.Y.Z` from
the `Mu2e/prodtools` GitHub tag of that name and points `current` at it —
run it directly on `cvmfsmu2e@oasiscfs.fnal.gov`; propagation to workers
takes about an hour. `-n` is a dry run, `-t [DIR]` installs into a local
writable dir instead of touching CVMFS, and `--no-current` installs the
version without moving `current` — for a pre-release that campaigns pin
explicitly with `json2jobdef --prodtools-dir` before it becomes the
default. Production grid jobs run only these releases (section 7), so a
worker-side change is live in production once it is tagged, installed,
and pinned or made `current`; a self-owned smoke of unreleased code can
pin a checkout instead (`--prodtools-dir $PWD`, section 3).

```bash
./bin/install_prodtools.sh -n v3.3.0                 # check the tag and the path, change nothing
./bin/install_prodtools.sh --no-current v3.3.0-rc1   # publish for pinning, leave current alone
./bin/install_prodtools.sh v3.3.0                    # install and make it current
```
`submissions_cron` sets up a quiet Mu2e environment and runs
`submissions run` (the per-DB lock is taken inside `run` itself, not by
the cron wrapper) for mu2epro's crontab, appending output to a
`submissions-YYYYMMDD.log` beside the ledger DB. One tick drives the
recovery pass, the sliced-campaign top-up, and the draining tick. It
deliberately performs no token pre-check: the submitting steps
authenticate for themselves and fail loudly, and a gate there
false-negatives on mu2epro's own token path — which under `set -e`
turned every tick into a silent no-op. Token problems are reported,
never remediated. Not installed into any crontab by this repo — that is
a one-time operator step (section 11 `submissions`, wiki page
`2026-07-18-direct-recovery-loop`).

## 12. Troubleshooting

- `Missing required field: <name>` — the JSON entry lacks one of
  `fcl`, `dsconf`, `outloc`.
- `Exactly one of 'simjob_setup' and 'code' is required` — the entry
  set both keys, or neither; a cnf is built from a `/cvmfs` Musing
  setup script or a `muse tarball` code build, never both, never
  neither.
- `Please specify either --desc AND --dsconf, --dsconf only, or --index only`
  — json2jobdef entry selection is exactly one of those three forms.
- `json2jobdef: 'mu2e' not on PATH — art entries need a Musing (muse
  setup SimJob <tag> or source a Musing setup.sh)` — an art (non-g4bl)
  entry was built in a bare `muse setup ops` shell; source the entry's
  Musing first. g4bl entries never hit this check.
- `json2jobdef: g4bl entry missing required field: <name>` — a g4bl
  entry needs `desc`, `dsconf`, `outloc`, `g4bl_dir`, `main_input`,
  `events_per_job`, `njobs` (section 3).
- `json2jobdef: g4bl entry must not carry '<key>'` — an art-pipeline
  key (`fcl`, `simjob_setup`, `inloc`, ...) on a g4bl entry; g4bl is
  decoupled from Offline, so the key is refused rather than ignored.
- `json2jobdef: g4bl entry '<key>' must be a positive integer, got
  <value>` — `events_per_job`/`njobs` must be positive ints (not
  booleans, not strings).
- `json2jobdef: g4bl_params must be a dict of name -> value, got ...` /
  `g4bl_params name '<name>' is not a g4bl parameter name` /
  `g4bl_params must not set '<name>': the worker owns First_Event,
  Num_Events, histoFile, viewer` / `g4bl_params['<name>'] must be a
  string or number` — the entry's `g4bl_params` (section 3) is checked
  at the boundary; a worker-owned name would silently move every job's
  event range or output, so it is refused rather than overridden.
- `json2jobdef: g4bl_dir not found: <dir>` / `json2jobdef: main_input
  not found: <path>` — the deck directory (or the deck inside it) does
  not exist; both are checked before anything is built.
- `json2jobdef: --extend is not supported for g4bl entries (no SAM
  inputs to exclude)` — drop `--extend`; a g4bl cnf has no input list
  to diff against.
- `json2jobdef: --prod requires --enqueue (otherwise a bare --prod
  pushes the cnf to SAM and registers no campaign -- a silent no-op)`
  — add `--enqueue`. There is no `--jobdefs` alternative any more.
- `json2jobdef: --enqueue requires --prod (a campaign needs the cnf in
  SAM)` — `--enqueue` resolves the tarball from SAM, so the cnf must
  have been pushed first.
- `json2jobdef: --prodtools-dir requires --enqueue` — the release is a
  property of the campaign being registered; without `--enqueue` there
  is nothing to record it on.
- `prodtools_dir '<dir>' is not a prodtools release: missing bin/setup.sh,
  ...` / `prodtools_dir must be an absolute path` — the release dir
  (`--prodtools-dir`, or `submissions set-entry ... prodtools_dir`) is
  checked on the submit host, where cvmfs is mounted too: a tree without
  `bin/setup.sh`, `bin/runjob.sh` and `utils/runmu2e.py` would be a whole
  cluster of setup-phase exit 1s on the grid.
- `prodtools_dir '<dir>' predates the cvmfs worker bootstrap (its
  bin/runjob.sh does not read MU2EGRID_PRODTOOLS_DIR); publish a newer
  release and pin that` — releases up to v3.2.0 ship a `runjob.sh` that
  untars a dropbox tarball no submission ships any more. Until a newer
  release is installed (section 11) nothing can be enqueued; that is
  deliberate.
- `entry has no prodtools_dir: it predates the cvmfs worker bootstrap.
  Set one with submissions set-entry <campaign> prodtools_dir <dir>
  --include-open-rows` (prefixed `submit:` from a recovery, `json2jobdef:`
  at enqueue) — a ledger row from before releases were recorded cannot be
  resubmitted until it names one; the flag is what reaches the open rows.
- `json2jobdef: --prodtools-dir <dir> is not a cvmfs release; mu2epro
  campaigns run a published release under
  /cvmfs/mu2e.opensciencegrid.org/bin/prodtools only` — the dev-checkout
  tarball (section 3) is a self-account tool; as mu2epro, publish and pin
  a release.
- `prodtools_tar '<tar>' sha256 <a> does not match the entry's
  prodtools_ref <b> (... bytes now, ... at enqueue): the tarball changed
  under the campaign. Re-enqueue from the checkout` / `prodtools_tar
  '<tar>' no longer exists` (prefixed `submit:` from a slice or recovery,
  `json2jobdef:` at enqueue) — the dev tarball is digest-pinned to the
  campaign; a rebuilt, edited or deleted tar is refused rather than
  shipped with stale provenance. Enqueue a new campaign from the current
  checkout.
- Worker log `ERROR: MU2EGRID_PRODTOOLS_DIR is not set and no
  MU2EGRID_PRODTOOLS_TAR was shipped — this job was not submitted with a
  prodtools release` / `ERROR: <dir> is not a prodtools release on this
  worker` — `runjob.sh` exits 1 before any setup. The second form on a
  freshly published version usually means that worker's cvmfs catalog
  has not caught up; the recovery pass re-fires the index.
- Worker log `ERROR: both MU2EGRID_PRODTOOLS_DIR and MU2EGRID_PRODTOOLS_TAR
  are set` / `ERROR: tar xf <input>/<tar> failed` — the first cannot come
  from `jobsub_argv` (it emits exactly one); the second means the dropbox
  file did not land or is not a tar — check the tar under
  `prodtools-tarballs/` on the submit host still matches `prodtools_ref`.
- `json2jobdef: --slice-size requires --enqueue` — `--slice-size` only
  has meaning for the campaign `--enqueue` registers.
- `json2jobdef: inloc must be one of tape, disk, scratch, resilient,
  stash, none or 'dir:/<absolute path>', got '<value>'` — a config
  typo, refused before the cnf is built (same validator fires on
  `submissions set-entry`, prefixed `submissions:` there instead).
  A misspelled `inloc` does NOT fail at runtime — it silently falls
  through to SAM — which is why it is refused at the boundary.
- `code must be an absolute path, got '<value>'` — the `code` entry
  key (or `submissions set-entry ... code ...`) needs an absolute
  path: the submit host and the local runner resolve it from different
  working directories, so a relative path would silently mean
  different files to each.
- `code tarball is not readable: <path>` / `code tarball is not a
  bzip2-compressed tar archive: <path> (<reason>)` / `code tarball has
  no Code/setup.sh: <path> — build it with muse tarball` —
  `json2jobdef`/`jobdef --code` validate the code tarball before
  building anything, so a broken build costs one command instead of a
  thousand grid jobs. The last one is what a hand-tarred Muse work
  directory produces — only `muse tarball` writes `Code/setup.sh`.
- `json2jobdef: code tarball does not match the cnf — no campaign
  created` — the enqueue gate re-hashes the entry's `code` tarball and
  it no longer matches the cnf's `code_ref`; the tarball was rebuilt or
  replaced since the cnf was made. Rebuild the cnf, or point the entry
  back at the original tarball. The same gate also refuses when the
  tarball named by the entry no longer exists at all, or when the
  entry and the cnf disagree about code mode (one has `code`/`code_ref`
  and the other doesn't) — both are reasons to keep a `--prod` code
  tarball on a durable path (section 3) rather than scratch. This gate
  is not enqueue-only — the identical check runs again immediately
  before every submit (cron-fed slice, direct `--first`/`--num`, or
  `submissions resubmit` recovery), so `input pre-flight FAILED ... —
  refusing to submit` with a `code_mismatch`/`missing` problem is the
  same message surfacing at submit time instead of enqueue time.
- ``json2jobdef: outloc['<pattern>'] must be one of tape, disk, scratch,
  outstage, got '<value>'`` — a misspelled output location, refused
  before the cnf is built. Unlike a bad `inloc`, a bad `outloc` would
  have reached pushOutput on the worker and failed there, after the job
  had already run.
- `json2jobdef: outloc must be a dictionary of dataset pattern ->
  location, got '<value>'` — `outloc` is a map, e.g.
  `{"*.art": "disk"}`, not a bare string.
- `json2jobdef: outstage outputs are not declared to SAM, so campaign
  verification cannot see them and every slice would recover forever. An
  outstage entry cannot be enqueued — submit it by hand.` — drop
  `--enqueue` (and `--prod`) for an outstage entry, or change `outloc`
  to a declared location if you did want a campaign.
- `<N> of <M> entries were SKIPPED and no campaign exists for them`
  (exit 2) — a bulk `--dsconf` run dropped entries. The listed ones
  need fixing and re-running individually with `--desc --dsconf`; the
  others are already done.
- `njobs=N exceeds the M jobs supported by the input file list` — the
  declared `njobs` is larger than `ceil(nfiles / merge_factor)`; fix
  `njobs` or the input selection.
- `Error: input_pattern requires generic_tarball: true (a draining entry
  has no fixed job count)` — a draining config must also set
  `"generic_tarball": true`; an entry cannot claim both an input
  pattern and a fixed index window.
- `outputs dataset glob '<glob>' matches ...` — a draining entry's output
  glob also matches its input pattern; make the glob tier-specific
  (`mcs.*.art`, never `*.art`).
- `contains unsubstituted placeholder` (from jobfcl / the build-time
  guard) — an `outputs.*.fileName` still carries a literal
  `description`/`owner`/`version`/`sequencer` token after substitution;
  add an explicit per-output `fcl_overrides` entry (typical for suffixed
  outputs like `{desc}-CH`).
- `window [F, F+M) exceeds cnf capacity N` — a `firstjob` window runs past
  a closed cnf's `tbs.njobs`. Only open-ended cnfs (capacity 0) accept any
  window.
- `--indices takes absolute cnf indices and cannot be combined with a
  windowed entry (firstjob=F); drop firstjob ...` — drop `firstjob` from
  the JSON config entry before recovering with `--indices`; the values
  are already absolute.
- `Could not locate file: <name>` — SAM has no location for an input
  file; check the entry's `inloc` against where the files actually live
  (`samweb locate-file <name>`).
- `=== output validation FAILED (rc=1) — outputs will not be pushed; the
  log will be ===`, preceded by `BAD <file> {'<tree>': (n, first, last)}`
  and ROOT's `R__unzip` / `TBasket::Streamer` messages — an output could
  not be read back entry by entry (section 7). The data is not pushed;
  the recovery pass re-runs the index. If the same index fails the same
  way on a different node, the input, not the worker, is corrupt: run
  the validator on the input file.
- `Error: validate_outputs must be true or false, got '<value>'` — the
  entry key is a JSON boolean, not a string.
- `Error: MU2EGRID_JOBDEF is not set. runmu2e runs only as the
  direct-backend worker ...` — `runmu2e` was invoked outside a
  direct-backend job. To run a cnf's jobs locally use `runlocal`
  (section 11); to smoke the worker itself, set the direct-mode
  environment by hand from a dry-run's ops JSON (section 7).
- `runlocal: --timeout must be 0 (no limit) or positive` / `runlocal:
  --json directory does not exist: <dir>` — both are argument checks
  that fire before any job starts, so a typo costs nothing.
- `submissions run`: `row N: no cluster id recorded — cannot drain-check;
  update the row manually` — the ledger row has no cluster to query;
  `submissions run` will not guess one.
- `submissions run`: `row N: HELD jobs in cluster C — human decision
  needed (release or rm); loop will not act` — the loop never releases or
  removes held jobs; resolve with `condor_release`/`condor_rm` (or
  `jobsub_rm`) yourself, then re-run `submissions run`.
- `another submissions run holds <path>/submissions.lock — exiting` —
  an overlapping mutating invocation (manual `run`/`resubmit`/`pause`/
  `resume`/`cancel` racing the cron, or two cron ticks overlapping); let
  the first one finish, then retry.
- `submissions: no ledger row <N> in <db>` — `resubmit` was given a
  row id that doesn't exist in the target DB; check `submissions
  status` (or pass `--db`/`--mine` if you meant a different ledger).
- `submissions: refusing — row <N> (state=...) already covers part of
  this selection for <tarball>` — `resubmit`'s selection overlaps an
  unsettled row for the same tarball. Check `jobsub_q` yourself, then
  `submissions reconcile <N>` if the window is genuinely free — never
  resubmit past this without checking, since deterministic payloads mean
  live work gets duplicated, not just wasted.
- `submissions: row <N> is a draining (file-keyed) row — use --files,
  not --indices` / `submissions: row <N> is an index row — use
  --indices, not --files` — `resubmit`'s selector must match the row's
  kind.
- `submissions: campaign N: rows <ids> are still 'submitting' — a
  jobsub_submit may be in flight. Check jobsub_q and `submissions
  reconcile <id>` them first; nothing was closed` — `cancel
  --close-rows` refuses to close anything while a window is reserved
  but not yet attached to a cluster. Reconcile the named rows once
  jobsub_q confirms the window is free, then re-run the cancel.
- `submissions: campaign N: cannot go cancelled -> cancelled` — bare
  `cancel` on an already-cancelled campaign. If what you actually want
  is to stop its open rows from being recovered, that is `submissions
  cancel N --close-rows`, which accepts an already-cancelled campaign.
- `active campaign N already exists for <tarball>` / `paused campaign N
  already exists for <tarball>` — `--enqueue` refuses a second
  active-or-paused campaign for the same tarball. Use `submissions
  cancel <ID>` on the existing one, ONLY — do not pause it and then
  enqueue a replacement; a paused campaign still owns its index space,
  so a paused-then-enqueued pair would double-feed the same indices,
  and the guard refuses a paused tarball for exactly that reason. After
  `submissions cancel <ID>`, the new campaign's cursor starts at 0 with
  no memory of what the cancelled one already fed — check `submissions
  status` (or the ledger directly) for that tarball before
  re-enqueueing, so you don't resubmit indices already covered.
- `campaign N: ledger row R already covers indices in this slice — PAUSED
  (crash-window suspected; check jobsub_q, then submissions reconcile R
  and submissions resume N)` — top-up found a ledger row (`R`) whose
  indices already fall inside the campaign's next slice window, meaning
  a prior submission likely succeeded but its cursor advance or ledger
  write was lost to a crash. Check `jobsub_q` yourself to confirm the
  window is genuinely free (a `jobsub_submit` that exited non-zero can
  still have created a cluster), then `submissions reconcile R` to close
  the blocking row and `submissions resume N` to restart the campaign.
  Do not resume without reconciling first — the same row keeps
  overlapping and the very next tick re-pauses the campaign. If row `R`
  is not in a reconcilable state (`failed`/`submitting`), the message
  instead says to reconcile the campaign cursor by hand before
  resuming.
- `MU2E_MAX_QUEUED is not an integer: '<value>'` — the env var must
  parse as an int; unset it or fix the value, or pass `--max-queued`
  directly to override it for one run.
- `latestDatasets: --superseded cannot be combined with --emit or
  --skip-produced` — `--superseded` is a lister-mode-only listing; drop
  it to use `--emit`/`--skip-produced`, or drop those to list superseded
  datasets.
- `latestDatasets: --latest-by time: SAM has no creation date for:
  <names>` — a contended description (2+ dsconf versions) has a member
  with no SAM definition creation date; `--latest-by time` fails loud
  rather than silently falling back to dsconf order, which would answer
  a time-ordering question with a lexicographic result.

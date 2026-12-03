# Wiki Log

Append-only. Format: `## [YYYY-MM-DD] <operation> | <title>`
Recent entries: `grep "^## \[" log.md | tail -10`

---

## [2026-05-22] ingest | MDC2025ap RPCExternal chain (non-Physical RPC at MDC2025)
Pages written: 2026-05-22-mdc2025ap-rpcexternal-chain
Pages updated: index.md
Raw: raw/2026-05-22-mdc2025ap-rpcexternal-chain.md
Reason: added single `RPCExternal` entry to `data/mdc2025/resampler_beam.json` at MDC2025ap to produce `dts.mu2e.RPCExternal.MDC2025ap.art` — the MDC2025 analog of `dts.mu2e.RPCExternal.MDC2020aw.art`. MDC2025 previously shipped only Physical RPC variants. Records the `PiTargetFilt → PiMinusFilter` rename insight and the partial-PS-off vs full DS-off geom distinction.

## [2026-05-23] update | 2026-05-22-mdc2025ap-rpcexternal-chain (local smoke passed)
Reason: `mu2e -c cnf.mu2e.RPCExternal.MDC2025ap.0.fcl -n 5` exited status 0 against real xroot `sim.mu2e.PiMinusFilter.MDC2025ac.001430_00000005.art` input; CPU 33 s, VmPeak 2.57 GB. PrimaryFilter rejected all 5 events (expected low-stats prescale, matches Run1Bak `-n ≥ 5` convention). Entry confirmed wireable end-to-end; ready for production push.


## [2026-04-21] init | Mu2e prodtools operational knowledge

## [2026-04-21] lint | 0 errors, 0 warnings, 1 info
Report: [[lint-2026-04-21]]
Fixed: none (nothing to fix; wiki is freshly initialized)

## [2026-04-21] ingest | PBI sequence implementation (conversational)
Pages written: 2026-04-21-extend-jobdef-per-index-overrides, pbi-sequence-workflow
Pages updated: index.md, overview.md
Raw: raw/2026-04-21-pbi-sequence-implementation.md

## [2026-04-21] update | pbi-sequence-workflow (post-test findings)
Reason: end-to-end test surfaced six gotchas (path doubling, SAM vs local, PBISequence pset validator rejects 3 params, -n injects maxEvents, NoPrimary.fcl missing surfaceStepTag, output filename hardcoded in NoPrimary.fcl) plus one Offline-side blocker (CompressDetStepMCs ProductNotFound on SurfaceStep — not fixable from prodtools).
Source: in-session test runs on 2026-04-21 in /tmp/pbi_test.*

## [2026-04-21] update | pbi-sequence-workflow (MDC2025ai resolves blocker)
Reason: switching simjob_setup from MDC2025ac to MDC2025ai resolved both Offline-side issues (newer NoPrimary.fcl adds surfaceStepTag + genCounter to PrimaryPath). End-to-end test now passes: 1000 events processed, 202KB dts.mu2e.PBINormal_33344.MDC2025ai.00.art written, art exit status 0. pbi_sequence.json default dsconf updated to MDC2025ai.
Source: in-session test run 2026-04-21 in /tmp/pbi_test.VCZk

## [2026-04-21] ingest | Fold PBI sequence generation into json2jobdef
Pages written: 2026-04-21-fold-pbi-into-json2jobdef
Pages updated: pbi-sequence-workflow, index.md
Reason: refactor removed utils/pbi_sequence.py + bin/gen_pbi_sequence; all PBI work now flows through json2jobdef via new split_lines input_data shape. Verified end-to-end; unit tests 160/160 pass.

## [2026-04-21] update | pbi-sequence-workflow + fold-pbi-into-json2jobdef (Mu2e-standard chunk sequencers)
Reason: chunk filenames were `.NN.txt` producing non-standard outputs like `...00.art`. Updated to `<RRRRRR>_<SSSSSSSS>` sequencer (e.g. `001430_00000000.txt`) plus auto-injected `sequencer_from_index: True`, so outputs now follow Mu2e convention (`dts.mu2e.PBINormal_33344.MDC2025ai.001430_00000000.art`). Verified: index 0 → `001430_00000000.art`, index 25 → `001430_00000025.art`, mu2e exit 0 on both.
Source: in-session test run 2026-04-21 in /tmp/pbi_seq.*

## [2026-04-21] ingest | Literal input_data shape + inloc: literal + PBISequence runNumber sequencer
Pages written: input-data-literal-shape
Pages updated: pbi-sequence-workflow (literal is now the primary documented path), index.md
Reason: three-part extension to support cvmfs-resident inputs without SAM or staging: (1) new input_data shape `{"literal": true}` in json2jobdef, (2) new `literal` inloc mode in jobfcl that passes paths through verbatim, (3) jobfcl.sequencer() now recognizes `source.runNumber` (PBISequence's run key) as a short-circuit to avoid parsing non-Mu2e-named inputs. Verified end-to-end: 25,438 events, 2.5 MB art file, exit 0. Unit tests 160/160 pass. Also pushed to production SAM successfully via /mu2epro-run with --pushout.

## [2026-04-21] update | input-data-literal-shape (short form is canonical)
Reason: added auto-detection by absolute-path key in json2jobdef — `"input_data": {"/cvmfs/.../f.txt": 1}` is now the canonical literal shape. The explicit `{"literal": true}` form remains accepted for backward compat / clarity. Rule: a key starting with "/" triggers literal mode; SAM dataset names never start with "/" so the disambiguation is unambiguous. Mixing literal and non-literal keys in one input_data raises an explicit error.
Source: in-session refactor 2026-04-21, verified with unit tests (160/160) and end-to-end run in /tmp/pbi_short.*

## [2026-04-22] update | chunk_mode hardening (post-review)
Reason: code review of the chunk_mode abstraction surfaced four issues. All addressed: (1) `sed` extraction in prod_utils.process_jobdef now uses shlex.quote for paths (cvmfs-safe today, but future configs could contain shell-unsafe chars); (2) json2jobdef._configure_chunk_mode rejects chunk_lines < 1 with a clear error; (3) PBISequence branch in jobdef.py now requires inputs OR chunk_mode — prevents submit-time misconfig from surfacing as fileNames:@nil at mu2e time; (4) new TestConfigureChunkMode class in test/test_unit.py, 9 tests. Also fixed defensive isinstance(chunk_mode, dict) check so pre-existing stash test's MagicMock mocking pattern doesn't trip the new code path. Unit suite now 181/181.
Updated: input-data-chunk-mode.

## [2026-04-22] ingest | chunk_mode (on-the-fly chunking at grid)
Pages written: input-data-chunk-mode
Pages updated: pbi-sequence-workflow (chunk_mode is now canonical; dir: + split_lines relegated to alternatives), index.md
Reason: new input_data shape `{<cvmfs-path>: {"chunk_lines": N}}`. At submit, json2jobdef counts lines, sets njobs=ceil(lines/N), stores `tbs.chunk_mode={source,lines,local_filename}` in jobpars. At grid runtime, runmu2e reads chunk_mode, runs sed to extract the per-job slice to `chunk.txt`, mu2e reads it. No chunk staging, full N-way parallelism. Verified end-to-end locally: job index 5 extracted lines 5001-6000, produced dts.mu2e.PBINormal_33344.MDC2025ai.001430_00000005.art with 1000 events, art exit 0. Unit tests 172/172 pass. Implementation: json2jobdef._configure_chunk_mode helper + new 'chunk' job_type in determine_job_type (skip --inputs / --merge-factor), jobdef.py tbs pass-through, prod_utils.process_jobdef runtime sed extraction. PBISequence validation_rules relaxed: inputs+merge_factor now allowed not required. fname index gotcha documented: field [4] is job index (e.g. `etc.mu2e.index.000.0000005.txt` → index 5).
Source: in-session implementation + test 2026-04-22 in /tmp/pbi_chunk_run.*

## [2026-04-22] update | push_data API: `track_parents` bool instead of `inloc` string
Reason: initial fix passed `inloc` kwarg through push_data and checked `inloc.startswith('dir:')` inside. Cleaner: push_data takes `track_parents: bool`; runmu2e computes the policy from inloc at the call site. Keeps push_data reusable and free of inloc-specific knowledge. 172/172 unit tests still pass. input-data-dir-shape updated to reflect the new API.
Source: post-review refactor 2026-04-22

## [2026-04-22] update | push_data handles dir: inloc parent tracking
Reason: first real POMS grid run against iMDC2025-025 (v1.8.0 on cvmfs) succeeded in mu2e execution (25,438 events, art file produced) but pushOutput failed with `printJson --parents parents_list.txt <art> returned non-zero exit status 25` → `KeyError: 'checksum'` in pushOutput.copyFile. Root cause: for `inloc: dir:<path>` jobs, infiles are cvmfs paths that aren't SAM-registered; `printJson --parents` can't resolve them; metadata dict never gets 'checksum' populated. Fix: prod_utils.process_jobdef now returns inloc as 5th tuple element; push_data accepts inloc kwarg and writes `none` in output.txt third column (instead of `parents_list.txt`) when inloc starts with `dir:`. runmu2e updated to unpack and pass inloc through. Verified: 172/172 unit tests still pass. Wiki page input-data-dir-shape updated with a new "Output parent tracking" section.
Source: in-session fix 2026-04-22 diagnosing grid job `27819857.0@jobsub05.fnal.gov` stderr

## [2026-04-21] update | pbi-sequence-workflow (production push via POMS map 025)
Reason: first real --prod invocation landing in the production manager's poms_map/ directory. Pushed cnf.mu2e.PBINormal_33344.MDC2025ai.0.tar + cnf.mu2e.PBIPathological_33344.MDC2025ai.0.tar to /pnfs/mu2e/persistent/..., wrote /exp/mu2e/app/users/mu2epro/production_manager/poms_map/MDC2025-025.json (2-entry map), mkidxdef --prod created SAM index definition iMDC2025-025. POMS will discover iMDC2025-025 on its next scan and dispatch both PBI Normal + Pathological jobs using the dir:/cvmfs/.../DataFiles/PBI/ inloc. Also confirmed: --prod handles "already-exists" tarball gracefully (pushes without error when SAM already has that filename).
Source: in-session --prod run 2026-04-21 in /tmp/mu2epro_run.*

## [2026-04-21] update | pbi-sequence-workflow (end-to-end via runmu2e + SAM pull)
Reason: proved full production chain — mu2epro pushes tarball via json2jobdef --pushout, then (in a clean shell, no pre-SimJob setup) runmu2e pulls it from SAM via mdh copy-file, generates FCL, runs mu2e, produces 25,438-event art file. Captured the hand-written jobdefs_list.json pattern for SAM-pull, the --nevts -1 requirement (mu2e -n <N> injects source.maxEvents which PBISequence rejects), and the /mu2epro-run harness gotcha (pre-sourced SimJob collides with runmu2e's internal source). Also removed v.0 was retired manually by production team and re-pushed with the `dir:` form.
Source: in-session test runs 2026-04-21 in /tmp/mu2epro_run.zK13mB

## [2026-04-21] update | prod_utils uses `file` protocol for dir: inloc
Reason: runmu2e's runtime path hardcoded protocol=`root` (xroot). xroot rewriting in jobfcl only handles /pnfs paths; for cvmfs paths delivered via `dir:<path>` inloc, this raised "root protocol requested but a file pathname does not start with /pnfs". Fix: pick `proto = 'file' if inloc.startswith('dir:') else 'root'` in prod_utils.process_jobdef. Verified end-to-end — runmu2e --dry-run now generates correct FCL with direct cvmfs path. Unit tests 172/172 pass.
Updated: input-data-dir-shape.

## [2026-04-21] update | removed `literal` inloc in favor of existing `dir:` mode
Pages deleted: input-data-literal-shape
Pages written: input-data-dir-shape
Pages updated: pbi-sequence-workflow, index.md
Reason: in review it became clear that jobfcl's pre-existing `dir:<path>` inloc already handles our case (cvmfs-resident inputs). The `literal` mode I added duplicated functionality without earning its keep — the only case it won (inputs from multiple distinct directories in one input_data) has no real use today. Removed: `inloc: "literal"` branch in jobfcl._locate_file, absolute-path detection in json2jobdef._create_inputs_file, `{"literal": true}` handling in calculate_merge_factor. Replaced: a small dispatch in json2jobdef that writes input_data keys verbatim when `inloc.startswith('dir:')`. Kept: the `source.runNumber` sequencer short-circuit in jobfcl (orthogonal fix, still needed for PBISequence). PBI config now uses `"inloc": "dir:/cvmfs/.../PBI/"` + basename keys. End-to-end verified: 25,438 events, exit 0, correct output filename. Unit tests 160/160 pass.
Source: in-session revert 2026-04-21 in /tmp/pbi_dir.*

## [2026-04-22] lint | 0 errors, 2 warnings, 3 info
Report: [[lint-2026-04-22]]
Fixed: (A) dropped two stale Open Questions from overview.md + refreshed Current Understanding to reflect chunk_mode as canonical; (C) added [[input-data-chunk-mode]] cross-link in input-data-dir-shape.md Related section. Deferred: (B) raw-slug ambiguity — left as convention debate; (D) index annotation — ADR entry still accurate for the decision recorded.

## [2026-04-24] ingest | Mu2e/aitools skills + MCP READMEs
Source: https://github.com/Mu2e/aitools (fetched 2026-04-24, 22 commits upstream). Pulled: skills/finding-data-metacat, skills/coding-with-metacat, mcp/metacat/README, mcp/sim-epochs/README. Synthesized as [[metacat-reference]] — prodtools-focused cheatsheet covering samweb→metacat CLI translation, MQL patterns, Python API snippets, read-only safety default, and install steps for metacat + sim-epochs MCP servers. Raw snapshot at [[2026-04-24-mu2e-aitools-skills]]. Skipped: SAM skill (internal knowledge), query-engine skill (not prodtools concern), building-* skills, dqm/code-index MCPs.

## [2026-04-24] update | mix stage-2 push + POMS completion + event_id_per_index verified
Production push of `cnf.mu2e.PBI{Normal,Pathological}_33344Mix1BB.MDC2025ai_best_v1_3.0.tar` completed via `/mu2epro-run` with `--prod`; POMS map `MDC2025-025.json` extended in place (4 jobdef tarballs, 104 jobs total); SAM index `iMDC2025-025` recreated. Grid turnaround ~1 hour (cnf declared 05:00 UTC → dig datasets 06:00 UTC). All 52 mix jobs succeeded on first dispatch. Sample file metadata confirms `event_id_per_index` produced globally unique `(run, subrun, event)` tuples as designed — index 21 → (1430, 21, 21001..22000), matching the offset+step*index formula. Updated [[pbi-sequence-workflow]] Stage 2 → "Production push / POMS run" subsection.

## [2026-04-24] commission | metacat-readonly MCP server
Installed `Mu2e/aitools/mcp/metacat` under `muse_050125/aitools/`. Venv requires Python 3.10+ (Mu2e ops env; system py3.9 fails `mcp>=1.2.0`). Registered project-level via new `.mcp.json` + `.claude/settings.json enabledMcpjsonServers: ["metacat-readonly"]`. All 4 tools (`discover_datasets`, `get_dataset_details`, `query_dataset_files`, `get_server_info`) verified against live metacat on 2026-04-24. Schema quirk noted: `sort_by` limited to fixed short-name set (not arbitrary metadata keys). Updated [[metacat-reference]] with commissioned status + install recipe + schema quirks.

## [2026-04-24] lint | 0 errors, 4 warnings, 4 info
Report: [[lint-2026-04-24]]
Inventory: 8 pages, 2 raw sources, 11 distinct wikilinks. Warnings: (1) raw-slug ambiguity recurring — `[[2026-04-21-pbi-sequence-implementation]]` + `[[2026-04-24-mu2e-aitools-skills]]` resolve only in `raw/`, deferred per [[lint-2026-04-22]]; (2) [[lint-2026-04-22]] orphan — closed by today's lint referencing it; (3) [[metacat-reference]] orphan — only inbound from index.md and raw, no cross-link from [[pbi-sequence-workflow]] Stage 2 despite shared subject; (4) stale claim in `overview.md` Open Questions about chunk_mode scale — N=52 successful run on 2026-04-22 contradicts the framing. Info: raw-frontmatter convention not formalized; `Campaigns`/`Incidents` index sections still empty; `pbi-sequence-workflow ↔ metacat-reference` cross-link gap; lint-chain hygiene noted. Fixed: none yet — awaiting user confirmation on which warnings to apply.

## [2026-04-25] update | pbi-sequence-workflow Stage 3 reco verified end-to-end
Reason: added Stage 3 (`dig → mcs`) reco entry to `data/mdc2025/reco.json` matching the ag pattern (`tarball_append: "-reco"`, array cross-product). 1-event smoke test on PBINormal index 0 passed (exit 0, all reco modules KKDe/Dmu/Ue/Umu + helix + calo + crv ran with Visited=1 Passed=1; 568 KB mcs output preserving the per-index sequencer `001430_00000021`). Per-index event chain `dig→mcs` confirmed: index 21 → events 21001..22000 carry through. Non-obvious gotcha surfaced: reco.json entries need explicit `services.DbService.{purpose,version}` overrides or jobs fail at `ProtonBunchTimeFromStrawDigis` with `EMPTY -1/-1/-1` calibration set; existing af/ag entries lack these, possibly never smoke-tested locally — flagged in workflow page as open question. PBIPathological smoke + production push pending.
Source: in-session test 2026-04-25 under `oksuzian` user; tarballs in repo root.

## [2026-04-25] update | pbi-sequence-workflow Stage 3 PBIPathological smoke verified
Reason: second of two PBI flavors confirmed working — `dig.mu2e.PBIPathological_33344Mix1BB.MDC2025ai_best_v1_3.art` index 0 reco passes (exit 0, all modules Visited=1 Passed=1, CPU 1.55s, VmPeak 1.98 GB). Both PBI flavors validated locally under MDC2025ai env. Stage 3 section in [[pbi-sequence-workflow]] updated with Pathological smoke result. Production push (`/mu2epro-run --prod`) is the only remaining step.
Source: in-session test 2026-04-25.

## [2026-04-25] update | pbi-sequence-workflow Stage 3 reco production push complete
Reason: `/mu2epro-run MDC2025ai json2jobdef --json data/mdc2025/reco.json --dsconf MDC2025ai_best_v1_3 --prod --jobdefs MDC2025-026.json` completed at 11:24 UTC. Both reco tarballs (`cnf.mu2e.PBI{Normal,Pathological}_33344Mix1BB-reco.MDC2025ai_best_v1_3.0.tar`) SAM-declared and copied to `/pnfs/.../phy-etc/cnf/mu2e/PBI*Mix1BB-reco/MDC2025ai_best_v1_3/tar/...`. New POMS map `MDC2025-026.json` (52 jobs total, 26 per flavor); SAM index `iMDC2025-026` def_id 218067 declared. POMS scan will pick up the 52 reco jobs next pass. Expected mcs outputs: `mcs.mu2e.PBI{Normal,Pathological}_33344Mix1BB.MDC2025ai_best_v1_3.art` (26 files each) + sibling logs. Full PBI chain (dts → dig → mcs) now in production.
Source: /mu2epro-run skill output 2026-04-25 06:24 CDT; verified via `samweb list-files` + `samweb describe-definition iMDC2025-026`.

## [2026-04-25] update | pbi-sequence-workflow Stage 3 push remediation (POMS map convention)
Reason: initial Stage 3 push targeted a fresh `MDC2025-026.json` — wrong; PBI chain stages 1+2 already in `MDC2025-025`, the convention is extend-in-place. Remediated by re-running `json2jobdef --prod --jobdefs MDC2025-025.json` (tarballs already in SAM, pushOutput no-op; entries appended). `MDC2025-025.json` now 6 entries / 156 jobs total (Stage 1 × 2 + Stage 2 × 2 + Stage 3 × 2). `iMDC2025-025` regenerated by `mkidxdef --prod`, def_id 218087, dimension `dh.sequencer < 0000156`. Orphan `MDC2025-026.json` map file and `iMDC2025-026` SAM index deleted. Saved feedback memory `feedback_extend_existing_poms_map.md` so the convention is auto-loaded next session. samweb-CLI quirk noted: `delete-definition iMDC2025-026` hit `RecursionError` under ksu mu2epro from one shell, succeeded from another — root cause not investigated.
Source: in-session 2026-04-25 ~11:53 UTC.

## [2026-04-25] commission | poms-push skill
Drafted `.claude/commands/poms-push.md` to codify the extend-vs-allocate POMS map decision (the convention I broke earlier today by allocating MDC2025-026 instead of extending 025). Behavior: read JSON config + dsconf, derive workflow pattern by stripping known stage suffixes (Mix1BB, -reco, Triggered, etc.) and taking longest common prefix across entries; scan `^MDC2025-\d{3}\.json$` (filter excludes -test/-tes/-MDS3c variants in one regex), count matching tarballs in each; print recommended `/mu2epro-run` invocation and stop (does NOT push — production gate stays in /mu2epro-run). Validated on canonical case `data/mdc2025/reco.json --dsconf MDC2025ai_best_v1_3 MDC2025ai`: derived pattern PBI, found 6 matching tarballs in MDC2025-025, decided "extend in place" — exactly the post-remediation correct answer. Skill is registered and visible in the skill list. Convention is now triple-anchored: memory `feedback_extend_existing_poms_map.md` (auto-loaded), wiki Stage 3 "Process note" (queryable rationale), `/poms-push` skill (executable enforcement at decision time).
Source: in-session 2026-04-25 ~12:10 UTC.

## [2026-04-25] update | listNewDatasets gains --completeness flag with auto-rebuild
Reason: completeness questions previously required pomsMonitor (campaign-scoped) or manual `jobquery --njobs`/`samweb count-files` per dataset. Added `--completeness` to `listNewDatasets` that joins against the existing pomsMonitor SQLite DB (`<repo>/poms_data.db`) and prints `<actual>/<expected>` per row. Includes auto-rebuild: cheap mtime check against POMS map files in lookback window; if any map newer than DB, run `build_db(since=now-days)` to refresh only changed entries. `--no-rebuild` opts out. Verified end-to-end on the freshly-completed PBI Stage 3 mcs datasets — both 26/26 complete; fast path (DB fresh) sub-second; rebuild path ~190s for the one stale map. Quirk: requires `pyenv ana` post `muse setup ops` for SQLAlchemy import — saved as `reference_pyenv_ana_for_db.md` memory.
Source: in-session 2026-04-25 ~12:30 UTC.

## [2026-04-25] update | pbi-sequence-workflow Stage 3 reco completed in production
Reason: POMS dispatched and completed all 52 PBI reco jobs (Normal + Pathological, 26 each) within ~30 minutes of the SAM index recreation. Verified via `listNewDatasets --completeness`: both mcs datasets show 26/26. Sibling log datasets also landed. Full PBI chain (dts → dig → mcs) end-to-end in production with globally-unique (run, subrun, event) tuples preserved.
Source: listNewDatasets query 2026-04-25 ~12:30 UTC.

## [2026-04-25] update | bin wrappers guard SQLAlchemy import
Reason: cryptic ModuleNotFoundError tracebacks turned into clear "Run pyenv ana" message at startup. Added to `bin/pomsMonitor`, `bin/list_no_child_datasets`, `bin/pomsMonitorWeb` (also guards Flask) — exit 2 on missing module. `bin/listNewDatasets` (via `utils/listNewDatasets.py`) checks only when `--completeness` is requested and degrades softly: prints warning, disables completeness column, runs the rest. Verified both modes by running each wrapper in `env -i` shell with only `muse setup ops` (no `pyenv ana`). Memory `reference_pyenv_ana_for_db.md` updated to describe the new clear symptom.
Source: in-session 2026-04-25 ~12:50 UTC.

## [2026-04-25] commission | recent-datasets skill
Drafted `.claude/commands/recent-datasets.md` to wrap `bin/listNewDatasets --completeness` with the right env (Mu2e setup + `pyenv ana` for SQLAlchemy + `python3` not `bash`) and sensible defaults (`--days 1`, completeness on). Also filters the noisy db_builder rebuild trace lines (`Skipping logparser ...`, `Loaded N job definitions`, `Discovered and cached ...`, etc.) so output is just the dataset table — keeps real signals (DB stale messages, warnings, custom-query echo) intact. Encodes three frictions hit during this session: wrong invocation (bash vs python3), forgot pyenv ana, forgot --completeness. Verified pipeline produces clean table on PBI mcs query (both 26/26).
Source: in-session 2026-04-25 ~13:00 UTC.

## [2026-04-27] commission | parallel-audit skill
Drafted `.claude/commands/parallel-audit.md` to encode the "fan out N Explore agents on non-overlapping slices, then synthesize" pattern. Inspired by Hermes Agent's `software-development/subagent-driven-development` skill (NousResearch/hermes-agent). Behavior: parse `<topic> [--agents N]` (default 4, clamp [2,6]); pick non-overlapping slicing dimension (by directory / concern / layer / risk); spawn all agents in a single tool-call message; synthesize returns into prioritized punch list with [critical|high|medium|low] tags and file:line citations. Dedupes findings (multi-agent mentions = higher confidence). Default Mu2e 4-cut documented in skill: `utils+bin code quality / CLI ergonomics+EXAMPLES drift / DB+JSON / tests+repo hygiene` — the cut already validated by today's deep-review run. Read-only by design; agents do not edit. Skill registered and visible in skill list.
Source: in-session 2026-04-27 ~14:00 UTC, after Hermes Agent comparison + earlier 4-agent prodtools audit.

## [2026-04-27] update | repo hygiene + Mu2eFilename consolidation
Reason: multiple noise files at repo root (`os`, `sys` PostScript blobs ~8MB each, `test2/`, `test_runmu2e/`, `test_reco/`, `prompts*.txt`, `momentum_resolution_*.png`, `MDC*-test.json`, `mu2e_common.gdml`) cluttering `git status`; duplicate `Mu2eFilename` class in `utils/job_common.py:15` and `utils/datasetFileList.py:21`. Added 11 root-anchored entries to `.gitignore` (untracked count dropped ~50→~30). Removed local `Mu2eFilename` from `datasetFileList.py`, added `relpathname()` (SHA256 hash subdir, byte-identical to old) to canonical class in `job_common.py`. Existing 13 unit tests across `TestMu2eFilename` (8) and `TestDatasetFileListFilename` (5) became regression tests for the merge — full suite 181/181 passing. Caveat: canonical class enforces 6+ dot-separated fields and raises `ValueError`; old local class was lenient. Safe in current call site (`f` from samweb is always well-formed) but flagged for downstream callers.
Source: in-session 2026-04-27 ~13:30 UTC.

## [2026-04-27] update | ~/.claude moved to /exp/mu2e/app
Reason: `/nashome` is at 93% capacity; `~/.claude` was 16M and growing. `~/.claude` is now a symlink to `/exp/mu2e/app/users/oksuzian/.claude` (cephfs, 334G free). Live session writes to `history.jsonl` continued through the symlink without disruption. Memory paths in MEMORY.md still resolve (the project memory key `-exp-mu2e-app-users-oksuzian-muse-050125-prodtools` is unchanged). Watch for any I/O lag on cephfs — small JSONL appends are the worst case but no symptoms so far.
Source: in-session 2026-04-27 ~13:45 UTC.

## [2026-04-28] update | g4bl tarball pushed to production SAM
First g4bl tarball declared in production SAM via `pushOutput`. Hand-built `cnf.mu2e.G4blPOT.TESTaa.0.tar` (625KB, contains `jobpars.json` + `work/Mu2E.in` + `work/Geometry/*.txt`). Resolves Unknown #1 from the demonstrator plan: `pushOutput` accepts our minimal `jobpars.json` (runner/main_input/events_per_job/desc/dsconf — no FCL-derived metadata) and produces valid SAM declaration. Tarball lives at `/pnfs/mu2e/tape/phy-etc/cnf/mu2e/G4blPOT/TESTaa/tar/c7/74/cnf.mu2e.G4blPOT.TESTaa.0.tar` (hash subdirs from `Mu2eFilename.relpathname()`). Pushed via `ksu mu2epro` direct (not `/mu2epro-run` because that skill expects prodtools `bin/` scripts; `pushOutput` is a UPS binary on PATH after `setup OfflineOps`). Next: Step 2 (`mkidxdef` for the dummy index dataset), Step 3 (POMS map JSON to dropbox).
Source: in-session 2026-04-28 ~14:30 UTC.

## [2026-04-28] ingest | poms-reference (FNAL POMS architecture + Mu2e conventions)
Spawned 3 parallel Explore agents to research github.com/fermitools/poms on architecture/data model, SAM-dataset/map wiring, and user operations. Synthesized into wiki/pages/poms-reference.md with raw sources at wiki/raw/2026-04-28-poms-{architecture,sam-wiring,user-ops}.md. Key findings: (1) POMS data model is Campaign → CampaignStage → Submission → Jobs, with the SAM-dataset name configured per-stage in POMS DB. (2) `i<map_stem>` is a Mu2e mkidxdef convention (in our `prod_utils.py:create_index_definition`), NOT a POMS hardcode — Agent #2 initially confused this; corrected in synthesis. (3) `poms_client` Python library exists with `update_campaign_stage()` and `launch_campaign_stage_jobs()` — stage config IS scriptable, not web-UI-only. (4) `iMDC2025-NNN` SAM defs are content-agnostic placeholders (just `etc.mu2e.index.000.<seq>.txt` files for job-count iteration); reusable across stages. Confirmed by user 2026-04-28 in the context of testing g4bl runner. Open questions: exact column name for stage's SAM dataset in `campaign_stages`, exact `update_campaign_stage()` payload, whether running Mu2e POMS allows admin-free SAM-def reuse — flagged in page for verification on the running instance. Pages written: poms-reference. Pages updated: index.md.
Source: in-session 2026-04-28, three Explore agents on github.com/fermitools/poms.

## [2026-04-28] update | iG4BL-000 SAM definition created
After samweb-write auth resolved upstream, retried `mkidxdef --prod` against the dropbox map `G4BL-000.json`. SAM def `iG4BL-000` (id 218203) created with one file `etc.mu2e.index.000.0000000.txt` (query `dh.dataset etc.mu2e.index.000.txt and dh.sequencer < 0000001`). Quirk: despite "Exceeded 30 redirects" error message during the create call, the operation actually succeeded — the def is registered under Username=`oksuzian` (not mu2epro, despite running through `ksu mu2epro`). Demonstrator state now: tarball at /pnfs/mu2e/tape/phy-etc/cnf/mu2e/G4blPOT/TESTaa/tar/c7/74/, map at /exp/mu2e/app/users/mu2epro/production_manager/poms_map/G4BL-000.json (5-field minimal shape), SAM def iG4BL-000 with 1 file. Ready for POMS-side stage configuration.
Source: in-session 2026-04-28 ~22:27 UTC.

## [2026-04-28] update | g4bl runner switched from SL7 container to native AL9 spack
User noted that `source mu2e-art.sh && spack load g4beamline` works natively on AL9 — no SL7 container needed. Refactored `process_g4bl_jobdef`: removed apptainer wrap path entirely (-50 LOC), removed `_is_inside_sl7()` helper, removed `DEFAULT_G4BL_CONTAINER` constant. New runner just does `unset SPACK_ENV PYTHONHOME PYTHONPATH PYTHONNOUSERSITE; source mu2e-art.sh; eval "$(spack load --sh g4beamline)"; cd embed_dir; g4bl <main_input> viewer=none First_Event=N Num_Events=M epsMax=0.01 histoFile=...`. Three discoveries: (1) g4bl 3.08b on AL9 (built against gcc-13.3.0 + Geant4 11.3.2) requires plain `key=value` CLI syntax, NOT `param key=value` — older 3.08 SL7 build was lenient. (2) `unset SPACK_ENV` is critical: `bin/runmu2e` does `muse setup ops` before invoking Python, which activates ops-019; subprocess inherits SPACK_ENV; `spack load g4beamline` then fails because g4beamline isn't in ops-019. Documented in reference_spack_env_after_muse_setup memory + Mu2e wiki. (3) Native AL9 path eliminates the entire SL7 nesting consideration; workers run in fnal-wn-el9 (standard fermigrid.cfg outer container) with no inner wrap. `poms/g4bl.cfg` could now be retired in favor of fermigrid.cfg. Both smoke modes pass: embed_dir produces 82KB ROOT + 570KB log; tarball mode produces 74KB ROOT + 570KB log; 0 fatal exceptions, 51 geometry warnings (normal for Mu2e Mau9 geometry). 181/181 unit tests still pass.
Source: in-session 2026-04-28 ~21:12 UTC, after user revealed `spack load g4beamline` works on AL9.

## [2026-04-28] update | retired poms/g4bl.cfg
Deleted `poms/g4bl.cfg` (SL7 outer-container submit cfg). No longer needed after the runner switched to native AL9 spack g4bl — workers can now run under the standard `poms/fermigrid.cfg` (fnal-wn-el9). Updated `wiki/pages/poms-reference.md` to note the retirement.
Source: in-session 2026-04-28.

## [2026-04-29] update | proposed: remove POMS from submit/recover loop
Filed [[2026-04-29-remove-poms-from-submit-loop]] — phased plan. Phase 1: add `utils/submit.py` + `bin/submit_map` driving existing `mu2ejobsub` from a local SQLite submissions table; repoint `mkrecovery` to emit `--jobs=...` argv (drop the SAM `etc.mu2e.index` dataset round-trip); switch `pomsMonitor`/`db_builder`/`listNewDatasets --completeness` off `poms_map/*.json`. Phase 2: replace `mu2ejobsub` with Python `jobsub_argv.py` driving `jobsub_submit` directly + Python/bash `run_job.sh` worker shim. Status: proposed, not started.
Source: in-session 2026-04-29.

## [2026-04-30] update | Phase 1 first-step shipped + Phase 2 plan filed
Phase 1: `utils/submit.py` + `bin/submit_map` written. Validated end-to-end: cluster 91222054 (2 BeamSplitter jobs, scratch outstage as oksuzian) submitted via prodtools→mu2ejobsub→jobsub_submit, no POMS in the loop. Outputs land in outstage but NOT in SAM (mu2ejobsub.sh does no pushOutput).

Phase 2 plan filed at [[2026-04-30-phase2-direct-jobsub-implementation]]. Driver: per-job pushOutput + Perl-free pipeline. Three review agents found 21 fidelity gaps; folded into the plan as 10 correctness blockers (CB1–CB10). Scope tightened to jobdef-mode only for v1 (template/direct-input/g4bl modes stay on `--backend mu2ejobsub`). Ownership cost (taking on `mu2egrid::impl` semantics) explicitly accepted in plan.
Source: in-session 2026-04-30.

## [2026-05-05] ingest | json2jobdef-staging-workflow page added
Pages written: json2jobdef-staging-workflow
Skill added: /stage-entry (.claude/commands/stage-entry.md)
Reason: cross-stage staging-config model (data/<campaign>/*.json entry shape, stage chain, dsconf flow, DbService rule) was undocumented; gap surfaced when planning a multi-dataset reco lift.

## [2026-05-05] lint | 3 errors, 0 warnings, 2 info
Report: [[lint-2026-05-05]]
Fixed: 4 broken `[[reference_*]]` cross-refs introduced in first draft of `json2jobdef-staging-workflow` (memory files don't resolve via `[[slug]]`; rewritten as prose pointers). 3 remaining errors are pre-existing broken slugs (`2026-04-21-pbi-sequence-implementation`, `2026-04-24-mu2e-aitools-skills`, `run1bai-campaign`) flagged in earlier lints; not addressed this pass.

## [2026-05-05] update | json2jobdef-staging-workflow + SimJob-version-selection rule
Pages updated: json2jobdef-staging-workflow (added "SimJob version selection" section)
Memory added: feedback_latest_simjob_in_new_entries
Reason: user codified a forward-only rule that new `data/<campaign>/*.json` entries default `simjob_setup` and dsconf prefix to the lexicographically-greatest available release under `/cvmfs/.../Musings/SimJob/`, with cross-checks against known-broken releases (aj trig-config drift, pre-aj PBI offset gap).

## [2026-05-05] update | json2jobdef-staging-workflow + stage-entry: --index semantics fix
Pages updated: json2jobdef-staging-workflow (added "Selector semantics" subsection)
Skill updated: /stage-entry (selectors block + examples now lead with --dsconf)
Memory added: reference_json2jobdef_index_is_flat
Reason: smoke test of am-bumped reco entries revealed --index N actually indexes the flattened (entry × input_data) expansion, not the JSON entry position — `--index 7` picked the 8th input of entry 0, not entry 7. argparse help is misleading. `--dsconf MDC2025am_best_v1_3` produced all 19 expected cnfs in one call (the natural bulk selector).

## [2026-05-05] update | MDC2025am reco entries event-validated end-to-end
Memory added: reference_mdc2025am_reco_verified
Reason: 3 new reco.json entries (OnSpill batch, Extracted_am, OffSpill) ran `mu2e -c` to status 0 on real dig tape inputs under MDC2025am simjob with `services.DbService.{purpose=Sim_best,version=v1_3}`. First production use of `recoMC/OffSpill.fcl` as a reco.json entry. Confirms the forward-only "latest SimJob" rule is safe to apply for reco against am. Token gotcha noted: stale `/tmp/bt_token_mu2e_Analysis_<uid>` insufficient; fresh `htgettoken -a htvaultprod.fnal.gov -i mu2e` after `setup OfflineOps` writes `/run/user/<uid>/bt_u<uid>` which xrootd accepts.

## [2026-05-05] update | MDC2025-025 extended with 19 MDC2025am reco entries
Pushed: 19 cnf tarballs SAM-declared as mu2e (CeEndpointTriggered, CeMLeadingLog{,Mix1BB}Triggered, CePLeadingLogTriggered, CePlusEndpointTriggered, CosmicCRYAllMix1BBTriggered, CosmicSignalTriggered, DIOtail95OnSpillTriggered, FlatGammaCalo/FlatGamma/FlateMinus/FlatePlus/NoPrimaryMix1BBTriggered, RMC/RPC{External,Internal}OnSpillTriggered, CosmicCRYExtractedTriggeredReco_am, CosmicSignalOffSpillTriggered) at MDC2025am_best_v1_3, three fcls (recoMC/{OnSpill,Extracted,OffSpill}.fcl).
Map: /exp/mu2e/app/users/mu2epro/production_manager/poms_map/MDC2025-025.json extended in place. iMDC2025-025 SAM index deleted+recreated. Map now holds 25 tarballs / 22402 jobs (was ~6/156 PBI-only before).
Reason: user-directed cross-purpose extension — MDC2025-025 originally housed the PBI chain; user chose to add the unrelated MDC2025am reco campaign to the same map (option A from session prompt) rather than allocate a new map number. Diverges from `feedback_extend_existing_poms_map.md` ("later stage of same workflow") — this is a same-map override for a different workflow.

## [2026-05-05] ingest | prodtools-prd page added (descriptive PRD via parallel agentic synthesis)
Pages written: prodtools-prd
Method: 3 parallel Explore agents (commands+workflows; integration+auth; users+history+gaps) → main-thread synthesis into a single ~330-line scannable PRD covering personas, goals/non-goals, capabilities (commands + skills), data flow diagram, integration surface, accounts/auth/env, in-flight roadmap signals, operational gotcha categories, repo layout, open questions.
Reason: user requested an "agentic teams" PRD; descriptive shape (what prodtools IS today) chosen as the safe default — no forward strategy assumed. Cross-links wiki + memory rather than restating; pruned a few unverifiable specifics from agent outputs (test counts, exact cluster IDs without source check). Open questions section captures Phase 2 cutover, cross-purpose POMS map precedent, MetaCat migration depth, and the lingering broken wiki slugs.

## [2026-05-05] update | corrected g4bl-vs-Offline chain conflation in PRD + staging-workflow
Pages updated: prodtools-prd (§1 problem statement + §7 data-flow diagram), json2jobdef-staging-workflow (added clarifying paragraph after the stage-chain table)
Memory added: reference_g4bl_decoupled_from_offline
Reason: user flagged that the chain `g4bl → primary → digi → mix → reco → evntuple` is wrong — g4bl is Geant4 Beamline (its own simulation tool, runner-driven, .root output, no mu2e -c) and is decoupled from the Offline chain. Its outputs reach Offline downstream consumers only via separate Offline-side conversion that lives outside prodtools. Corrected both pages to show Offline chain as `primary → digi → mix → reco → evntuple` with g4bl noted as a parallel prodtools-managed pipeline.

## [2026-05-05] update | pruned speculative "g4bl feeds Offline downstream" claim
Pages updated: prodtools-prd (§1 + §7 data-flow note), json2jobdef-staging-workflow (clarifying paragraph)
Memory updated: reference_g4bl_decoupled_from_offline (replaced "out-of-band conversion → downstream pileup/resampler inputs" diagram with terminal-within-prodtools)
Reason: user flagged that my earlier correction still over-claimed — I'd written that g4bl outputs feed Offline stages "only after Offline-side conversion". I had no evidence for that. Verified: no other `data/<campaign>/<stage>.json` references g4bl outputs as input; raw source `2026-04-27-g4bl-runner-integration.md` describes only the runner setup, no downstream path. Within prodtools, g4bl outputs are terminal; whether any external tool consumes them is not documented in this repo.

## [2026-05-05] update | g4bl runner is native AL9 spack, not SL7/apptainer
Pages updated: prodtools-prd (§1 + §7), json2jobdef-staging-workflow (clarifying paragraph)
Memory updated: reference_g4bl_decoupled_from_offline (history note + distinguishing markers)
Reason: I cited the 2026-04-27 raw notes (which captured the original SL7/apptainer integration) as if they described current state. Commit `401e3da` switched to native AL9 spack and retired `poms/g4bl.cfg`. Current code in `utils/prod_utils.py:679-710` uses `eval "$(spack load --sh g4beamline)"` directly on AL9 workers — no container wrap. The SPACK_ENV gotcha (memory `reference_spack_env_after_muse_setup.md`) was discovered during this migration.

## [2026-05-05] ingest | g4bl-runner page added (architecture detail per user request)
Pages written: g4bl-runner
Pages updated: prodtools-prd (§7 cross-link), json2jobdef-staging-workflow (clarifying paragraph cross-link), index.md
Reason: user asked for detail on the "no SL7/apptainer wrap since commit 401e3da" claim. Synthesized from `git show 401e3da` (commit message + diff): current execution path (bash → unset SPACK_ENV/PYTHON* → source mu2e-art.sh → eval spack load g4beamline → g4bl on AL9 worker, no nested wrap), before/after diff table (apptainer fnal-dev-sl7 → nothing; whole-/tmp + HOME + embed_dir binds → nothing; --cleanenv → selective unset; _is_inside_sl7 retired; DEFAULT_G4BL_CONTAINER constant retired; poms/g4bl.cfg deleted), why two prior gotchas became unnecessary, minimized POMS map shape (5 fields, runtime config in tarball jobpars.json), naming/dsconf renames (g4bl.mu2e → nts.mu2e, Mu2EBeamline → G4blPOT, MDC2025ai_g4bl_v1_0 → TESTaa), demonstrator artifacts. PRD stays scannable; deep history lives in the new page.

## [2026-05-08] update | MDC2025-025 extended with 20 MDC2025an ntuple entries (MDC2025-003)
Added 3 new entries to `data/mdc2025/evntuple.json` against the just-completed MDC2025an reco mcs outputs:
- mockdata batch (18 inputs: 17 OnSpill/Mix1BB triggered + 1 OffSpill-LH) → `from_mcs-mockdata.fcl`
- OffSpill-CH (1 input) → `from_mcs-OffSpill.fcl` (new in AnalysisMDC2025 v02_00_00, hardcodes FitType: CentralHelix)
- Extracted (1 input, merge factor 10) → `from_mcs-extracted.fcl`

simjob_setup: `AnalysisMDC2025/v02_00_00`. dsconf: `MDC2025-003` (next sequential after existing MDC2025-000/-002 ntuple campaigns).

Local smoke: OffSpill-CH cnf → `fcldump --local-jobdef` → `mu2e -c -n 1` ran clean (status 0, MergeKKOff + EventNtuple modules visited, ~0.4s CPU, 1.25 GB peak).

Production push via `/mu2epro-run AnalysisMDC2025/v02_00_00 json2jobdef --json data/mdc2025/evntuple.json --dsconf MDC2025-003 --prod --jobdefs /exp/mu2e/app/users/mu2epro/production_manager/poms_map/MDC2025-025.json`. 20 cnf tarballs SAM-declared and copied to `/pnfs/.../phy-etc/cnf/.../MDC2025-003/tar/...`. Map: `MDC2025-025.json` extended in place to **64 tarballs / 65594 jobs** (was 44 / 44648). `iMDC2025-025` deleted+recreated to span all 64 entries.

Findings worth noting:
- **OffSpill SIGSEGV is fixed in MDC2025an** (Offline v13_11_00). All 20 reco mcs outputs (incl. OffSpill -LH/-CH at 500/500 each) are complete.
- **fcl routing for OffSpill ntuples**: -LH → mockdata.fcl, -CH → OffSpill.fcl. The earlier evntuple.json precedent (v01_02_00) routed BOTH through mockdata, which was a latent bug (mockdata's default LoopHelix config doesn't match CH input). v02_00_00's dedicated OffSpill.fcl fixes it.
- **`fcldump --local-jobdef` is the cleaner smoke entry point** vs `jobfcl` directly — defaults to `--proto root, --loc tape, --index 0` and writes the fcl to a file. Saved as `reference_jobfcl_proto_root_for_tape_smoke.md`.
- **`/mu2e-run` and `/mu2epro-run` skills extended** to accept `<Musing>/<Version>` form (e.g. `AnalysisMDC2025/v02_00_00`) so they work for non-SimJob musings. Bare tags still treated as `SimJob/<tag>` for backwards compat.
- **`samweb list-definitions` ≠ file metadata** — initial completeness check missed OffSpill -LH/-CH because SAM definitions weren't auto-created for suffixed-output names; `samweb count-files 'dh.dataset X'` showed 500/500 each. Saved as `reference_samweb_definitions_vs_metadata.md`.

Source: in-session 2026-05-08 ~10:02 UTC; workdir `/tmp/mu2epro_run.PeRZO1`. Smoke artifacts in repo root: `cnf.oksuzian.CosmicSignalOffSpillTriggered-CH.MDC2025-003.0.tar`, `cnf.oksuzian....fcl`, `smoke_offspill_ch.fcl`.

## [2026-05-07] update | MDC2025-025 extended with 19 MDC2025an reco entries
Added 3 new entries to `data/mdc2025/reco.json` mirroring the am triplet (OnSpill batch of 17 inputs, Extracted, OffSpill) at `MDC2025an_best_v1_3` / `simjob_setup=MDC2025an`. Per the forward-only rule, am entries left untouched. Pushed via `/mu2epro-run`: 19 cnf tarballs SAM-declared + copied to `/pnfs/.../phy-etc/cnf/.../MDC2025an_best_v1_3/tar/...`.
Map: `MDC2025-025.json` extended in place to **44 tarballs / 44648 jobs** (was 25 / 22402); `iMDC2025-025` deleted+recreated to span all 44 entries.
Motivation: retry against the Offline `v13_11_00` build (am had `v13_09_00` and SIGSEGV'd OffSpill on grid 2026-05-06). Many `.so` libraries differ between am and an SimJob trees — realistic chance the SIGSEGV is fixed. Awaiting POMS dispatch + completeness check.
Gotcha encountered: first push attempt used relative `--jobdefs MDC2025-025.json` from /tmp workdir; json2jobdef created a fresh 19-entry map there, and `mkidxdef --prod` rebuilt `iMDC2025-025` to point only at those 19 entries (orphaning prior 25 PBI + am from the SAM index, dropbox file untouched). Recovered by re-running with absolute `/exp/mu2e/app/users/mu2epro/production_manager/poms_map/MDC2025-025.json`; pushOutput no-ops on already-declared tarballs ("File ... already exists on SAM, skipping push") so cost was zero. Saved as `reference_jobdefs_use_absolute_path.md`.
Source: in-session 2026-05-07 ~23:13 UTC (workdir `/tmp/mu2epro_run.mFz3O2`).

## [2026-05-06] update | reco multi-output suffix-substitution rule + OffSpill entry fix
Memory added: reference_reco_output_suffix_overrides
File updated: data/mdc2025/reco.json (entry 9 OffSpill — added `outputs.CentralHelixOutput.fileName` override + restored `-LH` suffix on `outputs.LoopHelixOutput.fileName`)
Reason: discovered while debugging the SIGSEGV on OffSpill grid job that the in-flight cnf had a malformed `mcs.mu2e.description-CH.…` name in the appended fcl. Root cause: `recoMC/OffSpill.fcl` declares two outputs (`LoopHelixOutput` with `-LH`, `CentralHelixOutput` with `-CH` suffixes glued onto the desc token); mu2ejobfcl's auto-sub matches `\.<keyword>\.` patterns and so leaves `description-CH` literal. Bug independent of the SIGSEGV (would have surfaced at pushOutput SAM-declare for all 500 OffSpill jobs in MDC2025-025 even if reco had succeeded). Rule: for any reco entry, audit the upstream fcl's output declarations and override every output explicitly with `{desc}-<suffix>` form.

## [2026-05-11] update | fcldump --dataset two-pass cnf search

Bug: `fcldump --dataset <output>` assumes 1:1 desc→cnf mapping. Breaks
on suffixed-output cnfs (e.g. `cnf.mu2e.CeEndpointMix1BB` produces
`dig.mu2e.CeEndpointMix1BBTriggered.*` + `Triggerable.*`).

Fix: extracted `_search_jobdefs(jobdefs, desc, input_type, name_filter)`
helper. `find_matching_jobdef` now runs two passes — first with the
original name pre-filter (fast, ~1s for 1:1 case), then on miss without
the filter (full scan, ~2.5s for ~24 cnfs at MDC2025af_best_v1_1; cheaper
than expected because samweb caches dataset-file lookups).

Decisions captured:
- Two-pass over single-pass: preserves the fast path for the 80% case
  where 1:1 holds; fallback only fires on miss.
- No multi-match defense: SAM enforces uniqueness on (desc, dsconf,
  sequencer); two cnfs claiming the same output would collide at
  pushOutput, so first-match-wins is safe.
- No caching for v1: fallback wall-clock ~2.5s is acceptable for an
  interactive tool.

See memory `reference_cnf_to_output_desc_mismatch.md` for the bug class
(same trap as reco LH/CH suffixes, one stage upstream).

## [2026-05-12] update | /mu2eg4bl-submit skill added

`.claude/commands/mu2eg4bl-submit.md` — wraps upstream `mu2eg4bl` with
the three flags it actually needs in 2026 (`--g4bl-version=v3_08`,
`--predefined-args=sl7`,
`--jobsub-arg=--need-storage-modify=/mu2e/scratch/users/$USER/outstage`).
Bare invocation submits and runs but silently loses output to dCache 403;
verified 2026-05-11 against clusters 28125879 (no scope, 0 files) and
28127301 (with scope, 12 files). The skill also auto-builds
`Geometry.tar` from `Geometry/` and verifies a bearer token before
submitting. Cross-references memory
`reference_mu2eg4bl_needs_storage_modify.md`.

Production-style g4bl still goes through `/stage-entry g4bl` →
`json2jobdef` → native-AL9 prodtools runner (per
`wiki/pages/g4bl-runner.md`). This skill is for one-off beamline
studies that need the upstream mu2egrid path.

## [2026-05-12] update | /mu2ejobsub-submit skill added

`.claude/commands/mu2ejobsub-submit.md` — wraps upstream `mu2ejobsub`
for direct, one-off invocations (smoke tests, recoveries, ad-hoc
JIT-cnf submissions) outside the POMS-map / `submit_map` flow. Unlike
`/mu2eg4bl-submit`, no `--need-storage-modify` workaround is needed
because mu2ejobsub's Perl already requests WFOUTSTAGE scope internally
(per ADR `2026-04-30` §CB1).

Surfaces the critical caveat that `mu2ejobsub`'s worker shim does NOT
run pushOutput — outputs land in outstage but are not SAM-registered.
This is the gap Phase 2 (`submit_map --backend direct` →
`runmu2e.py` direct mode) was built to close. Skill body steers
users who need SAM-registered outputs to `/stage-entry` or
`submit_map --backend direct` instead.

Wraps the four `JOB_SET_SPECIFICATION` forms (`--all`,
`--firstjob/--njobs`, `--jobs`, `--jobset`); enforces exactly one;
defaults `--default-location=tape --default-protocol=root
--predefined-args=al9`; passes all other flags through verbatim.

## [2026-05-12] update | /jit-cnf-build skill added

`.claude/commands/jit-cnf-build.md` — wraps the front half of the
[JustInTimeFcl](https://mu2ewiki.fnal.gov/wiki/JustInTimeFcl) workflow:
build a one-off `cnf.<owner>.<desc>.<dsconf>.0.tar` from a hand-written
template.fcl via prodtools `jobdef` (thin wrapper around upstream
`mu2ejobdef`), then auto-smoke via `fcldump --local-jobdef --index 0`.

Composes with the recently-added `/mu2ejobsub-submit` skill: the
build-and-smoke output of this skill feeds directly into a
`/mu2ejobsub-submit <cnf>.tar --firstjob 0 --njobs N` invocation to
ship the JIT cluster (per JustInTimeFcl steps 1-4).

Refuses to author the template, set DbService overrides, or inject
output filename patterns — those are user responsibility per the
"no fallbacks for missing required data" feedback memory. Resolves
short `--setup MDC2025af` tags to full
`/cvmfs/.../Musings/SimJob/<tag>/setup.sh` paths. Surfaces ADR
`2026-04-30` §CB10 reminder that direct-input/template cnfs must use
the `mu2ejobsub` backend for submission (direct backend rejects
them).

For the declared-entries flow (`data/<campaign>/*.json`), use
`/stage-entry` instead — covered by `wiki/pages/json2jobdef-staging-workflow.md`.

## [2026-05-12] update | /mu2ejobdef-fcl skill added (upstream-Perl twin of /jit-cnf-build)

`.claude/commands/mu2ejobdef-fcl.md` — wraps the upstream Perl
binaries `mu2ejobdef` and `mu2ejobfcl` from `mu2egrid v8_03_02`
directly, bypassing the prodtools Python parity reimplementations
(`utils/jobdef.py`, `utils/jobfcl.py`).

Two subcommands:
- `build` — `mu2ejobdef --embed template.fcl ...` then optional
  `mu2ejobfcl --index 0` smoke
- `inspect` — `mu2ejobfcl --jobdef cnf.tar (--index N | --target T)`
  for the wiki's "Inspect fcl by index" / "by output filename"
  modes; supports `--default-proto file --default-loc dir:...` for
  the local-undeclared-input case

Intentional twin to `/jit-cnf-build`: same conceptual workflow,
different runtime. Useful for following the JustInTimeFcl wiki
verbatim, parity-testing prodtools against upstream, or as a fallback
when a prodtools wrapper misbehaves. Both end at the same downstream
(`/mu2ejobsub-submit cnf.X.tar --firstjob 0 --njobs N`), so cnfs
produced by either are interchangeable for submission.

Forwards all unknown flags verbatim — no rewriting `--option=value`
to `--option value`. Resolves bare SimJob tags (`MDC2025af`) to full
`/cvmfs/.../Musings/SimJob/<tag>/setup.sh` paths.

## [2026-05-19] ingest | Run1Bak resampler_beam additions (DS-off, v40 geom)
Pages written: 2026-05-19-run1bak-resampler-additions, run1bak-campaign
Pages updated: index.md (Campaigns + Sources), json2jobdef-staging-workflow (Related)
Reason: appended 4 new entries (NeutralsFlash, MuBeamFlash, EleBeamFlash, MuStopPileup) to `data/Run1B/resampler_beam.json` under dsconf `Run1Bak`, geom `geom_run1_b_v40.txt` + `bfgeom_DSOff.txt`, run 1470. Additive (originals at Run1Baa/Run1Baa1 v01 run 1440 preserved). Pion entries excluded. `input_data` refs unchanged (still consume upstream Run1B* outputs). Seeded the first Campaigns-section page in the wiki. Branch: field-off-option.

## [2026-05-19] update | Run1Bak NeutralsFlash xroot validation
Pages updated: 2026-05-19-run1bak-resampler-additions (added Validation section)
Reason: `mu2e -c cnf.mu2e.NeutralsFlash.Run1Bak.0.fcl -n 5` against real xroot input `sim.mu2e.Neutrals.MDC2025ae3.001430_00000001.art` completed status 0 (29 s CPU, 2.5 GB VmPeak). Confirms v40 geom + DS-off field loads cleanly under Run1Bak musing and resampler reads xrootd upstream. All 5 events filtered out by EarlyPrescaleFilter/DetStepFilter (normal prescale). Also documented 1-event smoke artifact (`inconsistent simStage: 1 vs 0`) as a pre-existing local-smoke limitation reproducing on Run1Baa originals too — not a Run1Bak regression. Other 3 entries (MuBeam/EleBeam/MuStopPileup) not yet runtime-validated.

## [2026-05-23] lint | 4 errors, 1 warning, 3 info
Report: [[lint-2026-05-23]]
Fixed: 3 issues — created [[reference-rpc-primary-inherits-bfgeom]] (closes 3 dead links, retires duplicated rule from 2 chain pages), substituted `[[run1bai-campaign]]` → [[run1bak-campaign]] in [[prodtools-prd]], refreshed `overview.md` with RPC/Pbar/Run1Bak ingest summary and new open questions. Remaining: 2 dead links ([[2026-04-21-pbi-sequence-implementation]], [[2026-04-24-mu2e-aitools-skills]]) and 3 info items.

## [2026-05-26] lint | 2 errors, 0 warnings, 3 info
Report: [[lint-2026-05-26]]
Fixed: none (audit-only; same 2 recurring broken slugs as last cycle: [[2026-04-21-pbi-sequence-implementation]] and [[2026-04-24-mu2e-aitools-skills]]). Improvement vs [[lint-2026-05-23]]: [[run1bai-campaign]] no longer counted as active broken link — confirmed [[prodtools-prd]] substitution from last cycle stuck. New coverage gap flagged: CosmicCRYAll MDC2025ap chain (3 non-obvious facts currently memory-only — cosmic chain `PrimaryOutput.fileName` requirement, bfgeom non-inheritance, outloc-lives-in-POMS-map recovery procedure) warrants an ingest page to complete the MDC2025ap trilogy alongside [[2026-05-22-mdc2025ap-rpcexternal-chain]] / [[2026-05-23-mdc2025ap-pbarstgun-chain]].

## [2026-05-26] ingest | MDC2025ap CosmicCRYAll chain + cosmic-vs-stop divergence
Page added: [[2026-05-26-mdc2025ap-cosmiccryall-chain]]
Reason: closes the coverage gap flagged in [[lint-2026-05-26]]. Captures three cosmic-vs-stop divergences (PrimaryOutput.fileName required, bFieldFile not inherited, inputFile defaults) that bit the push, plus the outloc-fix-in-POMS-map recovery procedure (also documented in `reference_outloc_lives_in_poms_map_not_cnf.md` memory). Sister ingest to [[2026-05-22-mdc2025ap-rpcexternal-chain]] and [[2026-05-23-mdc2025ap-pbarstgun-chain]]; explicitly cites [[reference-rpc-primary-inherits-bfgeom]] as a counterexample (the bfgeom inheritance rule does NOT apply to cosmic chains). Also flags input-residency caveat: `sim.mu2e.CosmicDSStopsCRYAll.MDC2025ab.art` is 44% tape-only at submission time despite entry tagging `inloc: disk`.

## [2026-05-27] ingest | input_data max_nfiles cap
Page added: [[input-data-max-nfiles]]
Reason: extended `_write_sam_inputs` in `utils/json2jobdef.py` with an optional `max_nfiles` key inside the nested-dict value form of `input_data` (caps per-dataset file count written to inputs.txt). Documents both the shape (positive-int validation, sorted prefix slice for non-random, min-bound for random branch) and the design rationale (why nested-dict not a sibling key — the parser's `for dataset, merge_factor in input_data.items()` loop would treat sibling keys as dataset names). Establishes the rule of thumb for future input_data options: extend the value dict, don't add sibling keys to the `{dataset: value}` map. njobs not auto-recomputed; entry author keeps `merge_factor × njobs ≤ max_nfiles`.

## [2026-05-29] ingest | Mu2eName unified dot-name grammar
Page added: [[mu2ename-unified-grammar]]
Reason: consolidated the Mu2e dot-name grammar into one value object (`utils/job_common.Mu2eName`). Covers file (6 fields), dataset (5 fields), and tarball (6 fields, slot 4 = integer index). Parse + build entry points, ~10 derivations (`.dataset`, `.with_sequencer`, `.as_tier`, `.log_dataset`, `.relpathname`), plus sub-field accessors (`.index`, `.campaign`, `.dsconf_base`, `.dsconf_version`, `.tier_class`) that absorbed the 7 "carve-out" sites the architecture audit flagged. Replaced two half-classes (`Mu2eFilename`, `Mu2eDSName`) and ~45 hand-rolled `.split('.')` / f-string call sites across 13 files in `utils/`. `Mu2eFilename` kept as alias of `Mu2eName` to preserve the Perl-parity contract on `relpathname()`. `_TIER_TO_OWNER_CLASS` deleted from `jobsub_argv.py` (now on `Mu2eName.tier_class`). Fail-loud type; two deliberately-lenient sites (`latestDatasets.parse_name`, `jobsub_argv.{description,campaign}_from_tarball`) keep their own `try/except → None` boundary. 203/203 unit tests green.

## [2026-05-29] lint | 3 errors, 4 warnings, 3 info
Report: [[lint-2026-05-29]]
Fixed: none (offered)

## [2026-05-29] ingest | digi output stream schema by fcl (bug found in MDC2025af CosmicCRYExtracted)
Pages written: digi-output-stream-by-fcl
Pages updated: index.md
Trigger: json2jobdef validator caught literal `desc` placeholder in MDC2025ap CosmicCRYExtracted cnf output; root cause = override keys (TriggeredOutput/TriggerableOutput) don't match Extracted.fcl's single Output stream.

## [2026-06-07] ingest | Run1Ban self-contained MuminusStopsCat rebuild chain
Pages written: 2026-06-07-run1ban-mustop-rebuild-chain, run1ban-campaign
Pages updated: run1bak-campaign, index, overview

## [2026-06-07] update | 2026-06-07-run1ban-mustop-rebuild-chain (stage-A push complete + TS3 collection clarification)
Pages updated: 2026-06-07-run1ban-mustop-rebuild-chain
Reason: pushed EleBeamFlash@Run1Ban-001 and NeutralsFlash@Run1Ban-001 cnfs to production SAM via MDC2025-029.json (alongside MuBeamFlash already there; 15000 jobs total). Each smoke-tested locally with `mu2e -c ... --nevts 5` to status 0. Documented the non-obvious cut-tree override in `epilog_1b.fcl` that moves the `Beam` write point from DS2Vacuum to TS3Vacuum — explaining why EleBeamCat.Run1Bai / MuBeamCat.Run1Bai are safe to reuse as seeds for Run1Ban resamplers (TS region is identical between v06 and v40 musings) and why only MuminusStopsCat needs a Run1Ban rebuild.

## [2026-06-14] ingest | Run1Ban-001 primaries (CeEndpoint, FlateMinus, FlatGamma, NoPrimary) added
Pages written: 2026-06-14-run1ban-primaries-added
Pages updated: run1ban-campaign, 2026-06-07-run1ban-mustop-rebuild-chain, index
Reason: 4 entries appended to data/Run1B/primary_muon.json (after Run1Bai-001 block), mirroring Run1Bai shape with three deliberate divergences: geom v40 (not v06), run 1470 (not 1460), input MuminusStopsCat.Run1Ban (not Run1Bai). All 4 smoke-tested locally (mu2e -c --nevts 1 → Art status 0) on 2026-06-14 against /pnfs/.../MuminusStopsCat.Run1Ban tape file via xrootd. 26000 new jobs to extend MDC2025-029.json (20004 → 46004, under 100k cap). Not yet pushed to production.

## [2026-06-15] ingest | Run1Ban STM resampler entries added
Pages written: 2026-06-15-run1ban-stm-resampler-port
Pages updated: run1ban-campaign, index

## [2026-06-28] update | run1ban-campaign downstream (mixing/reco/evnt)
Pages updated: run1ban-campaign
Note: pushed generic evnt cnf cnf.mu2e.evnt.Run1Ban_best_v1_4-000.0.tar + jobdesc Run1Ban-evnt.json; documented Mix1BB conditions + -KL reco/evnt generic chain.

## [2026-07-02] decision | jobdef arithmetic consolidation + tbs.njobs self-description
Pages written: 2026-07-02-jobdef-arithmetic-and-tbs-njobs
Pages updated: index
Note: hoisted sequencer/job_outputs/job_event_settings/job_seed/njobs into Mu2eJobBase (jobfcl semantics canonical); deleted utils/jobiodetail.py; json2jobdef now embeds tbs.njobs (declared-or-derived, absent for generic/legacy = open-ended); compare_tarballs.sh dels tbs.njobs; 292 unit tests green incl. 16 new regressions; smoke-verified NoPrimary/Run1Bai build round-trip.

## [2026-07-03] plan | file-location resolver + SAM query module (approved, not started)
Pages written: 2026-07-03-file-resolver-and-sam-query-plan
Pages updated: index
Note: user approved review candidates #1+#3 ("Do 1 and 2"); plan documented with current code anchors, proposed shape, open grilling questions, bug-for-bug worker-path acceptance criteria, and the leftover quick wins (chain_emit Mu2eName, owner-default copies, _compute_jobset relaxation, source-type unification).

## [2026-07-03] update | Run1Ban NoPrimaryMix1BB reprocessing at v1_5, pushed to production
Pages updated: run1ban-campaign
Note: new dsconf Run1Ban_best_v1_5-000 (DB v1_5 native run-1470 coverage, CaloDtsClusterFilter enabled ~10x smaller/4x faster output, merge-factor-10 job packaging validated end-to-end); fixed mixing_utils.py bool-override serializer bug found along the way; pushed 2000 jobs to MDC2025-032 (34599 total).

## [2026-07-06] update | File resolver + SAM query module refactor implemented
Pages updated: 2026-07-03-file-resolver-and-sam-query-plan
Note: samweb_wrapper deepened (q_* builders + fail-loud named queries, absorbed jobfcl raw client + latestDatasets CLI); new utils/file_resolver.py owns all dCache/CVMFS path grammar (stash/resilient/dataset_dir/storage_scope) with FileResolver(inloc,proto) reproducing jobfcl bug-for-bug; jobfcl/stash_utils/datasetFileList/jobsub_argv delegate. Verified: 8/8 fcl outputs byte-identical on real cnfs across all inloc/proto combos; 292 unit tests at baseline pass state.

## [2026-07-06] update | Review quick wins + test hygiene
Pages updated: none
Note: chain_emit.output_datasets now parses/builds via Mu2eName (last core-path grammar bypass gone); owner-default USER->mu2e consolidated into job_common.default_owner() (was copied in jobdef.py x2, json2jobdef.py, Mu2eJobBase); DB-backed tests skipUnless(SQLAlchemy) so plain-ops runs are clean — OK (skipped=11) without pyenv ana, 292/292 OK with it.

## [2026-07-06] lint | 6 errors, 2 warnings, 3 info
Report: [[lint-2026-07-06]]
Fixed: all 6 broken-link sites (3 recurring slugs: raw-doc refs in pbi-sequence-workflow / extend-jobdef-per-index-overrides / metacat-reference converted to plain wiki/raw paths; memory cross-ref in mu2ename-unified-grammar converted to plain text; prodtools-prd gotcha updated), index contradiction on file-resolver plan page (proposed → implemented), orphan fixed via backlink from 2026-07-02-jobdef-arithmetic-and-tbs-njobs. Remaining: overview.md refresh recommended (stale since 2026-06-07).

## [2026-07-06] update | /simplify pass: 4-angle review applied (reuse/simplification/efficiency/altitude)
Pages updated: none
Note: ~25 findings fixed across 20 files — utils/__init__ emptied (kills eager samweb import tax + lazy-import workarounds), stash_utils copy-pair merged (~75 dup lines), db location classifier single-homed, json2jobdef/mkidxdef --prod block shared (summarize_and_index), expand_configs single-path, Mu2eName.build adopted at 9 name-assembly sites (cnf/nts/log/etc/dts), mkrecovery substring dataset match -> structured compare, batch locateFiles prefetch in worker fcl path (~90 seq SAM calls -> 1 per mixing job), Mu2eJobBase per-instance member cache, gfal2 context reuse, famtree --png NameError fixed. Verified: 292/292 tests both envs, 8/8 fcl outputs byte-identical incl. batch-locate tape path. Design-decision items deferred (template-writer unification, input_data normalizer, protocol-table divergence, njobs sentinel).

## [2026-07-07] update | Deferred-simplify follow-up: protocol table single-homed + template.fcl writer unified
Pages updated: none
Note: (1) submit.py INLOC_TO_PROTOCOL deleted — mu2ejobsub backend now uses jobsub_argv.default_protocol_for_inloc (the canonical table); fixes the latent resilient bug where a resilient-inloc entry got --default-location resilient with NO --default-protocol (mu2ejobsub would default to file → POSIX /pnfs reads on workers). Resilient now maps to root, verified via dry-run argv. (2) template.fcl now has exactly ONE writer: prod_utils.write_fcl_template(base, overrides, pre_lines, post_lines) — build_pileup_args passes pbeam include + per-mixer MaxEventsToSkip as pre_lines (overridable by fcl_overrides), json2jobdef resampler passes MaxEventsToSkip as post_lines (beats overrides, preserving historical append order); the duplicated override-serializer (origin of the bool FHiCL bug) is gone. Verified: 296/296 tests OK; plain/resampler/mixing cnf rebuilds byte-identical (mu2e.fcl + jobpars.json) vs pre-change baseline.

## [2026-07-07] update | /simplify round 2: 4-angle review applied
Pages updated: none
Note: ~16 findings fixed across 11 utils modules + tests. Headliners: (1) njobs capacity arithmetic single-homed in job_common.tbs_capacity (was duplicated reader/writer between Mu2eJobBase.njobs and jobdef._resolve_njobs, with validation drift); (2) SAM location-record→path grammar single-homed in file_resolver.sam_physical_path/path_from_sam_location — stash_utils, mkrecovery, db_builder, datasetFileList migrated (db_builder's loose colon-split and everyone's missing '(pool@node)' suffix handling fixed for free); (3) worker per-job path: one Mu2eJobPars per process_jobdef call instead of three (chunk check + input listing + setup extraction share the instance) and copy_input batch-locates all inputs in one SAM call; (4) datasetFileList batch locate (was N scalar calls to the batch API); (5) submit.py backends share _ensure_local_tarball + _run_submit (~60 dup lines gone); (6) MaxEventsToSkip derivation shared (prod_utils.max_events_to_skip); (7) jobdef: _parse_job_args rewritten as one ladder (was 3 parallel structures), dead --override-output-description plumbing removed, --samplinginput now actually forwarded by the CLI (was argparse'd and dropped — SamplingInput jobdefs were unbuildable via bin/jobdef), _seed_needed literals inlined; (8) write_fcl builds the fcl name via Mu2eName; (9) json2jobdef: _pushout_to_sam reuses push_output, main branches deduped, extend summary single-pass, double command echo removed. Verified: 296/296 both suites, plain/resampler/mixing cnf rebuilds byte-identical (mu2e.fcl + jobpars.json) vs the pre-round-1 baseline, resilient dry-run submit argv unchanged. Deferred (design decisions): fake-fname index round-trip, underscore-key config smuggling, track_parents choke point, job_chunk API, tier_class/remove_storage_prefix module home, source-type-in-jobpars, 7-tier prefix tuple in job_outputs (flagged for /code-review — latent behavior gap for mix/ntd/log outputs), log_storage_location move, fhicl-get transport batching, jobdef_lookup memo, validator table rewrite, mdh copy grouping.

## [2026-07-07] update | Tier-1 dead-code cleanup (usage-based, 3-agent investigation)
Pages updated: none
Note: deleted ~800 lines dead by usage+reachability+supersession triangulation: data/mdc2020/ (5 configs, zero mentions in 3 months of ops), poms/*.cfg (pre-April POMS workflow), utils/plot_logs.py (whole-module orphan), bin/add_inputs_from_list.py + bin/plot_straw_hits.py (EXAMPLES-only), mixconf/merge_events keys across 4 mix.json files (zero code readers — verified inert by byte-identical mixing cnf rebuild), test-pinned corpses (jobdef_lookup.cnf_for_output/cnf_njobs_for_output, chain_emit.stage_for_tier/TIER_TO_STAGE/dataset_complete + their 5 tests), json2jobdef's never-consumed mu2ejobfcl parity dict (parity_test filters type==mu2ejobdef only), jobquery.parfile duplicate attr, stale shim comments, orphan pyc. Investigation verdict recorded: POMS mode, mu2ejobsub backend, samweb passthroughs, tbs.njobs fallthrough all STILL-LIVE (production path or documented decision). Roadmap gap surfaced: direct path has no submit→track→recover loop (utils/recover.py never built) — the structural reason POMS machinery cannot retire. Verified: 291/291 tests, 3/3 cnf rebuilds byte-identical.

## [2026-07-07] update | input_data shape normalizer (last big deferred /simplify item)
Pages updated: none
Note: config_utils.normalize_input_data(input_data) -> [InputSpec(source, per_job, random, max_nfiles, split_lines, chunk_lines)] is now the single home of the input_data shape grammar. Migrated: json2jobdef._write_sam_inputs (spec loop), determine_job_type (chunk detection), _build_job_args resampler (first source), prod_utils.calculate_merge_factor, config_utils.prepare_fields_for_job (dict branch). Fail-loud tightenings: unknown spec keys now raise (typo protection — config scan verified only count/merge_factor/random/max_nfiles/chunk_lines exist in the wild); count-vs-merge_factor precedence unified to truthy-count-wins (the two old copies disagreed on count=0). chunk/split helpers (_configure_chunk_mode/_split_text_file_input) stay shape-routed as-is. Verified: 301/301 tests (10 new), plain/resampler/mixing cnf rebuilds byte-identical. This normalized shape is what predictive-naming's predict_outputs() would consume ([[predictive-naming-proposal]]).

## [2026-07-07] ingest | justIN vs prodtools comparison
Pages written: justin-vs-prodtools
Pages updated: index.md
Note: DUNE justIN docs (v01.06.01, fetched live) mapped onto prodtools concepts. Verified mechanics: generic jobs + justin-get-file (DID/PFN/RSE per call), MQL inputs, --monte-carlo N, unallocated→allocated→processed state machine with auto-reset of unlisted files (built-in per-file recovery), --output-pattern/-next-stage + MetaCat .json sidecars. Core inversion documented: JIT allocation vs frozen cnf input lists — justIN has the submit→track→recover loop the direct path lacks; prodtools has deterministic job identity justIN lacks. Poor fits: mixing's structured aux inputs, byte-reproducible fcl. Adoption shape: justIN takes submit/track/recover, prodtools becomes the payload builder (samweb_wrapper seam = single-module MetaCat port).

## [2026-07-07] update | justin-vs-prodtools: n→1 determinism section
Pages updated: justin-vs-prodtools
Note: verified from file_processing.md — multi-file jobs = jobscript loops justin-get-file (no grouping flag); partition non-deterministic on three grounds (live-queue allocation with replica locality, concurrent interleaving, failure-reset reallocating files to OTHER jobs ≤6 attempts). justIN = provenance after the fact; prodtools = prediction before the fact. Matters when merged files are citable artifacts (Cat datasets referenced by name downstream).

## [2026-07-09] production | MDC2025ar mix round — 4 primaries added
Extended templates/MDC2025/mix.json roster (entry 1) with DIOtail95,
RPCExternalPhysical, RPCInternalPhysical, IPAMuminusMichel. Emitted via
`latestDatasets --emit mix --campaign MDC2025ar --skip-produced` (auto-resolved
to MDC2025ap primaries, 5000 files each), pushed `json2jobdef --prod` to POMS map
MDC2025-032.json (9→13 entries, 34599→54599 jobs). All 4 cnf tarballs SAM-registered,
RC=0. Verified: fcldump of DIOtail95 mix fcl shows 4 pileup mixers wired, DbService
Sim_best/v1_3, run 001430 — structurally identical to the 11 ar mixes already in
production. Memory: reference_mdc2025ar_mix_round.

## [2026-07-09] production | RMC ap remake — Phase 1 primaries
Added RMCExternal + RMCInternal @ MDC2025ap to data/mdc2025/primary_muon.json
(resample MuminusStopsCat.MDC2025ac, geom_run1_a.txt, outloc disk). Reduced stats
per user: RMCExternal events 2M→400k keeping 5000 jobs (~17h→~3-4h/job, 5× less
total events ~314k), RMCInternal njobs 5000→1000 (~1.9M events). Pushed --prod to
MDC2025-032 (54599→60599 jobs), both cnfs SAM-registered RC=0. Staged for later:
merge_filter.json RMCExternalCat (artcat merge 5, Phase 2 after grid completion) →
then mix into ar round (Phase 3). Memory: project_rmc_ap_remake.

## [2026-07-09] rule + incident | mixing pileup → resilient
MDC2025ar mix jobs failed with FileOpenError opening a tape pileup file
(NeutralsFlashCat.MDC2025ad, evicted). Root cause: MDC2025 mix template used
inloc=tape and the 4 pileup Cats were tape-only. Rule: mixing pileup must be
resilient (inloc=resilient AND Cats physically staged to /pnfs/mu2e/resilient),
matching the working Run1Ban mixes. Flipped inloc tape→resilient in
templates/MDC2025/mix.json + data/{mdc2025,Run1B,mdc2030}/mix.json mixing entries
(outloc→tape unchanged; stash entries left as-is). Staged the 4 MDC2025 pileup
Cats to resilient (~1470 files, ~156GB) and flipped inloc in POMS map MDC2025-032
ar mix entries. Memory: reference_mixing_pileup_resilient_rule.

## [2026-07-09] incident | Run1Ban mix 54-file loss — mechanism nailed
Full SAM forensics of dig.mu2e.NoPrimaryMix1BB.Run1Ban_best_v1_4-000 (19946/20000).
Four layers: POMS re-queued completed indices (51333 logs/20k outputs); pushOutput
recoverDelay=3600s clobber-rewrote 6240 good outputs (books balance: 26239 records
= 19999 originals + 6240 redeclares; 6293 retires = 6240 paired + 53 dangling);
53 final rewrites (all written Jul 4 23:30–Jul 5 00:19 + one 03:46) vanished from
dCache off-grid Jul 5–9 (no SAM trace; pool-loss-of-unflushed vs cleanup script —
dCache billing decides); sweep retired the 53 danglers Jul 9 21:59:26–33Z (7/s,
sorted burst). Key tools: `with availability retired` + get-metadata by file_id
(Retired Date faithful, calibrated), log-name epochs as round map, cnf jobpars
index mapping. Page: [[2026-07-05-run1ban-mix-recovery-data-loss]]. Memory:
reference_run1ban_mix_recovery_loss.

## [2026-07-10] decision | firstjob index windows implemented
POMS-map entries gained `firstjob` — windows an entry into cnf indices
`[F, F+njobs)` so a dataset can be extended with fresh seeds
(baseSeed = 1 + cnf index) while reusing the existing tarball; the old
version/run-bump convention duplicates physics on same input and is
retired for expansions. Dispatch arithmetic extracted into pure
`resolve_map_index` (+21 unit tests); json2jobdef dedupe now
(tarball, firstjob); mu2ejobsub backend emits `--firstjob/--njobs`;
mkrecovery + db_builder window-aware. First use: MuStopPileup.Run1Ban
5000→+N expansion. Page: [[2026-07-10-firstjob-index-windows]].

## [2026-07-10] run | MuStopPileup.Run1Ban expansion submitted (firstjob first use)
First production use of the firstjob index window: map
poms_map/Run1Ban-pileupext.json (existing cnf.mu2e.MuStopPileup.Run1Ban-001.0.tar,
firstjob=5000, njobs=5000, inloc=resilient) submitted via
`submit_map --backend direct` as mu2epro → cluster 28708717 (5000 jobs,
cnf indices 5000..9999 → baseSeed 5001..10000, sequencers 001470_00005000+).
Pre-staged the 2 MuminusStopsCat.Run1Ban inputs to resilient (tape-custody,
no resilient copy — June run rode the disk cache). Gotcha: jobsub under ksu
needs USER/LOGNAME/HOME/XDG_RUNTIME_DIR re-exported for mu2epro or
condor_vault_storer fails (first attempt submitted NOTHING despite rc=0 —
verified via jobsub_q before retrying). Recovery will be manual mkrecovery
(user choice); Cat step must APPEND. Page: [[2026-07-10-firstjob-index-windows]].

## [2026-07-10] ops | pomsMonitor dashboard refreshed + render import fix
`update_pomsmonitor_web` run (DB rebuilt from MDC202* maps; render step
initially failed: bin/pomsMonitorWeb imported `locate_file` from
utils.db_builder, removed by the 2026-07-06 SAM single-homing refactor —
fixed to import from utils.samweb_wrapper). index.html 29.8 KB /
jobs.json 503 KB (1024 jobs) published 13:01.

## [2026-07-10] analysis | Run1Bai vs Run1Ban stop-rate drop decomposed (measured)
StoppedParticlesDumper (leaves mode, TargetStopFilter) on one MuminusStopsCat
file each (=1e9 resampled events both): ratio 2.56 = 1.58 halo suppression
(v06 set Coll5 material=DSVacuum; 49.6% of Bai stops at r>128mm ending exactly
at r=248 = Coll5 jacket radius; Ban halo/core 0.66 vs Bai 1.62) x 1.62
core-level (1.14 Al thickness 20->17.5mm, ~1.4 beam-parent chain/release).
NO stops beyond r~250 in either config (TS5 bore caps the envelope — the
600mm wall area is irrelevant, as is "tracker-facing radii"). v40 mobile-target
disk measured at z=4236-4250, BEHIND the plate hole (69% disk / 31% plate).
SimEff2 flash x5 = x2.5 interception + ~x2 presumed poly-absorber (unmeasured).
Also: Run1Bai SimEfficiencies2 textFile carries a live x100 eff-column typo
(NeutralsFlashCat 7.196e-08 vs true 7.196e-06; Offline findEff consumes the
eff column). Memory: reference_simeff2_eff_column_and_bai_typo.

## [2026-07-10] incident | nightly extracted validation red since 07-02 (CRV channels)
All 5 extracted jobs crash at first event with CRVCALIBMAKE_BAD_N_CHANNEL
(geometry 2304 vs CRVSiPM/CRVTime 2048) since the 07/02 nightly. Cause:
Offline#1864 (ehrlich-uva, merged 07-02 02:01 UTC) added muon taggers to the
extracted/KPP CRV (+256 ch) with text calibs only — its own description says
DB tables still needed. Nightly fcl reads CRV calib fromDb (Sim_best/v1_5).
Fix: commit 2304-ch tables + extend Sim_best, or switch validation to
epilog_extracted_v04 textFile calib. Logs:
/pnfs/.../valjob2/YYYY/MM/DD/extracted/log/*_crashed. Memory:
reference_extracted_nightly_crv_failure.

## [2026-07-10] analysis | MuStopPileup G4 CPU anatomy (5-way + neutron decomposition)
Measured (2k then 20k-event A/B on the Run1Ban cnf, local): g4run = 94% of job
CPU at 0.75% pass rate; capture-NEUTRON transport = 85% of g4 time, sub-keV
thermal walk = 42% of the whole job; soft photons free; minRangeCut -7% and
distorts the calo-sum keep rate. Every neutron-trimming knob loses kept events
proportionally (timecut100us -18%CPU/-13%kept; 1keV floor -42%/-22%; 1MeV
-72%/-35%; combo=floor) — lost events are the thermal-capture-gamma calo
class, so composition bias, not thinning. Conclusion: no free speedup;
1 keV kineticEnergy floor (pdgId 2112 intersection) is the best-ratio option
IF physics-blessed. Addendum: e+- 1 MeV floor tested (20k) — CPU -11% but
kept -53% and CPU/kept WORSE than baseline (3.24 vs 1.69 s): it kills the
sub-MeV terminal cascade of every calo shower (energy-scale corruption, not
class removal). Never cut charged EM. Memory:
reference_mustoppileup_g4_cpu_anatomy.

## [2026-07-10] incident | Production#557 CI red — CRV_C3 enum vs frozen MDC2020 geometry
All 8 CI physics tests (incl. POT) die at geometry load with "SurfaceIdEnum
invalid enum name: CRV_C3". Root cause: new Offline KinKalGeomMaker (in
GeometryService since the July trk2crv-material work) maps every CRV shield
name to SurfaceId for every job; MDC2020-branch validation fcls pin frozen
geom_common_MDC2020 -> geom_2021_PhaseI_v03 -> crv_counters_v09 (sector C3),
while the modern enum dropped C3 (v10 CRV + M1-M8 taggers). PR is innocent
(diff = output renames + database v1_5). Verified by local repro from the
exact museCIBuild tree: geom_common_current rc=0, geom_common_MDC2020 rc=1.
Fix: tolerant makeCRV upstream (or legacy enum entry). Memory:
reference_mdc2020_ci_crv_c3_breakage.

## [2026-07-11] research | POMS internals pass #2 (recovery machinery + Mu2e wiring)
Source-level (fermitools/poms develop) + local recon. Closed 3 of 4 open
questions from the 2026-04-28 pass (campaign_stages.dataset column;
no map->def auto-derivation; update_campaign_stage payload). NEW substance:
recovery types are JobType-attached ordered chains; ONLY pending_files
verifies output existence (isparentof dims, output_ancestor_depth); the
consumption-based types (process_status/consumed_status/
delivered_not_consumed) re-dispatch finished work — Mu2e MDC2020 inis
configure process_status x2 (mem bumps) = the Run1Ban L1 exposure at config
level; POMS-native guard = switch chain to pending_files. Also: 'draining'
split type is a NO-OP (exclusion lives in the SAM def text); completion
'located' counts outputs (availability physical, create_date>submission) +
2-day force-locate fallback. Mu2e wiring: poms_includes shims ->
Production/CampaignConfig/mdc2025_*.cfg; one static stage_main_runjobdef
serves every MDC2025-NNN.json via %(map)s; MDC2025 recovery config lives
ONLY in the POMS DB (web-UI check = new open question #5). Page:
[[poms-reference]] updated; stale prodtools/poms/ pointer corrected.

## [2026-07-11] run | NoPrimary.Run1Ban-001 remake (100× stats, 10B events)
Pages written: 2026-07-11-noprimary-run1ban-001-remake
Pages updated: none
Push: json2jobdef --prod RC=0 → cnf.mu2e.NoPrimary.Run1Ban-001.0.tar in SAM,
new POMS map MDC2025-033.json (njobs 50000), idx iMDC2025-033. New dataset
name (option B, non-destructive) forced by name collision + 200k-vs-5k
ev/file granularity change; mix.json NoPrimary entries repointed to -001,
merge 10→1 (200k ev/file makes merge-10 = 2M ev/mixing-job). PENDING: POMS
campaign stage for the new map number to dispatch the 50k jobs.

## [2026-07-12] decision | hygiene tiers 1+2 applied; kept-duplication list recorded
Pages written: 2026-07-12-hygiene-tiers-and-kept-duplication
Commits: 3a6b961 (tier 1: dead symbols, locate/definitions dedup, q_* privatized,
fail()/_reorder helpers), af681e1 (tier 2: write_direct_input_fcl unifies the
DRIFTED worker/fcldump direct-input writers; config_utils.cnf_name single-homes
the cnf-name contract, byte-verified vs pushed NoPrimary.Run1Ban-001 cnf;
runmu2e._execute_mu2e). Net −150 lines, 322/322 tests. Tier 3 deferred
(prod_utils runner-family relocation, validation-ladder tabling, campaign-regex
unification-after-parity-check, bin stubs).

## [2026-07-17] update | tier-3 runner-family relocation executed
Pages updated: 2026-07-12-hygiene-tiers-and-kept-duplication
Commit: bff51a4 — the 7 runner functions + private helpers + validate_jobdesc
moved prod_utils→runmu2e (byte-identical bodies; prod_utils 921→345,
runmu2e 359→933; _fetch_file_local/resolve_map_index stayed — submit.py
consumes them). 342/342 tests before and after. Re-evaluated the rest of
tier 3: validation-ladder tabling and bin-stub symlinks have stale premises
(rules already tabled + coverage exists; stubs not byte-identical) — marked
skip. Campaign-regex co-location and json_data typed accessors remain open.

## [2026-07-18] update | /simplify pass applied across utils+bin+web
Pages added: 2026-07-18-simplify-pass-consolidations
Four-agent reuse/simplification/efficiency/altitude sweep; ~26 findings
applied, 342/342 green. New single homes: poms_entry map-dir/pattern +
default_db_path (POMS_DB_PATH honored in-function, WSGI monkey-patch gone),
config_utils.mixing_desc, file_resolver location classifier +
path_from_sam_locations, famtree.output_stem, Mu2eJobBase.setup. New
samweb_wrapper batch surface: metadata_for_files, first_file_in_definition,
definition_creation_date. Batch SAM adoption in copy_to_stash, /api/jobs,
mkrecovery (single scan per entry), build_lineage (known-set walk).
render_static now fails loudly on template drift. Dead json_output mode and
~10 unused imports removed. Skipped as behavior decisions: ntd tier-prefix
whitelist in job_outputs, Job.indef dual grammar, runmu2e normal-mode
double parse.

## [2026-07-18] decision | tool-retirement pass — verdicts applied, ops decommission recorded
Pages written: 2026-07-18-tool-retirement
Evidence-first 11-task pass (`docs/superpowers/plans/2026-07-18-tool-retirement-verdicts.md`)
retired `bin/mkidxdef`+`utils/mkidxdef.py` (`950106c`), `bin/setup_run1b.sh`
(`f5a84ab`), `latestDatasets --names-only` (`a911300`), and — after the user's
"decommission + retire" ruling on a live cgi-bin deployment the design spec
had assumed was unused — the Flask app + JSON-editor UI (`cd955de`). Kept:
all `pomsMonitor` flags, `latestDatasets`/`listNewDatasets` (distinct
charters, no fold), `datasetFileList` (real code callers). Byte-diff gate
(Task 8) surfaced a real `setup_script`-emptying bug in the old WSGI stub;
user accepted the corrected (slower, working) behavior. cgi-bin
deregistration is a human, out-of-repo step, not yet done — runbook in
`web/pomsMonitor/README.md` and quoted on the new page. 344/344 tests green.

## [2026-07-18] update | 2026-07-18-tool-retirement (ops decommission gap: cron also reads the stale checkout)
Pages updated: 2026-07-18-tool-retirement
Reason: final whole-branch review caught that `cron_run_inspect_datasets.sh`
runs `db_builder.py`/`build_lineage.py`/`render_static.py` from the same
synced `cgi-bin/prodtools/` checkout (pinned `3ad4069`) the WSGI shim used —
not just the retired Flask app. The prior runbook wording ("checkout can
stay") was wrong: until synced past this branch, the nightly cron keeps
running the old Flask-test-client render path with the `setup_script` bug.
Runbook in `web/pomsMonitor/README.md` and this page's Ops-decommission
section both gained an explicit sync-checkout step (before/with the
`wsgi.py` deregistration) plus a post-sync `setup_script` verification.

## [2026-07-18] ingest | direct-backend recovery loop implemented (ledger + recover + cron)
Pages written: 2026-07-18-direct-recovery-loop
Pages updated: (none — index.md left for a future lint pass)
Sources: `docs/superpowers/specs/2026-07-18-direct-recovery-design.md`,
`docs/superpowers/plans/2026-07-18-direct-recovery.md`
Reason: `submit_map --backend direct` had no automated recovery. Six-task
TDD plan built `utils/submission_ledger.py` (stdlib-sqlite3 row store,
states active|complete|recovered|exhausted, entry snapshot + absolute
cnf indices + full jobsub id, attempt chains via parent_id), a ledger
hook in `utils/submit.py` (new `--ledger-db`/`--ledger-parent`/
`--no-ledger` flags, full `cluster.proc@schedd` parsing), a scoped-index
extension to `utils/mkrecovery.build_file_maps`, `utils/recover.py` +
`bin/recover` (drain-gate via jobsub_q, SAM-only verification, capped
resubmit through the `submit_map` CLI, `--status`/`--dry-run`/`--row`/
`--max-attempts`, exit 2 on held/exhausted rows), and `bin/recover_cron`
(flock + quiet env + report-only token gate, dated log beside the DB —
not installed in any crontab by this work). 380/380 unit tests green,
all new tests injecting fakes for jobsub_q/SAM/subprocess (no network).
Docs regenerated: `docs/EXAMPLES_schema.md` tool list + tribal-knowledge
bullet, full `EXAMPLES.md` regen (submit_map ledger flags + new
`recover` subsection + updated ops-scripts line), this wiki page.
**Pre-activation checklist pending** (blocks the mu2epro crontab
install): duplicate-declare behavior needs a live verify against a
partially-landed index, one real `recover --dry-run` pass on a drained
cluster, and `jobsub_q --jobid <id> -af JobStatus` passthrough needs
confirming against the GPVM's actual jobsub_lite install. See the wiki
page's "Pre-activation checklist" section.

## [2026-07-19] ingest | sliced-campaign submission (top-up phase on the direct-recovery loop)
Pages updated: 2026-07-18-direct-recovery-loop
Sources: `docs/superpowers/specs/2026-07-18-sliced-submission-design.md`,
`docs/superpowers/plans/2026-07-18-sliced-submission.md`
Reason: POMS launches campaign stages via a server-side `drainingn`/
`nfiles` split-type cron; the direct backend had the slice mechanism
(`submit_map --first N --num M`) but no automation — a human advanced
the cursor by hand. Built on top of the direct-recovery loop merged
2026-07-18 (same ledger DB, same hourly cron, same lock): a new
`campaigns` table in `utils/submission_ledger.py` (entry snapshot,
cursor, slice_size, states active|complete|paused|cancelled,
duplicate-active-tarball refusal), `submit_map --enqueue`/`--slice-size`
(registers, submits nothing), a top-up phase inside `utils/recover.py`
that runs after the existing recovery pass under the same lock
(fast-path skip when no campaigns are active; round-robins whole
slices to active campaigns while `jobsub_q --user mu2epro -af
JobStatus` idle+running stays under a cap resolved `--max-queued` flag
`>` `MU2E_MAX_QUEUED` env `>` `DEFAULT_MAX_QUEUED = 10000`; submit
failure pauses the campaign rather than blind-retrying),
`--pause-campaign`/`--resume-campaign`/`--cancel-campaign` operator
switches, and a dated `submit-YYYYMMDD.log` beside the ledger DB
recording every direct-backend submission attempt (manual, slice, or
recovery resubmit) uniformly. A second, independent fix rode along:
resource requests (`memory`/`disk`/`expected_lifetime`) move into
optional map-entry keys (`utils/poms_entry.resources_of`,
`json2jobdef` passthrough via `append_jobdef`) with precedence CLI
flag > entry key > built-in default, frozen into the ledger/campaign
snapshot at submission time — recoveries no longer silently downgrade
a CLI `--memory 4000MB` to the 2000MB built-in default on resubmit.
434/434 unit tests green (fake queue-count function and fake subprocess
runner, no network). Docs: `docs/EXAMPLES_schema.md` coverage
requirements + three tribal-knowledge bullets, full `submit_map`/
`recover` section regen in `EXAMPLES.md` plus a resource-keys note in
section 3, and a new "Sliced campaigns (top-up phase)" section on the
existing wiki page (enqueue workflow, top-up semantics, pause/resume/
cancel, the three-log-layer debugging story, the resource-key
inheritance fix).
**NOT activated** — gated behind the same pre-activation checklist as
the underlying recovery loop (now four items: the original three plus
confirming `jobsub_q --user mu2epro -af JobStatus` passthrough, since
the top-up queue count is a new call site of that same assumption).
Nothing installed in mu2epro's crontab by this work.

## [2026-07-19] update | workflow hardening — submissions CLI, single-backend submit_map
Pages updated: 2026-07-18-direct-recovery-loop
Sources: `docs/superpowers/specs/2026-07-19-workflow-hardening-design.md`,
`docs/superpowers/plans/2026-07-19-workflow-hardening.md`
Reason: pre-activation review of the direct-recovery/sliced-campaign
subsystem (merged 2026-07-18/19, still not in any crontab) surfaced
multi-operator footguns — the target operators include production
people without this repo's tribal context, so the CLI had to become
safe by default before go-live. Seven-task TDD plan, all landed on
`field-off-option`:
1. **Rename `recover` → `submissions`, verb structure.** The bare
   command is now read-only `status` (explicit `argparse
   set_defaults`, not a hidden fallthrough); mutating actions require
   an explicit verb: `run [--dry-run|--row|--max-attempts|--max-queued]`,
   `pause CAMP_ID [--note TEXT]`, `resume CAMP_ID`, `cancel CAMP_ID`,
   plus a global `--db`. `bin/recover` deleted outright (no alias — no
   muscle memory existed yet); `bin/recover_cron` → `bin/submissions_cron`
   (now just `submissions run` under flock/token-gate/quiet-env,
   unchanged behavior otherwise); cron log renamed
   `submissions-YYYYMMDD.log`; lock file `submissions.lock`.
   `utils/recover.py` → `utils/submissions.py`.
2. **Exit-code honesty in `run`.** Two additions to the needs-attention
   (exit 2) set: a queue-count failure (`jobsub_q` itself unreadable —
   previously skipped top-up silently and exited 0, starving every
   campaign invisibly to cron monitoring) and a *lingering* paused
   campaign (any campaign still `paused` when `run` executes, not just
   the tick that paused it — the signal now repeats every tick until a
   human runs `resume`/`cancel`). Both apply under `--dry-run` too.
   `status` never exits 2 — display, not monitor.
3. **Clean errors and flag hygiene.** Enqueue failures (duplicate live
   campaign, invalid/missing njobs, DB errors) now print a one-line
   `submit_map: <reason>` and exit 1 — no tracebacks for
   operator-reachable errors. `--enqueue --no-ledger` is refused at
   argument validation (a campaign has nowhere to track its cursor
   without the ledger). The old "`--status` + a management flag
   silently ignores the management flag" footgun is resolved
   structurally by the verb split in (1).
4. **Pause-note preservation.** `resume` no longer clobbers the note
   explaining *why* a campaign was paused; `pause` gained an optional
   `--note TEXT` (default unchanged). `cancel` behavior unchanged.
5. **Scratch-dir cleanup.** One shared helper (used by both the
   sliced-campaign `submit_slice` and the recovery resubmit path)
   creates the child `submit_map`'s scratch map dir and removes it in
   `finally` after the child completes, success or failure — hourly
   cron was accumulating `mkdtemp` dirs in `/tmp` indefinitely.
   Cleanup failure warns, never raises.
6. **`submit_map` single-backend (direct-only) — `mu2ejobsub` backend
   retired.** Deleted: the `--backend` flag, `_submit_entry_mu2ejobsub`,
   `build_mu2ejobsub_argv`, and the backend dispatch in `submit_entry`;
   passing `--backend` anything is now an argparse error. `submit_slice`
   and the recovery resubmit path drop `--backend direct` from their
   child `submit_map` argv. **Boundary — untouched by this change:** the
   upstream `mu2ejobsub` tool, the POMS launch path that drives it,
   `runmu2e`'s worker-side Perl-shim compatibility for POMS-launched
   workers, and the Perl parity tests — all fully supported, unchanged.
   Only prodtools' own Phase-1 CLI *driver* of `mu2ejobsub` is gone.
   Policy going forward: `template`/`direct_input`/`g4bl` entry modes
   and HPC submission are not submittable via `submit_map` (the direct
   worker doesn't support them) — they run via POMS campaigns or the
   upstream `mu2ejobsub`/`mu2eg4bl` CLIs directly.
7. **Docs** (this update): wiki runbook
   `2026-07-18-direct-recovery-loop` respelled throughout (every
   `recover` invocation, `recover_cron`, the cron log/lock names, the
   5-item pre-activation checklist — items unchanged, spellings
   updated) plus a new **Operator quickstart** section (POMS-vs-direct
   decision tree including where template/direct_input/g4bl/HPC
   submissions live and the never-submit-both-paths warning; the human
   ksu environment for running `submit_map` as mu2epro; how to read
   `submissions` output; a one-line-per-cause exit-2 playbook covering
   all seven causes). `docs/EXAMPLES_schema.md` + full regen of the
   affected `EXAMPLES.md` sections (tools list, `submit_map`, the new
   `submissions` subsection replacing `recover`, troubleshooting
   entries matching the current `submit_map:`/lock/enqueue error text).
   460/460 unit tests green.

**Decided against — cross-path ownership key.** An earlier draft of
this hardening pass would have answered "nothing stops
double-submitting an entry POMS already runs" with a `"backend":
"direct"` map-entry key that `submit_map` would refuse to submit
without. Dropped by user decision 2026-07-19: the longer-term plan is
to move away from POMS entirely, so the key would be scaffolding for a
coexistence period that's meant to end, and its per-entry friction
would outlive its usefulness. During the transition the risk is
carried by the operator decision tree (this update's Operator
quickstart section) and the standing "ask how an entry was submitted
before recovering/resubmitting" rule. See "Decided against" in
`docs/superpowers/specs/2026-07-19-workflow-hardening-design.md` for
the full ruling; revisit only if a real cross-path near-miss occurs
before POMS is retired.

Still **NOT activated** — same pre-activation checklist as before
(now read with the new spellings), nothing installed in mu2epro's
crontab by this work.

## [2026-07-21] incident+update | first live direct campaign — jobsub_q -af unreliable, caught by count-error

First production use of the sliced-campaign workflow (supervised
manual mode, no cron): RMCPhaseSpace External mixes pushed to the
DEDICATED map `MDC2025ar-rmcextmix.json` (2 entries, 14,000 jobs —
deliberately NOT MDC2025-033: map separation is the cross-path
double-submit guard now that the ownership key was decided against).
Campaign 1 enqueued (`0NExternal`, slice 500). **First tick submitted
ZERO jobs and exited 2 with count-error**: `jobsub_q --user mu2epro
-af JobStatus` on this jobsub_lite returns blank attribute values,
and some flag orders silently DROP the --user filter and dump every
experiment's queue (13MB). Exactly the failure class the exit-code
honesty change (spec Change 2) and checklist items 3+4 existed for —
the loop refused to submit blind. Fix (commit 4467a7a): both queue
probes (`total_queued`, `queue_state`) now parse the DEFAULT jobsub_q
table, fail-closed (`_jobsub_table_states`: header required, skip
token noise + `N total;` summaries, jobid-regex rows with one-letter
ST at field 6, anything else → None). Empirical shapes captured
2026-07-21: drained = header + zero summary, no rows; DAG children
keep row geometry with the node name in OWNER. Second tick: 500 jobs submitted (cluster 92625184,
indices 0-499, ledger row 1), second slice correctly cap-waited
(690+500 > 1000). Campaign at cursor 500/7000; cap 1000 self-holds
until the queue drains. Checklist status: items 3+4 resolved by fix,
item 2 (real dry-run on drained row) pending the drain; kill-test
still pending; duplicate-declare opportunistic.

## 2026-07-21 — htcondor bindings: available, deferred

Followed up "is there a jobsub_q python library?" with a real search.
Correcting yesterday's entry: the bindings are NOT missing from this
node — RPM `python3-condor-23.0.28-1.el9`,
`/usr/lib64/python3.9/site-packages/htcondor`, imports fine from
`/usr/bin/python3`. `import htcondor` fails under `muse setup ops`
only because that env swaps python 3.9 → spack cvmfs 3.10.14; the 3.9
C-extensions cannot load into 3.10, so PYTHONPATH additions do not
help. jobsub_lite solves this by pinning every `/opt/jobsub_lite/bin/`
script to `#!/usr/bin/python3 -I` (isolated mode, ignores our
PYTHONPATH) — the same escape hatch is open to us.

Verified from inside the ops env: `/usr/bin/python3 -I` +
`htcondor.Collector()` auto-resolves gpcollector04/03.fnal.gov, all 8
schedds queryable, `Owner=="mu2epro"` → `{1:174, 2:19, 4:34}`
(idle/running/completed). No auth setup, no token handling, no text
parsing — structured ClassAds. `pip install htcondor` into the ops
3.10 would also work (manylinux wheel, bundled libcondor) but adds a
non-stdlib dep to the mu2epro path.

Also inspected `/opt/jobsub_lite/lib/jobsub_api.py`, which exposes
`q()`, `submit()`, `SubmittedJob`. Not an upgrade: `q()` shells out to
`jobsub_q` and regex-parses the same default table with a looser
pattern (`\S+` for status, no header requirement, no fail-closed), so
on Monday's malformed output it would have matched garbage rows and
returned a wrong count — precisely the failure the exit-2 honesty
change exists to catch.

Decision: keep `_jobsub_table_states` as-is. Not changing the counting
logic of a loop whose first live campaign has 500 jobs on the grid.
When adopted, the shape is a ~15-line helper invoked as
`/usr/bin/python3 -I` returning JSON, with the table parser as
fallback. See [[reference_jobsub_q_af_unreliable]].

## 2026-07-21 — logs went to tape on the first direct campaign (fixed)

Caught by inspection, not by a test: the first 500-job slice put its log
dataset on `enstore:/pnfs/mu2e/tape/phy-etc/log/...` (nearline). Every
POMS-submitted sibling of the same mix round — NoPrimaryMix1BB,
RPCInternalPhysicalMix1BB — has logs on
`dcache:/pnfs/mu2e/persistent/datasets/phy-etc/log/...`.

Root cause: `job_common.log_storage_location()` returned the FIRST data
output's location, and this entry declares `dig.mu2e.*.art -> tape`, so
logs inherited tape. The POMS path never hit it — `runmu2e.py:900`
calls `push_logs(fcl, ...)` with no location and takes the 'disk'
default. Only the direct path (`runmu2e.py:805`) passes a location.

The function was not gratuitous: a non-mu2epro account whose data goes
to `scratch` has no `storage.modify` on `/mu2e/persistent/datasets`, so
the 'disk' default 403s. Real problem, wrong key — it keyed on the data
location instead of on whether the account can write to persistent, so
it over-applied to tape production.

Fix (2eb8b87): logs -> 'disk' unless the data location is 'scratch'.
Token scoping in `submit.py` already computed the log scope separately,
so a tape campaign now requests BOTH
`/mu2e/tape/datasets/phy-sim/dig/mu2e` and
`/mu2e/persistent/datasets/phy-etc/log/mu2e` — verified. Added
`TestLogStorageLocation` (6 tests); the function previously had none,
which is how this reached production. 469 tests OK.

Deployment: `_bundle_prodtools` is mtime-gated, so the stale
`/tmp/prodtools-mu2epro.tar` (00:16) rebuilds on the next submission.
No manual step.

DECISION: the 500 tape logs stay put. Relocating means a tape->disk
read (against standing policy) to fix small, rarely-read files. The
dataset stays split — 500 nearline, 6500 on persistent — and that is
accepted. Do not "fix" it later without re-litigating.

Lesson: a helper that silently changes a storage class needs a test at
birth. Grep for other places the direct path diverges from the POMS
path by passing an explicit value where POMS takes a default.

## 2026-07-21 — second slice: first full reconcile + top-up tick

Ran `submissions run --dry-run --max-queued 1000` on the drained row
(pre-activation checklist item 2) — the first real dry-run against a
completed submission. It predicted exactly what the live tick did:
`row 1: would close complete (500 indices verified)`, one slice of 500,
then cap-wait.

Live tick: row 1 closed complete, cluster **70966619** (jobsub03), 500
jobs = indices 500-999, ledger row 2 active, campaign cursor
1000/7000, `cap-wait=1`. RC=0.

Cap arithmetic reads oddly at first glance and is CORRECT: the top-up
loop submits then does `count += n` and re-loops, so `193 idle+running`
becomes `693+500 > 1000` on the second pass. One slice out, then self-
hold. Not a double-count — do not "fix" it.

Log-location fix shipped: `_bundle_prodtools` is mtime-gated and
rebuilt `/tmp/prodtools-mu2epro.tar` at 10:06 (verified the fixed
marker is inside the shipped tarball). This slice's logs should land on
persistent disk.

OPEN CHECK ON DRAIN: `samweb locate-file` a log from cluster 70966619 —
expect `dcache:/pnfs/mu2e/persistent/datasets/phy-etc/log/`, NOT
`enstore:`. Token storage.modify scopes are not exposed on the condor
job ad, so placement is the only real proof. If it is tape again, stop
before slice 3.

## 2026-07-21 — first real recovery: index 519, scoped with --row

Slice 2 drained 499/500. `verify_row` (run read-only as oksuzian, no
ksu) named the gap: **index 519**, position 19 of the 500-index window,
`partial=[]`. Not a boundary index and no streams landed at all —
combined with dig count == log count, the job never reached the push
stage. Single-job grid attrition (eviction / node failure), not
systematic. 1 in 1000 across both slices.

Cause is UNPROVEN and will stay that way: `Schedd.history()` times out
on every schedd tried (`HTCondorIOError: Timeout when waiting for
remote host`), three attempts across jobsub02/03. Live-queue `query()`
works fine — it is history specifically that is unreachable. Exit codes
and hold reasons for finished jobs are therefore unobtainable here,
which independently validates verifying OUTPUT EXISTENCE rather than
exit codes.

Recovery run scoped with `submissions run --row 2` — `--row` skips
top-up, so the campaign did not advance past the agreed 1000-job stop.
Dry-run confirmed the scoping first (no top-up line emitted at all).
Result: row 2 -> `recovered`, row 3 active (attempt 2, parent 2, 1
index), cluster **29255796** on jobsub05, campaign cursor still
1000/7000.

`--row` is the right tool whenever recovery is wanted without campaign
advancement — do not reach for pause/resume, which trips the exit-2
lingering-paused-campaign check for no reason.

## 2026-07-21 — truncated resilient pileup file: root cause and fix

Index 519 failed twice, identically, with no output AND no log. The
reproducibility is what cracked it: attrition does not repeat.

`jobsub_fetchlog -G mu2e --jobid 29255796.0@jobsub05.fnal.gov` returned
the sandbox (this WORKS even though `Schedd.history()` times out on
every schedd, and even for a mu2epro job run as oksuzian — reach for it
before concluding "cause unknown"). The .out held the answer:

```
Fatal Root Error: TNetXNGFile::Init
  .../resilient/.../NeutralsFlashCat/MDC2025ad/art/
  dts.mu2e.NeutralsFlashCat.MDC2025ad.001430_00000637.art
  is truncated at 1048576 bytes: should be 113643009
```

Exactly 1 MiB — an interrupted dCache copy from the 2026-07-09
staging. The file EXISTS, so every existence-based check passed; only
art found out, at open time.

Scan of all 1470 staged pileup files by PER-DATASET median size found
exactly one bad file. (An absolute 10 MB threshold gives ~200 false
positives — EleBeamFlashCat files are legitimately ~3 MB while
NeutralsFlashCat are ~112 MB. Use `size < median/10`.)

Blast radius computed offline from the cnf tarball (pileup assignment
per index is deterministic): 9 of 7000 indices — 519, 1234, 1481, 1686,
1934, 2376, 2513, 3686, 6915. Only 519 was in the submitted range.

FIX: re-staged tape -> resilient as mu2epro. Source was
ONLINE_AND_NEARLINE so no recall. Copied to a `.restage.$$` temp,
verified size, `mv -f` over the bad file — no window with no file.
Verified size 113643009, ADLER32 cebd4339 matching tape (via dCache
`.(get)(<file>)(checksums)`, no 113 MB re-read), and a ROOT open
showing 90489 Events.

ROOT GAP (not yet fixed): `stash_utils._copy_dataset` runs `cp` with no
post-copy size or checksum check, so a partial copy is silently
accepted at staging time. That is why this sat undetected for 12 days.
A verify step there is the real remedy — see also the pushOutput log
bug below, which is why the failure left no SAM log to diagnose from.

SECOND BUG (not yet fixed): when the data push is skipped because mu2e
failed, pushOutput's log push errors `parents file parents_list.txt not
found` and STILL exits RC=0, so the log never reaches SAM. Failed jobs
are not debuggable in SAM — defeating runmu2e's always-push-logs
design. Corollary: `log count == dig count` when both are short does
NOT prove "died before push"; it can equally mean the log push
no-oped. Do not infer failure stage from that equality.

## 2026-07-21 — input pre-flight check shipped (check_inputs)

New `utils/check_inputs.py` + `bin/check_inputs` + a gate in
`submit_map --enqueue`. Motivated by today's index-519 incident: a
1 MiB truncated pileup replica on resilient that passed every existence
check and killed 9 of 7000 jobs deterministically. The check verifies a
campaign's inputs are readable BEFORE jobs launch — resilient pileup
present and byte-size-matching SAM (direct stat; mdh is blind to
resilient), tape inputs staged (mdh query-dcache, not NEARLINE).
Read-only, block-only (exit 2), fails closed. Detects and defers
prestaging to /prestage; the enqueue gate refuses to create a campaign
with unreadable inputs. Built via subagent-driven-development (7 tasks,
TDD); suite 474 → 507. Full rationale on
[[2026-07-21-input-preflight-check]].

Still open from the incident (NOT addressed by this feature): staging
(`stash_utils._copy_dataset`) accepts a partial `cp` with no size/
checksum verify — the actual root cause of the truncated file — and
pushOutput's log push silently no-ops on the failure path (fixed the
specific parents_list.txt trigger in 81962f7, but pushOutput still exits
0 after an internal ERROR).

## 2026-07-22 — RMCPhaseSpace0NExternalMix1BB: production resumed (1000→1500)

Index-519 recovery closed: the re-staged NeutralsFlashCat file let attempt 3
(cluster 92640949) produce output; outputs for indices 0-999 now 1000/1000
(dig+log). Ledger row 4 reconciled `complete` on this tick — chain 2→3→4
fully resolved.

Resumed production at the agreed conservative pace (--max-queued 1000, "one
more slice"): cluster **29263198** (jobsub05), 500 jobs, indices 1000-1499,
ledger row 5. Cursor 1000→1500/7000. Self-holds at cap (794 in flight).
Dry-run predicted it exactly (row 4 would-complete + 1 would-slice). Cron
still not installed — advancing via supervised manual ticks.

## 2026-07-22 — INCIDENT+FIX: submissions drain-check fail-opened (premature recovery)

Raised slice_size 500→2000 (manual `UPDATE campaigns` — no CLI verb for it;
cap is the per-tick lever, slice_size is frozen at enqueue). The 2000-job
slice fed cleanly (cluster 29281091, indices 4000-5999, row 13; cursor
4000→6000/7000). But the same tick's verify pass marked rows 9/10
`recovered` and resubmitted 142+158 indices **while ~126 of their jobs were
still state R** — a premature double-submit.

Root cause: `queue_state()` probed `jobsub_q --jobid <cluster>.0@schedd`
(the representative proc-form id stored per row). On this jobsub_lite the
proc-qualified form matches NOTHING — `jobsub_q --jobid 29281091.0@jobsub05`
returned `0 total` while `jobsub_q --group mu2e | grep '^29281091\.'` showed
1976 running (row 13's own slice, proc .0 among them). queue_state fail-
OPENED that empty-but-valid table to `drained`, so the skip-gate never
fired. Cluster-form `<cluster>@schedd` was ALSO unreliable (undercounts /
zeros during churn) — jobsub_q is eventually-consistent across query paths,
so the fix can't be a smarter count.

Fix (commit e090116): fail-closed cluster-membership check. `live_clusters()`
takes ONE `jobsub_q --user mu2epro` snapshot per tick (the complete
collector view `total_queued` already trusts) → `{cluster:[states]}` or None
(untrusted/unlaunchable). `cluster_queue_state(cluster_id, snapshot)`:
None→error (never drained), absent/terminal-only→drained, any idle/running→
running, all-held→held. `process_row` keys on `row['cluster_id']`;
`_run_pass` fetches the snapshot once and threads it in. Validated live
(dry-run): rows 11/12/13 (running) now correctly "jobs still in queue —
skip". Suite 511→512.

The already-fired recovery of rows 9/10 is self-healing — duplicate outputs
dedupe via pushOutput/completeness — so no cleanup. **Large slice_size
amplifies this exact hazard** (a 2000-job slice would resubmit up to ~2000
duplicates on a fail-open tick); the fix removes the amplifier. See
[[2026-07-18-direct-recovery-loop]].

## 2026-07-22 — RMCPhaseSpace0NExternalMix1BB: fully submitted 7000/7000 (fix validated in prod)

Closing tick (fixed code, cap 3500) fed the final slice: cluster **92690597**
(jobsub02), indices 6000-6999, 1000 jobs, ledger row 14. Cursor 6000→7000;
`campaign 1: fully submitted — complete`.

The same tick proved the drain-check fix (e090116) in production: **row 13
(the 2000-slice's 3 still-running tail) correctly `jobs still in queue —
skip`** instead of being mass-recovered. Rows 11/12 (the rows 9/10 recovery
children) verified `complete` (142+158 indices) — outputs landed, chain
closed. Jobs succeed and register promptly: `dig` dataset held 5997/6000
files for indices 0-5999 with exactly the 3 in-flight jobs outstanding; no
duplicate inflation despite the earlier premature recovery (self-healing
dedup confirmed).

Review verdict (brainstorming pass): fix accepted as-is. `--user mu2epro`
empirically matches the independent `--group mu2e` view cluster-for-cluster,
so the membership drain signal is complete and trustworthy; residual SAM-
registration-lag window is narrow and self-healing — a debounce would be
over-engineering. Remaining: rows 13 (3 jobs) + 14 (1000 jobs) verify as
they drain. See [[2026-07-18-direct-recovery-loop]].

## [2026-07-25] update | Mix merge factors sized to ~5 GB with exact, round job counts

Re-derived all 19 per-desc `merge` values in `templates/MDC2025/mix.json`
against the au round's resolved input campaigns. Ten changed; all 19 now
divide their input file count exactly, and 18 land on a round job count
(total 7,721 jobs, 3.86–6.49 GB/file).

Key enabler: the entire MDC2025ar mix round ran at **merge 1** (every
output file count equals its input file count), so output-size ÷ file-count
is bytes-per-input-file directly — measured, not inferred from previously
rounded merge factors.

Two impossibilities recorded rather than papered over: `ensembleMDS3c`
(4960 = 2^5·5·31 admits no round job count) and `IPAMuminusMichel` (ideal
merge 3.08, and 3 does not divide 5000). Open concern: `RPCExternalPhysical`
at merge 100 runs 50 jobs, sampling ~50 of 1000 NeutralsFlashCat pileup
files. See [[mix-merge-factor-sizing]].

## [2026-07-25] update | MDC2025au mix round — wave 1 submitted (500 jobs)

Wave 1 of the au mix reprocessing submitted: FlatGamma (125),
RMCPhaseSpace0NInternal (125), RMCPhaseSpace1NInternal (50),
MuCap1809keVCalo (200) = 500 jobs / 2.8 TB, clusters 29308498/29308499/
92753604/29308501, ledger campaigns 6-9 rows 22-25. 0 held. Two local
`mu2e -c -n 2` smokes exit 0 before the push.

Split into waves deliberately to validate au mixing before committing
wave 2's 6,821 jobs / 36.4 TB, which is blocked on an mdh residency
check for four tape-backed inputs (IPAMuminusMichel, PbarResampling,
RPCInternalPhysical, ensembleMDS3c).

Two corrections recorded: direct campaigns use a throwaway /tmp map (NOT
a new file under poms_map/, and never an append to a POMS-active
MDC2025-NNN.json), and `json2jobdef --prod` is idempotent so re-running
it is the correct way to add an already-pushed cnf to a map — hand-
editing skips the index-definition rebuild. Both /mu2epro-run and
/mu2epro-submit amended accordingly. See [[2026-07-25-mdc2025au-mix-round]].

## [2026-08-08] update | POMS-removal final-review polish (index/log entries, stale comment, dead code)

Pages updated: index.md (new Decisions entry for
[[2026-08-08-retire-poms-backend]]; superseded-by pointers added to the
three older bullets — `2026-07-02-jobdef-arithmetic-and-tbs-njobs`,
`2026-07-10-firstjob-index-windows`, `justin-vs-prodtools` — that still
described mkrecovery/db_builder as live mechanics).

Reason: the whole-branch final review of the POMS-removal work
(`.superpowers/sdd/2026-08-08-poms-removal/final-review.md`) flagged
that `wiki/pages/2026-08-08-retire-poms-backend.md` was unindexed and
unlogged — a SCHEMA.md obligation triggered by adding the page, not
pre-existing drift — plus three index summaries still presenting
retired tools as live. Same commit also fixed the code-side minors the
review named: reworded the present-tense `DEFAULT_POMS_DIR`/
`POMS_MAP_PATTERN` comment in `utils/map_entry.py` to document the
external mu2epro convention as intentionally unreferenced; deleted the
now consumer-less `q_dataset_below_sequencer`/`q_dataset_files_named`
query builders from `utils/samweb_wrapper.py` (verified zero remaining
references repo-wide); realigned the `map_entry` import continuation
indentation in `utils/submit.py` (stale from the `poms_entry` rename,
one column short/long); de-duplicated the `--indices-file` help text's
double "ignored". `[[slug]]` cross-ref additions and the EXAMPLES.md
tag-pointer bullet remain deferred per the review's own triage.
Source: .superpowers/sdd/2026-08-08-poms-removal/final-review.md

## [2026-08-12] update | Run1B consolidation landed; branch retirement prepared
Added [[2026-08-12-run1b-consolidation]]. Offline #1923 merged 2026-08-12
(main @ 38f6943d5), joining #1927; Production #565 and 1dacb738 also on
main, so all four pieces of the consolidation are in. Verified on main:
all three production geometries present; v40 differs from the branch copy
only in commented-out dead lines; v01 differs FUNCTIONALLY (branch adds
mu2e.detectorSystemZ0 and the EMC source VD positions) and no code on
main reads inDS2Vacuum, so a re-run of a v01 campaign exits 0 with the
wrong world. Recorded the freeze in data/Run1B/README.md. Archive tag
run1b-archive-2026-08-08 created locally on the branch tip
(5122019310278bbfada64ec68098ce6bf6bb5f66); push and branch deletion are
the user's to run.
Source: docs/superpowers/plans/2026-08-08-run1b-consolidation.md Task 7

## [2026-08-12] update | Run1B branch kept, not deleted
Correction to the entry above: the user declined branch deletion. The
`Run1B` branch stays in Mu2e/Offline, frozen — consolidation is complete
so nothing further lands on it, and it remains the source-code record of
v02-v06, the fuller v01, and the un-ported Mu2eWorld.cc /
constructVirtualDetectors.cc changes. The tag run1b-archive-2026-08-08
was NOT pushed; it exists only in the local scratch clone at
5122019310278bbfada64ec68098ce6bf6bb5f66 and is redundant while the
branch lives. Push it first if the branch is ever deleted. Updated
data/Run1B/README.md, the wiki page, and the index accordingly.

## [2026-08-12] update | Merged Run1B consolidation verified on main
Built and ran Offline main (38f6943d5) with Production 5aa34efb and
mu2e-trig-config 51b30e6 in a scratch Muse workspace, because CI never
built the merged result (pending, no statuses on the merge commit).
muse build exit 0; gdmldump_run1_b_v40 exit 0 with no overlaps or G4
exceptions; Run1BReco.fcl -n 1 exit 0 over a prestaged real digi from
dig.mu2e.CosmicCRYAllMix1BB.Run1Ban_best_v1_4-000. fhicl-dump confirmed
the smoke resolved to geom_run1_b_v40.txt + bfgeom_no_field.txt, so it
exercised the newly-landed geometry and not a default.
Source: docs/superpowers/plans/2026-08-08-run1b-consolidation.md Task 7 step 2

## [2026-08-20] ingest | jobwait 0/N ok — jobsub_history drops -name schedd
Pages written: 2026-08-20-jobwait-jobsub-history-drops-schedd
Pages updated: index.md
## [2026-08-24] update | Incident: cosmic livetime integer truncation (Run1Ban dts = 0)

## [2026-08-27] update | Incident: inloc fallback rendered with declared proto (campaign 94)
Pages written: 2026-08-27-inloc-fallback-rendered-with-declared-proto
Pages updated: index.md

## [2026-08-28] update | Incident: corrupt basket in two digs passes integrity gates (campaign 83, fnpc18003)
Pages written: 2026-08-28-corrupt-basket-dig-passes-integrity-gates
Pages updated: index.md

## [2026-08-28] update | Decision: workers run prodtools from cvmfs releases; dev tarball removed
Pages written: 2026-08-28-workers-run-prodtools-from-cvmfs-releases
Pages updated: index.md

## [2026-08-28] update | Read-back validation gate added to the worker (corrupt-basket incident)
Pages updated: 2026-08-28-corrupt-basket-dig-passes-integrity-gates

## [2026-08-28] incident | Self-account submit blocked by expired kerberos ticket; grid smoke as oksuzian verified
Pages updated: 2026-08-28-self-submit-fails-on-expired-kerberos-ticket, index.md

## [2026-09-01] update | g4bl revived as a direct-backend entry mode; retired path marked historical
Rewrote g4bl-runner.md's "Current execution path" section: g4bl is now
`"runner": "g4bl"` in the prodtools direct backend (spec+plan
2026-08-31, commits 8d5182c..469a2f6) — self-describing cnf
(work/+jobpars.json), zero new MCP tools, ledger/slicing/recovery
unchanged. Output/log names are owner-aware
(`nts.<owner>.<desc>.<dsconf>.<seq>.root`, never a literal `mu2e`) —
a hardcoded-`mu2e` defect inherited from the retired path was found
live in the 2026-09-01 local smoke (`DESTINATION MAKE_PARENT HTTP
403` for a self-submitted cnf) and fixed in dd0d437; the smoke then
confirmed the push chain end to end as self (nts declared in SAM
under the owner-routed usr-nts namespace; log push blocked only by a
known local-harness limitation, not worker code). The mu2ejobsub-era
`process_g4bl_jobdef` implementation and its POMS-map shape are
retired (2026-07-19) and now documented as historical; the `401e3da`
native-AL9-spack execution recipe is kept verbatim — it is exactly
what the new worker branch runs, only the caller changed. Grid
rollout is pending the prodtools v3.3.1 cvmfs release.
Pages updated: g4bl-runner, index.md
Source: docs/superpowers/specs/2026-08-31-g4bl-entry-mode-design.md, docs/superpowers/plans/2026-08-31-g4bl-entry-mode.md, .superpowers/sdd/2026-08-31-g4bl-entry-mode/progress.md

## [2026-09-01] update | Incident: direct-backend art logs never carried the SAM manifest (fixed v3.3.2)
Wrote incident-mu2e-log-manifest-never-landed: `_direct_dispatch`
appended the `mu2egrid manifest` block only `if
Path(log_file).exists()`, but nothing created the SAM-named log
before that point on a worker — `push_logs` created it afterwards by
copying the jobsub log, so the manifest step always found the file
missing. g4bl was exempt only because its runner streamed its own
log file first. Evidence:
log.mu2e.CeEndpoint.Run1Ban-001.617-1781534797.log (0 matches for
`mu2egrid manifest`; line 891 shows the jobsub-log copy happening
after the point where the manifest would have been appended). Fixed
in commit `92dc555` ("fix(runmu2e): materialize the SAM log before
the manifest step"): `_materialize_log` now copies the jobsub log
first, `_finish_job` appends the manifest for both runners. Also
updated g4bl-runner.md (its references to the now-retired g4bl
dispatch function were stale — the runner is now `_run_g4bl_job` ->
`JobRun` -> the shared `_finish_job` tail) and EXAMPLES_schema.md
section 7 with the shared push-tail description and the pre-v3.3.2
missing-manifest caveat.
Pages written: incident-mu2e-log-manifest-never-landed
Pages updated: g4bl-runner, index.md
Source: .superpowers/sdd/2026-09-01-runmu2e-runner-consolidation/task-5-brief.md

## [2026-09-01] update | Manifest incident had a second, deeper layer: pushOutput's writeLog discards the file append
Final-review pass on the runmu2e consolidation branch found that
92dc555 (materialize the log before the manifest) was NOT sufficient:
OfflineOps pushOutput's `writeLog` (Util/pushOutput.py:801)
`os.remove()`s every `log`-tier file it pushes and rewrites it from
`$JSB_TMP/JOBSUB_LOG_FILE` before declaring it, for every
disk/scratch/tape destination — discarding whatever `_emit_manifest`
had appended to the file. Only the `outstage` path (ifdh, no
pushOutput) ever shipped runmu2e's own file untouched. Fixed in commit
`987f987` ("fix(runmu2e): print the SAM manifest to stdout, not just
the log file"): `_emit_manifest` now builds the manifest block once,
appends it to the file (still serving `outstage`), and prints the
identical block to stdout — which IS `$JSB_TMP/JOBSUB_LOG_FILE` on a
worker, so it survives `writeLog`'s rewrite. Also wrapped the
materialize/manifest step in `_finish_job` in `try/except OSError` so
a failure there (e.g. ENOSPC) can never skip `_push_all` (M1), and
fixed two stale comments: `utils/jobsub_argv.py:147` named
`runmu2e._direct_dispatch` as the `process_jobdef` consumer (it's
`_run_mu2e_job`), and `_finish_job`'s manifest comment cited
`mu2eClusterCheckAndMove` as a consumer, which has no implementation
in this repo. Renamed incident-mu2e-log-manifest-never-landed →
2026-09-01-mu2e-log-manifest-never-landed (date-prefix convention) and
rewrote its Root cause as the two stacked layers above; updated
`docs/superpowers/specs/2026-09-01-runmu2e-runner-consolidation-design.md`
(§1, §2.3, §3.1, §6) and `docs/EXAMPLES_schema.md` §7 to describe the
print-based mechanism.
Pages written: 2026-09-01-mu2e-log-manifest-never-landed (renamed from incident-mu2e-log-manifest-never-landed)
Pages updated: g4bl-runner, index.md
Source: .superpowers/sdd/2026-09-01-runmu2e-runner-consolidation/final-fix-report.md

## [2026-09-02] update | sim-epochs design proposal

New page `2026-09-02-sim-epochs-design`: catalog design rooted at dig patterns, membership rule, remake cases, generation/format attributes, derived products, phases, Slack draft for Ray.

## [2026-09-02] ingest | trkqual xgboost inf single-file loss

New page `2026-09-02-trkqual-xgboost-inf-single-file-loss` from job log 86501262@jobsub01 and condor history 71817349@jobsub03.

## [2026-09-02] update | dev prodtools tarball restored as opt-in

Amended `2026-08-28-workers-run-prodtools-from-cvmfs-releases` (restored mechanism from 4314038^, opt-in via non-cvmfs `--prodtools-dir`, digest-pinned `prodtools_tar`/`prodtools_ref`, mu2epro refused) and `g4bl-runner` (grid smoke without a cvmfs release).

## [2026-09-02] update | g4bl grid smoke passed via dev prodtools tarball

`g4bl-runner` gains the grid smoke section (self campaign 5, cluster 29824782@jobsub04, 3 jobs exit 0, nts+logs in SAM, SAM log shows tar mode and 2 manifest lines); `2026-09-01-mu2e-log-manifest-never-landed` records the first SAM-declared log carrying the manifest; the cvmfs-release decision page notes the validation.

## [2026-09-02] update | data/g4bl/g4bl.json checked in

`g4bl-runner` now points at the checked-in config `data/g4bl/g4bl.json` (G4blSmoke entry, dsconf MCPTest007 next free); EXAMPLES regenerated for the three command sites.

## [2026-09-03] update | g4bl_params entry key

`g4bl-runner` documents the optional `g4bl_params` dict (command-line `key=value` overrides, worker-owned names refused) so deck modes such as `READ_Beam_File=1` come from the JSON instead of an edited `.in`.

## [2026-09-04] update | beamkit implemented; first g4bl thin-client grid smoke

## [2026-09-04] update | beamkit architecture pass: five bugs, identity/publishing/naming re-homed

`beamkit` records the pass (`1ff5d29..848206f`, 221 tests): make_recoveries uses the bare tick on a `complete` campaign, a failed push's campaign is adopted, rc=2 is state `needs_attention`, inputs are refused before side effects, and the bridge has a contract test against real prodtools.
- 2026-09-04 beamkit simplify pass: one error base, direct FastMCP registration, leaner record; see [[beamkit]].
- 2026-09-05 `submissions cancel --close-rows` refused a `complete` campaign (complete -> cancelled is not a transition), so a one-slice campaign with doomed rows could not be abandoned; fixed on branch close-rows-on-complete, beamkit smoke campaign 6 row 12 closed. See [[beamkit]], [[g4bl-epsmax-deck-gap]].
- 2026-09-05 beamkit second grid smoke on prodtools v3.3.2 (release path, no dev tarball): campaign 7, 3/3 exit 0, first beam file built. See [[beamkit]].
- 2026-09-05 beamkit sizing run (campaign 8, 10x1000 events, v3.3.2): 10/10 green, ~1.4 s/event, 1.07 GB RSS, bm beam file 0.81 rows/POT at ~107 B/POT. See [[beamkit]].
- 2026-09-05 prodtools push_file (branch push-file) + first published beam file etc.oksuzian.G4blBeamBeam-bmpub.e470313.0.txt with 10 parents; beam-file name fixed to six fields. See [[beamkit]].
## [2026-09-11] update | sim-epochs moved out of prodtools

- Cut with `git filter-repo` on 2026-09-05 to github.com/oksuzian/sim-epochs (transfer to Mu2e pending); PR #58 closed unmerged 2026-09-11, prodtools `main` never carried `utils/epochs`. The design page is now a pointer; full design, glossary and ADRs 0003–0006 live in the new repo. Prodtools owes ADR 0003 (`runmu2e` appends the cnf to `parents_list.txt`). See [[2026-09-02-sim-epochs-design]].

- 2026-09-10 NERSC IRI feasibility assessed: HEPCloud route needs only a `site` knob in jobsub_argv; IRI API route blocked on interactive Globus tokens and missing worker credmon token; Perlmutter cvmfs now mounts mu2e.opensciencegrid.org live. See [[nersc-iri-feasibility]].
- 2026-09-10 NERSC IRI probe ran: sfapi red client authenticates unattended (Globus rejected), m4599 visible, CFS ops + Slurm submit + status work, cvmfs mounted natively, EL9 container pulls on node; adapter bug: >1 volume_mounts breaks podman-hpc; inline bash form escapes the container. See [[nersc-iri-feasibility]].
- 2026-09-10 IRI job 58177878: Mu2e stack (muse setup SimJob MDC2025aw, g4test_03 2 events) ran to art exit 0 on Perlmutter inside fnal-wn-el9 via apptainer-from-cvmfs, launched through api.iri.nersc.gov. See [[nersc-iri-feasibility]].
- 2026-09-11 IRI job 58197742: g4bl (prodtools worker recipe, beamkit deck e470313, 100 events) ran to exit 0 on Perlmutter inside fnal-wn-el9 via apptainer-from-cvmfs; warning summary identical to the Fermilab run. Both prodtools runners proven at NERSC. See [[nersc-iri-feasibility]].
- 2026-09-12 beamkit NERSC backend built (15-task plan, 320 tests) and live-verified on Perlmutter: Slurm 58227570 two g4bl indices, 58227941 beam file; API quirks recorded (whoami numeric id, mkdir not -p, Idempotency-Key 501). See [[nersc-iri-feasibility]] and [[beamkit]].
- 2026-09-12 beamkit NERSC backend final review: 4 Important fixes (IriError wrapping, owner/base_dir validation, record-driven slicing, shlex on node), branch v1 at cc4b964, 332 tests. See [[nersc-iri-feasibility]].
- 2026-09-12 beamkit cvmfs installer + launcher (dc45f75), mcp pinned <2 (01985f6); rehearsal install passed. Decision: cvmfs per-user, not central HTTP. See [[nersc-iri-feasibility]].
- 2026-09-12 beamkit v0.3.0 published to /cvmfs/mu2e.opensciencegrid.org/bin/beamkit (first cvmfs release, repo made public); propagated in ~25 min; MCP over stdio from the cvmfs launcher reports fermilab and nersc backends available. See [[nersc-iri-feasibility]].
- 2026-09-13 IRI v2 adapter down since 2026-09-12 16:36 CDT (all facility endpoints 500, identity fine, new red and amber clients same; ticket to NERSC). beamkit gained `transport = "sfapi"` (legacy Superfacility API v1.2, same client): live run G4blSfapi.e470313-001 complete via v1.2; shared-qos rule confirmed (qos=shared on Slurm). See [[nersc-iri-feasibility]].
- 2026-09-13 beamkit `fetch_outputs(run_id, dest, kind)` (22e6213): NERSC nts/beam files to a local dir via API download, 5 MB/file cap on both APIs, sfapi binary path verified live, IRI v2 binary unverified (refuses). See [[nersc-iri-feasibility]].
- 2026-09-14 IRI v2 adapter back (iri-ping all OK 21:36 CDT; down since 2026-09-12 16:36 CDT). Verified v2 filesystem/download cannot carry a ROOT file (task fails, pydantic string_unicode): fetch_outputs stays sfapi-only. See [[nersc-iri-feasibility]].
- 2026-09-14 IRI v2 end-to-end re-verified after the outage: G4blIri.e470313 (Slurm 58332220, transport iri, shared qos) 2/2 outputs in 4m05s. fetch_outputs still needs sfapi (v2 download cannot carry binary). See [[nersc-iri-feasibility]].
- 2026-09-15 beamkit 0.4.0: prodtools driven over MCP (stdio children), cvmfs release retired, uvx install; prodtools gains locate_file/dataset_files (branch mcp-locate-and-dataset-files). Live Fermilab submit blocked: ops-021 (py3.12) + setup OfflineOps (six 1.11) breaks json2jobdef's samweb import since 2026-09-12; affects prodtools-write too. See [[nersc-iri-feasibility]].
- 2026-09-15 push_cnf six.moves fix: runner does `setup OfflineOps` before `muse setup ops` (8785ad2); beamkit 0.4.0 live Fermilab submit verified through the real prodtools-write child (G4blMcp.e470313, campaign 9, cluster 93730445). Proper fix: drop ifdhc/sam_web_client setupRequired from OfflineOps' table. See [[nersc-iri-feasibility]].
- 2026-09-15 worker script had the same six.moves trap: cluster 93730445 died at import on both workers. runjob.sh fixed (69b9b90, OfflineOps before muse). Verified with the dev tree shipped: G4blMcpFix.e470313 campaign 10 cluster 29960571, 2/2 outputs, beam file built through beamkit 0.4.0 over MCP. Production untouched (last mu2epro submission 2026-09-03) but any tick before a prodtools cvmfs release with both fixes would fail every job. See [[nersc-iri-feasibility]].
- 2026-09-17 read-only prodtools MCP gained `--transport streamable-http` (+ `--host`/`--port`/`--allowed-host`, default stdio on 127.0.0.1, port 8008) so collaborators can share one instance with no checkout, plus `user="<login>"` on campaign_status/list_campaigns; `mine=true` is refused over HTTP because there the process account is the host, not the caller. systemd unit in `mcp/deploy/`. Live-verified on 127.0.0.1:8899; 1411 unit tests pass. `prodtools-write` stays stdio. See [[prodtools-mcp-server]].
- 2026-09-18 prodtools MCP servers migrated to mcp SDK 2.x (`mcp>=2,<3`): FastMCP -> MCPServer, host/port/transport_security moved to run(), sync tools now run in worker threads; found because an unpinned spec made fresh installs resolve to 2.2.0 and fail, and because all eight mu2eaigpvm01 servers run 2.x. Default HTTP port moved 8003 -> 8008 (8003 is arxiv-mcp). Dev venv rebuilt on ops python 3.12; 1412 tests, both --check, stdio smoke and live HTTP verified. See [[prodtools-mcp-server]].

## [2026-10-08] ingest | MC-1 Slurm cluster access and first runlocal smoke
- New page [[2026-10-08-mc1-slurm-runlocal-smoke]]. Andrew Norman's DAQ Slurm cluster on the MC-1 workers: gateway hop as `mu2eshift`, submit as `mu2ebatch`; cvmfs everywhere, no /pnfs, /exp or shared FS. One ExtractedCRY.MDC2025as job, 10 events, via cvmfs prodtools v3.3.4 `runlocal` under salloc + sbcast on worker-02: rc=0, 143 s, output passed read-back. Open: token for mu2ebatch and an xrootd-input smoke.

## [2026-10-08] update | MC-1 network reachability and CPU benchmark
- [[2026-10-08-mc1-slurm-runlocal-smoke]]: all 17 workers reach dCache xrootd/WebDAV, conditions DB, sammu2e:8483, htvaultprod, GitHub. Workers 02–16 are Opteron 6320 (2.4× slower per event than a gpvm EPYC on ExtractedCRY), 17–18 Xeon E5-2683 v4 (1.5×). Rough capacity ~100–120 modern cores.

## [2026-10-08] update | MC-1 vs FermiGrid per-event timing
- [[2026-10-08-mc1-slurm-runlocal-smoke]]: 5000-event ExtractedCRY runs vs 300 sampled FermiGrid production logs of the same dataset. Typical FermiGrid slot 0.0300 s/event mean; MC-1 Xeon ~1.2× slower, Opteron ~1.9× slower (FermiGrid's slowest decile); gpvm 0.8×. Cluster ≈ 150 FermiGrid-slot equivalents, upper bound.

## [2026-10-08] update | MC-1 xrootd input read verified
- [[2026-10-08-mc1-slurm-runlocal-smoke]]: htgettoken missing on MC-1; a read-only (`--scopes storage.read:/mu2e`) bearer token minted on a gpvm and sbcast to worker-03 let a MuCap1809keVCalo.MDC2025ar resampler job stream its 7 GB input from fndcadoor over xrootd: art exit 0. Token removed afterwards. Open: managed token for mu2ebatch, full-node load test.

## [2026-10-08] update | MC-1 full-node load test
- [[2026-10-08-mc1-slurm-runlocal-smoke]]: 16 concurrent ExtractedCRY jobs on Opteron worker-04, 16/16 OK; 0.0900 s/event vs 0.0583 alone (1.5×), ~3× a FermiGrid slot. Cluster revised to ~100 FermiGrid-slot equivalents.

## [2026-10-21] ingest | Fcl-only code tarball for a self campaign (TS at 30%)
- [[2026-10-21-fcl-only-code-tarball-ts30]]: the 30% TS field needs a bfgeom file with `bfield.scaleFactor` (no FHiCL knob), so it ships in a 2.8 KB code tarball of a `.muse` repo backed on cvmfs SimJob MDC2025ay. push_cnf accepts self code entries since Mu2e/prodtools#81. Campaigns 52–54 (dsconf MDC2025ay-001). Build steps in /exp/mu2e/app/users/oksuzian/ts30_musing/README.md.

## [2026-10-21] update | TS-at-30% result
- [[2026-10-21-fcl-only-code-tarball-ts30]]: μ⁻ at the TS5 exit is 5.24e-4/POT at 100% (validates the two-stage split against DocDB 55033) and 2.0e-7/POT at 30% (2 μ⁻ from 1e7 POT), a ratio of about 3.8e-4.

## [2026-10-21] update | TS field scan 30–100%
- [[2026-10-21-fcl-only-code-tarball-ts30]]: μ⁻/POT at the TS5 exit, from 2.0e-7 at 30% to 5.2e-4 at 100%. The 50%/100% ratio is 5.3% and the 60%/100% ratio 14%.

## [2026-10-21] ingest | DIF flash dts to digitize
- [[2026-10-21-dif-flash-dts-to-digitize]]: a beam-flash dts reaches `digitize/OnSpill.fcl` only with a real run number, a fixed DS50 reco field file, FindMCPrimary in the resampler, and blank VD/surface/trajectory tags in compressDigiMCs. The decay-in-flight electrons hit the tracker at 125–550 ns, so they need digitizationStart near 100 ns and an open output selection.

## [2026-10-21] update | DIF prodtools workflow
- [[2026-10-21-dif-flash-dts-to-digitize]]: four-stage code-tarball workflow (`dif_musing`, `dif.json`) smoke-tested through prodtools v3.3.4. Reco needs the straw-hit windows at 100 ns; VD steps come from `FlashFilter:virtualdetector`; MuBeamCat.Run1Bai must be prestaged first.

## [2026-10-25] update | DIF EventNtuple fit selection
- [[2026-10-21-dif-flash-dts-to-digitize]]: `trk.pdg` in EventNtuple's merged trk branch is the fitted charge, not the fitter; the DIF workflow now writes separate de/ue/dm/um branches (tarball v2) and the note counts 223 KKDe fits, all truth-matched DIF electrons.

## [2026-11-08] ingest | Run 1A COL5 production week (campaigns 193–197)
Pages written: 2026-11-08-run1a-col5-production-week, 2026-11-05-cnf-registered-before-input-check, 2026-11-08-push-downstream-only-when-upstream-stopped
Pages updated: 2026-07-18-direct-recovery-loop (dated caveat: a wall-clock tail can be the node, so one same-seed retry is worth it), 2026-07-21-input-preflight-check (the gate ran after the push until PR #88), json2jobdef-staging-workflow, justin-vs-prodtools, 2026-08-20-jobwait-jobsub-history-drops-schedd (backlinks), index, overview

## [2026-11-10] update | docs/adr moved into the wiki
Pages written: 2026-08-28-chain-map-override-precedence, 2026-08-28-exit-codes-harvested-at-tick-time, 2026-09-11-cnf-tarball-declared-as-sam-parent (ADR text unchanged, frontmatter added)
Pages updated: 2026-09-02-sim-epochs-design, 2026-07-18-direct-recovery-loop, 2026-08-20-jobwait-jobsub-history-drops-schedd (backlinks), index
`docs/adr/` removed: the wiki's Decisions category is the one home for decision records. The code comments that cited "ADR 0003" now name the wiki page.

## [2026-11-13] update | log_metrics MCP tool and prodtools-tool guard hook
Pages updated: prodtools-mcp-server (tool list: run_status, log_metrics)
A cosmic stage-2 CPU question was answered by hand-scanning 112k job logs before `logparser` was remembered. Added `log_metrics` to the read-only MCP server (evenly spread sample, total = mean × log count; Run1Bah 500-log estimate 28,812 h vs 28,762 h exact), a question-to-tool table in CLAUDE.md, and `.claude/hooks/prodtools-tool-guard.py`, which denies bulk /pnfs scans, inline samweb_client, SHA-256 path building and direct SAM web calls unless the command carries `# no-prodtools-tool: <reason>`.

## [2026-11-26] update | EAF as a site for --once --local runs
Pages added: 2026-11-26-eaf-site-for-local-runs; index (Decisions)
After reviewing RobMina/hep-endpoints, probed EAF from mu2egpvm with a hub API token: /exp is shared read-write, Mu2e software sets up, no grid token. Built `--local --site eaf` on branch eaf-site (utils/eaf.py, json2jobdef `_start_eaf`, run_status `executor: "eaf"`, MCP `run_local(site=)`), verified live 8/8.

## [2026-11-27] update | draining campaigns never resend an unconfirmed submit
Pages updated: 2026-07-18-direct-recovery-loop (pending predicate)
`draining_state` counted only `active` rows as in flight, so the files of a `submitting` row (a tick killed inside jobsub_submit) or a `failed` row (after `submissions resume`) went back into the next batch, though either can have made a cluster. They are now held in a new `unconfirmed` bucket; the tick prints ATTENTION and exits 2 until `submissions reconcile <row>`. Rule borrowed from RobMina/hep-endpoints: an attempt nobody saw finish may only be reconciled, never resent.

## [2026-11-27] fix | list_campaigns(mine=true) died on a campaign with no entry
Pages updated: none (code + tests)
Campaign 62 of oksuzian's ledger (cancelled, desc RereadDesc, 2026-11-10, the name a unit test uses) has entry_json 'null'; njobs_of(None) raised AttributeError and the whole listing failed. list_campaigns and campaign_status now show such a campaign with njobs null and outputs state unknown; create_campaign refuses an entry that is not an object.

## [2026-12-03] feature | `site` entry key for HEPCloud at NERSC
Pages updated: nersc-iri-feasibility (Route A implemented)
An entry with `"site": "NERSC-Perlmutter-CPU"` submits with the Mu2eWiki HPC recipe (`--site`, `--OS EL9`, usage_model OFFSITE, 10GB, 23h, `--no-timing` to mu2e). Production role only; code tarball and g4bl entries refused; recoveries keep the site lifetime. `site: fermigrid` sends a campaign back. Checked with `jobsub_submit --no-submit`, not yet run on the grid.

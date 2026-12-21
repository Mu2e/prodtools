#!/usr/bin/env python3
"""
json2jobdef.py: JSON to jobdef generator.

Usage (from the repo root, with `muse setup ops` sourced):
  - Wrapper:     bin/json2jobdef --help          # sets up the Mu2e env itself
  - As module:   python3 -m utils.json2jobdef --help
  - Direct file: python3 utils/json2jobdef.py --help
"""
import fnmatch
import io
import os, sys
import re
import random
# Run directly: make package root importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import argparse
import json
import shutil
import tarfile
from pathlib import Path
from utils import account
from utils.prod_utils import *
from utils.mixing_utils import *
from utils.config_utils import cnf_name, get_tarball_desc, prepare_fields_for_job, normalize_input_data
from utils.jobdesc import (
    OUTSTAGE_LOCATION, njobs_of,
    DRAINING_KEYS, ENTRY_VALUE_KEYS, RESOURCE_KEYS, firstjob_of, is_dir_inloc,
    validate_entry_value,
    validate_site_entry,
    validate_outloc,
    validate_window,
                           PRODTOOLS_CVMFS_CURRENT, PRODTOOLS_CVMFS_ROOT,
                           is_cvmfs_prodtools_dir, resolve_prodtools_dir)
from utils.submit import bundle_prodtools
from utils.job_common import Mu2eName, default_owner
from utils.jobquery import Mu2eJobPars
from utils.jobdef import (_validate_sequencer_suffix, create_jobdef,
                          get_output_dataset_names)
from utils.jobfcl import validate_output_filenames
from utils.samweb_wrapper import (
    list_files,
    locate_file,
    files_in_dataset,
    parents_of_dataset,
    q_dataset,
)


def _random_selection(files, total_needed: int, seed_source: str):
    """Deterministic pseudo-random selection from a fetched file list."""
    ordered = sorted(files)  # sort first: deterministic regardless of SAM order
    rng = random.Random(seed_source)
    rng.shuffle(ordered)
    if not ordered:
        return []
    count = len(ordered)
    return [ordered[i % count] for i in range(total_needed)]

def _configure_chunk_mode(config):
    """Handle `input_data = {"<path>": {"chunk_lines": N}}`.

    Doesn't pre-split. Records the source path + chunk size in
    `config['chunk_mode']` so the tarball carries it into jobpars; at grid
    runtime, `runmu2e` extracts the per-job slice from the cvmfs source
    before invoking mu2e. njobs = ceil(lines/chunk_lines), computed here and
    carried into the submission entry.

    Every job's FCL points at the same local filename (default `chunk.txt`)
    via fcl_overrides; the per-job content is created fresh on the worker.
    """
    input_data = config['input_data']
    if len(input_data) != 1:
        raise ValueError("chunk_lines input_data must have exactly one source file")

    src_str, spec = next(iter(input_data.items()))
    src = Path(src_str)
    if not src.is_file():
        raise ValueError(f"chunk_lines source file not found: {src}")

    chunk_lines = int(spec['chunk_lines'])
    if chunk_lines < 1:
        raise ValueError(f"chunk_lines must be >= 1, got {chunk_lines}")
    with src.open() as f:
        line_count = sum(1 for _ in f)
    njobs = (line_count + chunk_lines - 1) // chunk_lines

    local_chunk = 'chunk.txt'
    config['njobs'] = njobs
    config.setdefault('fcl_overrides', {})
    config['fcl_overrides'].setdefault('source.fileNames', [local_chunk])
    config['chunk_mode'] = {
        'source': str(src),
        'lines': chunk_lines,
        'local_filename': local_chunk,
    }
    # No inputs.txt: no SAM-tracked inputs; runmu2e materializes the
    # per-job chunk from cvmfs at job time.


def _split_text_file_input(config):
    """Handle `input_data = {"<path>": {"split_lines": N}}`.

    Splits a local text file from the given path into N-line chunks, writes
    them into a `chunks/` subdirectory of cwd, and writes basenames to
    `inputs.txt`. Runtime must pass `--default-location dir:<cwd>/chunks/`
    to jobfcl so the basenames resolve.

    Used for text-driven primary sources like PBISequence.
    """
    input_data = config['input_data']
    if len(input_data) != 1:
        raise ValueError("split_lines input_data must have exactly one source file")

    src_str, spec = next(iter(input_data.items()))
    src = Path(src_str)
    if not src.is_file():
        raise ValueError(f"split_lines source file not found: {src}")

    split_lines = int(spec['split_lines'])
    chunks_dir = Path('chunks')
    chunks_dir.mkdir(exist_ok=True)

    # Sequencer is <RRRRRR>_<SSSSSSSS> (run_subrun, zero-padded), Mu2e
    # convention. With sequencer_from_index, each output inherits the run
    # from its chunk's basename and substitutes job index as the subrun,
    # e.g. dts.mu2e.PBINormal_33344.MDC2025ai.001430_00000000.art
    run = int(config.get('run', 0))
    lines = src.read_text().splitlines()
    chunk_names = []
    for i in range(0, len(lines), split_lines):
        idx = i // split_lines
        chunk_seq = f"{run:06d}_{idx:08d}"
        chunk_path = chunks_dir / str(Mu2eName.build(
            tier='dts', owner=config['owner'], description=config['desc'],
            dsconf=config['dsconf'], sequencer=chunk_seq, extension='txt'))
        chunk_path.write_text("\n".join(lines[i:i + split_lines]) + "\n")
        chunk_names.append(chunk_path.name)

    with open('inputs.txt', 'w') as f:
        for name in chunk_names:
            f.write(name + '\n')

    # split_lines needs per-job sequencers from the job index, else every job
    # output collides on chunk 00's sequencer. Opt out with sequencer_from_index: false.
    config.setdefault('sequencer_from_index', True)


def _is_dir_inloc(config):
    """True if `config['inloc']` is the local-dir shape (`dir:<path>`).

    For that shape, `input_data` keys are bare file basenames written
    verbatim by `_create_inputs_file` (see its docstring below) — never SAM
    dataset names — so any SAM-dataset-name lookup keyed off the first
    `input_data` entry (e.g. resampler MaxEventsToSkip auto-computation)
    must be skipped rather than attempted.
    """
    return is_dir_inloc(config.get('inloc', ''))


def _create_inputs_file(config, exclude_files=None):
    """Create inputs.txt from input_data. `exclude_files` (used by --extend)
    omits already-processed filenames.

    input_data values may be a dict `{"count": N, "random": bool}` for
    (optionally random) SAM sampling, e.g.
    `{"sim.mu2e.NeutralsFlash.MDC2025ac.art": {"count": 100, "random": true}}`,
    or `{"split_lines": N}` to split a local text file into N-line chunks
    with basenames written to inputs.txt, e.g.
    `{"/cvmfs/.../DataFiles/PBI/PBI_Normal_33344.txt": {"split_lines": 1000}}`.
    """
    input_data = config.get('input_data')
    if not isinstance(input_data, dict):
        raise ValueError(f"input_data must be a dict, got {type(input_data)}")

    first_value = next(iter(input_data.values()), None)

    # Chunk-on-grid: {"<path>": {"chunk_lines": N}}. No pre-split, no
    # inputs.txt — runmu2e extracts each job's slice at runtime.
    if isinstance(first_value, dict) and 'chunk_lines' in first_value:
        _configure_chunk_mode(config)
        return

    # Text-file split: pre-split into chunks at submit time.
    if isinstance(first_value, dict) and 'split_lines' in first_value:
        _split_text_file_input(config)
        return

    # dir:<path> inloc: input_data keys are basenames, written verbatim (no
    # SAM lookup); jobfcl prepends the directory prefix at runtime. For
    # cvmfs-resident inputs not in SAM, e.g.
    #     "inloc": "dir:/cvmfs/.../DataFiles/PBI/",
    #     "input_data": {"PBI_Normal_33344.txt": 1}
    if _is_dir_inloc(config):
        specs = normalize_input_data(input_data)
        for key in ('offset', 'match'):
            if any(getattr(spec, key) for spec in specs):
                raise ValueError(
                    f"input_data: {key} applies only to SAM dataset selection; a dir: "
                    "inloc lists its files as the input_data keys, so list only the "
                    "files to read")
        with open('inputs.txt', 'w') as f:
            for key in input_data.keys():
                f.write(key + '\n')
        return

    _write_sam_inputs(config, input_data, exclude_files)


def _write_sam_inputs(config, input_data, exclude_files=None):
    """Write inputs.txt by resolving each input_data dataset against SAM.

    Each input_data value is a plain merge_factor (int) or a dict
    `{"count": N, "random": <bool>, "max_nfiles": M}`. `random: True` picks a
    deterministic pseudo-random sample of `count * njobs` files; otherwise
    all matching files are used. `max_nfiles` caps the per-dataset file
    count — a sorted prefix slice (non-random) or an upper bound on
    `total_needed` (random). njobs is NOT recomputed; the entry author must
    keep `merge_factor * njobs <= max_nfiles`.

    `config['_event_count_positive']` adds an explicit `event_count>0` SAM
    filter (older behavior applied this implicitly) so zero-event files
    aren't silently dropped.
    """
    event_count_positive = bool(config.get('_event_count_positive'))

    with open('inputs.txt', 'w') as out_f:
        for spec in normalize_input_data(input_data):
            if spec.per_job is None:
                raise ValueError(f"input_data spec for {spec.source} must include 'count' or 'merge_factor' when using dict form")

            query = q_dataset(spec.source, with_events=event_count_positive)
            if spec.random:
                files = _random_files(config, spec, query)
            else:
                files = _ordered_files(spec, query, exclude_files)
            for filepath in files:
                out_f.write(filepath + '\n')


def _random_files(config, spec, query):
    """Deterministic pseudo-random sample of `per_job * njobs` files (capped by
    `max_nfiles`), cycling the sorted+shuffled list when it is shorter."""
    per_job = spec.per_job
    raw_njobs = config.get('njobs', 1)
    try:
        njobs = int(raw_njobs)
    except (TypeError, ValueError):
        raise ValueError(
            f"njobs must be an integer for random input selection of "
            f"{spec.source}; got {raw_njobs!r}")

    # One SAM query serves njobs derivation and selection
    # (previously count_files + list_files ran it twice).
    files = list_files(query)
    if not files:
        raise ValueError(f"No files returned for query: {query}")
    files = _matching(spec, files, query)

    if njobs == -1:
        njobs = max(1, len(files) // max(per_job, 1))

    total_needed = per_job * max(njobs, 1)
    if spec.max_nfiles is not None:
        total_needed = min(total_needed, spec.max_nfiles)
    seed_source = (
        f"{config.get('owner','')}.{config.get('desc','')}.{config.get('dsconf','')}"
        f".{spec.source}.{per_job}.{njobs}"
    )
    return _random_selection(files, total_needed, seed_source)


def _matching(spec, files, query):
    """The files whose name matches `spec.match` (fnmatch, case-sensitive),
    in their listed order; all of them when there is no match. A match
    that selects nothing is an error, never an empty input list: a typo
    in the glob would otherwise build a cnf with no jobs."""
    if spec.match is None:
        return files
    kept = [f for f in files if fnmatch.fnmatchcase(os.path.basename(f), spec.match)]
    if not kept:
        raise ValueError(
            f"input_data spec for {spec.source}: match {spec.match!r} selects none "
            f"of the {len(files)} files of {query!r}")
    return kept


def _ordered_files(spec, query, exclude_files=None):
    """All matching files in SAM order, or, when `offset` or `max_nfiles` is
    set, the sorted list from `offset` capped at `max_nfiles`; minus
    `exclude_files`. A `match` glob filters the list first."""
    files = _matching(spec, list_files(query), query)
    if spec.offset or spec.max_nfiles is not None:
        matched = len(files)
        stop = None if spec.max_nfiles is None else spec.offset + spec.max_nfiles
        files = sorted(files)[spec.offset:stop]
        if spec.offset and not files:
            raise ValueError(
                f"input_data spec for {spec.source}: offset {spec.offset} leaves no files "
                f"({matched} matched {query!r})")
        if spec.offset and spec.max_nfiles is not None and len(files) < spec.max_nfiles:
            # A short range would make sequential readers reuse files.
            raise ValueError(
                f"input_data spec for {spec.source}: offset {spec.offset} leaves "
                f"{len(files)} of the {spec.max_nfiles} files asked ({matched} matched "
                f"{query!r})")
    if exclude_files:
        files = [f for f in files if f not in exclude_files]
    return files

def _next_version(config):
    """Find the next available version number for this job definition tarball.

    Queries SAM for existing files in the tarball dataset and returns
    max(existing versions) + 1, or 0 if none exist.
    """
    dataset = cnf_name(config, 'tar', dataset=True)

    files = files_in_dataset(dataset)
    if not files:
        return 0

    max_version = -1
    for fname in files:
        try:
            version = Mu2eName.parse(fname).index
        except ValueError:
            continue
        max_version = max(max_version, version)

    return max_version + 1


def _compute_extend_exclusions(config):
    """Derive output datasets, query SAM for already-processed parents,
    auto-increment the tarball version, and return the set of files to
    exclude from inputs.txt.

    Side-effect: updates config['version'] to the next available number.
    """
    output_datasets = get_output_dataset_names(config)
    if not output_datasets:
        sys.exit("--extend: could not determine output dataset names from FCL")

    exclude_files = set()
    for ds in output_datasets:
        parents = parents_of_dataset(ds)
        exclude_files.update(parents)
        print(f"  Output dataset {ds}: {len(parents)} already-processed input files")

    new_version = _next_version(config)
    config['version'] = new_version
    print(f"  Auto-incremented version to {new_version}")

    return exclude_files


def get_parfile_name(config):
    """Generate consistent parfile name from config (see config_utils.cnf_name)."""
    return cnf_name(config, 'tar')

def _validate_entry_values(config):
    """Value-check tail shared by art and g4bl entries: ENTRY_VALUE_KEYS
    plus outloc, converted to a fail-loud CLI exit."""
    try:
        for key in ENTRY_VALUE_KEYS:
            if key in config:
                validate_entry_value(key, config[key])
        validate_site_entry(config)
        validate_outloc(config['outloc'])
    except ValueError as exc:
        sys.exit(f"json2jobdef: {exc}")

def _validate_g4bl_entry(config):
    """Boundary validation for runner: g4bl entries. g4bl is decoupled
    from Offline: no fcl, no Musing, no SAM inputs — presence of any
    art-pipeline key is a config error, not something to ignore."""
    for req in ('desc', 'dsconf', 'outloc', 'g4bl_dir', 'main_input',
                'events_per_job', 'njobs'):
        if not config.get(req):
            sys.exit(f"json2jobdef: g4bl entry missing required field: {req}")
    forbidden = ('fcl', 'simjob_setup', 'code', 'input_data',
                 'resampler_name', 'pbeam', 'generic_tarball',
                 'input_pattern', 'firstjob', 'inloc', 'sequencer_suffix')
    for key in forbidden:
        if key in config:
            sys.exit(f"json2jobdef: g4bl entry must not carry '{key}'")
    for key in ('events_per_job', 'njobs'):
        v = config[key]
        if not isinstance(v, int) or isinstance(v, bool) or v < 1:
            sys.exit(f"json2jobdef: g4bl entry '{key}' must be a "
                     f"positive integer, got {v!r}")
    g4bl_dir = Path(config['g4bl_dir'])
    if not g4bl_dir.is_dir():
        sys.exit(f"json2jobdef: g4bl_dir not found: {g4bl_dir}")
    if not (g4bl_dir / config['main_input']).is_file():
        sys.exit(f"json2jobdef: main_input not found: "
                 f"{g4bl_dir / config['main_input']}")
    if 'g4bl_params' in config:
        _validate_g4bl_params(config['g4bl_params'])
    _validate_entry_values(config)


# Command-line params the worker itself sets on every g4bl job
# (utils/runmu2e._g4bl_script). An entry override of one of these would
# silently change every job's event range or output name, so it is a
# config error.
G4BL_WORKER_PARAMS = ('First_Event', 'Num_Events', 'histoFile', 'viewer')
_G4BL_PARAM_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def _validate_g4bl_params(params):
    """`g4bl_params`: {g4bl parameter name: scalar}. Each pair becomes a
    `key=value` command-line override for the deck's `param -unset`
    defaults (e.g. READ_Beam_File=1), so the JSON, not an edited .in,
    selects a deck mode. Values are str/int/float; bool is refused as
    ambiguous (g4bl reads 0/1)."""
    if not isinstance(params, dict):
        sys.exit(f"json2jobdef: g4bl_params must be a dict of "
                 f"name -> value, got {params!r}")
    for name, value in params.items():
        if not isinstance(name, str) or not _G4BL_PARAM_NAME.match(name):
            sys.exit(f"json2jobdef: g4bl_params name {name!r} is not a "
                     f"g4bl parameter name ([A-Za-z_][A-Za-z0-9_]*)")
        if name in G4BL_WORKER_PARAMS:
            sys.exit(f"json2jobdef: g4bl_params must not set {name!r}: "
                     f"the worker owns {', '.join(G4BL_WORKER_PARAMS)}")
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            sys.exit(f"json2jobdef: g4bl_params[{name!r}] must be a "
                     f"string or number, got {value!r}")

def validate_required_fields(config):
    """Validate required fields, and that supplied entry values are well formed.

    Value checks share utils/jobdesc.validate_entry_value with `submissions
    set-entry`, so a spelling the operator can't set on a live campaign is
    also one they can't enqueue. Unconditional, not gated on --enqueue: a
    misspelled inloc silently falls through to SAM, which is just as wrong
    on a local smoke and harder to notice there.

    Keys are validated only when present — inloc defaults to 'none'
    (process_single_entry), and the resource keys usually come from CLI flags.
    """
    if determine_job_type(config) == 'g4bl':
        return _validate_g4bl_entry(config)
    for req in ('fcl', 'dsconf', 'outloc'):
        if not config.get(req):
            sys.exit(f"Missing required field: {req}")
    # Exactly one source of Offline (mu2ejobdef's own rule): a /cvmfs Musing
    # setup script, or a code tarball that travels with the job.
    if bool(config.get('simjob_setup')) == bool(config.get('code')):
        sys.exit("Exactly one of 'simjob_setup' and 'code' is required")
    validate_era_agreement(config)
    _validate_entry_values(config)

# A Mu2e era tag: a campaign family (Run1B, MDC2025, MDC2030, ...) followed
# by the era letters and an optional revision digit. Anything else -- a
# personal dsconf like 'MCPTest001', a version like 'v02_01_00', a deck sha
# -- carries no era and must not be read as one.
_ERA_TAG = re.compile(r'(?:Run\d[A-Z]|MDC\d{4})([a-z]+)\d*')
# The one layout that names a Musing: .../Musings/<Musing>/<TAG>/setup.sh.
_MUSING_SETUP = re.compile(r'/Musings/[^/]+/([^/]+)/setup\.sh$')


def _era_suffix(token):
    """Era letters of a dsconf head or Musing tag, or None.

    'Run1Baw' -> 'aw', 'MDC2025aw' -> 'aw', 'Run1Bab2' -> 'ab'.
    None when the token is not a Mu2e era tag ('Run1B', 'MDC2025',
    'v02_01_00', 'MCPTest001'), which is the signal that the two are not
    comparable. A bare trailing-lowercase match is not enough: it read
    'MCPTest001' as era 'est' and 'Offline' as 'ffline'.
    """
    m = _ERA_TAG.fullmatch(token)
    return m.group(1) if m else None


def _musing_tag(setup):
    """The <TAG> of a cvmfs Musing setup path, or None.

    Only the Musings layout names a Musing. A dev checkout's setup.sh, or a
    test fixture like '/cvmfs/s.sh', has no tag to read -- its parent
    directory is not one.
    """
    m = _MUSING_SETUP.search(str(setup))
    return m.group(1) if m else None


def validate_era_agreement(config):
    """The dsconf era letters MUST match the Musing that reconstructs it.

    A dsconf of Run1Baw_best_v1_5 built under SimJob/Run1Baq produces files
    NAMED for an era they were not processed with: the name says v13_36_00,
    the payload is v13_34_10. Nothing downstream can detect that -- the mcs
    is valid, the reco exits 0, and the mislabel is only visible by reading
    this JSON. It cost a ~6400-job round of Run1Baw_best_v1_5 mcs that were
    actually reconstructed at Run1Baq.

    Only the era letters are compared, so a dsconf may legitimately sit in a
    different family from its Musing (Run1Baw under MDC2025aw is fine -- both
    are 'aw'). Tokens with no era letters are skipped, not guessed at, and so
    is a simjob_setup outside the cvmfs Musings layout: there is no Musing
    tag to read off a dev checkout's setup.sh.

    An entry that genuinely must cross eras states why:

        "era_mismatch_ok": "<reason this dsconf is not the Musing's era>"

    which is deliberately a sentence, not a bool, so the reason lands in the
    JSON next to the pin instead of in someone's memory.
    """
    setup = config.get('simjob_setup')
    if not setup:
        return                       # --code tarball: no Musing tag to read
    reason = config.get('era_mismatch_ok')
    if reason:
        return
    tag = _musing_tag(setup)
    if tag is None:
        return                       # not a Musing: no era to compare against
    dsconf = str(config.get('dsconf') or '')
    head = dsconf.split('_')[0].split('-')[0]
    ds_era, mu_era = _era_suffix(head), _era_suffix(tag)
    if ds_era and mu_era and ds_era != mu_era:
        sys.exit(
            f"json2jobdef: dsconf/Musing era mismatch: dsconf '{dsconf}' is era "
            f"'{ds_era}' but simjob_setup pins '{tag}' (era '{mu_era}').\n"
            f"  Outputs would be NAMED {ds_era} and PROCESSED {mu_era}.\n"
            f"  Fix the dsconf or the Musing. If the cross-era pin is "
            f"intentional, add \"era_mismatch_ok\": \"<reason>\" to the entry.")

# A resampler job re-reads its input file(s) `events / (files_per_job x
# events_per_file)` times. Above this, with the input streamed from dCache
# (persistent, tape or resilient), a cheap stage's jobs wait on reads
# instead of computing.
REREAD_LIMIT = 50
# Events per job are sized to a stage's cost, so this many marks a stage
# at well under a millisecond per event: one that cannot hide its reads
# behind compute. Every Geant4-heavy resampler (RPC, RMC, STM, flat gamma)
# runs at 1-2M per job and re-reads harmlessly, up to ~2400x for
# RPCExternalPhysical.Run1Bah.
CHEAP_STAGE_EVENTS = 2_000_000
# Inputs whose re-reads are served from the node's CVMFS cache. Resilient
# dCache is NOT exempt: the 2026-11-10 PhysicalPolyPionStops reruns read
# from resilient and most still ran at 14-16% CPU (see the docstring).
_REREAD_SAFE_INLOCS = ('stash',)

def validate_resampler_reread(config):
    """Refuse a resampler entry whose jobs would re-read a small input file
    many times over from dCache (persistent disk, tape or resilient).

    PhysicalPolyPionStops.MDC2025bb (2026-11-09) drew 5M events per job from
    ~11k-event files, ~437 re-reads, streamed from persistent disk by 500
    jobs at once: CPU was ~15% of wall time and 146/500 jobs hit the 24 h
    limit. PhysicalPionStops.Run1Bap (2026-08-10, ~307 re-reads) lost
    239/500 the same way. A local smoke cannot show it (no contention), so
    it is predicted from SAM's counts here, before the cnf is pushed.

    Moving the input to resilient does not cure it. The reruns of those
    jobs (2026-11-10) read from resilient: 62 of 146 and 61 of 159 finished
    in about an hour at 76-84% CPU, but the other 84 and 98 were still
    running after 6 h at 14-16% CPU. The fix is fewer re-reads.

    Re-reads alone do not predict it: compute-heavy resamplers re-read
    harmlessly (RPC primaries up to ~2400x, CPU-bound on disk). What stalls
    is a CHEAP stage re-reading heavily, and events per job is the proxy for
    cheap (CHEAP_STAGE_EVENTS). Over data/ on 2026-11-10 the rule matches
    exactly the four PhysicalPionStops / PhysicalPolyPionStops entries.
    An entry that must exceed it states why:

        "reread_ok": "<reason the re-reads are harmless here>"
    """
    if determine_job_type(config) != 'resampler':
        return
    inloc = str(config.get('inloc', ''))
    if inloc in _REREAD_SAFE_INLOCS or _is_dir_inloc(config):
        return
    events = config.get('events')
    per_file = config.get('_max_events_to_skip')   # mean events per input file
    if not events or not per_file or events < CHEAP_STAGE_EVENTS:
        return
    files = calculate_merge_factor(config)
    rereads = events / (files * per_file)
    if rereads <= REREAD_LIMIT:
        return
    detail = (f"{rereads:.0f} times per job ({events} events from {files} "
              f"file(s) of ~{per_file} events, inloc '{inloc}')")
    reason = config.get('reread_ok')
    if reason:
        # The override is the only record of why this push went ahead, so
        # say it in the push log rather than skipping silently.
        print(f"json2jobdef: {config.get('desc')} re-reads its input {detail}, "
              f"above the limit of {REREAD_LIMIT}; allowed by reread_ok: {reason}")
        return
    sys.exit(
        f"json2jobdef: {config.get('desc')} would re-read its input {detail}; "
        f"a stage this cheap per event stalls on dCache reads above "
        f"{REREAD_LIMIT}, from resilient as well as persistent disk.\n"
        f"  Lower the re-reads: give each job more input files (the "
        f"input_data merge factor), concatenate the input into larger "
        f"files, or draw fewer events per job. If the re-reads are "
        f"harmless (compute-heavy job), add \"reread_ok\": \"<reason>\" "
        f"to the entry.")

def determine_job_type(config):
    """Determine the job type based on config contents.

    Returns:
        'chunk'     - On-the-fly chunking (chunk_lines shape — no inputs.txt)
        'resampler' - Resampling jobs with resampler_name
        'merge'     - File merging jobs with input_data dict
        'mixing'    - Pileup mixing jobs with pbeam
        'stage1'    - Primary simulation jobs (cosmic, beam, etc.)
        'g4bl'      - G4Beamline jobs (runner: g4bl)

    Note: Order matters. chunk and resampler must be checked before
    the generic `merge` fallback that only tests for a dict input_data.
    """
    if config.get('runner') == 'g4bl':
        return 'g4bl'
    input_data = config.get('input_data')
    if isinstance(input_data, dict):
        specs = normalize_input_data(input_data)
        if specs and specs[0].chunk_lines is not None:
            return 'chunk'
    if 'resampler_name' in config:
        return 'resampler'
    elif 'pbeam' in config:
        return 'mixing'
    elif isinstance(input_data, dict):
        return 'merge'
    else:
        return 'stage1'

def _build_g4bl_tarball(config):
    """Pack the self-describing g4bl cnf: work/ (a copy of g4bl_dir)
    plus jobpars.json. No fcl, no mu2ejobdef — the worker's g4bl
    branch consumes this shape directly (spec section 2)."""
    parfile_name = get_parfile_name(config)
    # Same derivation the tarball name itself uses (get_parfile_name ->
    # cnf_name), so a top-level owner is present for whoever reads this
    # cnf through Mu2eJobBase (submit, verify) regardless of $USER.
    owner = Mu2eName(parfile_name).owner
    jobpars = {
        'runner': 'g4bl',
        'desc': config['desc'],
        'dsconf': config['dsconf'],
        'main_input': config['main_input'],
        'events_per_job': config['events_per_job'],
        'njobs': config['njobs'],
        'owner': owner,
        # g4bl_params (validated at the boundary) ride verbatim; absent
        # means absent, so older cnfs and the exact-shape test agree.
        **({'g4bl_params': config['g4bl_params']} if config.get('g4bl_params') else {}),
        # Mu2eJobBase has no g4bl-shaped reader of its own: submit's
        # _read_cnf_facts and verify_row both go through job_outputs()/
        # njobs(), which only look at tbs. njobs here must match the flat
        # njobs above; the outfiles template's owner/version/sequencer
        # tokens are substituted by job_outputs() from self.owner/
        # self.dsconf/self.sequencer(index) — same as every other runner.
        'tbs': {
            'njobs': config['njobs'],
            'outfiles': {'g4bl': f"nts.owner.{config['desc']}.version.sequencer.root"},
        },
    }
    def _skip_vcs(tarinfo):
        """Drop VCS internals (.git/.svn/.hg) from the cnf: g4bl_dir is
        often a live checkout, and this tarball is pushed to SAM
        permanently and dropbox-staged to every grid job — it must
        never carry repo internals."""
        if any(part in ('.git', '.svn', '.hg')
               for part in tarinfo.name.split('/')):
            return None
        return tarinfo

    data = (json.dumps(jobpars, indent=2) + '\n').encode()
    with tarfile.open(parfile_name, 'w') as tar:
        tar.add(config['g4bl_dir'], arcname='work', filter=_skip_vcs)
        info = tarfile.TarInfo('jobpars.json')
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    print(f"Created {parfile_name}")

def build_jobdef(config, job_args):
    # Embed template.fcl to preserve fcl_overrides. Mixing jobs already have
    # it (written by build_pileup_args); non-mixing jobs create it here.
    fcl_path = config['fcl']
    job_type = determine_job_type(config)

    if job_type != 'mixing':
        # Resampler MaxEventsToSkip goes after the overrides (last wins).
        # Skipped for dir:-inloc resamplers: _build_job_args never computes
        # `_max_events_to_skip` for them (no SAM dataset to query — see
        # _is_dir_inloc), so there is nothing to emit here, and the entry's
        # own fcl_overrides (or the base FCL's) stands undisturbed.
        post_lines = []
        if job_type == 'resampler' and not _is_dir_inloc(config):
            resampler = config['resampler_name']
            post_lines.append(
                f"physics.filters.{resampler}.mu2e.MaxEventsToSkip: {config['_max_events_to_skip']}")
            # The pool's totals, for a pool that carries no StageNormalization.
            # Emitted after the overrides for the same reason MaxEventsToSkip
            # is: they are derived from SAM and must beat whatever the entry or
            # the base FCL guessed.
            if '_pool_gen_count' in config:
                stem = f"physics.filters.{resampler}.mu2e.products.stageNormMixer"
                post_lines.append(f"{stem}.poolGenCount: {config['_pool_gen_count']}")
                post_lines.append(f"{stem}.poolEventCount: {config['_pool_event_count']}")
                post_lines.append(f'{stem}.srOutInstance: "resampled"')
                # One stage from the origin, which _build_job_args checked, so
                # these totals really are the origin's generated count.
                post_lines.append(f"{stem}.poolStages: 1")
                post_lines.append(f"{stem}.poolFromOrigin: true")
        write_fcl_template(fcl_path, config.get('fcl_overrides', {}),
                           post_lines=post_lines,
                           **fcl_template_kwargs(config))

    # Perl-equivalent command string. Kept even though create_jobdef echoes
    # its own version: test/parity_test.py consumes this exact string via
    # result['perl_commands'] to run the Perl mu2ejobdef comparison.
    cmd_parts = [
        'mu2ejobdef',
        '--setup' if config.get('simjob_setup') else '--code',
        config.get('simjob_setup') or config['code'],
        '--dsconf', config['dsconf'],
        '--desc', config['desc'],
        '--dsowner', config['owner']
    ]

    if 'run' in config:
        cmd_parts.extend(['--run-number', str(config['run'])])

    if 'events' in config:
        cmd_parts.extend(['--events-per-job', str(config['events'])])

    cmd_parts.extend(job_args)
    cmd_parts.extend(['--embed', 'template.fcl'])

    create_jobdef(config, fcl_path='template.fcl', job_args=job_args, embed=True, quiet=True)

    parfile_name = get_parfile_name(config)

    # Build-time guard: ensure every outputs.*.fileName substitutes cleanly.
    # Catches missing fcl_overrides for outputs whose upstream defaults embed
    # a suffix on the desc token (e.g. description-CH) before the cnf is pushed.
    # Skipped for generic tarballs: {desc}/sequencer are deferred to runtime
    # (direct-input mode) by design, so they cannot resolve at build time.
    if not config.get('generic_tarball'):
        try:
            validate_output_filenames(parfile_name)
        except ValueError as e:
            sys.exit(f"json2jobdef: cnf failed output-filename validation: {e}")
    
    # Structured result for machine consumption (parity_test consumes
    # perl_commands to run the Perl mu2ejobdef comparison)
    return {
        'success': True,
        'perl_commands': [
            {
                'type': 'mu2ejobdef',
                'command': ' '.join(cmd_parts),
                'desc': config['desc'],
                'simjob_setup': config.get('simjob_setup')
            }
        ]
    }

def build_jobdesc(config):
    """Project a build config onto the submission entry (the `jobdesc`).

    Pure except the `njobs: -1` branch, which asks the freshly-built cnf
    for its job count.

    Raises ValueError if `outloc` is malformed (validate_outloc owns the
    grammar). Fatal, not a warning, because the only caller is the enqueue
    path: skipping there would push a cnf to SAM and create no campaign — a
    half-done production push that reports success. This is a backstop;
    validate_required_fields already checked the same config earlier.
    """
    parfile_name = get_parfile_name(config)
    is_generic = config.get('generic_tarball', False)

    jobdef_entry = {
        "tarball": parfile_name,
        "inloc": config['inloc'],
        "outputs": []
    }

    if config.get('runner') == 'g4bl':
        jobdef_entry['runner'] = 'g4bl'

    # Optional per-entry resource requests, read at submit time via
    # jobdesc.resources_of (CLI flag > entry key > built-in default).
    for key in RESOURCE_KEYS:
        if key in config:
            jobdef_entry[key] = config[key]

    # The grid site (jobdesc.SITES) rides the entry for the same reason:
    # jobsub_argv reads it off the snapshot for every slice and recovery.
    if 'site' in config:
        jobdef_entry['site'] = config['site']

    # Draining config passes through too: submit and the tick read these
    # off the ENTRY, not the JSON config, so a value left only in the JSON
    # would silently do nothing.
    for key in DRAINING_KEYS:
        if key in config:
            jobdef_entry[key] = config[key]

    # copy_input (copy each input to the job before art starts, instead
    # of streaming it) is read by the worker off the ENTRY
    # (runmu2e.process_jobdef); left only in the JSON config it reached
    # no job. The worker fails a non-bool, so refuse one here, before the
    # cnf is pushed.
    if 'copy_input' in config:
        if not isinstance(config['copy_input'], bool):
            raise ValueError(f"copy_input must be true or false, got "
                             f"{config['copy_input']!r}")
        jobdef_entry['copy_input'] = config['copy_input']

    # Code tarball path travels on the entry, not the cnf: submit reads it
    # via jobdesc.code_of for jobsub's --tar_file_name, and the snapshot is
    # what later slices reuse.
    if config.get('code'):
        jobdef_entry['code'] = config['code']

    # A draining entry has input_pattern and NO index space; emitting both
    # would self-contradict (is_draining() true while njobs claims a fixed
    # window), so refuse rather than write it.
    if 'input_pattern' in config and not is_generic:
        fail("Error: input_pattern requires generic_tarball: true "
             "(a draining entry has no fixed job count)")

    # Optional cnf-index window start (statistics expansion; see
    # utils/jobdesc.py). firstjob_of/validate_window are shared with the
    # submit path as the single validation authority.
    try:
        firstjob = firstjob_of(config)
    except ValueError as e:
        fail(f"Error: {e}")
    if firstjob and is_generic:
        fail("Error: firstjob requires a fixed job count (njobs); "
             "generic tarball entries have no index window")

    # Generic tarballs have no pre-determined job count; omitting njobs is
    # what tells runmu2e to use direct-input mode.
    if not is_generic:
        njobs = config['njobs']
        jp = None
        if njobs == -1:
            jp = Mu2eJobPars(parfile_name)
            njobs = jp.njobs()
            print(f"Queried job count: {njobs}")
        jobdef_entry["njobs"] = njobs
        if firstjob:
            capacity = (jp or Mu2eJobPars(parfile_name)).njobs()
            try:
                validate_window(firstjob, njobs, capacity)
            except ValueError as e:
                fail(f"Error: {e} for {parfile_name}")
            jobdef_entry["firstjob"] = firstjob
            print(f"Windowed entry: cnf indices {firstjob}..{firstjob + njobs - 1}")

    outloc = config['outloc']
    validate_outloc(outloc)
    for dataset_name, location in outloc.items():
        jobdef_entry["outputs"].append({
            "dataset": dataset_name,
            "location": location
        })
    return jobdef_entry


def main(argv=None):
    p = argparse.ArgumentParser(description='Generate Mu2e job definitions from JSON configuration')
    p.add_argument('--json', required=True, help='Input JSON file')
    p.add_argument('--desc', type=str, help='Dataset descriptor')
    p.add_argument('--dsconf', type=str, help='Dataset configuration')
    p.add_argument('--index', type=int, help='Entry index in JSON list')
    p.add_argument('--pushout', action='store_true', help='Enable SAM pushOutput')
    p.add_argument('--prod', action='store_true', help='Production mode: enable pushout (SAM registration). Requires --enqueue, which registers a sliced-submission campaign in the ledger and prints its campaign id.')
    p.add_argument('--verbose', action='store_true', help='Verbose logging')
    p.add_argument('--no-cleanup', action='store_true', help='Keep temporary files (inputs.txt, template.fcl, *Cat.txt)')
    p.add_argument('--prodtools-dir', default=None,
                   help='prodtools the campaign runs (default: /cvmfs/'
                        'mu2e.opensciencegrid.org/bin/prodtools/current, '
                        'resolved to its version dir and recorded in the '
                        'ledger). A path outside that cvmfs root is a dev '
                        'CHECKOUT: its bin/ + utils/ are tarred once here, '
                        'digest recorded, and shipped to every job — '
                        'refused for mu2epro. Requires --enqueue.')
    p.add_argument('--enqueue', action='store_true',
                   help='After pushing the cnf, register the entry as a '
                        'sliced campaign in the ledger. Requires --prod.')
    p.add_argument('--slice-size', type=int, default=None,
                   help='Jobs per slice for --enqueue (default 1000; '
                        'frozen into the campaign).')
    p.add_argument('--once', action='store_true',
                   help='Submit the entry ONCE to outstage: build the cnf '
                        'locally, send every job in one jobsub_submit, '
                        'write a receipt. Nothing reaches SAM, no ledger, '
                        'no recovery; every outloc must be "outstage" '
                        '("tape" with --to-tape); never as mu2epro. '
                        'Excludes --prod/--enqueue.')
    p.add_argument('--to-tape', action='store_true',
                   help='With --once: every outloc must be "tape" instead '
                        'of "outstage". The cnf is pushed to SAM after the '
                        'input check, and the outputs (and their logs, on '
                        'scratch) are declared with it as parent. Still no '
                        'ledger and no recovery; a failed run is rerun under '
                        'a new desc or dsconf. Excludes --local.')
    p.add_argument('--local', action='store_true',
                   help='With --once: run the jobs on THIS node with '
                        'runlocal instead of submitting them. Returns once '
                        'runlocal has started, detached; the receipt says '
                        'where, and run_status reports. Excludes '
                        '--prodtools-dir.')
    from utils.runlocal import DEFAULT_PARALLEL, GB_PER_JOB
    from utils import eaf
    p.add_argument('--parallel', type=int, default=None,
                   help=f'With --local: jobs at once (default '
                        f'{DEFAULT_PARALLEL}, as runlocal -j; '
                        f'{eaf.DEFAULT_PARALLEL} with --site eaf; at most '
                        f'{MAX_LOCAL_PARALLEL}).')
    p.add_argument('--site', choices=['eaf'], default=None,
                   help='With --local: run runlocal on your Fermilab EAF '
                        'CPU server (8 cores guaranteed) instead of this '
                        'node. Starts the server through the hub API with '
                        'the token in /exp/mu2e/app/users/<you>/.eaf_token. '
                        'Inputs: inloc "none" or "dir:/exp/..." only (no '
                        'grid token on EAF).')
    p.add_argument('--extend', action='store_true',
                   help='Create delta job definition excluding already-processed inputs. '
                        'Auto-increments tarball version.')
    p.add_argument('--event-count-positive', action='store_true',
                   help='When building inputs.txt, require event_count>0 in SAM queries '
                        '(legacy behavior). Default is to include all files.')
    p.add_argument('--ignore-empty', action='store_true',
                   help='Skip entries whose input datasets have no files instead of failing')
    args = p.parse_args(argv)

    if args.once:
        clash = [f for f, on in (('--prod', args.prod),
                                 ('--enqueue', args.enqueue),
                                 ('--pushout', args.pushout),
                                 ('--extend', args.extend),
                                 ('--slice-size', args.slice_size is not None))
                 if on]
        if clash:
            sys.exit(f"json2jobdef: --once excludes {', '.join(clash)} (it "
                     f"pushes nothing to SAM and creates no campaign)")
        if args.index is None and not (args.desc and args.dsconf):
            sys.exit("json2jobdef: --once submits ONE entry: give --desc "
                     "AND --dsconf, or --index")

    if args.local and not args.once:
        sys.exit("json2jobdef: --local requires --once")
    if args.to_tape and not args.once:
        sys.exit("json2jobdef: --to-tape requires --once")
    if args.to_tape and args.local:
        sys.exit("json2jobdef: --to-tape excludes --local: a local run's "
                 "outputs stay in its run directory, never on tape")
    if args.site is not None and not args.local:
        sys.exit("json2jobdef: --site requires --local (it says where "
                 "runlocal runs)")
    if args.parallel is not None and not args.local:
        sys.exit("json2jobdef: --parallel requires --local")
    if args.parallel is not None and args.parallel < 1:
        sys.exit("json2jobdef: --parallel must be at least 1")
    if args.parallel is not None and args.parallel > MAX_LOCAL_PARALLEL:
        sys.exit(f"json2jobdef: --local runs at most {MAX_LOCAL_PARALLEL} "
                 f"jobs at once, got --parallel {args.parallel}: each "
                 f"holds ~{GB_PER_JOB:g} GB on a shared interactive node. "
                 f"A larger run belongs on the grid (--once without "
                 f"--local), or on runlocal directly.")
    if args.local and args.prodtools_dir is not None:
        sys.exit("json2jobdef: --local runs this checkout's runlocal on "
                 "this node; --prodtools-dir names worker code for grid "
                 "jobs, so it has no meaning here")

    if args.enqueue and not args.prod:
        sys.exit("json2jobdef: --enqueue requires --prod (a campaign "
                 "needs the cnf in SAM)")
    if args.slice_size is not None and not args.enqueue:
        sys.exit("json2jobdef: --slice-size requires --enqueue")
    if args.prodtools_dir is not None and not (args.enqueue or args.once):
        sys.exit("json2jobdef: --prodtools-dir requires --enqueue or --once")
    if args.slice_size is None:
        args.slice_size = 1000
    if args.prod and not args.enqueue:
        sys.exit("json2jobdef: --prod requires --enqueue (otherwise a "
                 "bare --prod pushes the cnf to SAM and registers no "
                 "campaign -- a silent no-op)")

    if args.prod:
        args.pushout = True

    setup_logging(args.verbose)

    expanded_configs = load_json(Path(args.json))

    # Bulk mode: dsconf only -> every entry at that dsconf
    if args.dsconf and args.desc is None and args.index is None:
        process_all_for_dsconf(expanded_configs, args.dsconf, args)
    else:
        # Scalar modes: --desc + --dsconf, or --index only
        if args.desc and args.dsconf and args.index is None:
            config = find_json_entry(expanded_configs, args.desc, args.dsconf, None)
        elif args.index is not None and args.desc is None and args.dsconf is None:
            config = find_json_entry(expanded_configs, None, None, args.index)
        else:
            sys.exit("Please specify either --desc AND --dsconf, --dsconf only, or --index only")
        config['_event_count_positive'] = args.event_count_positive
        if args.once:
            receipt = submit_once(config, json_path=args.json,
                                  prodtools_dir=args.prodtools_dir,
                                  local=args.local, parallel=args.parallel,
                                  site=args.site, to_tape=args.to_tape)
            from utils import run_receipt
            print(json.dumps({k: v for k, v in receipt.items()
                              if k != 'entry'}, indent=2))
            # One line a caller can find without parsing the JSON above
            # (the write MCP tool reads the receipt from this path).
            print('RECEIPT ' + os.path.join(
                run_receipt.runs_root(), receipt['name'],
                run_receipt.RECEIPT))
            sys.exit(0 if receipt['state'] in ('submitted', 'running')
                     else 1)
        process_single_entry(
            config,
            pushout=args.pushout,
            no_cleanup=args.no_cleanup,
            extend=args.extend,
            ignore_empty=args.ignore_empty,
            enqueue=args.enqueue,
            slice_size=args.slice_size,
            json_path=args.json,
            prodtools_dir=args.prodtools_dir,
        )

ONCE_MAX_JOBS = 10000   # one `jobsub_submit -N` takes no more


def submit_once(config, *, json_path=None, prodtools_dir=None, root=None,
                build=None, submit=None, local=False, parallel=None,
                launch=None, site=None, hub=None, to_tape=False):
    """`--once`: build the cnf locally, submit every job in one go to
    outstage, and leave a receipt (utils/run_receipt). Returns the receipt.

    Nothing reaches SAM, the cnf included: submit_entry ships it with
    `-f dropbox://` and the worker reads it from $CONDOR_DIR_INPUT. No
    ledger and no recovery either -- the ledger verifies against SAM, and
    this declares nothing (submit._check_tracking holds that line).

    `local` (`--once --local`): the same refusals, build and receipt, but
    the jobs run on THIS node with runlocal, started detached
    (_start_local), instead of one jobsub_submit. One entry shape serves
    both executors, and a desc+dsconf pair is used once across them.

    `to_tape` (`--once --to-tape`): every outloc must be tape instead.
    After the build, the enqueue checks (submit.preflight_entry, input
    check included) run on the local cnf, then the cnf is pushed to SAM,
    then the jobs are submitted: the worker declares each output with the
    cnf as its parent, and its log on scratch. Still no ledger and no
    recovery (SubmitOptions.declared_untracked). A cnf name SAM already
    has is refused before anything is reserved: names are never reused.

    Every refusal that can be made from the entry alone is made before
    anything exists on disk. `build`, `submit` and `launch` (runlocal's
    Popen) are seams for the tests.
    """
    from utils import run_receipt
    from utils import jobsub_argv
    from utils.submit import SubmitOptions, preflight_entry, submit_entry

    build = build or process_single_entry
    submit = submit or submit_entry
    user = account.current_account()
    config['owner'] = config.get('owner', default_owner())
    if user == 'mu2epro' or config['owner'] == 'mu2e':
        sys.exit("json2jobdef: --once is for personal runs only. "
                 "Production outputs are declared to SAM, always; use "
                 "--prod --enqueue.")
    try:
        validate_outloc(config.get('outloc'))
    except ValueError as exc:
        sys.exit(f"json2jobdef: {exc}")
    if to_tape:
        if local:
            sys.exit("json2jobdef: --to-tape excludes --local")
        elsewhere = {pat: loc for pat, loc in config['outloc'].items()
                     if loc != 'tape'}
        if elsewhere:
            sys.exit(f"json2jobdef: --once --to-tape needs every output on "
                     f"tape, but outloc sends {elsewhere} elsewhere. A user "
                     f"cannot push to disk (no /mu2e/persistent/datasets "
                     f"scope); scratch and outstage outputs go in a plain "
                     f"--once run.")
        try:
            firstjob = firstjob_of(config)
        except ValueError as exc:
            sys.exit(f"json2jobdef: {exc}")
        if firstjob:
            sys.exit(f"json2jobdef: --once --to-tape runs cnf indices "
                     f"0..njobs-1, but this entry has firstjob={firstjob}: "
                     f"run_status reports a --once run from index 0, so it "
                     f"would list the wrong tape paths and no logs. Drop "
                     f"firstjob from the entry.")
    else:
        declared = {pat: loc for pat, loc in config['outloc'].items()
                    if loc != OUTSTAGE_LOCATION}
        if declared:
            sys.exit(f"json2jobdef: --once needs every output on outstage, but "
                     f"outloc sends {declared} to a declared location. Change "
                     f"those outloc values to \"outstage\" in the entry "
                     f"(--once never rewrites it), or use --once --to-tape "
                     f"(all tape) or --prod --enqueue.")
    if isinstance(config.get('njobs'), int) and config['njobs'] > ONCE_MAX_JOBS:
        sys.exit(f"json2jobdef: --once submits everything in one "
                 f"jobsub_submit, which takes at most {ONCE_MAX_JOBS} jobs; "
                 f"this entry has njobs={config['njobs']}.")
    if local and determine_job_type(config) == 'g4bl':
        sys.exit("json2jobdef: --local runs art jobs with runlocal; a g4bl "
                 "entry cannot run locally.")
    if local:
        try:
            firstjob = firstjob_of(config)
        except ValueError as exc:
            sys.exit(f"json2jobdef: {exc}")
        if firstjob:
            sys.exit(
                f"json2jobdef: --local runs cnf indices 0..njobs-1, but "
                f"this entry has firstjob={firstjob}. Run that window by "
                f"hand: build the cnf with json2jobdef, then run "
                f"`runlocal --first {firstjob} --num {config.get('njobs')}` "
                f"on it; or drop firstjob from the entry.")
    # The suffix and the worker release are checked before the name is
    # reserved: a refusal after it would spend the desc+dsconf pair.
    worker_dir = None
    try:
        _validate_sequencer_suffix(config)
        if not local:
            # The worker code travels with grid jobs only.
            worker_dir = resolve_prodtools_dir(
                prodtools_dir or PRODTOOLS_CVMFS_CURRENT)
            require_worker_suffix_rule(config, worker_dir)
    except ValueError as exc:
        sys.exit(f"json2jobdef: {exc}")
    if site is not None and not local:
        sys.exit("json2jobdef: --site requires --local")
    if site == 'eaf':
        _refuse_for_eaf(config, root or run_receipt.runs_root(user))

    parfile = get_parfile_name(config)
    if to_tape and locate_file(parfile):
        sys.exit(f"json2jobdef: SAM already has {parfile}, and a cnf name is "
                 f"never reused: the stale SAM copy is what the jobs would "
                 f"name as their parent. Use a new desc or dsconf.")

    name = run_receipt.run_name(parfile)
    try:
        run_dir = run_receipt.reserve(root or run_receipt.runs_root(user),
                                      name, dict(config), state='building')
    except run_receipt.RunExists as exc:
        sys.exit(f"json2jobdef: {exc}")

    def fail(exc):
        error = str(exc)
        if isinstance(exc, SystemExit) and not isinstance(exc.code, str):
            # sys.exit(<int>) carries no text: "2" alone would tell
            # run_status nothing.
            error = (f"exit code {exc.code}; the reason was printed by the "
                     f"command, not recorded here (a failed input check "
                     f"prints its report and exits 2)")
        return run_receipt.update(run_dir, state='failed', error=error)

    try:
        os.chdir(run_dir)               # the cnf is built into the cwd
        build(config, pushout=False, enqueue=False, no_cleanup=False)
        entry = build_jobdesc(config)
        if not local:
            entry.update(prodtools_entry_keys(worker_dir, user=user))
        njobs = njobs_of(entry)
        if njobs is None or njobs < 1 or njobs > ONCE_MAX_JOBS:
            raise ValueError(
                f"--once needs between 1 and {ONCE_MAX_JOBS} jobs, the "
                f"built cnf has njobs={njobs}")
        if local and site == 'eaf':
            return _start_eaf(run_dir, entry, njobs, parallel=parallel,
                              hub=hub)
        if local:
            return _start_local(run_dir, entry, njobs, parallel=parallel,
                                launch=launch)
        if to_tape:
            # Nothing reaches SAM before the input check has passed.
            preflight_entry(entry)
            _pushout_to_sam(parfile, config['owner'])
            # _pushout_to_sam skips quietly when the local cnf is missing,
            # and every job would then fail declaring its parent.
            if not locate_file(parfile):
                raise RuntimeError(f"{parfile} is not in SAM after the push; "
                                   f"refusing to submit")
            run_receipt.update(run_dir, declared=True)
        # 'submitting' only from here: the one state that means "the grid
        # may have accepted a cluster this receipt does not name".
        run_receipt.update(run_dir, state='submitting', entry=entry)
        result = submit(entry, 0, SubmitOptions(
            ledger_db=None, declared_untracked=to_tape,
            origin=_provenance(json_path, config)))
    except (SystemExit, Exception) as exc:
        fail(exc)
        if isinstance(exc, SystemExit):
            raise
        sys.exit(f"json2jobdef: {exc}")

    if result.get('status') != 'submitted':
        return fail(f"jobsub_submit did not return a cluster: {result}")
    return run_receipt.update(
        run_dir, state='submitted', cluster_id=result['cluster_id'],
        jobid=result.get('jobsub_id'), njobs=result.get('njobs', njobs),
        outstage=(None if to_tape
                  else jobsub_argv.outstage_for(entry['tarball'], user)),
        prodtools_dir=entry.get('prodtools_dir'),
        submitted_utc=run_receipt._now())


LOCAL_SUMMARY = 'summary.json'
LOCAL_LOG = 'runlocal.log'
# Jobs at once for --once --local: each is ~2.5 GB (runlocal.GB_PER_JOB)
# on a shared interactive node, and every run_local call starts its own
# runlocal, so concurrent runs add up. Larger runs go to the grid.
MAX_LOCAL_PARALLEL = 16


def _start_local(run_dir, entry, njobs, parallel=None, launch=None):
    """`--once --local`: start runlocal on the cnf built in `run_dir`,
    detached, and return the receipt `running` without waiting.

    Its own session (start_new_session): the run outlives this process,
    the MCP runner's shell and the MCP call; `kill <pid>` stops it, jobs
    included (runlocal's SIGTERM handler). No inherited pipes: the MCP
    runner captures stdout/stderr and waits for EOF, so a child holding
    either would block the tool for the whole run -- stdin is /dev/null
    and both outputs go to the log. The environment is inherited (ops +
    the entry's Musing or tarball); each job re-sources the setup itself
    with MUSE_WORK_DIR removed (runlocal.child_env).
    """
    import socket
    import subprocess
    from utils import run_receipt
    from utils.runlocal import DEFAULT_PARALLEL

    if parallel is None:
        parallel = DEFAULT_PARALLEL
    launch = launch or subprocess.Popen
    run_receipt.update(run_dir, state='starting', executor='local',
                       entry=entry)
    summary = os.path.join(run_dir, LOCAL_SUMMARY)
    log = os.path.join(run_dir, LOCAL_LOG)
    # -u: stdout is the log FILE, so a buffered driver would show no
    # progress during the run and lose it to SIGKILL or the OOM killer.
    argv = [sys.executable, '-u',
            os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         'runlocal.py'),
            *_runlocal_args(run_dir, entry, njobs, parallel, summary)]
    with open(log, 'w') as fh:
        proc = launch(argv, cwd=run_dir, stdin=subprocess.DEVNULL,
                      stdout=fh, stderr=subprocess.STDOUT,
                      start_new_session=True)
    return run_receipt.update(
        run_dir, state='running', host=socket.getfqdn(), pid=proc.pid,
        started_utc=run_receipt._now(), summary=summary, log=log,
        njobs=njobs, parallel=parallel)


def _runlocal_args(run_dir, entry, njobs, parallel, summary):
    """runlocal's arguments for a `--once --local` run, wherever it runs."""
    from utils.jobdesc import code_of, inloc_of
    args = ['--jobdef', os.path.join(run_dir, entry['tarball']),
            '--inloc', inloc_of(entry),
            '--first', '0', '--num', str(njobs),
            '--parallel', str(parallel),
            '--workdir', run_dir,
            '--json', summary]
    if code_of(entry):
        # runlocal unpacks it through the same code cache (utils/code_cache).
        args += ['--code', code_of(entry)]
    return args


# The checkout this json2jobdef runs from: runlocal on EAF runs it too.
_CHECKOUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _refuse_for_eaf(config, root):
    """Every `--site eaf` refusal that needs no build, made before the run
    name is reserved: a refusal after it would spend the desc+dsconf
    pair."""
    from utils import eaf
    try:
        eaf.check_inloc(config.get('inloc'))
        eaf.check_visible(_CHECKOUT, 'this prodtools checkout')
        if config.get('code'):
            eaf.check_visible(config['code'], 'the code tarball')
        token_path = eaf.token_file()
        eaf.check_visible(token_path, 'the EAF token file')
        eaf.read_token(token_path)
    except eaf.EafError as exc:
        sys.exit(f"json2jobdef: {exc}")
    busy = eaf.busy_runs(root)
    if busy:
        sys.exit(f"json2jobdef: --site eaf runs one run at a time, and "
                 f"{busy[0]} may still be going (no {eaf.DONE}, heartbeat "
                 f"younger than {eaf.STALE_S} s). Wait for it, or stop it "
                 f"with `python -m utils.eaf stop {busy[0]}`.")


def _start_eaf(run_dir, entry, njobs, parallel=None, hub=None):
    """`--once --local --site eaf`: start runlocal detached on the user's
    EAF server (see utils/eaf) and return the receipt `running` once the
    launch script's eaf.pid appears on /exp -- not on anything the
    terminal prints. `hub` is an eaf.Hub, injectable for the tests."""
    import time
    from utils import eaf, run_receipt

    if parallel is None:
        parallel = eaf.DEFAULT_PARALLEL
    run_receipt.update(run_dir, state='starting', executor='eaf',
                       server=eaf.SERVER, entry=entry)
    summary = os.path.join(run_dir, LOCAL_SUMMARY)
    log = os.path.join(run_dir, eaf.LOG)
    token_path = eaf.token_file()
    hub = hub or eaf.Hub(eaf.read_token(token_path))
    script = os.path.join(run_dir, eaf.LAUNCH)
    with open(script, 'w') as fh:
        fh.write(eaf.launch_script(
            run_dir, _runlocal_args(run_dir, entry, njobs, parallel, summary),
            _CHECKOUT, token_path, hub.name))
    os.chmod(script, 0o700)
    server = hub.ensure_server()
    hub.run_in_terminal(server, eaf.launch_line(run_dir))
    t0 = time.time()
    while True:
        got = eaf.read_pid(run_dir)
        if got is not None:
            break
        code = eaf.read_done(run_dir)
        if code is not None:
            raise RuntimeError(
                f"the EAF launch script exited {code} before runlocal "
                f"started; see {log}")
        if time.time() - t0 > eaf.LAUNCH_CONFIRM_S:
            raise RuntimeError(
                f"runlocal did not report a pid ({eaf.PID}) within "
                f"{eaf.LAUNCH_CONFIRM_S:.0f} s of the launch on EAF server "
                f"{eaf.SERVER!r}. It may still start: look at {log} and "
                f"`python -m utils.eaf status` before running this entry "
                f"anywhere else.")
        time.sleep(5)
    pid, host = got
    return run_receipt.update(
        run_dir, state='running', host=host, pid=pid,
        started_utc=run_receipt._now(), summary=summary, log=log,
        njobs=njobs, parallel=parallel)


def _build_job_args(config):
    """Dispatch on `determine_job_type(config)` and return the per-mode
    `job_args` list passed to `build_jobdef`. Sets transient config keys
    where the job-type wants them (e.g. `_max_events_to_skip` for resampler)."""
    job_type = determine_job_type(config)

    if job_type == 'resampler':
        # dir:-inloc resamplers key input_data by bare basenames, not SAM
        # dataset names (see _is_dir_inloc), so skip the auto-computation
        # rather than feed a basename into a SAM lookup that can only fail.
        # build_jobdef mirrors this guard when emitting post_lines.
        if _is_dir_inloc(config) and config.get('stage_norm_bootstrap'):
            # The whole block below is skipped for a dir: input, so the key
            # would be honoured nowhere and the cnf would come out silently
            # without its normalization. There is no SAM dataset to sum.
            fail("Error: stage_norm_bootstrap needs SAM totals, and a dir: "
                 "inloc entry keys input_data by basename with no dataset to "
                 "query. State the totals in fcl_overrides instead "
                 "(stageNormMixer.poolGenCount / .poolEventCount); for an "
                 "undeclared pool both are readable from the files themselves "
                 "-- the SubRuns tree holds every GenEventCount and the Events "
                 "tree its entry count.")
        if not _is_dir_inloc(config):
            # A resampler cnf without MaxEventsToSkip is a physics bug (the
            # resampler silently re-reads the same leading events), so a
            # failed lookup is fatal, not a warning.
            first_dataset = normalize_input_data(config['input_data'])[0].source
            try:
                config['_max_events_to_skip'] = max_events_to_skip(first_dataset)
            except Exception as e:
                fail(f"Error: Could not calculate MaxEventsToSkip for {first_dataset}: {e}")
            # StageNormalization bootstrap, opt-in per entry. Not automatic:
            # the keys are rejected outright by an Offline release that does
            # not define them, and which release a cnf runs is the entry's
            # business, not ours. Only for a pool with no StageNormalization
            # of its own -- one that has it needs no numbers at all.
            if config.get('stage_norm_bootstrap'):
                # The totals below are SAM's, and SAM's dh.gencount is RESET by
                # a resampling stage to that stage's own draw count. They are
                # therefore the ORIGIN's generated count only for a pool whose
                # every step up to a parentless file was 1:1, which SAM decides
                # per file: a 1:1 stage has a file whose gencount equals the sum
                # over its art parents, and a resampling stage does not. (Per
                # DATASET it cannot be decided -- Run1Ban reads 2e9 at every
                # level because the beam stage and the resampler were sized
                # alike, while per file TargetStops is 400000 against parents
                # summing to 10000000.)
                #
                # Composing a longer chain is out of scope here; Mu2e/prodtools#75
                # has the stage arithmetic and the file reader that also serves a
                # dir: pool.
                pools = normalize_input_data(config['input_data'])
                if len(pools) > 1:
                    # MaxEventsToSkip takes input_data[0] and lives with a
                    # slightly wrong skip range; a normalization built from one
                    # of several pools is simply wrong, so refuse instead.
                    fail(f"Error: stage_norm_bootstrap describes one pool, but "
                         f"this entry resamples {len(pools)}: "
                         f"{', '.join(p.source for p in pools)}. State the "
                         f"combined totals in fcl_overrides, or split the entry.")
                try:
                    reaches = pool_reaches_origin(first_dataset)
                except Exception as e:
                    fail(f"Error: could not walk the parentage of {first_dataset}: {e}")
                if reaches is None:
                    fail(f"Error: SAM cannot say whether {first_dataset} reaches "
                         f"the origin of its chain -- a file on the way up "
                         f"carries no {GEN_COUNT_KEY}, or the chain is longer "
                         f"than the walk allows. State the totals in "
                         f"fcl_overrides if you know them.")
                if not reaches:
                    fail(f"Error: {first_dataset} was itself made by resampling, "
                         f"so SAM's {GEN_COUNT_KEY} for it counts that stage's "
                         f"draws and not the origin's generated events. "
                         f"Bootstrapping from it would overstate the chain by "
                         f"the upstream efficiency (about 78 for Run1B). Compose "
                         f"the chain, or state the totals in fcl_overrides.")
                try:
                    gen, nevts = pool_counts(first_dataset)
                except Exception as e:
                    fail(f"Error: Could not read pool counts for {first_dataset}: {e}")
                if gen is None:
                    fail(f"Error: SAM records no dh.gencount for every file of "
                         f"{first_dataset}, so its generated total cannot be "
                         f"summed; drop stage_norm_bootstrap for this entry, or "
                         f"state the totals in fcl_overrides.")
                config['_pool_gen_count'] = gen
                config['_pool_event_count'] = nevts
        merge_factor = calculate_merge_factor(config)
        return ['--auxinput', f"{merge_factor}:physics.filters.{config['resampler_name']}.fileNames:inputs.txt"]

    if job_type == 'merge':
        merge_factor = calculate_merge_factor(config)
        return ['--inputs', 'inputs.txt', '--merge-factor', str(merge_factor)]

    if job_type == 'chunk':
        # Chunk-on-grid: no inputs.txt, no --merge-factor. Per-job slice
        # is materialized at runtime by runmu2e via tbs.chunk_mode.
        return []

    if job_type == 'mixing':
        merge_factor = calculate_merge_factor(config)
        return ['--inputs', 'inputs.txt', '--merge-factor', str(merge_factor)] + build_pileup_args(config)

    # Stage1 / default: no special args
    return []


def cnf_location(owner):
    """Which storage class the cnf tarball is pushed to.

    Production cnfs live in the persistent `datasets` area
    (/pnfs/mu2e/persistent/datasets/usr-etc/cnf/...), writable only by the
    production account. An ordinary user's token grants
    `storage.modify:/mu2e/scratch/datasets/usr-etc/cnf/<user>` but nothing
    under `/mu2e/persistent/datasets`, so pushing a user-owned cnf to 'disk'
    dies after three gfal retries with `DESTINATION MAKE_PARENT HTTP 403 :
    Permission refused` — which made `json2jobdef --prod` unusable for
    anyone but mu2epro.

    Owner 'mu2e' keeps 'disk' (production unchanged); every other owner
    gets the scratch datasets area its own token actually covers.
    """
    return 'disk' if owner == 'mu2e' else 'scratch'


def _pushout_to_sam(parfile_name, owner):
    """If `parfile_name` exists locally and isn't already in SAM, push it.
    Idempotent — repeat calls are no-ops once SAM has the file."""
    if not Path(parfile_name).exists():
        print(f"Warning: Local file {parfile_name} not found, skipping pushout")
        return

    if locate_file(parfile_name):
        print(f"File {parfile_name} already exists on SAM, skipping push")
        return

    location = cnf_location(owner)
    print(f"Pushing {parfile_name} to SAM ({location})...")
    push_output([(location, parfile_name, 'none')], 'outputs.txt')


def _cleanup_temp_files():
    """Remove the well-known transient files left in the build workdir.
    Catalog names are derived from PILEUP_MIXERS (mixing_utils), the same
    table build_pileup_args writes them from."""
    for temp_file in ('inputs.txt', 'template.fcl',
                      *(f"{mixer_type}Cat.txt" for mixer_type in PILEUP_MIXERS)):
        if Path(temp_file).exists():
            Path(temp_file).unlink()
            print(f"Cleanup: {temp_file}")


def _provenance(json_path, config):
    """Free-text origin recorded as the campaign's origin column. It is
    never dispatched from — only the MCP status tools echo it — so it
    records where the entry CAME FROM rather than a filename that no
    longer exists."""
    return (f"{json_path}#{config.get('desc', '?')}"
            f"@{config.get('dsconf', '?')}")


def process_single_entry(config, pushout=False, no_cleanup=True,
                         extend=False, ignore_empty=False,
                         enqueue=False, slice_size=1000, json_path=None,
                         prodtools_dir=None):
    """Process a single configuration entry.

    `prodtools_dir` is the cvmfs prodtools release the campaign's jobs
    will run; None means the `current` release, resolved to its concrete
    version dir here so the ledger records a version, not a symlink."""
    validate_required_fields(config)
    config['owner'] = config.get('owner', default_owner())
    config['inloc'] = config.get('inloc', 'none')
    config['njobs'] = config.get('njobs', -1)

    if determine_job_type(config) == 'g4bl':
        if extend:
            sys.exit("json2jobdef: --extend is not supported for g4bl "
                     "entries (no SAM inputs to exclude)")
        _build_g4bl_tarball(config)
        result = None
    else:
        # Generic tarball mode: no input_data, {desc} deferred for runtime resolution
        if config.get('generic_tarball'):
            config['_defer_keys'] = {'desc'}
            config['njobs'] = 0

        # Auto-generate desc from input_data (3rd field of the dataset name,
        # e.g. "ensembleMDS3a" from "dts.mu2e.ensembleMDS3a.MDC2025af.art")
        if not config.get('desc'):
            config = prepare_fields_for_job(config, job_type='standard')

        exclude_files = None
        if extend:
            exclude_files = _compute_extend_exclusions(config)

        if config.get('input_data'):
            _create_inputs_file(config, exclude_files=exclude_files)

        # Check for empty inputs (count once; one extend summary print)
        remaining = sum(1 for _ in open('inputs.txt')) if Path('inputs.txt').exists() else 0
        if extend and exclude_files is not None:
            print(f"  Extend summary: {len(exclude_files)} excluded, {remaining} remaining input files")
        if Path('inputs.txt').exists() and remaining == 0:
            if ignore_empty:
                print(f"  Skipping {config.get('desc', 'unknown')}: no input files available")
                return None
            elif extend:
                sys.exit("--extend: no new input files to process")

        if shutil.which('mu2e') is None:
            sys.exit("json2jobdef: 'mu2e' not on PATH — art entries "
                     "need a Musing (muse setup SimJob <tag> or source "
                     "a Musing setup.sh)")

        job_args = _build_job_args(config)
        result = build_jobdef(config, job_args)

    parfile_name = get_parfile_name(config)

    # Every enqueue check runs on the LOCAL cnf BEFORE the push: the push
    # cannot be undone and a cnf name is never reused, so a check failing
    # after it leaves a registered cnf with no campaign. The campaign is
    # created only after the push, so it never names a cnf SAM lacks.
    if enqueue:
        validate_resampler_reread(config)
        from types import SimpleNamespace
        from utils.submit import (enqueue_entry, preflight_entry,
                                  _resolve_ledger_db)
        entry = build_jobdesc(config)
        try:
            worker_dir = resolve_prodtools_dir(
                prodtools_dir or PRODTOOLS_CVMFS_CURRENT)
            require_worker_suffix_rule(config, worker_dir)
            entry.update(prodtools_entry_keys(
                worker_dir, user=account.current_account()))
        except ValueError as e:
            sys.exit(f"json2jobdef: {e}")
        print(f"Campaign will run prodtools from {entry['prodtools_dir']}")
        if 'prodtools_tar' in entry:
            print(f"  dev checkout: {entry['prodtools_tar']} "
                  f"(sha256 {entry['prodtools_ref']['sha256'][:12]}) ships "
                  f"to every job")
        snap = preflight_entry(entry)

    if pushout:
        _pushout_to_sam(parfile_name, config['owner'])

    if enqueue:
        enqueue_entry(
            entry,
            ledger_db=_resolve_ledger_db(SimpleNamespace(ledger_db=None)),
            slice_size=slice_size,
            provenance=_provenance(json_path, config),
            snap=snap)

    if no_cleanup:
        print("Temporary files kept (--no-cleanup specified)")
    else:
        _cleanup_temp_files()

    return result

def require_worker_suffix_rule(config, prodtools_dir):
    """Raise ValueError when `config` carries sequencer_suffix and the
    prodtools release its grid jobs run (`prodtools_dir`, resolved) has
    no suffix rule.

    A grid worker regenerates the FCL and names its outputs with that
    release (MU2EGRID_PRODTOOLS_DIR), not with this checkout. A release
    without `apply_sequencer_suffix` ignores the key, so its outputs
    would lack the suffix and nothing would say so; cvmfs `current` was
    v03_04_01 when the key was added. Local runs use this checkout and
    do not call this."""
    if 'sequencer_suffix' not in config:
        return
    path = os.path.join(prodtools_dir, 'utils', 'job_common.py')
    try:
        text = Path(path).read_text()
    except OSError as e:
        raise ValueError(
            f"this entry sets sequencer_suffix, but the worker prodtools "
            f"release {prodtools_dir} cannot be checked for the suffix "
            f"rule ({e}). Pass a prodtools_dir (--prodtools-dir) that has "
            f"it.") from None
    if not re.search(r'^def apply_sequencer_suffix\b', text, re.M):
        raise ValueError(
            f"this entry sets sequencer_suffix, but the worker prodtools "
            f"release {prodtools_dir} has no suffix rule (no `def "
            f"apply_sequencer_suffix` in {path}): its jobs would name "
            f"outputs without the suffix. Pass a prodtools_dir "
            f"(--prodtools-dir) that has it.")


def prodtools_entry_keys(prodtools_dir, user):
    """Entry keys naming the prodtools every job of the campaign runs.
    `prodtools_dir` is already resolved (resolve_prodtools_dir).

    A release under the cvmfs root is recorded as-is; the worker runs it
    in place. Any other dir is a dev CHECKOUT — an explicit opt-in via
    `--prodtools-dir <checkout>`, never a fallback: it is tarred once
    (utils.submit.bundle_prodtools) into the user's prodtools data dir,
    the digest recorded as `prodtools_ref`, and shipped to every job
    (jobdesc.prodtools_tar_of re-checks the digest at each submit).
    Refused for mu2epro: production runs a published release only, the
    provenance rule from 4314038."""
    if is_cvmfs_prodtools_dir(prodtools_dir):
        return {'prodtools_dir': prodtools_dir}
    if user == 'mu2epro':
        sys.exit(f"json2jobdef: --prodtools-dir {prodtools_dir} is not a "
                 f"cvmfs release; mu2epro campaigns run a published "
                 f"release under {PRODTOOLS_CVMFS_ROOT} only")
    dest = f'/exp/mu2e/data/users/{user}/prodtools/prodtools-tarballs'
    tar, ref = bundle_prodtools(prodtools_dir, dest)
    return {'prodtools_dir': prodtools_dir, 'prodtools_tar': tar,
            'prodtools_ref': ref}


def is_already_expanded(configs):
    """True if every entry already has scalar values (no lists to expand)."""
    if not isinstance(configs, list) or len(configs) == 0:
        return False

    for i, config in enumerate(configs):
        if not isinstance(config, dict):
            raise ValueError(f"Entry {i} is not a dictionary: {type(config)}")
        if axis_fields(config):
            return False

    return True

#: Campaign-wide defaults, read from this file beside the stage files.
COMMON_JSON = 'common.json'

def _override_dicts(config):
    """Every fcl_overrides dict on an entry, creating one if absent.
    Expansion normally collapses the list-wrapped mixing shape `[{...}]`
    to a dict, but is_already_expanded can hand back a raw config."""
    overrides = config.setdefault('fcl_overrides', {})
    if isinstance(overrides, list):
        return [o for o in overrides if isinstance(o, dict)]
    return [overrides]

def apply_common_overlay(configs, json_path):
    """Overlay `<campaign>/common.json` onto the entries `json_path` loaded.

    The overlay is a DEFAULT, not an override: its includes go to
    COMMON_INCLUDE_KEY, which write_fcl_template emits before everything
    else, so an entry that pins a value still wins. That direction is the
    whole safety property — reversed, the campaign default would move the
    42 frozen Run1B entries (v01/v03/v06) onto the current geometry.

    common.json states the defaults two ways, both carrying that same
    direction: `'#include'`, a FCL holding the settings (preferred once it
    exists — one file states the campaign, Production owns it), or plain
    keys written out directly and applied via setdefault, so an entry that
    states the key keeps it and dict order never decides the outcome. Plain
    keys are what's used while the FCL is still an unmerged Production PR —
    an include would abort every build with a fhicl search_path error, and
    no entry-level override can suppress an include.

    common.json also states its own scope, since a campaign directory isn't
    uniform: `applies_to` lists the stage files it covers (merge, catalog
    and ntuple stages are excluded — artcat.fcl configures no
    GeometryService, and a geometry default there would construct a service
    the job has no use for), and the optional `dsconf_prefix` filters by
    dsconf (data/Run1B holds 15 MDC2025* entries that must not take a
    Run1B default).

    A default is only safe where it's redundant: before listing a stage file
    here, check every entry that leaves a key to the base FCL's own
    epilog — those take the default and change. `pileup/epilog.fcl` sets
    bfgeom_no_tsu_ps_v01 and `beam/POT.fcl` sets bfgeom_no_ds_v01, so six
    Run1B entries had to pin their inherited value explicitly first.
    """
    common_path = json_path.parent / COMMON_JSON
    if json_path.name == COMMON_JSON or not common_path.exists():
        return configs

    common = json.loads(common_path.read_text())
    if json_path.name not in common.get('applies_to', []):
        return configs

    common_overrides = common.get('fcl_overrides', {})
    includes = common_overrides.get('#include', [])
    defaults = {k: v for k, v in common_overrides.items() if k != '#include'}
    if not includes and not defaults:
        return configs
    prefix = common.get('dsconf_prefix')

    for config in configs:
        dsconf = config.get('dsconf')
        if isinstance(dsconf, list):
            dsconf = dsconf[0] if dsconf else None
        if prefix and not str(dsconf or '').startswith(prefix):
            continue
        for overrides in _override_dicts(config):
            # Idempotent: expansion may hand several entries one dict.
            kept = [i for i in overrides.get(COMMON_INCLUDE_KEY, [])
                    if i not in includes]
            if includes:
                overrides[COMMON_INCLUDE_KEY] = list(includes) + kept
            # setdefault, never assignment: an entry that states the key
            # keeps its own value, the same way it beats the include.
            for key, val in defaults.items():
                overrides.setdefault(key, val)
    return configs

def load_json(json_path):
    """Load and expand JSON configuration if needed"""
    json_text = json_path.read_text()
    configs = json.loads(json_text)

    if not is_already_expanded(configs):
        # mixing vs standard is determined per config from content (e.g. pbeam)
        configs = expand_configs(configs)

    return apply_common_overlay(configs, json_path)

def find_json_entry(configs, desc=None, dsconf=None, index=None):
    """Find a matching JSON entry from configuration list.

    `desc` matches an entry's own `desc` or its tarball description
    (`desc` + `tarball_append`, the name in `cnf.<owner>.<name>.<dsconf>`).
    The second form tells apart entries that share desc and dsconf and
    differ only in tarball_append, e.g. the generic reco-Mix1BB and
    reco-OnSpill entries at one dsconf. Exactly one match is still
    required; an ambiguous desc names the tarball descriptions to use.
    """
    if index is not None:
        try:
            return configs[index]
        except IndexError:
            sys.exit(f"Index {index} out of range.")

    matches = [e for e in configs
               if e.get('dsconf') == dsconf
               and (e.get('desc') == desc or get_tarball_desc(e) == desc)]
    if len(matches) != 1:
        names = [get_tarball_desc(e) or e.get('desc') for e in matches]
        hint = f": {names}" if len(matches) > 1 else ""
        sys.exit(f"Expected 1 match for desc={desc}, dsconf={dsconf}; "
                 f"found {len(matches)}{hint}.")
    return matches[0]

def process_all_for_dsconf(expanded_configs, dsconf, args):
    """Process every entry matching `dsconf` (exact match), building a job
    definition for each."""
    matching_configs = [config for config in expanded_configs if config.get('dsconf', '') == dsconf]

    if not matching_configs:
        sys.exit(f"No entries found matching dsconf: {dsconf}")

    print(f"Found {len(matching_configs)} entries matching dsconf: {dsconf}")

    skipped = []
    for i, config in enumerate(matching_configs):
        # get_tarball_desc handles tarball_append; fall back to input_data extraction
        display_desc = get_tarball_desc(config) or config.get('desc')
        if not display_desc:
            temp_config = prepare_fields_for_job(config, job_type='standard')
            display_desc = temp_config.get('desc', 'Unknown')
        print(f"\nProcessing entry {i+1}/{len(matching_configs)}: {display_desc}")

        try:
            validate_required_fields(config)
        except SystemExit as e:
            print(f"Warning: {e}, skipping entry")
            skipped.append(f"{display_desc}: {e}")
            continue

        config['_event_count_positive'] = args.event_count_positive

        process_single_entry(
            config,
            pushout=args.pushout,
            no_cleanup=True,
            ignore_empty=args.ignore_empty,
            enqueue=args.enqueue,
            slice_size=args.slice_size,
            json_path=args.json,
        )

        # process_single_entry runs with no_cleanup=True here, so template.fcl
        # is removed by hand before the next iteration writes its own.
        if Path('template.fcl').exists():
            Path('template.fcl').unlink()

    # A bulk run that silently dropped entries must NOT report success: the
    # per-entry warning scrolls past in a long log, and the MCP write server
    # (and any cron) reads only the exit code, so a typo'd inloc in entry 7
    # of 22 would be reported as "all 22 done". Entries that DID process are
    # left alone (already in SAM/ledger; undoing them is not this call).
    if skipped:
        print(f"\n{len(skipped)} of {len(matching_configs)} entries were "
              f"SKIPPED and no campaign exists for them:", file=sys.stderr)
        for note in skipped:
            print(f"  - {note}", file=sys.stderr)
        sys.exit(2)

if __name__ == '__main__':
    main()

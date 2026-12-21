import collections
import glob
import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from .config_utils import normalize_input_data
from .job_common import Mu2eName
from .jobfcl import Mu2eJobFCL
from .jobdesc import firstjob_of, njobs_of
from .samweb_wrapper import (
    GEN_COUNT_KEY,
    dataset_gen_count,
    dataset_summary,
    definition_file_count,
    pool_reaches_origin,
)

def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="[%(levelname)s] %(message)s"
    )
    
    # Keep third-party libraries quiet even when our own logging is verbose.
    if verbose:
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("requests").setLevel(logging.WARNING)
        logging.getLogger("samweb_client").setLevel(logging.WARNING)

# How many trailing output lines run() keeps for failure classification.
# Enough to span pushOutput's recover/retry block; small enough that
# streaming a full art job costs nothing.
RUN_TAIL_LINES = 200


def run(cmd, shell=False, retries=0, retry_delay=60):
    """Run a shell command with real-time output streaming. If shell=True,
    cmd is a string. retries: retry attempts (0 = run once). retry_delay:
    seconds between retries. Returns 0 on success, else raises
    CalledProcessError."""
    attempts = retries + 1
    for attempt in range(1, attempts + 1):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{timestamp}] Running: {cmd}")

        # Bounded tail lets a caller classify the failure (see
        # runmu2e._is_terminal_push_error) even though this same helper
        # streams `mu2e -c` output running to hundreds of thousands of
        # lines — the failure reason is always near the end.
        tail = collections.deque(maxlen=RUN_TAIL_LINES)
        # stdin=DEVNULL: nothing run here is interactive, and an inherited
        # terminal hangs pushOutput, whose debug block runs
        # `cat $BEARER_TOKEN_FILE` — getToken never exports that variable,
        # so off the grid `cat` gets no argument and waits on the keyboard.
        process = subprocess.Popen(cmd, shell=shell, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, bufsize=1)
        for line in iter(process.stdout.readline, ''):
            text = line.rstrip()
            print(text)
            tail.append(text)
            sys.stdout.flush()

        process.stdout.close()
        return_code = process.wait()

        if return_code == 0:
            return return_code

        if attempt < attempts:
            print(f"[{timestamp}] Command failed (attempt {attempt}/{attempts}), retrying in {retry_delay}s...")
            time.sleep(retry_delay)
        else:
            raise subprocess.CalledProcessError(return_code, cmd,
                                                output="\n".join(tail))


def _fetch_file_local(filename, src_location='disk'):
    """Fetch a SAM-registered file from dCache to cwd via `mdh copy-file`.
    No-op if `filename` is already present locally (basename-relative).
    `src_location` defaults to 'disk' (the cnf-tarball convention, matching
    pushOutput's `disk` destination); pass the real location for inputs."""
    if Path(filename).is_file():
        return
    run(f"mdh copy-file -e 3 -o -v -s {src_location} -l local {filename}",
        shell=True, retries=3, retry_delay=60)
    if not Path(filename).is_file():
        raise RuntimeError(f"mdh copy-file did not produce {filename} in cwd")


def fail(msg):
    """Print an error to stdout and exit 1 — the canonical fail-loud exit.
    (stdout, not stderr: grid logs interleave both, and the historical
    print+exit pattern this replaces wrote to stdout.)"""
    print(msg)
    sys.exit(1)


def write_fcl(jobdef, inloc='tape', proto='root', index=0, target=None):
    """Generate and write an FCL file using mu2ejobfcl."""
    # cnf.<owner>.<desc>.<dsconf>.<seq>.tar -> cnf.<owner>.<desc>.<dsconf>.<index>.fcl
    jobdef_name = Path(jobdef).name
    fcl = str(Mu2eName.parse(jobdef_name).with_sequencer(str(index)).with_extension('fcl'))
    
    job_fcl = Mu2eJobFCL(jobdef, inloc=inloc, proto=proto)

    if target:
        job_index = job_fcl.find_index(target=target)
    else:
        job_index = job_fcl.find_index(index=index)

    result = job_fcl.generate_fcl(job_index)

    print(f"Wrote {fcl}")
    with open(fcl, 'w') as f:
        f.write(result + '\n')

    print(f"\n--- {fcl} content ---")
    print(result + '\n')

    return fcl

def get_def_counts(dataset):
    """Get file count (events>0 files only) and event count for a dataset.
    Exits when the dataset has no such files."""
    nfiles = definition_file_count(dataset, with_events=True)
    result = dataset_summary(dataset)
    if not isinstance(result, dict):
        raise RuntimeError(f"dataset_summary({dataset}) returned {result!r}, expected a dict")
    nevts = result.get('total_event_count') or 0

    if nfiles == 0:
        sys.exit(f"No files found in dataset {dataset}")
    return nfiles, nevts

def max_events_to_skip(dataset):
    """MaxEventsToSkip for a resampler/mixer reading `dataset`: mean events
    per file (floor), so per-job skips stay within one file's budget.
    Single home of the derivation (mixing pre_lines + resampler post_lines)."""
    nfiles, nevts = get_def_counts(dataset)  # exits if nfiles == 0
    return nevts // nfiles

def pool_counts(dataset):
    """(generated, events) totals over `dataset`, for a resampler reading it.

    These are the two numbers StageNormalization's bootstrap needs, and
    neither is available to the job itself: the pool arrives as a mixing
    secondary, whose SubRun products do not reach the output and whose
    event count art never exposes. SAM has both, so a cnf built here can
    state them once instead of every user measuring the files by hand.

    Returns (None, events) when SAM does not record dh.gencount for every
    file of the dataset -- see samweb_wrapper.dataset_gen_count.
    """
    _, nevts = get_def_counts(dataset)          # exits if the dataset is empty
    return dataset_gen_count(dataset), nevts

def calculate_merge_factor(fields):
    """Merge factor from the first dataset in fields['input_data']."""
    spec = normalize_input_data(fields.get('input_data'))[0]
    if spec.split_lines is not None:
        # split_lines means "split a local text file into N-line chunks;
        # each job consumes one chunk" — merge_factor is implicitly 1.
        return 1
    if spec.per_job is None:
        raise ValueError("input_data dict spec must include 'count', 'merge_factor', or 'split_lines'")
    return spec.per_job

# Removed duplicate find_json_entry; use json2jobdef.load_json + json2jobdef.find_json_entry

#: Reserved `fcl_overrides` key: campaign-wide default includes, emitted
#: ahead of everything else so any entry key still beats them. Set by
#: json2jobdef.load_json from the campaign's common.json.
COMMON_INCLUDE_KEY = '#include_first'

def fcl_embed_requested(config):
    """True when the entry asks for its `fcl` to be embedded in the job
    instead of #included (`"fcl_embed": true`). The fcl must then be an
    absolute path to a local, self-contained file (e.g. fhicl-dump output):
    a per-study fcl a worker cannot find on its FHICL_FILE_PATH. Without
    the key the base is #included as always."""
    flag = config.get('fcl_embed', False)
    if not isinstance(flag, bool):
        raise ValueError(f"fcl_embed must be true or false, got {flag!r}")
    if not flag:
        return False
    fcl = config.get('fcl', '')
    if not (isinstance(fcl, str) and os.path.isabs(fcl) and os.path.isfile(fcl)):
        raise ValueError(
            f"fcl_embed needs fcl to be an absolute path to an existing local "
            f"file, got {fcl!r}")
    return True


def fcl_template_kwargs(config):
    """Extra write_fcl_template arguments for an entry: embed_base only when
    the entry asks for it, so every other entry makes the same call as
    before fcl_embed existed."""
    return {'embed_base': True} if fcl_embed_requested(config) else {}


def write_fcl_template(base, overrides, pre_lines=(), post_lines=(),
                       embed_base=False):
    """Write template.fcl — the single writer for every jobdef stage.

    Layout (FHiCL last-wins, so position is semantics):
        #include base / COMMON_INCLUDE_KEY / pre_lines / overrides / post_lines

    overrides: dict of FCL overrides. The reserved COMMON_INCLUDE_KEY
    holds campaign defaults; its position is enforced here rather than
    left to dict order (what the plain '#include' key relies on), so
    every caller gets the same answer: a frozen entry pinning
    geom_run1_b_v06 keeps it even when the campaign default says v40.
    pre_lines: raw FCL lines the overrides may still beat (mixing pbeam
    include + per-mixer MaxEventsToSkip). post_lines: raw FCL lines that
    beat the overrides (resampler MaxEventsToSkip, computed from SAM).
    embed_base: write the base file's content in place of its #include
    (see fcl_embed_requested); the layout is otherwise the same.
    """
    def _includes(val):
        return val if isinstance(val, list) else [val]

    with open('template.fcl', 'w') as f:
        if embed_base:
            with open(base) as src:
                content = src.read()
            f.write(f'# ---- embedded from {base}\n{content}')
            if not content.endswith('\n'):
                f.write('\n')
            f.write(f'# ---- end of {base}\n')
        else:
            f.write(f'#include "{base}"\n')

        for inc in _includes(overrides.get(COMMON_INCLUDE_KEY, [])):
            f.write(f'#include "{inc}"\n')

        for line in pre_lines:
            f.write(line + '\n')

        for key, val in overrides.items():
            if key == COMMON_INCLUDE_KEY:
                continue
            if key == '#include':
                for inc in _includes(val):
                    f.write(f'#include "{inc}"\n')
            else:
                # json.dumps for correct FHiCL formatting: quoted strings,
                # bracketed lists, lowercase true/false.
                f.write(f'{key}: {json.dumps(val)}\n')

        for line in post_lines:
            f.write(line + '\n')

def write_direct_input_fcl(job_fcl, fname, format_input=False, filter_base=False):
    """Write the direct-input FCL for `fname` from a generic cnf's base FCL:
    base content + appended source.fileNames and per-output filename
    overrides (FHiCL last-definition-wins).

    Single home for the worker runtime (runmu2e.process_direct_input) and
    the fcldump debug view, which had silently drifted apart. The flags
    ARE that drift, now explicit:
    - format_input: resolve fname to a full xroot/file URL via the
      resolver (fcldump debug view); the worker writes the raw fname it
      fetched.
    - filter_base: strip base-FCL lines the overrides re-define, so the
      debug view shows no unresolved {desc} placeholders (cosmetic — the
      appended overrides win either way).
    Returns the written fcl filename."""
    n = Mu2eName.parse(Path(fname).name)
    if not n.is_file:
        raise ValueError(
            f"Invalid filename format: {fname}. "
            f"Expected tier.owner.desc.dsconf.sequencer.ext"
        )
    base_fcl = job_fcl._extract_fcl()
    outputs_map = job_fcl.job_outputs(0, override_desc=n.description,
                                      override_seq=n.sequencer)
    source_name = job_fcl._format_filename(fname) if format_input else fname
    if filter_base:
        override_keys = set(outputs_map.keys()) | {'source.fileNames'}
        base_fcl = '\n'.join(
            line for line in base_fcl.splitlines()
            if not any(line.lstrip().startswith(k) for k in override_keys)
        )

    fcl = f"{Path(fname).stem}.fcl"
    with open(fcl, 'w') as f:
        f.write(base_fcl)
        f.write("\n# Direct-input overrides:\n")
        f.write(f'source.fileNames: ["{source_name}"]\n')
        for key, filename in outputs_map.items():
            f.write(f'{key}: "{filename}"\n')

    print(f"Wrote {fcl}")
    print(f"\n--- {fcl} content ---")
    with open(fcl) as f:
        print(f.read())
    return fcl


def resolve_entry_index(entry, job_index):
    """Map a global job index to the entry's cnf-local index.

    `local = job_index + firstjob`, so a windowed entry runs cnf indices
    [firstjob, firstjob+njobs). Window semantics (statistics expansion,
    seed safety): see utils/jobdesc.py. A generic entry (no njobs)
    occupies no index space.

    Returns (entry, local_job_index), or (None, None) if job_index is
    beyond the entry's njobs."""
    njobs = njobs_of(entry)
    if njobs is None or job_index >= njobs:
        return None, None
    return entry, job_index + firstjob_of(entry)


def push_output(output_specs, output_file="output.txt", simjob_setup=None):
    """Push output files via pushOutput.

    output_specs: list of (location, filename, parents) tuples — parents
    is the per-file third column ('parents_list.txt' or 'none').
    simjob_setup: path to a SimJob setup script for the art environment.
    Returns the exit code from pushOutput.
    """
    output_lines = []
    for spec in output_specs:
        location, pattern, parents = spec
        matching_files = glob.glob(pattern) if '*' in pattern else [pattern]
        for filename in matching_files:
            if Path(filename).exists():
                output_lines.append(f"{location} {filename} {parents}")
            else:
                print(f"Warning: File not found: {filename}")
    
    if not output_lines:
        print(f"Warning: No files to push for {output_file}")
        return 0
    
    Path(output_file).write_text("\n".join(output_lines) + "\n")
    print(f"Pushing {len(output_lines)} file(s) via {output_file}")
    push_cmd = f"pushOutput {output_file}"
    if simjob_setup:
        push_cmd = f"source {simjob_setup} && {push_cmd}"
    # run() returns 0 or raises CalledProcessError — no nonzero returns
    return run(push_cmd, shell=True)


#!/usr/bin/env python3
import argparse
import fnmatch
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional

# Allow running this file directly: make package root importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.job_common import Mu2eName, log_storage_location
from utils.jobdesc import OUTSTAGE_LOCATION, dir_inloc_path, is_dir_inloc
from utils.file_resolver import STAGE_LOCAL_EXEMPT
from utils.jobfcl import Mu2eJobFCL
from utils.jobquery import Mu2eJobPars
from utils.prod_utils import (
    run,
    fail,
    _fetch_file_local,
    resolve_entry_index,
    write_fcl,
    write_direct_input_fcl,
    push_output,
)
from utils.check_inputs import _dcache_client
from utils.samweb_wrapper import (FileNotFound, get_metadata, list_files,
                                  locate_file_strict, locate_files_strict)


# ============================================================
# Runner implementation: jobdesc validation, per-mode prep
# (direct-input / normal), mu2e command build, data/log pushes.
# runmu2e is the only consumer. Template and g4bl runner modes
# were deleted with the POMS backend (tag pre-poms-removal).
# ============================================================

def _job_index_from_fname(fname):
    """Parse (job_index, sequencer) from a Mu2e fname's sequencer field.
    Returns (0, sequencer) for all-zero sequencers (parent-tarball convention).
    Raises ValueError on a fname that isn't a 6-field Mu2e file/tarball."""
    n = Mu2eName.parse(Path(fname).name)
    sequencer = n.sequencer
    if sequencer is None:
        raise ValueError(f"Invalid Mu2e fname: {fname}; no sequencer field")
    stripped = sequencer.lstrip('0')
    return (int(stripped) if stripped else 0), sequencer

def _require_fields(entry, required_fields, mode_name):
    """Fail loudly (sys.exit 1) if any required field is missing from entry.
    Used by validate_jobdesc per-mode validation."""
    for field in required_fields:
        if field not in entry:
            fail(f"Error: {mode_name} requires '{field}' field")

def resolve_setup(jp_setup, code_root=None):
    """The absolute path of the script to source for this job.

    ABSOLUTE `jp_setup` is a /cvmfs Musing: returned unchanged, `code_root`
    ignored. RELATIVE means the cnf was built with `--code` and its Offline
    build ships as a separate tarball; join it onto `code_root`.

    Raises rather than falling back: silently sourcing a /cvmfs release
    for a code-mode job would run the WRONG Offline and report success.
    """
    if not jp_setup:
        raise ValueError(
            "cnf jobpars carries no 'setup' — the tarball is malformed")
    if os.path.isabs(jp_setup):
        return jp_setup
    if not code_root:
        raise ValueError(
            f"cnf setup {jp_setup!r} is relative, so this cnf was built "
            f"with --code and its Offline build travels as a separate "
            f"tarball, but no code root was given. On the grid that "
            f"means $INPUT_TAR_DIR_LOCAL is unset — was --tar_file_name "
            f"passed to jobsub_submit? Locally, pass --code to "
            f"bin/runlocal.")
    return os.path.join(code_root, jp_setup)

def _code_root_from(args):
    """Where an unpacked code tarball lives, for this caller.

    The grid worker learns it from $INPUT_TAR_DIR_LOCAL (set by jobsub
    when --tar_file_name was passed); the local runner passes --code-root
    on `args`. Checked in that order so a grid-like local run still wins.
    """
    return (getattr(args, 'code_root', None)
            or os.environ.get('INPUT_TAR_DIR_LOCAL'))

def _extract_simjob_setup(tarball, jp=None, code_root=None):
    """Read the setup-script path from a cnf.*.tar's jobpars.json (via
    Mu2eJobPars — pass a pre-built instance to avoid re-parsing the
    tarball), resolve it through `resolve_setup`. Failures propagate: the
    traceback (TarError/OSError from the tarball read, ValueError from
    resolve_setup) already names the tarball.
    """
    jp = jp if jp is not None else Mu2eJobPars(tarball)
    setup = resolve_setup(jp.setup(), code_root=code_root)
    print(f"Job setup script: {setup}")
    return setup

def replace_file_extensions(input_str, first_field, last_field):
    """Replace the tier and extension fields of a Mu2e dot-name."""
    return str(Mu2eName.parse(input_str).as_tier(first_field).with_extension(last_field))

def validate_jobdesc(jobdesc):
    """Validate the job description and pick the dispatch mode.

    Returns 'g4bl', 'direct_input' or False (normal mode); exits via
    fail() on invalid input.
    """
    if not jobdesc:
        fail("Error: No job description found in ops")

    # firstjob (cnf-index window) only makes sense with a fixed njobs —
    # otherwise it's silently ignored and the entry re-runs cnf indices
    # [0, N), duplicating physics.
    if 'firstjob' in jobdesc and 'njobs' not in jobdesc:
        fail("Error: jobdesc has 'firstjob' but no 'njobs' — "
             "index windows require a fixed job count")

    # g4bl mode: runner marker from the entry. No inloc (no inputs at
    # all), no fcl — the tarball is self-describing (spec 2026-08-31).
    if jobdesc.get('runner') == 'g4bl':
        _require_fields(jobdesc, ['tarball', 'outputs', 'njobs'],
                        'g4bl mode')
        return 'g4bl'

    # Direct-input mode: tarball present, no njobs.
    if 'tarball' in jobdesc and 'njobs' not in jobdesc:
        _require_fields(jobdesc, ['tarball', 'inloc', 'outputs'],
                        'Direct-input mode')
        return 'direct_input'

    if 'njobs' not in jobdesc:
        fail("Error: Normal mode requires 'njobs' in the jobdesc")
    _require_fields(jobdesc, ['tarball', 'inloc', 'outputs'],
                    'Normal mode')
    return False

def process_direct_input(jobdesc, fname, args):
    """Process a job in direct-input mode.

    fname is an actual art file (e.g. assigned by Data Dispatcher); output
    filenames are derived from its desc and sequencer fields. Returns
    (fcl, simjob_setup, fname, outputs).
    """

    jobdesc_entry = jobdesc
    tarball = jobdesc_entry['tarball']

    fname_base = Path(fname).name
    try:
        n = Mu2eName.parse(fname_base)
    except ValueError as exc:
        fail(f"Error: Invalid filename format: {fname_base}: {exc}")
    if not n.is_file:
        fail(f"Error: Invalid filename format: {fname_base}. "
             f"Expected tier.owner.desc.dsconf.sequencer.ext")
    print(f"Direct-input mode: fname={fname}, desc={n.description}, seq={n.sequencer}")

    _fetch_file_local(tarball)
    job_fcl = Mu2eJobFCL(tarball)
    fcl = write_direct_input_fcl(job_fcl, fname)

    # setup() lives on Mu2eJobBase, so job_fcl serves here too — avoids a
    # second gunzip+parse of jobpars.json.
    simjob_setup = _extract_simjob_setup(tarball, jp=job_fcl,
                                         code_root=_code_root_from(args))

    outputs = jobdesc_entry['outputs']
    return fcl, simjob_setup, fname, outputs

def proto_for_inloc(inloc):
    """'file' only for dir: paths a worker can POSIX-read. A dir: under
    /pnfs is dCache, never mounted on a worker, so it streams via xrootd
    like any other dCache location (file_resolver renders the xroot URL
    for dir:+root)."""
    if is_dir_inloc(inloc) and not dir_inloc_path(inloc).startswith('/pnfs/'):
        return 'file'
    return 'root'

def _stage_inputs_locally(all_files, tarball, job_index_num):
    """Copy every input into ./indir and return an FCL that reads from
    there. One batch SAM locate (a mixing job has ~90 inputs); a file
    with no usable location is an error, not a retry."""
    fcl = write_fcl(tarball, f"dir:{os.getcwd()}/indir", 'file', job_index_num)
    print("Starting to copy input files locally")
    located = locate_files_strict(all_files)
    for file in all_files:
        locations = located.get(file)
        if not locations or 'location_type' not in locations[0]:
            raise RuntimeError(f"Could not detect location for file: {file}")
        file_inloc = locations[0]['location_type']
        print(f"Detected location of {file}: {file_inloc}")
        print(f"Copying {file} from {file_inloc}")
        _fetch_file_local(file, src_location=file_inloc)
    run(f"mkdir indir; mv *.art indir/", shell=True)
    return fcl


def process_jobdef(jobdesc, fname, args):
    """Process a job in normal mode.

    fname is the index filename; args needs `copy_input` (overridden by
    the resolved entry's 'copy_input' key when present). Returns
    (fcl, simjob_setup, infiles, outputs).
    """

    try:
        job_index, _ = _job_index_from_fname(fname)
    except ValueError as e:
        fail(f"Error: Invalid Mu2e fname: {fname}: {e}")

    # Global job index -> entry's cnf-local index
    jobdesc_entry, job_index_num = resolve_entry_index(jobdesc, job_index)

    if jobdesc_entry is None:
        fail(f"Error: Job index {job_index} out of range. "
             f"Total jobs available: {jobdesc.get('njobs', 0)}")

    print(f"Global job index: {job_index}, "
          f"Local job index within definition: {job_index_num}")

    inloc = jobdesc_entry['inloc']
    tarball = jobdesc_entry['tarball']

    _fetch_file_local(tarball)

    # tbs.chunk_mode = {source, lines, local_filename}: materialize this
    # job's slice of the cvmfs source into local_filename before mu2e
    # runs. Every job's FCL references local_filename (via fcl_overrides
    # at jobdef-creation time), so mu2e reads whatever's written there.
    jp = Mu2eJobPars(tarball)
    chunk_mode = jp.json_data.get('tbs', {}).get('chunk_mode')
    if chunk_mode:
        src = chunk_mode['source']
        lines_per_chunk = int(chunk_mode['lines'])
        local_name = chunk_mode['local_filename']
        start = job_index_num * lines_per_chunk + 1
        end = start + lines_per_chunk - 1
        print(f"chunk_mode: extracting lines {start}-{end} of {src} -> {local_name}")
        # Quote paths from jobpars — cvmfs today, but future configs might
        # contain whitespace or shell metacharacters.
        sed_range = f"{start},{end}p"
        cmd = f"sed -n {shlex.quote(sed_range)} {shlex.quote(src)} > {shlex.quote(local_name)}"
        run(cmd, shell=True)

    inputs = jp.job_inputs(job_index_num)
    all_files = []
    for file_list in inputs.values():
        all_files.extend(file_list)
    infiles = " ".join(all_files)

    # copy_input: entry's key wins when present (per-entry opt-in, e.g.
    # fat-runtime-tail descs where a mid-job xroot drop wastes the most
    # CPU), else the CLI --copy-input flag. Streaming is the default —
    # the POMS launch template never passed --copy-input.
    copy_input = jobdesc_entry.get('copy_input', bool(args.copy_input))
    if not isinstance(copy_input, bool):
        fail(f"Error: copy_input must be true or false, got {copy_input!r}")

    # Stash files are on CVMFS and resilient files use xrootd — no local copy needed
    if copy_input and infiles.strip() and inloc not in STAGE_LOCAL_EXEMPT:
        print(f"Copying input files locally from {inloc}: {infiles}")
        fcl = _stage_inputs_locally(all_files, tarball, job_index_num)
        print(f"FCL: {fcl}")
    else:
        proto = proto_for_inloc(inloc)
        print(f"Using streaming inputs from {inloc} (protocol: {proto})")
        fcl = write_fcl(tarball, inloc, proto, job_index_num)
        print(f"FCL: {fcl}")

    simjob_setup = _extract_simjob_setup(tarball, jp=jp,
                                         code_root=_code_root_from(args))

    outputs = jobdesc_entry['outputs']
    return fcl, simjob_setup, infiles, outputs, inloc

def build_mu2e_cmd(fcl, simjob_setup, args):
    """Build the `subprocess.run(..., shell=False)`-ready arg list for
    running mu2e against an FCL.

    The inner bash script joins setup-source and mu2e with `&&` so mu2e
    is skipped if the source fails; shell=False here just closes the
    quoting hazard around the `fcl` / `simjob_setup` paths.
    """
    inner = f"source {simjob_setup} && mu2e -c {fcl}"
    if args.nevts > 0:
        inner += f" -n {int(args.nevts)}"
    if args.mu2e_options.strip():
        inner += f" {args.mu2e_options.strip()}"
    return ['bash', '-c', inner]

def _outstage_dir():
    """`$MU2EGRID_WFOUTSTAGE/$CLUSTER/$PROCESS` — the mu2egrid outstage
    layout `mu2eClusterCheckAndMove` already knows how to walk.

    jobsub_argv exports MU2EGRID_WFOUTSTAGE on every submission with
    `--need-storage-modify`, so the worker token covers this write.
    Missing means the caller isn't a real worker; raise rather than
    default, or the output lands where nobody looks.
    """
    base = os.environ.get('MU2EGRID_WFOUTSTAGE')
    if not base:
        raise RuntimeError(
            "MU2EGRID_WFOUTSTAGE is not set — outstage outputs have "
            "nowhere to go. It is exported by the submission argv; a "
            "job seeing it unset was not launched by prodtools.")
    cluster = os.environ.get('CLUSTER', '0')
    process = os.environ.get('PROCESS', '0')
    return f"{base}/{cluster}/{process}"


def _copy_to_outstage(filenames):
    """Copy files to the job's outstage directory. No SAM declare.

    Uses ifdh rather than `mdh copy-file`: mdh resolves a destination
    from a file's dataset name and location class — exactly the layout
    an outstage file is opting out of. ifdh takes a literal destination
    directory instead.
    """
    if not filenames:
        return 0
    dest = _outstage_dir()
    print(f"Copying {len(filenames)} file(s) to outstage: {dest}")
    rc = run(f"ifdh mkdir_p {dest}", shell=True, retries=3, retry_delay=60)
    if rc:
        return rc
    return run(f"ifdh cp -D {' '.join(filenames)} {dest}",
               shell=True, retries=3, retry_delay=60)


def _restarted_submit_time():
    """When this job was submitted (unix seconds) if HTCondor has started it
    before, else None.

    NumJobStarts in the job ad is 0 on the first start; jobsub's own
    wrapper reads it the same way to name the logs of later ones. A new
    submission of the same index is a new job: it starts at 0 and runs. An
    ad that does not answer counts as a first start.
    """
    try:
        ad = Path(os.environ['_CONDOR_JOB_AD']).read_text(errors='replace')
        values = {k: int(re.search(rf'^{k} = (\d+)$', ad, re.M).group(1))
                  for k in ('NumJobStarts', 'QDate')}
    except (KeyError, OSError, AttributeError):
        return None
    return values['QDate'] if values['NumJobStarts'] else None


def _manifest_files(log_text):
    """{name: (size, sha256)} of the outputs an `_emit_manifest` block
    lists (size None when its `ls` part does not name the file), or None
    when the log has no manifest or fails its selfcheck (cut short or
    altered). {} is a failed job's log: it names no outputs."""
    body, mark, check = log_text.rpartition(b"# mu2egrid manifest selfcheck: ")
    if not mark or check.split()[:1] != [
            hashlib.sha256(body).hexdigest().encode()]:
        return None
    manifest = body.decode(errors='replace').rpartition(
        "# mu2egrid manifest\n")[2]
    listing, _, sums = manifest.partition("# algorithm: sha256sum\n")
    sizes = {}
    for line in listing.splitlines():
        fields = line.split()       # '#' then the `ls -al` columns
        if len(fields) == 10 and fields[5].isdigit():
            sizes[fields[9]] = int(fields[5])
    return {name: (sizes.get(name), sha256)
            for sha256, name in (line.split() for line in sums.splitlines())}


def _sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _finished_earlier(outputs, log_file):
    """True when an earlier start of this same job already saved every
    output to outstage, so running again could only fail.

    HTCondor starts a job again when the schedd never hears how it ended:
    a worker that loses its connection cannot deliver "exit 0". The second
    start then simulates everything and dies on `ifdh cp`, which refuses
    to replace a file ("File exists"), so a good job is recorded as exit 1
    (2026-12-22: 143 jobs on jobsub01 and jobsub04).

    The proof is the first start's own log, copied last: its manifest must
    pass the selfcheck, name a file for each output, and every named file
    must be at the destination with the size and sha256 the manifest gives
    (each is read back; that costs a copy, on a restart only). Anything
    less, or any ifdh trouble, means False: run the job as before. Only
    outstage is checked; its directory belongs to this one job.
    """
    if not outputs or any(o['location'] != OUTSTAGE_LOCATION
                          for o in outputs):
        return False

    def ifdh(*args):
        return subprocess.run(['ifdh', *args], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=1800)

    dest = _outstage_dir()
    try:
        listing = ifdh('ll', dest)
        if listing.returncode:
            return False            # the usual case: nothing there yet
        there = {}
        for line in listing.stdout.splitlines():
            fields = line.split()
            if len(fields) == 9 and fields[4].isdigit():
                there[fields[8]] = int(fields[4])
        if log_file not in there:
            return False
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            def fetch(name):
                local = os.path.join(tmp, name)
                return (None if ifdh('cp', f"{dest}/{name}", local).returncode
                        else local)

            earlier = fetch(log_file)
            saved = _manifest_files(Path(earlier).read_bytes()) if earlier else None
            complete = bool(saved) and all(
                size is not None and there.get(name) == size
                for name, (size, _) in saved.items())
            for name, (_, sha256) in (saved.items() if complete else ()):
                local = fetch(name)
                if not local or _sha256_of(local) != sha256:
                    print(f"[direct] {name} at {dest} cannot be read back or "
                          f"does not match its sha256")
                    complete = False
                    break
                os.unlink(local)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"[direct] could not check for an earlier start: {e}")
        return False
    if not complete:
        print(f"[direct] {dest} holds an incomplete earlier start; "
              f"running the job")
        return False
    if not all(fnmatch.filter(saved, o['dataset']) for o in outputs):
        return False
    print(f"[direct] an earlier start of this job already saved every "
          f"output to {dest}; nothing to run")
    return True


def _adler32(checksums):
    """The adler32 among SAM's "type:value" strings or dCache's
    {type, value} records, in one spelling; None when there is none."""
    for c in checksums or []:
        kind, value = (c.split(':', 1) if isinstance(c, str)
                       else (c['type'], c['value']))
        if kind.lower() == 'adler32':
            return value.lower().zfill(8)
    return None


def _declared_earlier(outputs, log_file, cnf, index, submitted):
    """_finished_earlier for declared outputs (tape, disk, scratch).

    pushOutput exits nonzero when it finds a file registered less than an
    hour ago, so a restarted job fails although its first start delivered
    everything (2026-12-24, 19 of 50 jobs of 31163056@jobsub04).

    pushOutput registers a file in SAM only after its copy matched the
    checksum, and pushes the log last. So the job is done when every file
    the cnf names for this index has a good SAM record made from this same
    cnf since the job was `submitted`, the stored file still has the
    recorded size and adler32, and a log of this index is registered.
    Anything else, or any query that fails, means False: run the job as
    before. An older file belongs to an earlier submission, which this one
    may be meant to replace.
    """
    if not outputs or any(o['location'] == OUTSTAGE_LOCATION
                          for o in outputs):
        return False
    try:
        names = [n for n in (Mu2eJobPars(cnf).job_outputs(index) or {}).values()
                 if n]
        where = {n: o['location'] for o in outputs
                 for n in fnmatch.filter(names, o['dataset'])}
        if not all(fnmatch.filter(where, o['dataset']) for o in outputs):
            return False
        client = None
        for name, location in where.items():
            try:
                record = get_metadata(name)
            except FileNotFound:
                return False        # the usual case: not made yet
            client = client or _dcache_client()
            stored = client.query_dcache(name, location)
            adler32 = _adler32(record.get('checksum'))
            problem = (
                "its SAM record is retired or not good"
                if record.get('retired_date')
                or record.get('content_status') != 'good' else
                "it is older than this submission"
                if datetime.fromisoformat(record['create_date']).timestamp()
                < submitted else
                f"it was not made from {cnf}"
                if cnf not in [p.get('file_name')
                               for p in record.get('parents') or []] else
                "its stored size or checksum differs from its SAM record"
                if adler32 is None
                or adler32 != _adler32(stored.get('checksums'))
                or stored.get('size') != record.get('file_size') else None)
            if problem:
                print(f"[direct] {name} is registered, but {problem}; "
                      f"running the job")
                return False
        stem = log_file[:-len('.log')]
        if not list_files(f"file_name like {stem}-%.log"):
            print(f"[direct] the outputs are registered but no log is; "
                  f"running the job")
            return False
    except Exception as e:  # noqa: BLE001 - any trouble: run the job
        print(f"[direct] could not check for an earlier start: "
              f"{type(e).__name__}: {e}")
        return False
    print(f"[direct] an earlier start of this job already registered every "
          f"output ({', '.join(where)}); nothing to run")
    return True


def push_data(outputs, infiles, simjob_setup=None, track_parents=True, cnf=""):
    """Declare/push data files using wildcard patterns from JSON outputs.

    Outputs are partitioned by location. Anything bound for `outstage`
    is copied to $MU2EGRID_WFOUTSTAGE and never reaches pushOutput,
    which has no copy-without-declare mode (`dosam = True` is
    unconditional at pushOutput.py:268).

    `track_parents=False` leaves the input files out of parents_list.txt,
    for jobs whose inputs aren't SAM-registered (e.g. cvmfs via
    `inloc: dir:<path>`) — printJson --parents exits 25 on non-SAM
    parents, cascading into KeyError('checksum') inside pushOutput
    otherwise.

    `cnf` is the SAM name of the job's cnf tarball, declared as a parent
    of every output alongside the inputs (wiki/pages/2026-09-11-cnf-tarball-declared-as-sam-parent.md): SAM lineage then
    says what CODE made a file, not only what data. It is always
    SAM-registered — json2jobdef --prod and the self-owned path push it
    before any job runs — so it is a parent even when the inputs are
    not. With neither inputs nor cnf the third column reads 'none' and
    no parents_list.txt is written.
    """

    parents = infiles.split() if (track_parents and infiles) else []
    if cnf:
        parents.append(cnf)
    parents_field = "parents_list.txt" if parents else "none"

    # A job's own inputs are never outputs: in direct-input mode the
    # fetched input art file sits in cwd, so a broad glob (e.g. '*.art')
    # would declare it — and pushOutput, finding the original already at
    # its dataset path, tries to DELETE production data as a stale orphan
    # (smoke cluster 29444911; only the token scope blocked it).
    # Whether anything is DECLARED comes from config, not glob results:
    # an entry with a declared output still writes parents_list.txt and
    # calls pushOutput even on an empty match. Only outstage-only skips both.
    declares = any(o['location'] != OUTSTAGE_LOCATION for o in outputs)

    parent_names = {Path(p).name for p in infiles.split()} if infiles else set()
    output_specs = []
    outstage_files = []
    for output in outputs:
        dataset_pattern = output['dataset']
        location = output['location']
        matching_files = [f for f in glob.glob(dataset_pattern)
                          if Path(f).name not in parent_names]
        print(f"Pattern '{dataset_pattern}' matched {len(matching_files)} files: {matching_files}")
        for filename in matching_files:
            if location == OUTSTAGE_LOCATION:
                outstage_files.append(filename)
            else:
                output_specs.append((location, filename, parents_field))

    # parents_list.txt only exists to give pushOutput the SAM parents for
    # a declare; an outstage-only job has no use for it.
    if parents and declares:
        Path("parents_list.txt").write_text("\n".join(parents) + "\n")

    rc = _copy_to_outstage(outstage_files)
    if declares:
        rc = push_output(output_specs, "output.txt",
                         simjob_setup=simjob_setup) or rc
    return rc

def _materialize_log(log_file):
    """Create the SAM-named log from the jobsub log, BEFORE the manifest.

    On a worker nothing writes `log.<owner>.<desc>.<dsconf>.<seq>.log`
    itself — every runner streams to stdout, which jobsub captures in
    `$JSB_TMP/JOBSUB_LOG_FILE`. Copying it here (rather than inside
    push_logs, after the manifest step had already found the file
    missing) matters for two reasons, not one: (1) `push_output` only
    lists files that already exist, so without this copy a pushOutput
    destination (disk/scratch/tape) has nothing to push at all; (2) it
    carries runmu2e's own content on the `outstage` path, which is
    copied verbatim by ifdh and never passes through pushOutput. It is
    NOT how the manifest reaches a SAM log — OfflineOps pushOutput's
    `writeLog` (Util/pushOutput.py:801) rewrites every pushOutput-bound
    `log`-tier file from this same `$JSB_TMP/JOBSUB_LOG_FILE` before
    declaring it, discarding whatever runmu2e wrote here; `_emit_manifest`
    reaches those logs by printing to stdout instead (see its docstring).
    The jobsub log is the superset, so it overwrites any partial file a
    runner may have written. Without JSB_TMP (local runs) an existing
    file is kept; a missing one is a warning, never invented.
    """
    jsb_tmp = os.getenv("JSB_TMP")
    if jsb_tmp:
        src = os.path.join(jsb_tmp, "JOBSUB_LOG_FILE")
        if os.path.isfile(src):
            print(f"Copying jobsub log from {src} to {log_file}")
            shutil.copy(src, log_file)
            return
        print(f"Warning: Jobsub log not found at {src}")
    if not Path(log_file).exists():
        print(f"Warning: {log_file} does not exist and no jobsub log to "
              f"copy — manifest and log push will be skipped")


def push_logs(log_file, simjob_setup=None, location="disk", track_parents=True, cnf=""):
    """Declare/push the SAM-named log file, already materialized in cwd
    by `_materialize_log`. For a pushOutput destination (disk/scratch/
    tape), OfflineOps `writeLog` rewrites the file again from
    `$JSB_TMP/JOBSUB_LOG_FILE` before declaring it — the manifest
    reaches those SAM logs because `_emit_manifest` also printed it to
    stdout, not because of anything written to this file.

    `location` is a pushOutput destination class — "disk" (default,
    persistent), "scratch" (for user runs lacking `storage.modify` on
    `/mu2e/persistent/.../log/<owner>/`), or "tape". "outstage" is not a
    pushOutput class: the log is copied to $MU2EGRID_WFOUTSTAGE and left
    undeclared, matching a job whose data went to outstage (a declared
    log would name undeclared parents) — log_storage_location() routes
    it here.

    `track_parents` and `cnf` are what push_data received; the list is
    wanted when either says there is a parent. parents_list.txt
    is named only when it is wanted AND on disk: pushOutput reports
    `ERROR - parents file ... not found` then exits 0, so a missing file
    makes the log push a SILENT no-op — and it is routinely absent (mu2e
    failed so push_data never ran; or track_parents=False for `dir:`
    inputs and g4bl, which have no SAM parents).
    """
    if not Path(log_file).exists():
        print(f"Warning: Log file {log_file} not found, skipping log push")
        return 0
    if location == OUTSTAGE_LOCATION:
        return _copy_to_outstage([log_file])
    parents = ("parents_list.txt"
               if (track_parents or cnf) and Path("parents_list.txt").is_file()
               else "none")
    return push_output([(location, log_file, parents)], "log_output.txt",
                       simjob_setup=simjob_setup)


# ============================================================
# Direct mode (jobsub_submit) — Phase 2 v1, and the only worker mode
#
# Detected by MU2EGRID_JOBDEF in the environment (set by the
# jobsub_submit argv); runmu2e refuses to run without it. The submitter
# ships the cnf tarball + an "ops JSON" via dropbox, both landing under
# $CONDOR_DIR_INPUT. Per-job index resolves via ops['jobs'][PROCESS].
# ============================================================


def _is_direct_mode():
    """Direct mode is signalled by env vars set by our jobsub_submit argv."""
    return 'MU2EGRID_JOBDEF' in os.environ


def _direct_input_dir():
    """jobsub_submit lands -f dropbox:// files under $CONDOR_DIR_INPUT.
    Fall back to cwd for local testing."""
    return os.environ.get('CONDOR_DIR_INPUT', '.')


def _load_direct_ops():
    """Load the ops JSON shipped via dropbox. Contains: jobs (PROCESS→index
    array), inspec (dataset → [protocol, location]), jobdesc (the
    submission-map entry, consumed via process_jobdef)."""
    ops_basename = os.environ['MU2EGRID_OPSJSON']
    ops_path = os.path.join(_direct_input_dir(), ops_basename)
    with open(ops_path) as f:
        return json.load(f)


def _resolve_direct_index(ops):
    """PROCESS → real job index via ops['jobs'][PROCESS] (replaces mu2ejobmap)."""
    process = int(os.environ.get('PROCESS', '0'))
    jobs = ops.get('jobs', [])
    if process < 0 or process >= len(jobs):
        raise RuntimeError(
            f"PROCESS={process} out of range for jobset of length {len(jobs)}"
        )
    return jobs[process]


def _synthesize_direct_fname(index):
    """Build a fake fname string that _job_index_from_fname() reverses to
    `index`. process_jobdef and friends only consume the parts[4] sequencer."""
    return f"x.x.x.x.{index:08d}.x"


def _emit_manifest(log_path, manifest_files):
    """Append the SHA256 manifest block to the log file, in a format
    `mu2eClusterCheckAndMove` can parse, AND print the identical block
    to stdout. Port of `addManifest` from
    mu2egrid::impl/mu2ejobsub.sh:44-56.

    The file append by itself never reaches a pushOutput-declared SAM
    log: OfflineOps pushOutput's `writeLog` (Util/pushOutput.py:801)
    rewrites every `log`-tier file it pushes from
    `$JSB_TMP/JOBSUB_LOG_FILE` plus a JOBSUB_ERR banner, discarding
    whatever this function wrote to the file on disk. On a worker,
    stdout IS `$JSB_TMP/JOBSUB_LOG_FILE`, so printing the block is what
    actually lands it in a disk/scratch/tape SAM log; the file append
    only serves the `outstage` destination, which ifdh copies verbatim
    and which pushOutput/writeLog never touches.

    Format (the parser is regex-strict):

        mu2egrid diskUse = <kbytes>
        #================================================================
        # mu2egrid manifest
        # <ls -al line, each prefixed with '# '>
        ...
        #----------------------------------------------------------------
        # algorithm: sha256sum
        <hex>  <file>
        ...
        # mu2egrid manifest selfcheck: <hex>  -

    The selfcheck reads the manifest from stdin (`sha256sum < log`), which
    is why the trailing `  -` is part of the contract.
    """
    log = Path(log_path)

    # Raw `du -ks` output (kbytes \t path) for byte-exact parity with the
    # bash addManifest reference; regex parsers match
    # `^mu2egrid diskUse = (\d+)` regardless of trailing content.
    du = subprocess.run(['du', '-ks'], capture_output=True, text=True, check=False)
    du_out = du.stdout.rstrip('\n') if du.stdout else '0'

    # C locale so ls's positional fields are stable
    ls = subprocess.run(['ls', '-al'], capture_output=True, text=True,
                        env={**os.environ, 'LC_ALL': 'C'}, check=False)

    lines = [f"mu2egrid diskUse = {du_out}\n",
             "#" + "=" * 64 + "\n",
             "# mu2egrid manifest\n"]
    for line in ls.stdout.splitlines():
        lines.append(f"# {line}\n")
    lines.append("#" + "-" * 64 + "\n")
    lines.append("# algorithm: sha256sum\n")
    for fname in manifest_files:
        if not Path(fname).exists():
            continue
        h = hashlib.sha256()
        with open(fname, 'rb') as g:
            for chunk in iter(lambda: g.read(1 << 20), b''):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {fname}\n")

    with log.open('a') as f:
        f.writelines(lines)

    # Selfcheck: sha256sum of everything written so far, in `sha256sum <
    # log` format ("  -" trailer, no filename).
    sc = hashlib.sha256()
    with log.open('rb') as g:
        for chunk in iter(lambda: g.read(1 << 20), b''):
            sc.update(chunk)
    selfcheck_line = f"# mu2egrid manifest selfcheck: {sc.hexdigest()}  -\n"
    with log.open('a') as f:
        f.write(selfcheck_line)
    lines.append(selfcheck_line)

    # Print the SAME block to stdout — see the docstring above for why
    # this, not the file write, is what a SAM log actually ends up with.
    print(''.join(lines), end='')
    sys.stdout.flush()


def _is_terminal_push_error(output):
    """True when pushOutput failed for a reason no retry can ever clear.

    Known case: the target already exists on tape from an earlier push
    that copied the file but never finished declaring it. pushOutput's
    `recover` path then tries to gfal-rm the orphan to rewrite it, and
    tape is write-once — the delete 403s every time, so retrying just
    re-runs mu2e for hours and dies at the same step.

    Deliberately narrow: a bare 403 is NOT enough — a 403 on the *write*
    means a missing storage.modify scope, a different diagnosis.
    Unknown/unavailable output stays retryable, since misclassifying a
    transient failure as terminal would strand recoverable work.
    """
    if not output:
        return False
    text = str(output)
    return 'rm failed' in text and ('HTTP 403' in text
                                    or 'Permission refused' in text)


def _push_with_retry(push_fn, *args, retries=3, base_delay=30, **kwargs):
    """Direct-mode wrapper for push_data / push_logs. Retries on
    CalledProcessError with exponential backoff, then raises so condor
    sees a job failure (CB2: don't silently leave files unregistered).

    Terminal failures (see _is_terminal_push_error) skip retries and
    raise on the first attempt — retrying only burns grid time and
    delays the human who has to intervene."""
    last_exc = None
    for attempt in range(retries + 1):
        try:
            push_fn(*args, **kwargs)
            return
        except subprocess.CalledProcessError as e:
            last_exc = e
            if _is_terminal_push_error(getattr(e, 'output', None)):
                print(f"[direct] {push_fn.__name__} failed for a "
                      f"NON-RETRYABLE reason (rc={e.returncode}): an "
                      f"undeclared file already occupies the tape path and "
                      f"cannot be removed. Not retrying — a human must "
                      f"clear the orphan.")
                raise
            if attempt == retries:
                break
            delay = base_delay * (2 ** attempt)
            print(f"[direct] {push_fn.__name__} attempt {attempt + 1}/{retries + 1} "
                  f"failed (rc={e.returncode}); retrying in {delay}s")
            time.sleep(delay)
    raise last_exc


def _push_all(data_push, log_push):
    """Run `data_push`, then `log_push` — and run `log_push` even when
    `data_push` raises: a data-push failure is precisely when the log is
    the only surviving evidence (retries that die on the same
    tape-orphan 403 left zero forensic trace once, because the log push
    never ran).

    Failure precedence: the data-push exception always wins (a log-push
    failure next to it is just a symptom); a log-push failure after a
    successful data push still fails the job (CB2 — never silently
    leave a file unregistered).
    """
    data_exc = None
    try:
        data_push()
    except subprocess.CalledProcessError as exc:
        data_exc = exc
        print(f"[direct] data push failed (rc={exc.returncode}) — pushing the "
              f"log before failing the job")

    try:
        log_push()
    except subprocess.CalledProcessError as exc:
        if data_exc is None:
            raise
        print(f"[direct] WARNING: log push also failed (rc={exc.returncode}); "
              f"re-raising the data-push failure")

    if data_exc is not None:
        raise data_exc


def _execute_mu2e(fcl, simjob_setup, args):
    """Execute step for the direct worker: build the mu2e command, run
    it, return True iff it failed. Callers push data only on success but
    always push logs (so failures stay debuggable) — that split, plus
    retry/manifest/log-location, stay caller-side by design."""
    cmd = build_mu2e_cmd(fcl, simjob_setup, args)
    print(f"[direct] Executing: {cmd}")
    print(f"[direct] Working dir: {os.getcwd()}, FCL exists: {os.path.exists(fcl)}")
    print("=== Starting Mu2e execution ===")
    try:
        run(cmd, shell=False)
        print("=== Mu2e execution completed successfully ===")
        return False
    except subprocess.CalledProcessError as e:
        print(f"=== Mu2e execution failed with exit code {e.returncode} ===")
        # Don't re-raise — callers still upload logs (and decide on outputs)
        return True


def _validate_outputs(files, simjob_setup):
    """Read every ROOT/art output back before anything is pushed; True
    iff a file is unreadable. The only gate that looks at the payload —
    exit code, manifest and CRC all certify the bytes as written, which
    is exactly what a worker whose storage layer scrambled a block hands
    us (see utils/validate_root_outputs.py). Runs under the job's own
    setup because the ops environment has no ROOT."""
    files = [f for f in files if f.endswith(('.art', '.root'))]
    if not files:
        return False
    script = Path(__file__).resolve().parent / 'validate_root_outputs.py'
    inner = (f"source {simjob_setup} && python3 {shlex.quote(str(script))} "
             + " ".join(shlex.quote(f) for f in files))
    print(f"[direct] read-back validation of {len(files)} output(s)")
    try:
        run(['bash', '-c', inner], shell=False)
        print("[direct] output validation: OK")
        return False
    except subprocess.CalledProcessError as e:
        print(f"=== output validation FAILED (rc={e.returncode}) — "
              f"outputs will not be pushed; the log will be ===")
        return True


def _validation_enabled(jobdesc, args):
    """Entry key `validate_outputs` wins over the CLI, like copy_input:
    the per-entry opt-out is for outputs a job legitimately writes that
    ROOT cannot read back as trees, not a global default."""
    enabled = jobdesc.get('validate_outputs',
                          not getattr(args, 'no_validate', False))
    if not isinstance(enabled, bool):
        fail(f"Error: validate_outputs must be true or false, got {enabled!r}")
    return enabled


def _g4bl_script(main_input, first_event, num_events, histo_path, params=None):
    """Bash for one g4bl process — the proven 401e3da recipe: native
    AL9 spack, selective env unset (muse setup ops leaves SPACK_ENV
    pointing at ops-019, where g4beamline does not exist), and CLI
    `key=value` overrides (g4bl 3.08b rejects `param k=v` on the
    command line; that form is input-file syntax only).

    `params` are the entry's `g4bl_params` (jobpars), appended after the
    worker's own overrides in sorted order — a stable command line, and
    the validator at enqueue guarantees no key collides with the
    worker's (json2jobdef.G4BL_WORKER_PARAMS)."""
    extra = "".join(f" {k}={shlex.quote(str(v))}"
                    for k, v in sorted((params or {}).items()))
    return (
        "unset SPACK_ENV PYTHONHOME PYTHONPATH PYTHONNOUSERSITE\n"
        "source /cvmfs/mu2e.opensciencegrid.org/setupmu2e-art.sh"
        " > /dev/null 2>&1\n"
        'eval "$(spack load --sh g4beamline)"\n'
        "cd work\n"
        f"g4bl {shlex.quote(main_input)} viewer=none "
        f"First_Event={first_event} Num_Events={num_events} "
        f"histoFile={shlex.quote(histo_path)}" + extra
    )


class JobRun(NamedTuple):
    """What a runner hands _finish_job: the facts the shared push tail
    needs, and nothing about how the job was produced.

    outputs        jobdesc['outputs']: [{'dataset': glob, 'location': ...}]
    log_file       SAM-named log in cwd; may not exist yet (the tail
                   materializes it from the jobsub log)
    job_failed     True iff the payload process failed
    owner          routes the log location and the dCache namespace —
                   parsed from the cnf/fcl name, never a literal 'mu2e'
    infiles        space-separated SAM parents; "" = none
    simjob_setup   Musing setup.sh to source for pushOutput; None = the
                   worker bootstrap's own OfflineOps (g4bl)
    track_parents  whether infiles are SAM-registered parents
    cnf            SAM name of the job's cnf tarball, declared as a parent
                   of every output and of the log (wiki decision
                   2026-09-11-cnf-tarball-declared-as-sam-parent); "" = none
    """
    outputs: list
    log_file: str
    job_failed: bool
    owner: str
    infiles: str = ""
    simjob_setup: Optional[str] = None
    track_parents: bool = False
    cnf: str = ""


def _finish_job(args, job):
    """Shared direct-mode tail for every runner: materialize the log,
    append the SHA256 manifest, push data (success only) then the log
    (always — including when the data push raises, see _push_all),
    honoring --dry-run. Returns job.job_failed."""
    # A failed materialize/manifest step (e.g. ENOSPC writing the log)
    # must never take the pushes down with it — _push_all is the last
    # chance to get SOMETHING registered in SAM for this job.
    try:
        _materialize_log(job.log_file)

        # Append the SHA256 manifest before pushing, and print the
        # identical block to stdout — on a worker stdout IS
        # $JSB_TMP/JOBSUB_LOG_FILE, which is what actually carries the
        # manifest into a pushOutput-declared SAM log (writeLog rewrites
        # the file copy away); the file append only serves `outstage`,
        # which pushOutput never touches. A failed job names no outputs
        # (nothing is pushed for it).
        manifest_files = []
        if not job.job_failed:
            for o in job.outputs:
                manifest_files.extend(
                    str(p) for p in sorted(Path('.').glob(o['dataset'])))
        if Path(job.log_file).exists():
            _emit_manifest(job.log_file, manifest_files)
    except OSError as e:
        print(f"[direct] WARNING: log materialize/manifest step failed "
              f"({e}); pushing anyway")

    # Logs share the first output's location so the worker token's
    # storage.modify scope covers both. Without this, a non-mu2epro
    # account whose data goes to `scratch` would still try to push the
    # log to `disk`, which `/mu2e/persistent/datasets/...` doesn't grant.
    log_location = log_storage_location(job.outputs, owner=job.owner)

    def data_push():
        if job.job_failed:
            return
        _push_with_retry(push_data, job.outputs, job.infiles,
                         simjob_setup=job.simjob_setup,
                         track_parents=job.track_parents, cnf=job.cnf)

    def log_push():
        _push_with_retry(push_logs, job.log_file,
                         simjob_setup=job.simjob_setup,
                         location=log_location,
                         track_parents=job.track_parents, cnf=job.cnf)

    if args.dry_run:
        datasets = ('none (job failed)' if job.job_failed
                    else ', '.join(o['dataset'] for o in job.outputs))
        print(f"[direct] DRY RUN — would push data: {datasets}; "
              f"would push log to '{log_location}'. Skipping pushes.")
        return job.job_failed

    if job.job_failed:
        print("[direct] job failed — skipping data push, still pushing log")
    _push_all(data_push, log_push)
    return job.job_failed


def _run_g4bl_job(jobdesc, index):
    """g4bl runner: extract the cnf (already fetched into cwd by
    _direct_main), run one g4bl process through prod_utils.run — its
    output reaches $JSB_TMP/JOBSUB_LOG_FILE via the worker's stdout like
    every other job — and return the JobRun for _finish_job.
    RuntimeError on prep failures: nothing ran, so there is no log to
    push and the recovery pass re-fires the index."""
    tarball = Path(jobdesc['tarball']).name
    if not Path(tarball).is_file():
        raise RuntimeError(f"g4bl cnf not found in cwd: {tarball}")
    with tarfile.open(tarball) as t:
        t.extractall('.')
    if not Path('work').is_dir():
        raise RuntimeError(f"tarball missing 'work/' subdir: {tarball}")
    if not Path('jobpars.json').is_file():
        raise RuntimeError(f"tarball missing jobpars.json: {tarball}")
    jp = json.loads(Path('jobpars.json').read_text())
    main_input = jp['main_input']
    events_per_job = int(jp['events_per_job'])
    if not (Path('work') / main_input).is_file():
        raise RuntimeError(f"main_input not found: work/{main_input}")

    # Owner comes from the cnf tarball name, never a literal 'mu2e' —
    # the owner field routes the dCache/pushOutput namespace (production
    # phy-nts/phy-etc vs. a user's own scope); a user bearer token
    # cannot write production paths (2026-09-01 live-smoke 403).
    owner = Mu2eName(jobdesc['tarball']).owner
    sequencer = f"{index:08d}"
    first_event = index * events_per_job + 1
    name_fields = dict(owner=owner, description=jp['desc'],
                       dsconf=jp['dsconf'], sequencer=sequencer)
    histo_file = str(Mu2eName.build(tier='nts', extension='root', **name_fields))
    log_file = str(Mu2eName.build(tier='log', extension='log', **name_fields))
    params = jp.get('g4bl_params') or {}
    script = _g4bl_script(main_input, first_event, events_per_job,
                          os.path.abspath(histo_file), params=params)
    print(f"[g4bl] events_per_job={events_per_job} "
          f"first_event={first_event} histo={histo_file}"
          + (f" params={params}" if params else ""))
    try:
        run(['bash', '-c', script], shell=False)
        job_failed = False
    except subprocess.CalledProcessError as e:
        print(f"[g4bl] g4bl failed with exit code {e.returncode}")
        job_failed = True
    return JobRun(outputs=jobdesc['outputs'], log_file=log_file,
                  job_failed=job_failed, owner=owner,
                  cnf=Path(jobdesc['tarball']).name)


def _run_mu2e_job(args, jobdesc, files, mode, index):
    """mu2e runner: the entry's prep — a draining batch (ops ships a
    `files` list) via process_direct_input, or normal index mode via
    process_jobdef — then `mu2e -c`, then the optional output read-back.
    Returns the JobRun for _finish_job, or None when an earlier start of
    the job already saved its outputs."""
    if files is not None:
        # Draining batch: PROCESS → position in the batch → input file.
        if mode != 'direct_input':
            print(f"ERROR: ops carries a files list but the jobdesc is "
                  f"'{mode or 'normal'}' mode — draining batches ship "
                  f"direct-input entries only.")
            sys.exit(1)
        if not 0 <= index < len(files):
            print(f"ERROR: job index {index} out of range for files "
                  f"list of length {len(files)}")
            sys.exit(1)
        fname = files[index]
        print(f"[direct] files[{index}] = {fname}")
        inloc = jobdesc.get('inloc')
        # direct-input FCL writes the bare local filename (no xroot
        # fallback), so every draining input must be fetched. Resolve the
        # REAL location via SAM rather than trusting _fetch_file_local's
        # 'disk' default — draining entries typically ship inloc='tape'.
        locations = locate_file_strict(fname)
        if not locations or 'location_type' not in locations[0]:
            raise RuntimeError(f"Could not detect location for file: {fname}")
        file_inloc = locations[0]['location_type']
        print(f"Detected location of {fname}: {file_inloc}")
        _fetch_file_local(fname, src_location=file_inloc)
        fcl, simjob_setup, infiles, outputs = process_direct_input(
            jobdesc, fname, args)
    else:
        if mode != False:  # noqa: E712 — validate_jobdesc returns False for normal
            print(f"ERROR: direct mode supports normal-mode jobdescs "
                  f"only, got '{mode}'. direct_input entries run as "
                  f"draining batches (submissions resubmit --files).")
            sys.exit(1)
        fname = _synthesize_direct_fname(index)
        fcl, simjob_setup, infiles, outputs, inloc = process_jobdef(
            jobdesc, fname, args)

    log_file = replace_file_extensions(fcl, "log", "log")
    submitted = None if args.dry_run else _restarted_submit_time()
    if submitted is not None:
        print("[direct] HTCondor has started this job before")
        if (_finished_earlier(outputs, log_file)
                or files is None and _declared_earlier(
                    outputs, log_file, Path(jobdesc['tarball']).name,
                    resolve_entry_index(jobdesc, index)[1], submitted)):
            return None

    job_failed = _execute_mu2e(fcl, simjob_setup, args)

    if not job_failed and _validation_enabled(jobdesc, args):
        produced = []
        for o in outputs:
            produced.extend(str(p) for p in sorted(Path('.').glob(o['dataset'])))
        job_failed = _validate_outputs(produced, simjob_setup)

    return JobRun(
        outputs=outputs,
        log_file=log_file,
        job_failed=job_failed,
        owner=Mu2eName(Path(fcl).name).owner,
        infiles=infiles,
        simjob_setup=simjob_setup,
        # `dir:<path>` inloc means inputs come from a locally-mounted FS
        # and have no SAM parents.
        track_parents=not is_dir_inloc(inloc),
        cnf=Path(jobdesc['tarball']).name)


def _direct_dispatch(args, ops, index):
    """Dispatch one direct-mode job: pick the runner for the jobdesc's
    mode (g4bl, or mu2e in its draining / normal shapes), run it, and
    hand its JobRun to the shared push tail."""
    jobdesc = ops['jobdesc']
    files = ops.get('files')

    mode = validate_jobdesc(jobdesc)
    if mode == 'g4bl':
        if files is not None:
            print("ERROR: ops carries a files list but the jobdesc is "
                  "g4bl mode — g4bl entries have no input files and "
                  "take no draining batches.")
            sys.exit(1)
        job = _run_g4bl_job(jobdesc, index)
    else:
        job = _run_mu2e_job(args, jobdesc, files, mode, index)
        if job is None:
            return False
    return _finish_job(args, job)


def _direct_main(args):
    """Entry for direct mode. Resolves index, dispatches via _direct_dispatch."""
    ops = _load_direct_ops()
    index = _resolve_direct_index(ops)

    print(f"[direct] PROCESS={os.environ.get('PROCESS', '0')} → job index {index}")
    print(f"[direct] jobdef={os.environ.get('MU2EGRID_JOBDEF')}")

    # -f dropbox:// drops the cnf tarball under $CONDOR_DIR_INPUT but
    # process_jobdef expects the basename in cwd (_fetch_file_local is a
    # no-op if already local).
    jobdef_basename = os.environ['MU2EGRID_JOBDEF']
    if not Path(jobdef_basename).is_file():
        src = Path(_direct_input_dir()) / jobdef_basename
        if src.is_file():
            os.symlink(src, jobdef_basename)
        # else: process_jobdef falls back to _fetch_file_local() from SAM.

    # Inputs stream via xroot by default (POMS-era worker never passed
    # --copy-input); a map entry opts in via "copy_input": true, read in
    # process_jobdef. Forcing args.copy_input=True here was reverted 2026-08-02.

    if _direct_dispatch(args, ops, index):
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Execute production jobs from job definitions.")
    parser.add_argument("--copy-input", action="store_true", help="Copy input files using mdh")
    parser.add_argument("--no-validate", action="store_true",
                        help="Skip the ROOT read-back of every .art/.root output "
                             "before the push (entry key validate_outputs wins)")
    parser.add_argument('--dry-run', action='store_true', help='Print commands without actually running pushOutput')
    parser.add_argument('--nevts', type=int, default=-1, help='Number of events to process (-1 for all events, default: -1)')
    parser.add_argument('--mu2e-options', type=str, default='', help='Extra options to pass to mu2e command (e.g., "--no-timing --debug")')

    args = parser.parse_args()

    if not _is_direct_mode():
        print("Error: MU2EGRID_JOBDEF is not set. runmu2e runs only as the "
              "direct-backend worker; the POMS --jobdesc mode was removed "
              "(recover it from the pre-poms-removal git tag).")
        sys.exit(1)
    _direct_main(args)


if __name__ == "__main__":
    main()

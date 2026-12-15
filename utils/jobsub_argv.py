#!/usr/bin/env python3
"""
Pure-Python builder for the jobsub_submit argv that drives our direct-mode
worker (utils/runmu2e.py via bin/runjob.sh). Replicates the submit-side
behavior of mu2egrid's mu2ejobsub but routes the worker to our Python
pipeline so per-job pushOutput happens. Phase 2 Step 2 of the plan in
wiki/pages/2026-04-30-phase2-direct-jobsub-implementation.md.

Pure functions only — no I/O, no subprocess. submit.py's direct backend
actually invokes jobsub_submit with the resulting argv.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.job_common import Mu2eName
from utils.jobdesc import SITES, tarball_of, inloc_of, site_of
from utils.file_resolver import default_protocol_for_inloc, storage_scope


# --- Mu2egrid-compatible defaults (mirrors mu2egrid::commonOptDefaultsJobsub) ---
DEFAULT_DISK = "30GB"
# Deliberately ABOVE mu2egrid's 2000MB: Mu2e primaries cluster just over
# that line (measured VmHWM 2266-2377 MB, base-10), so 2000MB OOM'd
# entries with no memory key. Naming a memory key forfeits the 4000MB
# recovery floor (submissions.RECOVERY_MEMORY / recovery_resource_kwargs
# apply only when the key is absent).
DEFAULT_MEMORY = "2500MB"
DEFAULT_LIFETIME = "24h"
DEFAULT_RESOURCE = "usage_model=OPPORTUNISTIC,DEDICATED"
DEFAULT_GROUP = "mu2e"
DEFAULT_SINGULARITY = "/cvmfs/singularity.opensciencegrid.org/fermilab/fnal-wn-el9:latest"
DEFAULT_MU2E_SETUP = "/cvmfs/mu2e.opensciencegrid.org/setupmu2e-art.sh"

# Added to the mu2e command line of every grid job. The Production configs
# turn on art's TimeTracker, which keeps a row per module per event in a
# temporary file on the worker's disk: 137 MB per 100k events of
# STM1809ToVD, so ~7 GB at 5M. Those jobs finished their physics in ~4 h and
# then sat ~10 h (up to 42 h) at shutdown, and the file does not fit NERSC's
# 10 GB scratch at all. The `TimeReport CPU/Real` line log_metrics reads does
# not come from TimeTracker and is still printed.
GRID_MU2E_OPTIONS = '--no-timing'


def role_for_user(user):
    """mu2epro implies Production role; everyone else inherits jobsub default."""
    return "Production" if user == "mu2epro" else None


def jobsub_token_file(user, uid, env=os.environ):
    """The bearer-token file jobsub_lite uses when `user` submits, or None
    when `user` submits with jobsub's default role. jobsub_lite's rule
    (cred_token.getToken): $TMPDIR (default /tmp)/bt_token_<group>_<role>_<uid>;
    the role is lower-case on disk (/tmp/bt_token_mu2e_production_44592)."""
    role = role_for_user(user)
    if role is None:
        return None
    return os.path.join(env.get('TMPDIR') or '/tmp',
                        f'bt_token_{DEFAULT_GROUP}_{role.lower()}_{uid}')


def default_wftop(role):
    """Outstage wftop default: persistent for Production, scratch otherwise.
    Mirrors the Perl `mu2ejobsub:294-298` logic."""
    if role == "Production":
        return "/pnfs/mu2e/persistent/users"
    return "/pnfs/mu2e/scratch/users"


def compute_outstage(*, wftop, submitter, wfproject):
    """`$wftop/$USER/workflow/$wfproject/outstage` — same shape as the Perl."""
    return f"{wftop}/{submitter}/workflow/{wfproject}/outstage"


def outstage_for(tarball_name, submitter, role=None, wftop=None,
                 wfproject=None):
    """The `$MU2EGRID_WFOUTSTAGE` build_jobsub_argv gives the jobs of this
    cnf, with the same defaulting. For a caller that has to SAY where the
    outputs will land (a `--once` receipt); pinned against the argv by
    TestOutstageForMatchesTheSubmitCommand."""
    if role is None:
        role = role_for_user(submitter)
    if wftop is None or wftop == "":
        wftop = default_wftop(role)
    if wfproject is None:
        wfproject = campaign_from_tarball(tarball_name)
    return compute_outstage(wftop=wftop, submitter=submitter,
                            wfproject=wfproject)


def storage_modify_dir(outstage):
    """Token request directory: `/pnfs/mu2e/...` → `/mu2e/...`. Per
    `mu2ejobsub:142-146`, dCache token paths drop the `/pnfs` prefix."""
    return re.sub(r"^/pnfs/mu2e", "/mu2e", outstage)


def storage_scope_for_file(filename, location):
    """Narrowest dCache scope that covers writes of `filename` to `location`.
    Delegates to file_resolver.storage_scope (the layout's single home)."""
    return storage_scope(filename, location)


def output_storage_dirs(output_filenames, outputs):
    """Derive `--need-storage-modify` scopes for direct-mode pushOutput.

    `output_filenames` are actual filenames the cnf will produce;
    `outputs` is the map-entry `outputs[]` list of `{dataset, location}`
    globs. Each filename is matched against those globs to find its
    location, then the narrowest scope is computed via
    `storage_scope_for_file`. Returns a sorted, deduped list.

    Direct mode runs `pushOutput` on the worker, which writes to
    `/pnfs/mu2e/<area>/datasets/<owner-class>-<tier>/<tier>/<owner>/...`
    — a path the WFOUTSTAGE-only token (all `mu2ejobsub.sh` needs) does
    NOT cover.

    EVERY matching spec contributes a scope, not just the first: the
    worker-side push (`runmu2e.push_data`) applies every matching
    pattern, so stopping at the first match here would request one
    location's scope while the worker pushes to several — the extra
    pushes then 403 hours in, after the CPU is spent. (All current
    entries carry a single outloc pattern, so this is a trap guard, not
    a behaviour change; an extra requested scope is harmless, a missing
    one kills the job.)
    """
    import fnmatch
    dirs = set()
    for fname in output_filenames or []:
        for spec in outputs or []:
            if not fnmatch.fnmatch(fname, spec.get("dataset") or "*"):
                continue
            scope = storage_scope_for_file(fname, spec.get("location"))
            if scope:
                dirs.add(scope)
    return sorted(dirs)


# --- Filename → metadata ---

def description_from_tarball(tarball_name):
    """`cnf.<owner>.<desc>.<dsconf>.<seq>.tar` → `<desc>`.

    Raises ValueError on an unparseable name (tarball_of already
    rejects those at the entry boundary).
    """
    return Mu2eName.parse(os.path.basename(tarball_name)).description


def campaign_from_tarball(tarball_name):
    """`cnf.<owner>.<desc>.<dsconf>.<seq>.tar` → MDC campaign token in `<dsconf>`,
    else the full `<dsconf>`. Raises ValueError on an unparseable name."""
    n = Mu2eName.parse(os.path.basename(tarball_name))
    m = re.match(r"(MDC\d{4})", n.dsconf)
    return m.group(1) if m else n.dsconf


# --- Inspec / ops JSON ---

# Protocol defaults live with the other location facts in
# utils/file_resolver.py (default_protocol_for_inloc, imported above).
# Note mu2ejobsub disables the `file` protocol on the worker; valid
# choices there are `ifdh` (stage-in) and `root` (xrootd stream).

def build_inspec(input_datasets, inloc):
    """`{dataset: [protocol, location]}` for every input dataset.

    Submission maps carry one `inloc` per entry, so all input datasets share the
    same protocol/location in v1. mu2ejobsub allows per-dataset overrides
    (`--protocol ds:proto`) which we can fold in later if a campaign needs them.
    """
    proto = default_protocol_for_inloc(inloc) or "ifdh"
    return {ds: [proto, inloc] for ds in input_datasets}


def build_ops_json(*, entry, jobset, input_datasets, files=None):
    """Worker-side ops JSON. Top-level keys:

    - `jobs`: PROCESS → real-job-index lookup table (replaces `mu2ejobmap`)
    - `inspec`: per-input-dataset (protocol, location)
    - `jobdesc`: the submission entry, consumed by
      `runmu2e._run_mu2e_job` via `process_jobdef`
    - `files` (draining batches only): job index → input art filename;
      the worker runs process_direct_input on files[index]
    """
    ops = {
        "jobs": list(jobset),
        "inspec": build_inspec(input_datasets, inloc_of(entry)),
        "jobdesc": dict(entry),
    }
    if files is not None:
        ops["files"] = list(files)
    return ops


# --- argv ---

def _env_args(env_dict):
    """Flatten {KEY: VAL} → ['-e', 'KEY=VAL', ...] in stable order, skipping
    empty values (jobsub_client rejects `-e KEY=`)."""
    out = []
    for k in sorted(env_dict):
        v = env_dict[k]
        if v == "" or v is None:
            continue
        out.extend(["-e", f"{k}={v}"])
    return out


def build_jobsub_argv(
    *,
    entry,
    jobset,
    jobdef_path,
    ops_json_path,
    prodtools_dir,
    submitter,
    prodtools_tar=None,
    extra_storage_modify=(),
    role=None,
    wftop=None,
    wfproject=None,
    cluster_name=None,
    disk=None,
    memory=None,
    expected_lifetime=None,
    priority=0,
    singularity_image=None,
    mu2e_setup=None,
    extra_jobsub_args=None,
    code_tarball=None,
):
    """Build the full `jobsub_submit` argv (without the `jobsub_submit`
    command itself) for direct-mode submission.

    All path arguments are absolute paths on the submitter's filesystem;
    `-f dropbox://<path>` ships them to the worker under `$CONDOR_DIR_INPUT`.

    `prodtools_dir` is the cvmfs release the worker runs: its
    `bin/runjob.sh` is the job executable and `MU2EGRID_PRODTOOLS_DIR`
    tells that script where the rest of the release is (jobsub copies the
    executable into the sandbox, so `$0` cannot find it). For a release
    entry nothing of prodtools is shipped per job.

    `prodtools_tar`, when set, is the dev-checkout opt-in
    (jobdesc.prodtools_tar_of): the checkout's `prodtools/{bin,utils}`
    tarball rides `-f dropbox://` beside the cnf and
    `MU2EGRID_PRODTOOLS_TAR` names it INSTEAD of `MU2EGRID_PRODTOOLS_DIR`;
    runjob.sh extracts it under $_CONDOR_SCRATCH_DIR and runs from there.
    The executable is still `<prodtools_dir>/bin/runjob.sh` — the
    checkout's own copy.

    `code_tarball`, when set, is an absolute path to a `muse tarball`
    Code.tar.bz2. It rides `--tar_file_name dropbox://`, NOT `-f
    dropbox://`: jobsub publishes it to RCDS/cvmfs once, deduplicated by
    content, at $INPUT_TAR_DIR_LOCAL — `-f` transfers per job, which a
    ~1 GB build tree can't afford (mu2eprodsys:474 uses the same split).

    The entry's `site` key (jobdesc.site_of) names a grid site other than
    FermiGrid. Its recipe in jobdesc.SITES then replaces the usage model,
    adds `--site` and `--OS` and drops `--singularity-image` (unless the
    recipe `keeps_container`, as `osg` does), and supplies the disk and
    lifetime an entry does not name. Read from the ENTRY, so every slice
    and every recovery of a campaign goes where its snapshot says.

    GRID_MU2E_OPTIONS goes to the worker on every site, as an argument of
    the executable.
    """
    site = site_of(entry)
    site_cfg = SITES[site] if site else {}
    if site and code_tarball:
        raise ValueError(
            f"site {site!r} cannot run a code tarball entry: the tarball "
            f"is published through RCDS, which that site does not serve")
    if role is None:
        role = role_for_user(submitter)
    if site and site_cfg.get('role') and role != site_cfg['role']:
        raise ValueError(
            f"site {site!r} runs {site_cfg['role']}-role jobs only; this "
            f"submission is by {submitter!r} with role {role!r} and would "
            f"sit idle in the queue")
    if wftop is None or wftop == "":
        wftop = default_wftop(role)
    tarball_name = tarball_of(entry)
    if wfproject is None:
        wfproject = campaign_from_tarball(tarball_name)
    if cluster_name is None:
        cluster_name = description_from_tarball(tarball_name)
    if singularity_image is None:
        singularity_image = DEFAULT_SINGULARITY
    if mu2e_setup is None:
        mu2e_setup = DEFAULT_MU2E_SETUP

    outstage = compute_outstage(wftop=wftop, submitter=submitter, wfproject=wfproject)

    env = {
        "EXPERIMENT": "mu2e",
        "MU2EGRID_OPSJSON": os.path.basename(ops_json_path),
        "MU2EGRID_JOBDEF": os.path.basename(jobdef_path),
        "MU2EGRID_CLUSTERNAME": cluster_name,
        "MU2EGRID_WFOUTSTAGE": outstage,
        "MU2EGRID_MU2ESETUP": mu2e_setup,
    }
    # Exactly one of the two: runjob.sh refuses both and neither.
    if prodtools_tar:
        env["MU2EGRID_PRODTOOLS_TAR"] = os.path.basename(prodtools_tar)
    else:
        env["MU2EGRID_PRODTOOLS_DIR"] = prodtools_dir

    if site:
        resource = f"usage_model={site_cfg['usage_model']}"
    else:
        resource = DEFAULT_RESOURCE
    argv = [
        "--resource-provides", resource,
        "--disk", disk or site_cfg.get('disk') or DEFAULT_DISK,
        "--expected-lifetime", (expected_lifetime
                                or site_cfg.get('expected_lifetime')
                                or DEFAULT_LIFETIME),
        "--memory", memory or DEFAULT_MEMORY,
        "--group", DEFAULT_GROUP,
    ]
    if role:
        argv.extend(["--role", role])
    argv.extend(["-l", f"priority={priority}"])
    if site and not site_cfg.get('keeps_container'):
        # The site's own recipe names the OS and no container image.
        argv.extend(["--site", site, "--OS", site_cfg['os']])
    else:
        # FermiGrid, or a recipe that only widens the usage model (osg):
        # the same container, and no --site pin.
        argv.extend(["--singularity-image", singularity_image])
    argv.extend(_env_args(env))
    # `--need-storage-modify` accumulates: WFOUTSTAGE plus whatever the
    # caller computed from cnf outputs (CB1). htvault rejects the broad
    # `/mu2e/<area>/datasets` scope, so callers derive narrow
    # `.../<owner-class>-<tier>/<tier>/<owner>` paths via storage_scope_for_file.
    scopes = [storage_modify_dir(outstage), *extra_storage_modify]
    for d in dict.fromkeys(scopes):  # dedupe, preserve order
        argv.extend(["--need-storage-modify", d])
    argv.extend(["-N", str(len(jobset))])
    argv.extend(["-f", f"dropbox://{ops_json_path}"])
    argv.extend(["-f", f"dropbox://{jobdef_path}"])
    if prodtools_tar:
        argv.extend(["-f", f"dropbox://{prodtools_tar}"])
    if code_tarball:
        argv.extend(["--tar_file_name", f"dropbox://{code_tarball}"])
    if extra_jobsub_args:
        argv.extend(extra_jobsub_args)
    argv.append(f"file://{os.path.join(prodtools_dir, 'bin', 'runjob.sh')}")
    # Everything after the executable is its own argument list: runjob.sh
    # execs runmu2e.py "$@". One `--opt=value` token, because the value
    # itself starts with `--`.
    argv.append(f"--mu2e-options={GRID_MU2E_OPTIONS}")
    return argv

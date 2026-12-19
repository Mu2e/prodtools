#!/usr/bin/env python3
"""Block until a submitted cluster finishes; record how each job ended.

The grid twin of runlocal: `submit` starts a cluster and returns; this
waits for it to leave the queue, collects each job's exit code from
condor history, and writes the same style of `--json` summary runlocal
writes. Spec: docs/superpowers/specs/2026-08-16-jobwait-design.md.

Exit codes are the complete success record in direct mode: runjob.sh ->
runmu2e runs the output copy INSIDE the job, so a job can only exit 0
after its copies landed. No filesystem is consulted, deliberately:
pre-drain file checks race condor's evict-and-rerun, and post-drain
counting is guessing (empty history reports `unknown`, never inferred
complete).

Also deliberately absent: any timeout (patience is the caller's policy
— `timeout 24h jobwait ...`) and any acceptance threshold (exit 0 means
ALL jobs ok; a caller happy with 95% reads `ok`/`failed` from the JSON).

Condor history is a fading record — jobs from ~2 weeks back are already
gone — so the JSON written here at drain time is the durable per-job
outcome record, not a cache of one.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

# Allow running this file directly: make package root importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.job_common import OUTPUT_TIERS, Mu2eName
from utils.jobquery import Mu2eJobPars
from utils.queue_state import (cluster_queue_state, confirmed_queue_state,
                               live_clusters, schedd_of)

# One jobsub_q snapshot per this many seconds while the cluster runs.
# 300 s against 30-120 min stages notices completion "immediately" on
# that scale without drumming on the schedd.
DEFAULT_POLL_S = 300


def split_jobid(jobid):
    """`'12345678@jobsub01.fnal.gov'` -> `('12345678', full id)`.

    The bare numeric cluster is what `live_clusters` keys on; the schedd
    is what `collect_exit_codes` passes to condor_history via `-name` —
    without it the query only reaches the node's default SCHEDD_HOST,
    returning nothing (or a colliding cluster id) for any other schedd.
    A bare id is still accepted so a caller that lost the schedd isn't
    stuck, but its history is trustworthy only on the default schedd.
    """
    cluster = jobid.split('@', 1)[0].split('.', 1)[0]
    if not cluster.isdigit():
        raise ValueError(f"bad --cluster {jobid!r} (want NNNN or NNNN@schedd)")
    return cluster, jobid


def wait_for_drain(cluster, jobid, poll_s, runner=subprocess.run,
                   sleeper=time.sleep, log=print):
    """Return when the cluster has left the queue. Fail-closed.

    `error` (jobsub_q failed or unparseable) is waited out exactly like
    `running`: a failed query is never evidence the jobs are done. `held`
    is also waited out, visibly — the operator resolves holds, not this
    tool.

    A cluster absent from the snapshot is confirmed with its own schedd
    (schedd_cluster_state): the jobsub_q table silently drops a schedd
    that did not answer, so absence alone is not proof. A mistyped
    cluster id on a real schedd confirms `drained` and falls through to
    history, which yields all-`unknown` and a nonzero exit — visibly
    wrong, never a hang. A bare id names no schedd to ask; it keeps the
    unconfirmed reading and says so.
    """
    schedd = schedd_of(jobid)
    if not schedd:
        log(f"[jobwait] cluster {jobid}: no schedd to confirm with, so "
            f"absence from jobsub_q --user is read as drained, unconfirmed")
    while True:
        clusters = live_clusters(runner=runner)
        state = (confirmed_queue_state(cluster, clusters, schedd,
                                       runner=runner) if schedd
                 else cluster_queue_state(cluster, clusters))
        log(f"[jobwait] cluster {jobid}: {state}")
        if state == 'drained':
            return
        sleeper(poll_s)


HISTORY_ATTRS = ('ProcId', 'ExitCode', 'JobStatus', 'ExitBySignal',
                 'ExitSignal')

# The rc of a job that left the queue by removal (condor_rm, jobsub_rm,
# or a periodic_remove policy). Such a record has no ExitCode and never
# will; it is a failure, not an unknown (Mu2e/prodtools#93).
REMOVED = 'removed'


def _job_outcome(exit_code, job_status, by_signal, exit_signal):
    """How one history record says its job ended: the exit code, minus
    the signal number for a job killed by a signal (the subprocess
    convention runlocal's rc follows), REMOVED, or None when the record
    does not say.

    Removal is checked first. A removed job also carries the SIGTERM
    the removal sent (ExitBySignal true, ExitSignal 15), and an
    ExitCode on it would be from an attempt condor requeued: a removed
    job never completed.
    """
    if job_status == '3':
        return REMOVED
    if by_signal == 'true' and exit_signal.isdigit():
        return -int(exit_signal)
    if exit_code.lstrip('-').isdigit():
        return int(exit_code)
    return None


def collect_exit_codes(jobid, njobs, runner=subprocess.run, log=print):
    """{proc: rc} from one condor_history call. Missing procs -> absent.

    condor_history is called DIRECTLY, `-name <schedd>` from the jobid,
    NOT jobsub_history: the deployed jobsub_lite (1.13) wrapper parses
    `@schedd` out of `-J` and builds a `-name schedd`, then drops it on
    the floor, so every query silently hits the default SCHEDD_HOST — a
    cluster on any other schedd comes back as zero rows, or worse, a
    colliding id on the default schedd returns some OTHER cluster's exit
    codes (seen 2026-08-20, cluster 29868598@jobsub05; upstream master
    has since rewritten the wrapper).

    `-limit njobs` stops condor_history's newest-first scan early
    (8.4s vs 51s unlimited, measured on a 999-job cluster) since a
    just-drained cluster sits at the head of the history file; fewer
    records than njobs just completes the scan.

    A proc can appear more than once (condor re-ran it); records come
    newest-first, so the FIRST occurrence wins. Each record's rc is read
    by _job_outcome: an exit code, minus the signal, or REMOVED. A
    record that says none of these stays out of the map — unknown, not
    zero.
    """
    cluster, _, schedd = jobid.partition('@')
    cluster = cluster.split('.', 1)[0]
    where = schedd or 'the default schedd'
    cmd = (['condor_history'] + (['-name', schedd] if schedd else [])
           + [cluster, '-limit', str(njobs), '-af', *HISTORY_ATTRS])
    res = runner(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        # One call, no retries (spec): the caller reports unknowns.
        log(f"[jobwait] condor_history rc={res.returncode}; "
            f"stderr:\n{res.stderr}")
        return {}
    codes, seen = {}, set()
    for line in (res.stdout or '').splitlines():
        fields = line.split()
        # Real rows hold one value per HISTORY_ATTRS entry, ProcId
        # first. Anything else is not data.
        if len(fields) != len(HISTORY_ATTRS) or not fields[0].isdigit():
            continue
        proc = int(fields[0])
        if proc in seen:
            continue
        seen.add(proc)
        rc = _job_outcome(*fields[1:])
        if rc is not None:
            codes[proc] = rc
    if not codes:
        # Name the condition: "history unavailable on <schedd>" reads
        # very differently from an unknown list that looks like failed
        # jobs.
        log(f"[jobwait] history on {where} returned no usable records "
            f"for cluster {cluster} — outcomes unknown, not failed")
    return codes


def job_output_names(job_pars, index):
    """This index's output filenames, from the cnf. Non-Mu2e-named
    streams (a /dev/null sink) are dropped, mirroring runlocal's
    output_globs."""
    out = job_pars.job_outputs(index) or {}
    return sorted(v for v in out.values() if v and v.startswith(OUTPUT_TIERS))


def summary(args, codes, job_pars):
    """The run's facts as plain data — runlocal's summary contract.

    Same core shape (`jobs` with per-index `rc`/`outputs`, `ok`,
    `failed`) so a caller reads one schema whether the stage ran locally
    or on the grid. Grid-only additions: `proc` (condor proc id; `index`
    is `--first` + proc, the cnf index), `cluster`, and `unknown` — the
    indices condor history had no usable record for. Unknown is NEVER
    folded into ok: an unverifiable job is not a successful one. A
    job's `rc` is an int (negative: killed by that signal) or REMOVED;
    both non-zero kinds count as failed.

    Output paths are `<outstage>/<cluster>/<proc>/<name>` when
    `--outstage` names the root (exit 0 is the receipt they exist), tape
    paths when `args.to_tape` is set (a `--once --to-tape` run declares
    every output on tape), bare cnf filenames otherwise.
    """
    from utils.file_resolver import file_path_at
    cluster_num, _ = split_jobid(args.cluster)
    to_tape = getattr(args, 'to_tape', False)
    jobs = []
    for proc in range(args.njobs):
        index = args.first + proc
        names = job_output_names(job_pars, index)
        if to_tape:
            names = [file_path_at(n, 'tape') for n in names]
        elif args.outstage:
            names = [f"{args.outstage.rstrip('/')}/{cluster_num}/{proc}/{n}"
                     for n in names]
        jobs.append({'index': index,
                     'proc': proc,
                     'rc': codes.get(proc),
                     'outputs': names})
    return {
        'jobdef': str(args.jobdef),
        'cluster': args.cluster,
        'jobs': jobs,
        'ok': sum(1 for j in jobs if j['rc'] == 0),
        'failed': [j['index'] for j in jobs
                   if j['rc'] is not None and j['rc'] != 0],
        'unknown': [j['index'] for j in jobs if j['rc'] is None],
    }


def log_dataset(cnf):
    """The log dataset a cnf's jobs declare their logs in:
    cnf.<owner>.<desc>.<dsconf>.<N>.tar -> log.<owner>.<desc>.<dsconf>.log."""
    n = Mu2eName.parse(os.path.basename(str(cnf)))
    return f"log.{n.owner}.{n.description}.{n.dsconf}.log"


def log_paths(log_names, cnf, indices):
    """{index: scratch path} of each index's newest log among
    `log_names` (the log dataset's file names). The worker names a log
    after its fcl, log.<owner>.<desc>.<dsconf>.<index>.log, and pushOutput
    appends "-<unix run time>" to the sequencer, so the name is found, not
    computed; a rerun's later run time wins. Indices with no log (a job
    whose push failed declares none) are absent."""
    from utils.file_resolver import file_path_at
    prefix = log_dataset(cnf)[:-len('log')]
    wanted = set(indices)
    best = {}
    for name in log_names:
        if not (name.startswith(prefix) and name.endswith('.log')):
            continue
        index, _, run_time = name[len(prefix):-len('.log')].partition('-')
        if not index.isdigit() or (run_time and not run_time.isdigit()):
            continue
        index, run_time = int(index), int(run_time or -1)
        if index in wanted and (index not in best or run_time > best[index][0]):
            best[index] = (run_time, name)
    return {i: file_path_at(name, 'scratch')
            for i, (_, name) in sorted(best.items())}


def write_summary(path, data, log=print):
    """Atomic temp-then-rename, same contract as runlocal's: a polling
    caller never reads a half-written file, and a MISSING file means the
    driver died before reporting — not that zero jobs ran."""
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, indent=1) + '\n')
    tmp.replace(path)
    log(f"[jobwait] summary: {path}")


def drive(args, runner=subprocess.run, sleeper=time.sleep, log=print):
    """Wait, collect, report. Returns the process exit code:
    0 iff every job exited 0 — a convenience summary only; the JSON is
    written regardless, and the partial run is exactly when a caller
    needs it (runlocal's rule)."""
    cluster, jobid = split_jobid(args.cluster)
    wait_for_drain(cluster, jobid, args.poll_s,
                   runner=runner, sleeper=sleeper, log=log)
    codes = collect_exit_codes(jobid, args.njobs, runner=runner, log=log)
    data = summary(args, codes, Mu2eJobPars(args.jobdef))
    log(f"[jobwait] {data['ok']}/{args.njobs} ok, "
        f"failed: {data['failed'] or '-'}, "
        f"unknown: {data['unknown'] or '-'}")
    if args.json:
        write_summary(args.json, data, log=log)
    return 0 if data['ok'] == args.njobs else 1


def build_parser():
    parser = argparse.ArgumentParser(
        description="Block until a submitted cluster finishes, then record "
                    "each job's exit code (the complete success record in "
                    "direct mode: the output copy runs inside the job). "
                    "No timeout of its own — wrap in `timeout` if you "
                    "want one.")
    parser.add_argument('--jobdef', required=True,
                        help='cnf tarball the cluster was submitted from')
    parser.add_argument('--cluster', required=True,
                        help='cluster id, ideally with schedd: '
                             'NNNN@jobsub0X.fnal.gov (submit prints it)')
    parser.add_argument('--njobs', type=int, default=None,
                        help='jobs in the cluster (default: the cnf\'s '
                             'njobs; required for an open-ended cnf)')
    parser.add_argument('--first', type=int, default=0,
                        help='cnf index of proc 0 (default 0), for windows '
                             'submitted with a firstjob offset')
    parser.add_argument('--poll-s', type=float, default=DEFAULT_POLL_S,
                        help=f'seconds between jobsub_q snapshots '
                             f'(default {DEFAULT_POLL_S})')
    parser.add_argument('--outstage', default=None,
                        help='outstage root the submission used '
                             '($MU2EGRID_WFOUTSTAGE); with it, summary '
                             'output paths are absolute')
    parser.add_argument('--json', default=None, metavar='PATH',
                        help='write the machine-readable summary to PATH '
                             '(atomic; written on failure too)')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        split_jobid(args.cluster)
    except ValueError as exc:
        sys.exit(f"jobwait: {exc}")
    if args.poll_s <= 0:
        sys.exit("jobwait: --poll-s must be positive")
    if args.json:
        # Checked before hours of waiting — same reason as runlocal: a
        # directory typo must not lose the summary at the one moment it
        # can't be recomputed.
        args.json = str(Path(args.json).resolve())
        parent = Path(args.json).parent
        if not parent.is_dir():
            sys.exit(f"jobwait: --json directory does not exist: {parent}")
    if not Path(args.jobdef).is_file():
        sys.exit(f"jobwait: no such jobdef: {args.jobdef}")
    if args.njobs is None:
        args.njobs = Mu2eJobPars(args.jobdef).njobs()
    if args.njobs < 1:
        sys.exit("jobwait: cnf is open-ended (njobs 0) — pass --njobs")
    return drive(args)


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Explicit input names under a `dir:` inloc, and `fcl_embed`.

- A `dir:` inloc input may be an absolute path (under the dir: path) or a
  URL instead of a basename: an explicit file list that spans a dataset's
  hashed subdirectories, with no SAM query or definition.
- `"fcl_embed": true` embeds a local, absolute `fcl` in the job instead of
  #including it from the worker's FHICL_FILE_PATH.

The existing shapes (basenames under dir:, /pnfs dirs streamed via xrootd,
the plain #include) are pinned here too, next to the new ones.

Standalone style (see test_runmu2e_dir_pnfs.py): stub the Mu2e-only
modules before any utils import.

Run with:  cd test && python3 -m unittest test_explicit_inputs
"""

import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

for _mod in ('samweb_client', 'ifdh'):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

from utils.check_inputs import check_dir                       # noqa: E402
from utils.file_resolver import (FileResolver, dir_input_path,  # noqa: E402
                                 is_explicit_input, pnfs_path_of_url,
                                 xroot_read_url)
from utils.prod_utils import (fcl_embed_requested,              # noqa: E402
                              fcl_template_kwargs, write_fcl_template)
from utils.runmu2e import proto_for_inloc                       # noqa: E402

NAME = "dig.mu2e.CeMLeadingLogMix1BB.MDC2025be_best_v2_0.001430_00000012.art"
PNFS = f"/pnfs/mu2e/tape/phy-sim/dig/mu2e/CeMLeadingLogMix1BB/MDC2025be_best_v2_0/art/3f/a1/{NAME}"
XROOT = xroot_read_url(PNFS)


class TestExistingDirInlocUnchanged(unittest.TestCase):
    """Basenames under dir: behave exactly as before."""

    def test_basename_file_proto(self):
        r = FileResolver(inloc='dir:/cvmfs/mu2e/DataFiles/PBI/', proto='file')
        self.assertEqual(r.url('PBI_Normal.txt'), '/cvmfs/mu2e/DataFiles/PBI/PBI_Normal.txt')

    def test_basename_pnfs_dir_root_proto(self):
        r = FileResolver(inloc='dir:/pnfs/mu2e/scratch/users/u/out', proto='root')
        self.assertEqual(r.url(NAME),
                         xroot_read_url(f'/pnfs/mu2e/scratch/users/u/out/{NAME}'))

    def test_basename_other_proto_is_bare(self):
        r = FileResolver(inloc='dir:/pnfs/mu2e/scratch/x', proto='ifdh')
        self.assertEqual(r.url(NAME), NAME)

    def test_basename_locate(self):
        r = FileResolver(inloc='dir:/pnfs/mu2e/scratch/x/', proto='root')
        self.assertEqual(r.locate(NAME), f'/pnfs/mu2e/scratch/x/{NAME}')

    def test_worker_proto_choice(self):
        self.assertEqual(proto_for_inloc('dir:/pnfs/'), 'root')
        self.assertEqual(proto_for_inloc('dir:/pnfs/mu2e/scratch/x'), 'root')
        self.assertEqual(proto_for_inloc('dir:/cvmfs/x'), 'file')


class TestAbsolutePathInputs(unittest.TestCase):

    def test_pnfs_path_streams_as_xroot(self):
        # what the worker does for dir:/pnfs/ (proto root)
        r = FileResolver(inloc='dir:/pnfs/', proto='root')
        self.assertEqual(r.url(PNFS), XROOT)
        self.assertTrue(XROOT.startswith('xroot://'))
        self.assertIn('//pnfs/fnal.gov/usr/mu2e/tape/', XROOT)

    def test_pnfs_path_file_proto_is_path(self):
        r = FileResolver(inloc='dir:/pnfs/', proto='file')
        self.assertEqual(r.url(PNFS), PNFS)

    def test_locate_is_the_path(self):
        self.assertEqual(FileResolver(inloc='dir:/pnfs/mu2e', proto='root').locate(PNFS), PNFS)
        self.assertEqual(FileResolver(inloc='dir:/', proto='file').locate(PNFS), PNFS)

    def test_path_outside_dir_refused(self):
        r = FileResolver(inloc='dir:/pnfs/mu2e/scratch', proto='root')
        with self.assertRaises(ValueError):
            r.locate(PNFS)
        with self.assertRaises(ValueError):
            FileResolver(inloc='dir:/pnfs/mu2e/tape-other', proto='root').locate(PNFS)

    def test_non_pnfs_path_root_proto_still_refused(self):
        r = FileResolver(inloc='dir:/exp', proto='root')
        with self.assertRaises(ValueError):
            r.url('/exp/mu2e/data/x/' + NAME)


class TestUrlInputs(unittest.TestCase):

    def test_url_is_verbatim_for_any_proto(self):
        for proto in ('root', 'file', 'ifdh'):
            for url in (XROOT, 'root://fndcadoor.fnal.gov:1094/mu2e/tape/x/' + NAME):
                r = FileResolver(inloc='dir:/pnfs/', proto=proto)
                self.assertEqual(r.url(url), url)
                self.assertEqual(r.locate(url), url)

    def test_pnfs_path_of_url(self):
        self.assertEqual(pnfs_path_of_url(XROOT), PNFS)
        self.assertEqual(pnfs_path_of_url(XROOT.replace('xroot://', 'root://')), PNFS)
        self.assertEqual(pnfs_path_of_url('root://host:1094//pnfs/mu2e/tape/a/' + NAME),
                         '/pnfs/mu2e/tape/a/' + NAME)
        self.assertIsNone(pnfs_path_of_url('https://example.org/' + NAME))

    def test_is_explicit_input(self):
        self.assertTrue(is_explicit_input(PNFS))
        self.assertTrue(is_explicit_input(XROOT))
        self.assertFalse(is_explicit_input(NAME))

    def test_dir_input_path(self):
        self.assertEqual(dir_input_path('/a/b/', NAME), f'/a/b/{NAME}')
        self.assertEqual(dir_input_path('/a/b', PNFS), PNFS)
        self.assertEqual(dir_input_path('/a/b', XROOT), PNFS)
        self.assertIsNone(dir_input_path('/a/b', 'https://example.org/x'))


class TestCheckDir(unittest.TestCase):

    def test_mixed_names(self):
        seen = []

        def size(path):
            seen.append(path)
            return {f'/d/{NAME}': 10, PNFS: 20}.get(path)

        problems = check_dir([NAME, PNFS, XROOT, 'missing.art'], '/d', size)
        self.assertIn(f'/d/{NAME}', seen)
        self.assertIn(PNFS, seen)           # path and URL both stat the /pnfs path
        self.assertEqual([(p.filename, p.kind) for p in problems], [('missing.art', 'missing')])

    def test_unknown_url_fails_closed(self):
        problems = check_dir(['https://example.org/' + NAME], '/d', lambda p: 1)
        self.assertEqual(len(problems), 1)
        self.assertIn('query_error', repr(problems[0]))


def _tarball(jobpars, fcl="#include \"base.fcl\"\n"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w') as tar:
        for name, data in (('jobpars.json', json.dumps(jobpars).encode()), ('mu2e.fcl', fcl.encode())):
            ti = tarfile.TarInfo(name=name)
            ti.size = len(data)
            tar.addfile(ti, io.BytesIO(data))
    fd, path = tempfile.mkstemp(suffix='.tar')
    with os.fdopen(fd, 'wb') as f:
        f.write(buf.getvalue())
    return path


class TestSequencerFromExplicitNames(unittest.TestCase):

    def _jobpars(self, files):
        return {"code": "", "setup": "/cvmfs/x/setup.sh",
                "tbs": {"seed": "services.SeedService.baseSeed", "subrunkey": "",
                        "outfiles": {"outputs.out.fileName": "nts.u.TctTest.c1.sequencer.root"},
                        "inputs": {"source.fileNames": [1, files]}},
                "jobname": "cnf.u.TctTest.c1.0.tar", "owner": "u", "dsconf": "c1"}

    def test_sequencer_from_basename(self):
        from utils.jobfcl import Mu2eJobFCL
        for name in (PNFS, XROOT, NAME):
            tar = _tarball(self._jobpars([name]), "source: { module_type: RootInput }\n")
            try:
                job = Mu2eJobFCL(tar, inloc='dir:/pnfs/', proto='root')
                self.assertEqual(job.sequencer(0), '001430_00000012')
            finally:
                os.unlink(tar)

    def test_worker_fcl_streams_explicit_inputs(self):
        # the fcl the worker writes (runmu2e.write_fcl -> generate_fcl) for
        # dir:/pnfs/ under its proto: absolute /pnfs paths become xroot URLs,
        # a URL input is kept, and the outputs keep the basename's sequencer
        from utils.jobfcl import Mu2eJobFCL
        other = PNFS.replace('3f/a1', '0c/77').replace('00000012', '00000013')
        tar = _tarball(self._jobpars([PNFS, other]), "source: { module_type: RootInput }\n")
        try:
            job = Mu2eJobFCL(tar, inloc='dir:/pnfs/', proto=proto_for_inloc('dir:/pnfs/'))
            fcl = job.generate_fcl(0)
        finally:
            os.unlink(tar)
        self.assertIn(f'"{XROOT}"', fcl)
        self.assertNotIn(f'"{PNFS}"', fcl)
        self.assertIn('nts.u.TctTest.c1.001430_00000012.root', fcl)


class TestFclEmbed(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.fcl = os.path.join(self.tmp.name, 'grid.fcl')
        with open(self.fcl, 'w') as f:
            f.write('process_name: TctGrid\nphysics: {}\n')

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def test_default_is_include_and_same_call(self):
        cfg = {'fcl': 'Production/JobConfig/x.fcl'}
        self.assertFalse(fcl_embed_requested(cfg))
        self.assertEqual(fcl_template_kwargs(cfg), {})
        write_fcl_template(cfg['fcl'], {'a.b': 1})
        with open('template.fcl') as f:
            self.assertEqual(f.read(), '#include "Production/JobConfig/x.fcl"\na.b: 1\n')
        self.assertFalse(fcl_embed_requested({'fcl': self.fcl, 'fcl_embed': False}))

    def test_embed_writes_content_then_overrides(self):
        cfg = {'fcl': self.fcl, 'fcl_embed': True}
        self.assertEqual(fcl_template_kwargs(cfg), {'embed_base': True})
        write_fcl_template(cfg['fcl'], {'a.b': 1}, **fcl_template_kwargs(cfg))
        with open('template.fcl') as f:
            text = f.read()
        self.assertNotIn('#include', text)
        self.assertIn('process_name: TctGrid\nphysics: {}\n', text)
        self.assertTrue(text.rstrip().endswith('a.b: 1'))

    def test_embed_needs_absolute_existing_file(self):
        for bad in ({'fcl': 'grid.fcl', 'fcl_embed': True},
                    {'fcl': self.fcl + '.missing', 'fcl_embed': True},
                    {'fcl': self.fcl, 'fcl_embed': 'yes'}):
            with self.assertRaises(ValueError):
                fcl_embed_requested(bad)


class TestRootInputEventCap(unittest.TestCase):
    """RootInput jobs accept --events-per-job: it caps source.maxEvents per job."""

    def test_events_per_job_allowed_for_rootinput(self):
        from utils import jobdef
        jobdef._validate_options_for_source_type(
            'RootInput', {'inputs_list': ['a.art'], 'merge_factor': 1, 'events_per_job': 2000,
                          'run_number': None})

    def test_run_number_still_refused_for_rootinput(self):
        from utils import jobdef
        with self.assertRaises(ValueError):
            jobdef._validate_options_for_source_type(
                'RootInput', {'inputs_list': ['a.art'], 'merge_factor': 1, 'run_number': 5})


if __name__ == '__main__':
    unittest.main()

"""Regression tests for the macOS link and prelink runner. No network or firmware."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import enuma_macos as build
import enuma_macos_deps as deps

HEADER = 'Undefined symbols for architecture arm64e:\n'
FOOTER = 'ld: symbol(s) not found for architecture arm64e\n'
ENTRY = '  "_example", referenced from:\n      _caller in archive.a(caller.o)\n'


class MacOSRunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / 'logs/kernel.log'
        self.log.parent.mkdir()

    def test_deduplicate_full_ld_block(self):
        self.log.write_text(HEADER + ENTRY * 2 + ENTRY.replace('_example', '_other') + FOOTER)
        self.assertEqual(build.link_result(self.log, False), ('undefined-symbols', ['_example', '_other']))

    def test_ld_new_format(self):
        self.log.write_text('ld: Undefined symbols:\n' + ENTRY + 'clang: error: linker command failed with exit code 1\n')
        self.assertEqual(build.link_result(self.log, False), ('undefined-symbols', ['_example']))
        self.log.write_text('ld: Undefined symbols:\n' + ENTRY + '  _bare, referenced from:\n'
                            '      _caller in caller.o\nclang++: error: linker command failed with exit code 1\n')
        self.assertEqual(build.link_result(self.log, False), ('undefined-symbols', ['_bare', '_example']))

    def test_incomplete_or_truncated(self):
        self.log.write_text(HEADER + ENTRY)
        self.assertEqual(build.link_result(self.log, False), ('incomplete-diagnostics', None))
        self.log.write_text('== compiler/linker errors ==\n' + HEADER + ENTRY + FOOTER)
        self.assertEqual(build.link_result(self.log, False), ('truncated-console', None))

    def test_no_final_link(self):
        self.log.with_name('kernel-bootstrap.log').write_text(HEADER + ENTRY + FOOTER)
        dest = self.root / 'collected'
        self.assertEqual(build.collect(self.root, dest, 0, False), 'no-final-log')
        self.assertIsNone(json.loads((dest / 'link.json').read_text())['undefined_count'])
        self.assertFalse((dest / 'undefined.txt').exists())

    def test_chained_imports_are_separate_from_undefined_symbols(self):
        image = self.root / 'native.macho'
        prefix = (0xfeedfacf, 0x100000c, 2, 2)
        image.write_bytes(struct.pack('<8I', *prefix, 0, 0, 0, 0))
        self.assertIsNone(build.chained_imports(image))
        header = struct.pack('<8I', *prefix, 1, 16, 0, 0)
        command = struct.pack('<4I', 0x80000034, 16, 48, 40)
        for count in (0, 2):
            image.write_bytes(header + command + struct.pack('<7I', 0, 28, 32, 40, count, 1, 0) + bytes(12))
            self.assertEqual(build.chained_imports(image), count)
        image.write_bytes(header + command)
        with self.assertRaises(ValueError):
            build.chained_imports(image)

    def test_native_audit_does_not_report_status_of_later_prelink(self):
        dest = self.log.parent
        with patch.object(build, 'chained_imports', return_value=0), patch.object(build.subprocess, 'run') as nm:
            nm.return_value.stdout = nm.return_value.stderr = ''
            self.assertEqual(build.inspect_native(self.root, dest), [])
        self.assertEqual(json.loads((dest / 'chained-imports.json').read_text()),
                         dict(stage='native', has_chained_fixups=True, imports_count=0))

    def test_fileset_rejects_missing_or_corrupt_members(self):
        path = self.root / 'collection'
        ident = b'com.apple.kernel\0'
        header = struct.pack('<8I', 0xfeedfacf, 0x100000c, 2, 12, 1, 56, 0, 0)
        member = struct.pack('<8I', 0xfeedfacf, 0x100000c, 2, 2, 0, 0, 0, 0)
        def collection(name=ident, offset=88, data=member):
            command = struct.pack('<IIQQII', 0x80000035, 56, 0, offset, 32, 0)
            path.write_bytes(header + command + name.ljust(24, b'\0') + data)
        collection()
        self.assertEqual(build.fileset_entries(path), {'com.apple.kernel'})
        for change in [dict(name=b'wrong'), dict(name=b'X' * 24), dict(offset=0),
                       dict(offset=89), dict(data=bytes(32)), dict(data=b'')]:
            collection(**change)
            with self.assertRaises(ValueError):
                build.fileset_entries(path)

    def test_prelink_requires_verified_output_closure_and_fresh_input(self):
        dest = self.log.parent
        image = self.root / 'kernel/kernel.macho'
        image.parent.mkdir()
        image.write_bytes(b'fileset')
        record = dest / 'prelink.json'
        (dest / 'kernel.json').write_text(json.dumps(dict(native_sha256='native')))
        proof = dict(format='MH_FILESET', page_size=4096, mapping_complete=True, candidate_written=True,
                     allow_missing=False, missing={}, stubbed={}, candidate_bytes=7,
                     candidate_sha256=hashlib.sha256(b'fileset').hexdigest(),
                     inputs=dict(native_sha256='native', kernelcache_sha256=build.KERNELCACHE_SHA256),
                     closure=['driver', 'kpi'], runtime_qualified=False, loadable=False)
        def check(**changes):
            record.write_text(json.dumps({**proof, **changes}))
            build.verify_prelink(self.root, dest, self.root / 'donor', ['driver', '!other'], 0)
        entries = {'com.apple.kernel', 'driver'}
        with (patch.object(build, 'fileset_entries', return_value=entries) as members,
              patch.object(build, 'chained_imports', return_value=0) as imports):
            for change in [dict(allow_missing=True), dict(missing={'driver': 1}), dict(stubbed={'driver': 1}),
                           dict(candidate_sha256='old'), dict(candidate_written=False), dict(page_size=16384),
                           dict(inputs={}), dict(closure=['other']), dict(closure=['driver', 'other'])]:
                with self.assertRaises(SystemExit):
                    check(**change)
            imports.return_value = 60
            with self.assertRaises(SystemExit):
                check()
            imports.return_value = 0
            members.side_effect = [entries, {'com.apple.kernel'}]
            with self.assertRaises(SystemExit):
                check()
            members.side_effect = None
            with self.assertRaisesRegex(SystemExit, 'fresh'):
                build.verify_prelink(self.root, dest, image, ['driver'], time.time_ns() + 10**9)
            self.assertFalse((dest / 'prelink-audit.json').exists())
            check()
            result = json.loads((dest / 'prelink-audit.json').read_text())
            self.assertEqual(result['metadata_only'], ['kpi'])
            self.assertFalse(result['boot_verified'])

    def test_loader_rejects_mismatched_subtypes_and_parser_failures(self):
        dest = self.log.parent
        self.log.write_text('LD kernel\n')
        image = self.root / 'kernel/kernel.macho'
        image.parent.mkdir()
        native = image.with_name('native.macho')
        image.write_bytes(struct.pack('<4I', 0xfeedfacf, 0x100000c, 0xc0000002, 12))
        for subtype, status, accepted in [(0x80000002, 0, False), (0xc0000002, 1, False),
                                           (0xc0000002, 0, True)]:
            native.write_bytes(struct.pack('<4I', 0xfeedfacf, 0x100000c, subtype, 2))
            digest = hashlib.sha256(native.read_bytes()).hexdigest()
            (dest / 'kernel.json').write_text(json.dumps(dict(native=str(native), native_sha256=digest)))
            with patch.object(build.subprocess, 'run') as run:
                run.return_value.returncode = status
                if accepted:
                    build.verify_loader(self.root, dest)
                else:
                    with self.assertRaisesRegex(SystemExit, 'DarwinBoot'):
                        build.verify_loader(self.root, dest)
                self.assertIn('-I', run.call_args.args[0])
                self.assertEqual(run.call_args.args[0][-2:], [native, image])
            report = json.loads((dest / 'loader.json').read_text())
            self.assertEqual(report['loader_parser_passed'], accepted)
            self.assertFalse(report['boot_verified'])
        self.log.write_text('ld: warning: object file was built for different arm64e ABI (user version 0)\n')
        with patch.object(build.subprocess, 'run') as run:
            run.return_value.returncode = 0
            with self.assertRaisesRegex(SystemExit, 'Mixed arm64e ABIs'):
                build.verify_loader(self.root, dest)
        self.assertEqual(json.loads((dest / 'loader.json').read_text())['mixed_abi_warnings'], 1)
        native.write_bytes(b'old')
        with self.assertRaisesRegex(SystemExit, 'changed'):
            build.verify_loader(self.root, dest)

    def test_other_failures_are_not_zero(self):
        self.log.write_text('ld: duplicate symbols\n')
        self.assertEqual(build.link_result(self.log, False), ('other-build-error', None))
        self.log.write_text('')
        self.assertEqual(build.link_result(self.log, True), ('no-final-log', None))

    def test_clean_console_is_not_enough(self):
        self.log.write_text('LD kernel\n')
        dest = self.root / 'collected'
        self.assertEqual(build.collect(self.root, dest, 0, True, ['_leftover']), 'undefined-in-image')
        self.assertEqual(json.loads((dest / 'link.json').read_text())['nm_undefined_count'], 1)
        self.assertEqual((dest / 'undefined.txt').read_text(), '_leftover\n')

    def test_weak_or_wrong_archive_member_cannot_replace_a_driver(self):
        rows = ('display.a:GpuProbe.o: 0000000000000110 (__TEXT,__text) external _pipa_sleep_timer\n'
                'display.a:GpuProbe.o: 0000000000000110 (__TEXT,__text) weak external _pipa_sleep_ddr\n'
                'display.a:GpuProbe.o:                  (undefined) external _pipa_sleep_pdc\n'
                'display.a:FirstPassWeakDefaults.o: 0000000000000000 (__TEXT,__text) external _pipa_sleep_gpu\n')
        with patch.object(build.subprocess, 'check_output', return_value=rows):
            with self.assertRaisesRegex(SystemExit, 'Missing strong definitions'):
                build.verify_providers(self.root, self.root)
        report = json.loads((self.root / 'providers.json').read_text())
        self.assertEqual(report['strong'], {'_pipa_sleep_timer': 'GpuProbe.o'})
        for name in ('_pipa_sleep_ddr', '_pipa_sleep_pdc', '_pipa_sleep_gpu'):
            self.assertIn(name, report['missing'])

    def test_collect_preserves_raw_logs(self):
        original = b'first line\n' + b'compile\n' * 200 + b'last line\n'
        self.log.write_bytes(original)
        reference = self.root / 'tree/build/xnu/fileset-reference/release-key/release-build.log'
        reference.parent.mkdir(parents=True)
        reference.write_bytes(original)
        dest = self.root / 'collected'
        self.assertEqual(build.collect(self.root, dest, 0, True), 'linked')
        self.assertEqual((dest / 'kernel.log').read_bytes(), original)
        self.assertEqual((dest / 'build/xnu/fileset-reference/release-key/release-build.log').read_bytes(), original)
        self.assertEqual(json.loads((dest / 'link.json').read_text())['undefined_count'], 0)
        self.assertEqual(build.collect(self.root, self.root / 'later', time.time_ns() + 10**9, False),
                         'no-final-log')

    def test_native_proof_needs_matching_arm64e_image(self):
        path = self.root / 'kernel/kernel.macho'
        path.parent.mkdir()
        record = path.with_suffix('.json')
        for subtype in (0, 0x80000002):
            data = struct.pack('<8I', 0xfeedfacf, 0x100000c, subtype, 2, 0, 0, 0, 0)
            path.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            proof = dict(mode='native-only', candidate_sha256=digest, native_sha256=digest,
                         prelink_skipped=True, kernelcache_kexts_added=False)
            record.write_text(json.dumps(proof))
            if not subtype:
                with self.assertRaises(SystemExit):
                    build.verify_native(self.root, 0)
            else:
                self.assertEqual(build.verify_native(self.root, 0), record)
        for change in ({'kernelcache_kexts_added': True}, {'prelink_skipped': False}):
            record.write_text(json.dumps({**proof, **change}))
            with self.assertRaises(SystemExit):
                build.verify_native(self.root, 0)
        record.write_text(json.dumps(proof))
        path.write_bytes(data + b'changed')
        with self.assertRaises(SystemExit):
            build.verify_native(self.root, 0)

    @patch.object(deps, 'fetch_firmware', return_value=b'bad')
    def test_firmware_offline_and_wrong_hash(self, fetch):
        dest = self.root / 'firmware'
        with self.assertRaises(SystemExit):
            deps.prepare_firmware(dest, False)
        fetch.assert_not_called()
        with self.assertRaises(SystemExit):
            deps.prepare_firmware(dest, True)
        self.assertFalse(list(dest.iterdir()))

    def test_stage_reference_only_on_macos(self):
        core = self.root / 'UniXNU'
        reference = 'scripts/build-fileset-release-reference.py'
        profile = 'profiles/os/macos-27.3-26C5035r/profile.toml'
        diff = self.root / 'pipa/patches/submodules/UniXNU.patch'
        diff.parent.mkdir(parents=True)
        chunks = []
        for name in (reference, profile):
            (core / name).parent.mkdir(parents=True)
            (core / name).write_text('old\n')
            chunks.append(f'--- a/{name}\n+++ b/{name}\n@@ -1 +1 @@\n-old\n+new\n')
        diff.write_text(''.join(chunks))
        with patch.object(sys, 'platform', 'darwin'):
            staged = deps.build_core(self.root)
            self.assertEqual(deps.build_core(self.root), staged)
            self.assertEqual((staged / reference).read_text(), 'new\n')
            self.assertEqual((staged / profile).read_text(), 'old\n')
            self.assertEqual((core / reference).read_text(), 'old\n')

    def test_old_logs_are_excluded_even_after_failure(self):
        self.log.write_text(HEADER + ENTRY + FOOTER)
        cutoff = self.log.stat().st_mtime_ns + 1
        dest = self.root / 'fresh'
        self.assertEqual(build.collect(self.root, dest, cutoff, False), 'no-final-log')
        self.assertFalse((dest / 'kernel.log').exists())
        self.assertIsNone(json.loads((dest / 'link.json').read_text())['undefined_count'])


if __name__ == '__main__':
    unittest.main()

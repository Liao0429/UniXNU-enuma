#!/usr/bin/env python3
"""Link the native enuma kernel and optionally prelink the macOS collection. No device images."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from enuma_macos_deps import DEVICE, prepare, prepare_firmware

PROFILE = 'macos-27.3-26C5035r'
CONFIG = 'enuma_macos_defconfig'
KERNELCACHE_SHA256 = 'd1003b5143ffd88439b4d45b6017f587171cfe6855660bed05370a2ea5db9fe9'
LINK_HEADER = re.compile(r'^(?:ld(?:64)?: )?Undefined symbols(?: for architecture arm64e?)?:\s*$')
LINK_ENTRY = re.compile(r'^\s*"(.+)", referenced from:\s*$')
LINK_BARE_ENTRY = re.compile(r'^\s+([^\s"].*), referenced from:\s*$')
LINK_END = re.compile(r'^ld(?:64)?: symbol\(s\) not found(?: for architecture arm64e?)?\s*$')
CLANG_END = re.compile(r'^clang(?:\+\+)?(?:-\d+)?: error: linker command failed')


def check_objcopy():
    """Test the Mach-O operations used for late initialization before compiling XNU."""
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / 'init.o', Path(tmp) / 'late.o'
        subprocess.run(['llvm-objcopy', '--version'], check=True)
        subprocess.run(['xcrun', '--sdk', 'iphoneos', 'clang', '-target', 'arm64e-apple-ios27.0',
                        '-x', 'c', '-c', '-o', src, '-'], check=True,
                       input=b'__attribute__((constructor, used)) static void enuma_init(void) {}\n')
        subprocess.run(['llvm-objcopy', '--remove-section=__DATA,__mod_init_func',
                        '--globalize-symbol=_enuma_init', src, dst], check=True)
        names = subprocess.check_output(['llvm-nm', '-g', '--format=just-symbols', dst], text=True)
        if '_enuma_init' not in names.splitlines():
            raise SystemExit('llvm-objcopy cannot globalize a Mach-O symbol')
    print('Mach-O llvm-objcopy check passed', flush=True)


def link_result(log, success):
    """Count complete ld64 blocks only. A bootstrap failure has its own log."""
    if not log.is_file() or not log.stat().st_size:
        return 'no-final-log', None
    symbols = set()
    block = None
    with log.open(errors='replace') as stream:
        for line in stream:
            if line.strip() == '== compiler/linker errors ==':
                return 'truncated-console', None
            if LINK_HEADER.match(line):
                if block is not None:
                    return 'incomplete-diagnostics', None
                block = set()
            elif block is not None:
                entry = LINK_ENTRY.match(line) or LINK_BARE_ENTRY.match(line)
                if entry:
                    block.add(entry.group(1))
                elif LINK_END.match(line) or CLANG_END.match(line):
                    if not block:
                        return 'incomplete-diagnostics', None
                    symbols.update(block)
                    block = None
    if block is not None:
        return 'incomplete-diagnostics', None
    if symbols:
        return 'undefined-symbols', sorted(symbols)
    if success:
        return 'linked', []
    return 'other-build-error', None


def collect(work, dest, started, success, image_symbols=None):
    # Copy the actual files written by unixnu.util.run, including bootstrap and
    # every archive. The console contains only 100 trailing lines on failure.
    dest.mkdir(parents=True, exist_ok=True)
    for log in sorted((work / 'logs').glob('*.log')):
        if log.is_file() and not log.is_symlink() and log.stat().st_mtime_ns >= started:
            shutil.copy2(log, dest / log.name)
    # The RELEASE reference and some component compilers redirect their own
    # output. Keep the layout so that different compile.log files cannot collide.
    build_dir = work / 'tree/build'
    for log in build_dir.rglob('*.log'):
        if log.is_file() and not log.is_symlink() and log.stat().st_mtime_ns >= started:
            target = dest / 'build' / log.relative_to(build_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(log, target)
    report = work / 'tree/build/native-legacy-display/build-report.json'
    if report.exists() and report.stat().st_mtime_ns >= started:
        shutil.copy2(report, dest / 'display.json')
    for name in ('xnu-inputs.json', 'tree/build/libpthread-kernel/report.json'):
        item = work / name
        if item.is_file() and not item.is_symlink() and item.stat().st_mtime_ns >= started:
            shutil.copy2(item, dest / ('libpthread.json' if item.name == 'report.json' else item.name))
    state, symbols = link_result(dest / 'kernel.log', success)
    if state == 'linked' and image_symbols:
        state, symbols = 'undefined-in-image', image_symbols
    result = {'state': state, 'undefined_count': len(symbols) if symbols is not None else None,
              'undefined_symbols': symbols,
              'nm_undefined_count': len(image_symbols) if image_symbols is not None else None}
    (dest / 'link.json').write_text(json.dumps(result, indent=2) + '\n')
    if symbols is not None:
        (dest / 'undefined.txt').write_text(''.join(s + '\n' for s in symbols))
    print('Final kernel link:', state, 'undefined:', result['undefined_count'], flush=True)
    return state


def verify_native(work, started):
    record = work / 'kernel/kernel.json'
    image = work / 'kernel/kernel.macho'
    if min(record.stat().st_mtime_ns, image.stat().st_mtime_ns) < started:
        raise SystemExit('No fresh native kernel record')
    proof = json.loads(record.read_text())
    with image.open('rb') as src:
        magic, cpu, subtype, kind = struct.unpack('<4I', src.read(16))
        src.seek(0)
        digest = hashlib.file_digest(src, 'sha256').hexdigest()
    if ((magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x100000c, 2, 2)
            or proof.get('mode') != 'native-only' or proof.get('prelink_skipped') is not True
            or proof.get('kernelcache_kexts_added') is not False or proof.get('candidate_sha256') != digest
            or proof.get('native_sha256') != digest):
        raise SystemExit('Expected a matching, unmodified arm64e MH_EXECUTE')
    return record


def chained_imports(image):
    """Report the separate prelink constraint without running the prelinker."""
    size = image.stat().st_size
    with image.open('rb') as src:
        _, _, _, _, count, span, _, _ = struct.unpack('<8I', src.read(32))
        if 32 + span > size or count > span // 8:
            raise ValueError('Invalid Mach-O load command range')
        offset = 32
        for _ in range(count):
            src.seek(offset)
            cmd, length = struct.unpack('<II', src.read(8))
            if length < 8 or offset + length > 32 + span:
                raise ValueError('Invalid Mach-O load command length')
            if cmd == 0x80000034:  # LC_DYLD_CHAINED_FIXUPS
                if length != 16:
                    raise ValueError('Invalid chained fixups command')
                start, length = struct.unpack('<II', src.read(8))
                if start < 32 + span or length < 28 or start + length > size:
                    raise ValueError('Invalid chained fixups range')
                src.seek(start)
                version, _, _, _, imports, _, _ = struct.unpack('<7I', src.read(28))
                if version:
                    raise ValueError('Unsupported chained fixups header')
                return imports
            offset += length
    return None


def inspect_native(work, dest):
    image = work / 'kernel/kernel.macho'
    imports = chained_imports(image)
    (dest / 'chained-imports.json').write_text(json.dumps({
        'stage': 'native', 'has_chained_fixups': imports is not None, 'imports_count': imports,
    }, indent=2) + '\n')
    print('Native chained fixup imports:', imports, flush=True)
    result = subprocess.run(['llvm-nm', '--undefined-only', '--format=just-symbols', image],
                            capture_output=True, text=True)
    (dest / 'kernel-nm.log').write_text(result.stdout + result.stderr)
    result.check_returncode()
    if 'no symbols' in result.stderr.lower():
        raise SystemExit('Cannot audit the native kernel symbol table')
    return sorted({s.strip() for s in result.stdout.splitlines() if s.strip()})


def verify_providers(work, dest):
    """A weak fallback can link cleanly even when a whole driver is absent."""
    build = work / 'tree/build'
    archives = [build / name for name in (
        'native-legacy-display/libNativeLegacyDisplay.late.a', 'armcpu/libArmCpu.a',
        'pipa-ufs/libPipaUfs.a', 'adreno650/libAdreno650.a', 'pipa-ath11k-wifi/libPipaAth11kWifi.a')]
    required = {
        'GpuProbe.o': 'pipa_llcc_report pipa_llcc_set pipa_rpmh_dump pipa_sleep_ddr pipa_sleep_gpu '
                      'pipa_sleep_pdc pipa_sleep_sets pipa_sleep_timer pipa_sleep_votes pipa_sleep_votes_set',
        'ArmCpu.o': 'armcpu_osi_rc armcpu_psci_raw armcpu_sleep_deep_dbg armcpu_sleep_osi armcpu_sleep_set_wake_after',
        'NativeUfs.late.o': 'native_ufs_link native_ufs_read_slots native_ufs_read_stats native_ufs_slot '
                            'native_ufs_store_readv pipa_dpu_enable pipa_dpu_variant',
        'PipaSwPac.o': 'pipa_swpac_handle_sleh pipa_swpac_handle_sleh_ctx pipa_swpac_sign_user_ptr',
        'PipaSwPacPatcher.o': 'pipa_swpac_patcher_is_enabled',
        'NativeAdrenoVm.o': 'native_adreno_readonly_mode',
        'ath12k_src_nw_mainline.c.o': 'nw_wifi_scan nw_wifi_connect',
        'pipa_src_nw_qca6390_wifi.c.o': 'nw_board_mac nw_wifi_start',
    }
    if sys.platform == 'linux':
        archives.append(work / 'tree/.cache/fakeroot/usr/local/lib/kernel/libcc_kext.a')
        required.update({'udivti3.o': '__udivti3', 'udivmodti4.o': '__udivmodti4',
                         'InstrProfilingBuffer.o': '__llvm_profile_get_size_for_buffer_internal '
                                                   '__llvm_profile_write_buffer_internal'})
    expected = {'_' + name: obj for obj, names in required.items() for name in names.split()}
    output = subprocess.check_output(['llvm-nm', '-m', '-g', '--print-file-name', *archives], text=True)
    # Match only defined, non-weak Mach-O externals from the expected member.
    rows = re.findall(r':([^:\n]+\.o):\s+[0-9a-fA-F]+ \([^\n)]+\) (?:private )?external (\S+)$', output, re.M)
    found = {name: member for member, name in rows if expected.get(name) == member}
    missing = sorted(expected.keys() - found.keys())
    (dest / 'providers.json').write_text(json.dumps({'strong': found, 'missing': missing}, indent=2) + '\n')
    if missing:
        raise SystemExit('Missing strong definitions in pinned archives: ' + ', '.join(missing))
    print('Strong archive providers verified:', len(found), flush=True)


def fileset_entries(image):
    """Read file-backed entries only. Some closure members have no Mach-O of their own."""
    size = image.stat().st_size
    names = set()
    with image.open('rb') as src:
        magic, cpu, subtype, kind, count, span, _, _ = struct.unpack('<8I', src.read(32))
        if ((magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x100000c, 2, 12)
                or 32 + span > size or count > span // 8):
            raise ValueError('Expected an arm64e MH_FILESET')
        offset = 32
        for _ in range(count):
            src.seek(offset)
            cmd, length = struct.unpack('<II', src.read(8))
            if length < 8 or length % 8 or offset + length > 32 + span:
                raise ValueError('Invalid fileset load command')
            if cmd == 0x80000035:  # LC_FILESET_ENTRY
                if length < 32:
                    raise ValueError('Truncated fileset entry')
                _, fileoff, nameoff, _ = struct.unpack('<QQII', src.read(24))
                if nameoff not in range(32, length) or not 32 + span <= fileoff <= size - 32:
                    raise ValueError('Invalid fileset member offsets')
                src.seek(offset + nameoff)
                name, end, _ = src.read(length - nameoff).partition(b'\0')
                name = name.decode('ascii')
                src.seek(fileoff)
                if not name or not end or name in names or src.read(4) != b'\xcf\xfa\xed\xfe':
                    raise ValueError('Invalid or duplicate fileset member')
                names.add(name)
            offset += length
        if offset != 32 + span or 'com.apple.kernel' not in names:
            raise ValueError('Missing kernel or incorrect load command span')
    return names


def verify_prelink(work, dest, cache, roots, started):
    image = work / 'kernel/kernel.macho'
    record = dest / 'prelink.json'
    if min(image.stat().st_mtime_ns, record.stat().st_mtime_ns) < started:
        raise SystemExit('No fresh prelinked kernel')
    native = json.loads((dest / 'kernel.json').read_text())
    proof = json.loads(record.read_text())
    with image.open('rb') as src:
        digest = hashlib.file_digest(src, 'sha256').hexdigest()
    if (proof.get('format') != 'MH_FILESET' or proof.get('page_size') != 4096
            or proof.get('mapping_complete') is not True or proof.get('candidate_written') is not True
            or proof.get('allow_missing') is not False or proof.get('missing') != {} or proof.get('stubbed') != {}
            or proof.get('candidate_sha256') != digest or proof.get('candidate_bytes') != image.stat().st_size
            or proof.get('inputs', {}).get('native_sha256') != native['native_sha256']
            or proof.get('inputs', {}).get('kernelcache_sha256') != KERNELCACHE_SHA256):
        raise SystemExit('Prelink is incomplete or the input/output hashes do not match')
    closure = set(proof['closure'])
    required = {name for name in roots if not name.startswith('!')}
    excluded = {name[1:] for name in roots if name.startswith('!')}
    if not required or not required <= closure or excluded & closure:
        raise SystemExit('Prelink closure does not cover the configured roots')
    donor = fileset_entries(cache)
    members = fileset_entries(image)
    if members != (closure & donor) | {'com.apple.kernel'} or len(members) <= 1 or chained_imports(image) != 0:
        raise SystemExit('Prelinked member list or collection chained imports do not match')
    audit = dict(candidate_sha256=digest, candidate_bytes=image.stat().st_size, closure_count=len(closure),
                 required_roots=len(required), excluded_roots=len(excluded), fileset_entries=sorted(members),
                 metadata_only=sorted(closure - donor), collection_chained_imports=0,
                 unresolved_references=0, stubbed_functions=0, boot_verified=False)
    (dest / 'prelink-audit.json').write_text(json.dumps(audit, indent=2) + '\n')
    print(f'Full prelink verified: {len(members)} Mach-O entries, {len(closure)} closure members, '
          '0 unresolved references, 0 prelink stubs. Boot untested.', flush=True)


def verify_loader(work, dest):
    """Use the pinned DarwinBoot C parser on the actual native and prelinked kernels."""
    record = json.loads((dest / 'kernel.json').read_text())
    native = Path(record['native'])
    image = work / 'kernel/kernel.macho'
    with native.open('rb') as src:
        if hashlib.file_digest(src, 'sha256').hexdigest() != record['native_sha256']:
            raise SystemExit('Native kernel changed during prelink')
        src.seek(8)
        native_subtype, = struct.unpack('<I', src.read(4))
    with image.open('rb') as src:
        src.seek(8)
        collection_subtype, = struct.unpack('<I', src.read(4))
    parser = work / 'tree/drivers/DarwinBoot/Test/test-kernel-parser.py'
    # ld64 accepts a mixed ABI with a warning and records only the first input's subtype.
    with (dest / 'kernel.log').open('rb') as lines:
        mixed = sum(b'different arm64e ABI' in line or b'incompatible arm64e ABI' in line for line in lines)
    with (dest / 'loader.log').open('w') as out:
        print(f'CPU subtypes: native={native_subtype:#010x} collection={collection_subtype:#010x}',
              file=out, flush=True)
        print(f'Incompatible arm64e object warnings: {mixed}', file=out, flush=True)
        # -I ignores PYTHONOPTIMIZE. The upstream parser test uses assertions.
        result = subprocess.run([sys.executable, '-I', '-B', '-u', parser, native, image],
                                stdout=out, stderr=subprocess.STDOUT)
    accepted = result.returncode == 0 and native_subtype == collection_subtype
    audit = dict(native_cpu_subtype=hex(native_subtype), collection_cpu_subtype=hex(collection_subtype),
                 mixed_abi_warnings=mixed,
                 parser_exit=result.returncode, loader_parser_passed=accepted, boot_verified=False)
    (dest / 'loader.json').write_text(json.dumps(audit, indent=2) + '\n')
    if not accepted:
        hint = (' Check the kernel compiler ABI (on Linux see scripts/enuma-llvm-arm64e.patch).'
                if native_subtype != collection_subtype else '')
        raise SystemExit(f'DarwinBoot parser check failed, see {dest / "loader.log"}.' + hint)
    if mixed:
        raise SystemExit(f'Mixed arm64e ABIs in the final link, see {dest / "kernel.log"}')
    print('DarwinBoot kernel parser passed. No boot or desktop qualification.', flush=True)


def build(root, dest, jobs, cache, public_firmware, prelink=False):
    deps = root / 'deps'
    out = root / 'out'
    work = out / 'enuma' / PROFILE / CONFIG.removesuffix('_defconfig')
    common = ['-D', str(DEVICE), '--out', str(out), '--os', 'macos-27', '-j', str(jobs)]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    env.setdefault('UNIXNU_IPSW_JOBS', '4')

    def unixnu(*args, stdout=None):
        cmd = [sys.executable, 'unixnu', *args, *common]
        print('+', ' '.join(cmd), flush=True)
        subprocess.run(cmd, cwd=core, env=env, check=True, stdout=stdout)

    # Each run owns its log directory. Reuse object files, never old diagnostics.
    dest.mkdir(parents=True, exist_ok=False)
    started = time.time_ns()
    linked = False
    image_symbols = None
    try:
        check_objcopy()
        pinned, core = prepare(deps)
        shutil.copy2(deps / 'versions.json', dest / 'versions.json')
        env.update(prepare_firmware(root / 'firmware', public_firmware))
        env.update(ENUMA_MACOS_DRIVERS=str(pinned),
                   UNIXNU_GOP_FRAMEBUFFER=str(pinned / 'GopFramebuffer'),
                   UNIXNU_ATH12K_DIR=str(pinned / 'Ath12kWifi'),
                   PIPA_IONETWORKING_FAMILY=str(deps / 'IONetworkingFamily-188'))
        unixnu('defconfig', CONFIG)
        config = work / '.config'
        settings = re.findall(r'^(?:CONFIG_XNU_SW_PAC=\S+|#\s*CONFIG_XNU_SW_PAC is not set)\s*$',
                              config.read_text(), re.MULTILINE)
        if not settings or settings[-1].strip() != 'CONFIG_XNU_SW_PAC=y':
            raise SystemExit('The resolved enuma configuration must enable SW-PAC')
        with (dest / 'status.json').open('w') as status:
            unixnu('status', '--json', stdout=status)
        status_data = json.loads((dest / 'status.json').read_text())
        if (status_data['configuration'] != CONFIG or Path(status_data['profiles']['os']).name != PROFILE
                or Path(status_data['profiles']['arch']).name != 'arm64e'):
            raise SystemExit('Expected the enuma macOS 27.3 arm64e configuration')
        board = status_data['board']
        identity = board['ipsw']
        if (identity['product'], identity['build'], identity['device_class']) != ('Mac17,11', '26C5035r', 'k114cap'):
            raise SystemExit('Wrong IPSW identity for enuma macOS 27.3')
        if {'044-76034-038.dmg', '044-76040-038.dmg'}.intersection(identity.get('sha256', {})):
            raise SystemExit('Legacy DMG hashes leaked into the macOS profile')
        if cache is None:
            # RangeFile requires HTTP 206 and exact Content-Range. No whole IPSW.
            unixnu('ipsw', 'fetch', 'KernelCache')
            cache = out / 'ipsw/26C5035r/kernelcache.decompressed'
        with cache.open('rb') as src:
            if hashlib.file_digest(src, 'sha256').hexdigest() != KERNELCACHE_SHA256:
                raise SystemExit('Kernelcache does not match the pinned macOS 27.3 profile')
        env['PIPA_MACOS_KERNELCACHE'] = str(cache)
        unixnu('build', 'kernel', '--skip-prelink')
        # stage_native validates ARM64 MH_EXECUTE after the final link.
        shutil.copy2(verify_native(work, started), dest / 'kernel.json')
        image_symbols = inspect_native(work, dest)
        if not image_symbols:
            verify_providers(work, dest)
        linked = True
    finally:
        state = collect(work, dest, started, linked, image_symbols)
    if state != 'linked':
        raise SystemExit(f'Native kernel verification failed: {state}')
    if prelink:
        started = time.time_ns()
        try:
            # Run the real prelinker even on incompatible imports to preserve its diagnostic.
            unixnu('build', 'prelink', '--kernelcache', str(cache))
        finally:
            for source, target in [('logs/prelink.log', 'prelink.log'),
                                   ('kernel/kernel.failed.json', 'prelink.failed.json'),
                                   ('kernel/kernel.json', 'prelink.json')]:
                path = work / source
                if path.is_file() and not path.is_symlink() and path.stat().st_mtime_ns >= started:
                    shutil.copy2(path, dest / target)
        verify_prelink(work, dest, cache, board['kernel']['prelink']['roots'], started)
        verify_loader(work, dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path, help='external dependency and object cache')
    parser.add_argument('--logs', required=True, type=Path, help='new directory for this run')
    parser.add_argument('--kernelcache', type=Path, help='local decompressed 26C5035r file')
    parser.add_argument('--prelink', action='store_true',
                        help='run a complete MH_FILESET prelink after the native link audit')
    parser.add_argument('--public-firmware', action='store_true',
                        help='fetch missing pinned inputs into ROOT/firmware for this build')
    parser.add_argument('-j', '--jobs', type=int, default=4)
    a = parser.parse_args()
    paths = [a.root, a.logs] + ([a.kernelcache] if a.kernelcache else [])
    if a.jobs < 1 or any(p.resolve().is_relative_to(DEVICE) for p in paths):
        parser.error('use positive jobs and paths outside the device repository')
    try:
        build(a.root.resolve(), a.logs.resolve(), a.jobs, a.kernelcache.resolve() if a.kernelcache else None,
              a.public_firmware, a.prelink)
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)

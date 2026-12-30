"""Stage the exact macOS 27 sources and patches outside the device checkout."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

DEVICE = Path(__file__).resolve().parents[1]
# The board package (especially GpuProbe.cpp) comes from this pipa revision.
SOURCES = {
    'UniXNU': ('UniXNU/UniXNU', '45d3308c932cc32ee3b604900ed4e347a4ba59d1'),
    'pipa': ('Liao0429/UniXNU-pipa-macos27', 'de805df2780dd0924fc9b055582ff31e22623b6a'),
    # Same tree as the board copy before its source export redacted C++ token fields.
    'Adreno650': ('xVanTuring/Adreno650', '01db67e0620fe0e70ab8cbce533cbdb1369f5922'),
    'GopFramebuffer': ('UniXNU/GopFramebuffer', '96c183498769aadd9af774ee71588570afb9b5e3'),
    'ArmSmmu4K': ('xVanTuring/ArmSmmu4K', '6d4441db4b850cfd5a265a5bec59ac629a8f78cd'),
    'IONetworkingFamily-188': ('apple-oss-distributions/IONetworkingFamily', 'bb910e2b458939f6b1f53c0fa6907f258b431ea4'),
    'Ath12kWifi': ('UniXNU/Ath12kWifi', '7a7ea62c01535804e6da0e65ab01b5f01f6934df'),
}
PATCHES = ('Adreno650', 'ArmCpu', 'ArmSmmu4K', 'GopFramebuffer', 'PipaUfs')
LINUX_FW = '9a2a3333228a853a6e1f0fbb4ce0176335c337df'
XIAOMI_KERNEL = 'e581642becc45d61f36136f36db9f9b19c74b434'
TOUCH = 'novatek_nt36523_k81_fw01.bin'
# These are link inputs only. They do not qualify the hardware or the drivers.
FIRMWARE = {
    'qcom/a650_gmu.bin': 'df79fa8482fcc7587bb239b9c9e2b24bce4729893b990fe3f82b30da8175b01c',
    'qcom/a650_sqe.fw': 'c863ceac3a823af215205d7803776bfdc68098c2c2a5d2fd05b4aa77cd336b4b',
    'qcom/sm8250/a650_zap.mbn': '0624d84e0ecc5e08dce55e33c4e0e34a4c1221bb8b9b2716c699a2cb79fe99de',
    'qca/htbtfw20.tlv': '3fbe07f93d170b1483c1c7f71bdfd6c98862281bfc10898b8cd537b700f688ec',
    'qca/htnv20.bin': 'a4c0cbafc102998805679a2947aa82dd3b0abf1a1c0b372f1630b8ea327e2e8a',
    TOUCH: 'd2edec0ae3cc70483d6bcd026cdd18c0d4bb96c780971f6868e58f8e4f936b9b',
}


def fetch_firmware(name):
    if name == TOUCH:
        url = (f'https://raw.githubusercontent.com/LineageOS/android_kernel_xiaomi_sm8250/'
               f'{XIAOMI_KERNEL}/firmware/{TOUCH}.ihex')
    else:
        url = (f'https://kernel.googlesource.com/pub/scm/linux/kernel/git/firmware/'
               f'linux-firmware/+/{LINUX_FW}/{name}?format=TEXT')
    print('Fetching', url, flush=True)
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read(1024 * 1024)
    if name != TOUCH:
        return base64.b64decode(data, validate=True)
    if hashlib.sha256(data).hexdigest() != 'f1e80658416bcba605c5cd63b4c72e03f6aeacc2e9fb6424401c4a4eaf54c59b':
        raise SystemExit('Wrong K81 touchscreen firmware source')
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / 'touch.ihex', Path(tmp) / TOUCH
        src.write_bytes(data)
        subprocess.run(['llvm-objcopy', '-I', 'ihex', '-O', 'binary', src, dst], check=True)
        return dst.read_bytes()


def prepare_firmware(root, download):
    if root.resolve().is_relative_to(DEVICE):
        raise SystemExit('Keep firmware outside the device repository')
    root.mkdir(parents=True, exist_ok=True)
    for name, expected in FIRMWARE.items():
        path = root / Path(name).name
        if path.is_symlink():
            raise SystemExit(f'Unexpected firmware symlink: {path}')
        if not path.is_file() and not download:
            raise SystemExit(f'Missing {path}. Use --public-firmware for the pinned public inputs.')
        data = path.read_bytes() if path.is_file() else fetch_firmware(name)
        if hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit(f'Incorrect firmware SHA-256: {name}')
        if not path.exists():
            with path.open('xb') as out:
                out.write(data)
        print(f'Firmware {path.name}: {len(data)} bytes, sha256 {expected}', flush=True)
    return {
        'PIPA_GMU_FIRMWARE': str(root / 'a650_gmu.bin'),
        'PIPA_SQE_FIRMWARE': str(root / 'a650_sqe.fw'),
        'PIPA_ZAP_FIRMWARE': str(root / 'a650_zap.mbn'),
        'PIPA_TOUCH_FIRMWARE': str(root / TOUCH),
        'ENUMA_BT_FIRMWARE': str(root),
    }


def git(root, *args):
    return subprocess.check_output(['git', '-C', root, *args]).decode().strip()


def checkout(directory, repo, commit):
    print(f'{repo} @ {commit}', flush=True)
    if not directory.exists():
        with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
            dest = Path(tmp) / 'src'
            git(tmp, 'init', '-q', dest)
            git(dest, 'fetch', '-q', '--depth=1', '--no-tags', f'https://github.com/{repo}.git', commit)
            git(dest, 'checkout', '-q', '--detach', commit)
            dest.rename(directory)
    if git(directory, 'rev-parse', 'HEAD') != commit or git(directory, 'status', '--porcelain', '--ignore-submodules=none'):
        raise SystemExit(f'{directory} differs from pinned sources. Use a fresh dependency directory.')


def prepare_wifi(wifi):
    # The component fetcher clones the tip of releng/15.1, but its locked
    # FreeBSD commit may predate that tip. Fetch both exact SHAs first.
    lock = json.loads((wifi / 'tools/source-lock.json').read_text())
    for key in ('linux', 'freebsd'):
        spec = lock[key]
        dest = wifi / 'deps' / key
        if not dest.exists():
            dest.parent.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                src = Path(tmp) / key
                url = 'https://github.com/gregkh/linux.git' if key == 'linux' else spec['url']
                git(tmp, 'init', '-q', src)
                git(src, 'remote', 'add', 'origin', url)
                git(src, 'fetch', '-q', '--depth=1', '--no-tags', '--filter=blob:none', 'origin', spec['commit'])
                git(src, 'sparse-checkout', 'set', '--skip-checks', *(p.strip('/') for p in spec['paths']))
                git(src, 'checkout', '-q', '--detach', spec['commit'])
                src.rename(dest)
        print(f'{key} @ {spec["commit"]}', flush=True)
    subprocess.run([sys.executable, wifi / 'tools/fetch-sources.py'], cwd=wifi, check=True)
    ready = wifi / 'out/.enuma-prepared'
    required = ['pinned', 'mhi-src', 'mac80211', 'cfg80211', 'crypto', 'os-src',
                'cfg80211-native-protocol.c', 'cfg80211-native-events.c']
    if not ready.is_file() or not all((wifi / 'out' / name).exists() for name in required):
        subprocess.run(['bash', 'tools/prepare.sh'], cwd=wifi, check=True)
        ready.touch()
    return {'linux': lock['linux']['commit'], 'freebsd': lock['freebsd']['commit'],
            'supplicant_sha256': lock['supplicant']['sha256']}


def build_core(root):
    """Stage the comparison-kernel recipe without changing the OS profile or the native link."""
    core = root / 'UniXNU'
    # Only the non-bootable RELEASE layout reference uses pipa's hook list.
    # The other hunk adds unrelated prelink roots. Leave that profile intact.
    reference = 'scripts/build-fileset-release-reference.py'
    patches = [(root / 'pipa/patches/submodules/UniXNU.patch', ['--include=' + reference])]
    if sys.platform == 'linux':
        patches.append((DEVICE / 'scripts/enuma-linux-target.patch', []))
    key = hashlib.sha256(SOURCES['UniXNU'][1].encode())
    for patch, flags in patches:
        key.update(' '.join(flags).encode() + b'\0' + patch.read_bytes())
    staged = root / ('UniXNU-build-' + key.hexdigest()[:16])
    if not staged.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            dest = Path(tmp) / 'UniXNU'
            shutil.copytree(core, dest, symlinks=True)
            for patch, flags in patches:
                git(dest, 'apply', '--check', *flags, patch)
                git(dest, 'apply', *flags, patch)
            dest.rename(staged)
    for patch, flags in reversed(patches):
        git(staged, 'apply', '--reverse', '--check', *flags, patch)
    profile = 'profiles/os/macos-27.3-26C5035r/profile.toml'
    if ((staged / profile).read_bytes() != (core / profile).read_bytes()
            or (staged / reference).read_bytes() == (core / reference).read_bytes()):
        raise SystemExit('Expected only the RELEASE comparison recipe from the pipa core patch')
    return staged


def prepare(root):
    if root.is_relative_to(DEVICE):
        raise SystemExit('Keep the dependency and output directories outside the device repository')
    root.mkdir(parents=True, exist_ok=True)
    for name, (repo, commit) in SOURCES.items():
        checkout(root / name, repo, commit)
    subprocess.run([sys.executable, DEVICE / 'drivers/PipaAth11kWifi/tools/build-pipa-ath11k.py',
                    '--check', '--ath12k', root / 'Ath12kWifi'], check=True)
    core = root / 'UniXNU'
    git(core, 'submodule', 'update', '--init', '--recursive', '--depth=1', '--jobs=4')
    # Never patch the checked-out submodules. UniXNU refreshes those at each build.
    digest = hashlib.sha256()
    patches = {name: root / 'pipa/patches/submodules' / f'{name}.patch' for name in PATCHES}
    # GNU patch --fuzz=0 rejects an asymmetric context block in the pinned
    # wmi.c patch. Git applies the exact context, without dropping lines.
    patches['Ath12kWifi'] = DEVICE / 'scripts/enuma-ath12k-prepare.patch'
    sources = {name: root / name for name in patches}
    # ArmCpu is a gitlink in the pinned core. The enuma tree already carries
    # the PipaUfs sources targeted by the matching pipa patch.
    sources['ArmCpu'] = core / 'drivers/ArmCpu'
    sources['PipaUfs'] = DEVICE / 'drivers/PipaUfs'
    source_ids = {name: git(src, 'hash-object', file) for name, src, file in (
        ('ArmCpu', sources['ArmCpu'], 'ArmCpu.cpp'),
        ('PipaUfs', sources['PipaUfs'], 'NativeUfs.cpp'),
    )}
    if source_ids != {'ArmCpu': '943bcbf8cd2f4b4dc83eb79aab5545d723f2bad2',
                      'PipaUfs': '6301862f3afc37b07574fecfae905fac458e3ae6'}:
        raise SystemExit('Unexpected ArmCpu or PipaUfs base before applying pipa patches')
    for name, src in sorted(sources.items()):
        digest.update(patches[name].read_bytes())
        for path in sorted(src.rglob('*')):
            rel = path.relative_to(src)
            if not {'.git', 'deps', 'out', '__pycache__'}.intersection(rel.parts) and path.is_file():
                digest.update(rel.as_posix().encode() + b'\0')
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    staged = root / ('patched-' + digest.hexdigest()[:16])
    if not staged.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            for name, src in sources.items():
                dest = Path(tmp) / 'patched' / name
                ignore = shutil.ignore_patterns('.git', 'deps', 'out', '__pycache__')
                shutil.copytree(src, dest, ignore=ignore, symlinks=True)
                patch = patches[name]
                git(dest, 'apply', '--check', patch)
                git(dest, 'apply', patch)
            (Path(tmp) / 'patched').rename(staged)
    for name, patch in patches.items():
        git(staged / name, 'apply', '--check', '--reverse', patch)
    wifi = prepare_wifi(staged / 'Ath12kWifi')
    core = build_core(root)
    record = {'revisions': {k: rev for k, (_, rev) in SOURCES.items()}, 'patched': staged.name,
              'build_core': core.name, 'base_blobs': source_ids,
              'patch_sha256': {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in patches.items()},
              'linux-firmware': LINUX_FW, 'android_kernel_xiaomi_sm8250': XIAOMI_KERNEL,
              'firmware_sha256': FIRMWARE, 'wireless': wifi}
    (root / 'versions.json').write_text(json.dumps(record, indent=2) + '\n')
    return staged, core


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    print(prepare(parser.parse_args().root.resolve()))

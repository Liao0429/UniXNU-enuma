#!/usr/bin/env python3
"""Read-only check of enuma's resolved build and local inputs. No downloads or mounts."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('status',type=Path,help='native/status.json for this build')
    p.add_argument('--image-cache',type=Path,help='existing 26C5035r cache')
    p.add_argument('--data-seed',type=Path,help='original packed Data seed')
    p.add_argument('--boot-inputs',type=Path,help='enuma-virt-probe inputs.json')
    a = p.parse_args()
    status = json.loads(a.status.read_bytes())
    board = status['board']
    identity = (board['board']['name'],board['os']['target'],board['ipsw']['build'])
    if identity!=('enuma','macosx','26C5035r') or not status['configured']:
        p.error('Expected configured enuma macOS 26C5035r')
    work = Path(status['output'])
    config_path = Path(status['config_path'])
    compiler_tree = work/'tree'
    sys.path.insert(0,str(compiler_tree/'scripts'))
    from unixnu.config import parse_config
    from unixnu.payload import check_data_input
    from unixnu.runtime import seed_uuid
    from unixnu.util import Error
    cfg = parse_config(config_path.read_text())
    ctx = SimpleNamespace(config=cfg,config_path=config_path)
    spec = board['payload']['runtime']
    disk = board['userdata']
    seed = a.data_seed or work/'runtime/data.dbr'
    cache = a.image_cache or work.parents[2]/'ipsw'/identity[2]
    image_inputs = {}
    problems = []
    label_for = {'OS':'os','SystemOS':'systemos','App':'app'}
    for item in disk['windows']:
        src = cache/(item['name']+'.raw.dmg')
        label = label_for[item['name']]
        expected = board['root'][label+'_image_sha256']
        match = None
        if src.is_file():
            with src.open('rb') as f:
                match = hashlib.file_digest(f,'sha256').hexdigest()==expected
            if not match:
                problems.append('Raw image hash mismatch for '+item['name'])
        image_inputs[item['component']] = dict(optional=item.get('optional',False),
            volume_uuid=board['root'][label+'_volume_uuid'],expected_sha256=expected,sha256_matches=match,
            path=str(src),bytes=src.stat().st_size if src.is_file() else 0)
    if not image_inputs.get('OS',{}).get('bytes'):
        problems.append('No raw System volume at the selected cache path')
    identity_matches = None
    if seed.is_file():
        identity_matches = seed_uuid(compiler_tree,seed)==cfg.get('XNU_OWNER_DATA_VOLUME_UUID')
        if not identity_matches:
            problems.append('Packed Data seed UUID differs from this kernel')
    try:
        check_data_input(ctx,seed if seed.is_file() else None)
    except Error as e:
        problems.append(str(e))
    tools = {x:bool(shutil.which(x)) for x in ('hdiutil','diskutil','xcodebuild')}
    storage = {key:disk.get(key) for key in ('first_lba','last_lba','lba_bytes')}
    boot = None
    if a.boot_inputs:
        inputs = json.loads(a.boot_inputs.read_bytes())
        boot = {key:inputs[key] for key in ('system_volume','data_volume','hardware')}
        boot['root_match']=inputs.get('root_match')
        if boot['root_match']!=board['root']['os_volume_uuid']:
            problems.append('Guest does not request the macOS profile OS UUID')
        hardware = boot['hardware'] or {}
        if not hardware.get('ufs') and cfg.get('XNU_NATIVE_UFS') and not cfg.get('XNU_NATIVE_VIRTIO_BLOCK'):
            problems.append('QEMU has no UFS device and this build has no native VirtIO block driver')
        for d in ('system_volume','data_volume'):
            if not boot[d]:
                problems.append('QEMU test did not attach '+d)
    result = dict(build=identity[2],os=board['os']['name'],xnu=board['os']['xnu_version'],
        kernel_target=identity[1],darwin=board['os']['darwin'],tool_availability=tools,
        seeded_data_gib_setting=spec['data_gib'],data_seed_provided=seed.is_file(),
        data_uuid_matches=identity_matches,images=image_inputs,geometry=storage,
        owner_data_mount=bool(cfg.get('XNU_OWNER_DATA_MOUNT')),native_ufs=bool(cfg.get('XNU_NATIVE_UFS')),
        native_virtio_block=bool(cfg.get('XNU_NATIVE_VIRTIO_BLOCK')),
        source_storage=bool(cfg.get('XNU_SOURCE_STORAGE')),native_ram_block=bool(cfg.get('XNU_NATIVE_RAM_BLOCK')),
        vm_input=boot,blocking_inputs=problems,desktop_proven=False,tablet_proven=False,
        scope='Local image hashes and seed identity only. Boot and interaction are not certified.')
    print(json.dumps(result,indent=2))
    return 2 if problems else 0

if __name__=='__main__':
    raise SystemExit(main())

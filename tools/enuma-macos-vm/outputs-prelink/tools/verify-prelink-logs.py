#!/usr/bin/env python3
"""Read the entire original log archive, verify hashes and correlate QEMU inputs. Python 3.11+."""
from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import zipfile


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def check(zipname, expected=None):
    if not __debug__:
        raise ValueError("Do not disable assertions")
    checksum = sha(zipname)
    if expected is not None and checksum != expected:
        raise ValueError('Unexpected archive SHA-256')
    print(f'ZIP {zipname.name}  {checksum}',flush=True)
    with zipfile.ZipFile(zipname) as z:
        names = z.namelist()
        assert len(set(names))==len(names)
        assert all(not PurePosixPath(k).is_absolute() and '..' not in PurePosixPath(k).parts
                   and '\\' not in k and ':' not in k for k in names)
        assert all(PurePosixPath(k).suffix in ('.log','.txt','.json','.rc','.sha256','.png') for k in names)
        index = z.read('SHA256SUMS.txt').decode().splitlines()
        values = {}
        for line in index:
            digest, key = line.split('  ',1)
            assert re.fullmatch('[0-9a-f]{64}',digest) and key not in values
            values[key] = digest
        assert set(names)==set(values)|{'SHA256SUMS.txt'}
        for key,digest in values.items():
            with z.open(key) as f:
                assert hashlib.file_digest(f,'sha256').hexdigest()==digest,key
        size = sum(i.file_size for i in z.infolist())
        print('Verified CRC/SHA-256:',len(values),'records;',size,'uncompressed bytes')
        read = lambda key: json.loads(z.read(key))
        summary = read('scan-summary.json')
        assert summary['unreviewed_findings']==0 and summary['desktop_verified'] is False
        assert b'Chained fixup imports are not supported' in z.read('baseline/stage1-kernel41-prelink.log')
        kernels = {}
        runs = summary['runs']
        assert {f'r{i}' for i in range(14,24)}<=runs.keys()
        assert not summary['device_qualified'] and runs['r23']['exit']==0
        for rid,d in sorted(runs.items()):
            base = f'phase2/{rid}/'
            assert int(z.read(f'logs/prelink-{rid}.rc'))==d['exit']
            if d['exit']!=0:
                assert d.get('undefined_count') is None or d.get('state')!='linked'
                print(rid,'FAILED exit',d['exit'],'link',d.get('state'),'undefined',d.get('undefined_count'))
                continue
            a = read(base+'audit.json')
            link = read(base+'native/link.json')
            assert link['state']=='linked' and link['undefined_count']==link['nm_undefined_count']==0
            assert read(base+'native/chained-imports.json')['imports_count']==0
            assert not z.read(base+'native/undefined.txt')
            assert a['collection_imports']==a['unresolved_references']==a['stubbed_functions']==0
            assert not a['runtime_qualified'] and not a['loadable'] and a['conflicts']==0
            assert a['archive_stages']==13 and a['driver_providers']==35
            pre = read(base+('kernel.json' if rid in ('r14','r15') else 'native/prelink.json'))
            assert pre['format']=='MH_FILESET' and not pre['allow_missing'] and not pre['stubbed'] and not pre['missing']
            assert pre['candidate_sha256']==d['candidate_sha256']==a['prelink_sha256']
            assert pre['inputs']['native_sha256']==a['native_sha256']
            kernels[a['prelink_sha256']] = rid+'-fileset'
            kernels[a['native_sha256']] = rid+'-native'
            if int(rid[1:])>=19:
                loader = read(base+'native/loader.json')
                assert loader['loader_parser_passed'] and not loader['mixed_abi_warnings']
                assert a['native_abi_matches_collection'] and not a['object_outlier_sample']
                assert a['nlist']['undefined']==a['nlist']['chained_imports']==0
                assert a['fileset_entries']==len(read(base+'native/prelink-audit.json')['fileset_entries'])
                assert a['nlist']['strong_providers']==35
            print(rid,'kernel/prelink OK',a['fileset_entries'],'entries',a['closure'],'closure; ABI matches',
                  a['native_abi_matches_collection'],'logs',d['diagnostics'])
        assert set(summary['screenshots'])=={k for k in names if k.endswith('.png')}
        for k,v in summary['screenshots'].items():
            assert v['sha256']==values[k]
        reviews = [k for k in names if re.fullmatch(r'logs/armvirt-console-review-[0-9]+\.json',k)
                   and int(z.read(k.replace('.json','.rc')))==0]
        review = read(sorted(reviews)[-1])
        observed = set()
        for key in sorted(k for k in names if re.fullmatch('phase2/boot/b[0-9]+/inputs.json',k)):
            base = key[:-len('inputs.json')]
            settings = read(key)
            seq = base.split('/')[-2][1:]
            assert not settings['system_volume'] and not settings['data_volume']
            digest = settings['hashes']['EFI/UniXNU/Payloads/kernel.macho']
            assert digest in kernels,(key,digest)
            uart = z.read(base+'uart.log')
            b = 'b'+seq
            observed.add(b)
            info = review[b]
            assert info['kernel_sha256']==digest and not info['desktop']
            assert info['uart_bytes']==len(uart)
            assert info['loader_handoff']==(b'inputs validated; exiting boot services' in uart)
            assert int(z.read(f'logs/armvirt-boot-{seq}.rc'))==info['exit']
            stage = 'no handoff'
            if b'inputs validated; exiting boot services' in uart:
                stage = 'UEFI handoff'
            if base+'progress.log' in names:
                lines = z.read(base+'progress.log').decode(errors='replace').splitlines()
                if lines:
                    stage += ' / '+lines[-1][:98]
            if info.get('status')=='capture-failed-before-handoff':
                assert b'Enable PNG support with libpng for screendump' in z.read(f'logs/armvirt-boot-{seq}.log')
                assert info['exit']!=0 and not info['loader_handoff']
                stage += ' / PNG capture failed'
            elif int(seq)>=22 or base+'result.json' in names:
                result = read(base+'result.json')
                assert result['exit']==info['exit']!=0 and result['kernel_sha256']==digest
                assert result['firmware_handoff']==info['loader_handoff']
                assert result['status']==info['status']
                assert not any(result[k] for k in ('desktop_verified','tablet_qualified','system_volume','data_volume'))
                if result['status']=='waiting-for-profile-root':
                    board = read(f"phase2/{info['run']}/native/status.json")['board']
                    uuid = board['root']['os_volume_uuid']
                    assert uuid==settings['root_match']==info['expected_volume_uuid']==result['requested_os_uuid']
                    messages = z.read(base+'messages.log')
                    assert b'load: com.apple.filesystems.apfs' in messages and b'MACH Reboot' not in messages
                    assert any(b'Waiting on' in line and b'IOMedia' in line and uuid.encode() in line
                               for line in messages.splitlines())
                    assert result['task'].endswith('calling setconf') and result['exit']==4
                    assert info['skywalk_mask_passed'] and int(result['panic']['caller'],16)==0
                    count = settings['hardware']['cpus']
                    online = sorted(set(int(i) for i in re.findall(rb'arm_cpu_init\(\): cpu (\d+) online', messages)))
                    assert online==info['cpus_online']==list(range(1,count)), (b,count,online)
                    assert info['irq_cpus']==list(range(count))
                    assert settings['hardware']['ufs'] is False
                    assert settings['config'].find('pipa-battery=0 pipa-thermal=0')>=0
                    assert b'Skywalk: memcmp mask ... PASSED' in messages
                    assert base+'last.png' in summary['screenshots']
                    stage+=f' / {count} vCPU'
                stage += ' / '+result['status']
            elif 'native_xnu_format' in info:
                stage += ' / kernel panic'
            if info['skywalk_mask_passed']:
                stage += ' / Skywalk mask passed'
            print(b, kernels[digest],stage)
        for b in sorted(review.keys()-observed):
            info = review[b]
            assert info['status']=='emulator-setup-failed-vvfat' and info['exit']!=0
            assert info['kernel_sha256'] in kernels and not info['loader_handoff'] and not info['desktop']
            assert b"Unknown protocol 'fat'" in z.read(f'logs/armvirt-boot-{b[1:]}.log')
            print(b,'emulator setup failed before boot / VVFAT')
        cases = {'b'+k.split('-')[-1][:-3] for k in names if re.fullmatch(r'logs/armvirt-boot-[0-9]+\.rc',k)}
        assert cases==review.keys() and {f'b{i:02d}' for i in range(1,33)}<=observed
        assert review['b29']['status']=='waiting-for-profile-root'
        if 'b46' in review:
            for a,b in (('b37','b38'),('b44','b45')):
                orig,patched = [read('phase2/boot/'+k+'/inputs.json') for k in (a,b)]
                assert orig['config']==patched['config'] and orig['timeout']==patched['timeout']
                assert {k for k in orig['hashes'] if orig['hashes'][k]!=patched['hashes'][k]}=={
                    'qemu-system-aarch64','EFI/UniXNU/Payloads/kernel.macho.adt'}
                assert orig['hardware']['timer_hz']==patched['hardware']['timer_hz']==62500000
                assert orig['hardware']['cpus']==patched['hardware']['cpus']==2
                print('Interleaving comparison',a,review[a]['status'],b,review[b]['status'])
            assert {k['vcpus'] for k in review.values() if k.get('status')=='waiting-for-profile-root'}=={1,2,4,8}
        print('Content',dict(Counter(PurePosixPath(k).suffix for k in names)))
        print('No macOS desktop or tablet operation is certified by this check.')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--sha256')
    options = parser.parse_args()
    check(options.archive,options.sha256)

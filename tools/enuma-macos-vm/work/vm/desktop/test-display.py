"""Check guest-only scale overrides against the untouched board defaults and boot evidence."""
import json, runpy, tomllib
from pathlib import Path
root=Path.home()/'lab'
assert __debug__ and root.resolve()==Path('/home/ubuntu/lab')
api=runpy.run_path(str(root/'tools/desktop-probe.py'))
board=tomllib.loads((root/'vm-device/board.toml').read_text())
args=board['os_overrides']['macos-27.3-26C5035r']['payload']['kernel_args']
original=args.copy()
options=api['display_options']
before=options(args)
assert 'offline-legacy-unit-scale=2' in before
for run in ['b57','b58']:
    cfg=json.loads((root/'boot'/run/'inputs.json').read_text())['config']
    entry=tomllib.loads(cfg)['entry'][0]['args'].split()
    assert before==entry[-len(before):]
    print(run,'current arguments reproduce board defaults')
for scale in (1,2,3):
    after=options(args,scale)
    assert after==[f'offline-legacy-unit-scale={scale}' if x=='offline-legacy-unit-scale=2' else x for x in before]
    print('OK',scale,'only scale may differ')
for params,s in [(args,0),(args,4),(args+['offline-legacy-unit-scale=1'],1),
                 ([x for x in args if 'unit-scale=' not in x],1),
                 ([x for x in args if 'offline-hid-input=' not in x],1)]:
    try:options(params,s)
    except ValueError:continue
    raise AssertionError((params,s))
assert args==original
print('Rejected 5 invalid configurations. Original board arguments unchanged.')
fileset=json.loads((root/'logs/r27/native/prelink-audit.json').read_text())['fileset_entries']
simulator=api['simulator_options']
assert simulator(args,fileset)==['acm_fastsim=1']
for arguments,entries in [(args,[]),(args,fileset+['com.apple.driver.AppleSEPManager']),
                          (args+['acm_fastsim=1'],fileset),([],fileset)]:
    try:simulator(arguments,entries)
    except ValueError:continue
    raise AssertionError('Unexpected virtual platform')
assert args==original
print('VM profile and audited R27 agree. Rejected 4 incompatible combinations.')

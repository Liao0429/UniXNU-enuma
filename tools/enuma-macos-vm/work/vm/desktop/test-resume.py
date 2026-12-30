"""Read-only tests for per-VM profile continuity and safe evidence filtering."""
from vm_media import check_source_profile,private_platform_tokens,screen_text,stage_report,lab,document
from vm_overlay import source
assert __debug__ and lab.resolve()==lab
for case in [(None,True,True),('b55',False,False),('b60',True,True)]:
    check_source_profile(*case)
for case in [('b55',False,True),('b55',True,False),('b60',False,True),('b60',True,False),
             ('b60',False,False),('../b60',True,True),('b59',True,True),('b59',False,True)]:
    try:check_source_profile(*case)
    except ValueError:continue
    raise AssertionError('Changed machine accepted')
if (lab/'boot/b60/control.sock').is_socket():
    try:source('b60',document(lab/'fixtures/data-02/audit.json'))
    except AssertionError:print('Active store rejected.')
    else:raise AssertionError('Attempted access to a live store')
tokens=private_platform_tokens(['b60'])
assert len(tokens)>=4 and not private_platform_tokens(['b57','b58','b59'])
for sensitive in tokens:
    for value in (sensitive,sensitive.upper()):
        try:screen_text(b'test '+value+b' end',tokens)
        except ValueError:continue
        raise AssertionError('Missing export filter')
print('Profile checks and identifier export filter passed.')
folder=lab/'boot/b57'
r=stage_report(lambda k:(folder/k).read_text(errors='replace') if (folder/k).is_file() else '',folder)
assert r['WindowServer'] and r['loginwindow'] and r['launchd'] and not r['Setup Assistant']
print('Boot log recovered beyond 128 KiB message buffer.')

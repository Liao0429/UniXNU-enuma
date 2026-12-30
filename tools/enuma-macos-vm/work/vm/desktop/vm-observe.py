"""Read-only telemetry for the test VM. No general memory access or interactive monitor."""
from pathlib import Path
import hashlib,json,re,runpy,socket,subprocess,sys,time
lab=Path.home()/'lab'
target=sys.argv[1]
assert re.fullmatch(r'b\d+',target)
out=lab/'boot'/target
api=runpy.run_path(str(lab/'tools/desktop-probe.py'))
qmp=api['qmp']
def sync(f):
    values=json.loads(f.read_text())
    return values
rev=sys.argv[2]
assert re.fullmatch('r[0-9]+',rev)
proof=sync(lab/'logs'/rev/'native/prelink.json')
assert sync(out/'inputs.json')['hashes']['EFI/UniXNU/Payloads/kernel.macho']==proof['candidate_sha256']
native=Path(proof['native'])
assert api['digest'](native)==proof['inputs']['native_sha256']
layout=proof['statistics']['segment_layout']['__DATA']
old,new,size=(int(layout[x],16) for x in ('old','new','size'))
telemetry={}
for field in ('native_virtio_verified_devices native_virtio_integrity_failures native_virtio_read_requests native_virtio_read_failures native_data_store_stage native_data_store_failures native_data_persist_state native_data_persist_header native_ram_block_ready native_legacy_stage native_legacy_surface_found native_legacy_transfer_calls native_legacy_start_result native_legacy_client_calls native_legacy_gop_width native_legacy_gop_height native_hid_stage native_virtio_input_devices native_virtio_input_events native_virtio_input_failures enuma_vm_hid_reports enuma_vm_hid_errors').split():
    telemetry['_'+field]=4
for field in 'native_virtio_verified_blocks native_data_store_reads native_data_store_writes native_data_store_bytes native_data_store_flushes native_ram_block_reads native_ram_block_bytes'.split():
    telemetry['_'+field]=8
for field in ('registration_calls dt_attached unit_scale_status unit_scale_calls chosen_scale chosen_rotation '
              'pm_stage pm_calls pm_callbacks pm_ordinal pm_status client_pid client_type client_status '
              'swap_validation_calls swap_validation_result swap_validation_reason transfer_status '
              'retirement_calls presented_generation retired_frames prepare_calls prepare_failures').split():
    telemetry['_native_legacy_'+field]=4
telemetry['_native_legacy_transfer_bytes']=8
# IOPlatformExpert.cpp exposes a bool. Do not inspect device identifiers.
telemetry['_gIOPlatformUUIDAndSerialDone']=1
for field in ('swap_accepted_count swap_rejected_count rej_reason frame_count').split():
    telemetry['_native_legacy_'+field]=4
# Fixed-size fields only, declared in the VM's LegacyDisplayProbe.cpp.
telemetry.update({'__ZL14swapEventCount':4,'__ZL7vsyncHz':4,'__ZL11vsyncEvents':48})
symbols={}
for field in ('native_data_persist_loaded native_data_persist_present native_data_persist_errors '
              'native_data_io_read_bytes native_data_io_write_bytes native_data_flushes').split():
    telemetry['_'+field]=8
for row in subprocess.check_output(['llvm-nm','-nm',native],text=True).splitlines():
    fields=row.split()
    if len(fields)<4 or fields[-1] not in telemetry or not fields[1].startswith('(__DATA,'):continue
    key=fields[-1]
    off=int(fields[0],16)-old
    assert 0<=off<=size-telemetry[key] and key not in symbols
    symbols[key]=new+off
for local,public in [('__ZL14swapEventCount','_display_swaps'),('__ZL7vsyncHz','_vsync_hz')]:
    if local in symbols:
        symbols[public]=symbols.pop(local)
        telemetry[public]=telemetry.pop(local)
if '__ZL11vsyncEvents' in symbols:
    base=symbols.pop('__ZL11vsyncEvents')
    assert telemetry.pop('__ZL11vsyncEvents')==6*8
    for i,name in enumerate(['arms','sent','idle','late','starts','refresh']):
        key='_vsync_'+name
        symbols[key]=base+8*i
        telemetry[key]=8
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(10)
    client.connect(str(out/'control.sock'))
    with client.makefile('rwb',buffering=0) as s:
        json.loads(s.readline())
        qmp(s,'qmp_capabilities')
        report=dict(utc=time.strftime('%FT%TZ',time.gmtime()),state=qmp(s,'query-status'),media={},counters={})
        for dev in qmp(s,'query-blockstats'):
            if dev.get('device') in ('mediaOS','mediaSystemOS','mediaApp','store'):
                report['media'][dev['device']]={k:v for k,v in dev['stats'].items() if k in ('rd_bytes','wr_bytes','rd_operations','wr_operations','flush_operations','failed_rd_operations','failed_wr_operations')}
        # A guest transition to EL0 may temporarily unmap kernel counters.
        # Retry only missing fields, never infer zero or pause a live VM.
        start=time.monotonic()
        for attempt in range(6):
            for name,address in sorted(symbols.items()):
                if name[1:] in report['counters']:continue
                n=telemetry[name]
                result=qmp(s,'human-monitor-command',**{'command-line':f'x /{n}xb 0x{address:x}'})
                raw=bytes(int(x,16) for x in re.findall(r'\b0x([0-9a-fA-F]{2})\b',result))
                if len(raw)==n:report['counters'][name[1:]]=int.from_bytes(raw,'little')
            if len(report['counters'])==len(symbols):break
            time.sleep(0.035)
        report['interval_ms']=round((time.monotonic()-start)*1000)
        report['unread']=sorted(k[1:] for k in symbols if k[1:] not in report['counters'])
        report['unsymbolized']=sorted(k[1:] for k in telemetry if k not in symbols)
        if '--screen' in sys.argv:
            api['screenshot'](s,out/('interaction-observe-'+str(time.time_ns())+'.png'))
with (out/('telemetry-'+str(time.time_ns())+'.json')).open('x') as f:json.dump(report,f,indent=2)
print(target,report['utc'],report['state']['status'],'read/write MiB',[(k,v['rd_bytes']>>20,v['wr_bytes']>>20) for k,v in report['media'].items()])
print(' '.join(k.removeprefix('native_')+'='+str(v) for k,v in report['counters'].items()))

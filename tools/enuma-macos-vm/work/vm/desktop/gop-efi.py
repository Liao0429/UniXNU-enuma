"""Build the virtual-display variant of the same loader. Leave the baseline and DarwinBoot intact."""
from pathlib import Path
import difflib,hashlib,os,re,shutil,subprocess,sys
lab=Path.home()/'lab'
arm=Path.home()/'tools/armvirt'
core=Path.home()/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
baseline=Path.home()/'phase2/uefi'
dest=lab/'probes'/sys.argv[1]
assert __debug__ and lab==Path('/home/ubuntu/lab') and dest.resolve().parent==lab/'probes' and re.fullmatch(r'gop-\d+',dest.name)
dest.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
name='package/UniXNUPkg/Library/UniXNULib/Ui.c'
assert sha(core/name)==sha(baseline/name)=='f0a02272caa05786ef4c8deb1705d183c103482663b27ca5dd6a881e704c96e8'
shutil.copytree(core/'package',dest/'package',symlinks=True)
file=dest/name
old=file.read_text()
entry='VOID\nUniXNUUiInit ('
point='      Ui->Mode   = UniXNUUiGraphics;'
assert old.count(entry)==1 and old.count(point)==1 and file.resolve()==file and file.stat().st_nlink==1
new=old.replace(entry,(lab/'tools/gop-select.inc').read_text()+'\n\n'+entry).replace(point,'      EnumaGuestMode (Ui->Gop);\n'+point)
print(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),n=2)))
file.write_text(new)
env=dict(os.environ,UNIXNU_EDK2=str(arm/'mu'),PATH=f'{arm}/root/usr/bin:/usr/lib/llvm-18/bin:'+os.environ['PATH'],
         CLANG_BIN='/usr/lib/llvm-18/bin/',JOBS='4',PYTHONDONTWRITEBYTECODE='1')
subprocess.run(['bash','package/build.sh'],cwd=dest,env=env,check=True)
loader='package/Build/Out/AARCH64-DEBUG/UniXNU.efi'
boot='build/DarwinBoot/DEBUG_CLANGPDB/AARCH64/DarwinBoot.efi'
(dest/boot).parent.mkdir(parents=True)
os.link(baseline/boot,dest/boot)
assert sha(dest/boot)==sha(baseline/boot) and sha(dest/loader)!=sha(baseline/loader)
print('GOP loader',sha(dest/loader),'unchanged DarwinBoot',sha(dest/boot))

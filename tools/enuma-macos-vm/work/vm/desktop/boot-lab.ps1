param([switch]$Create,[int]$MemoryMiB=14336)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$root='D:\UniXNU-enuma-VM-20261230'
$child=Join-Path $root 'enuma-lab.qcow2'
$qemu=Join-Path $pwd 'qemu\qemu-system-x86_64.exe'
$img=Join-Path $pwd 'qemu\qemu-img.exe'
$base=(Resolve-Path -LiteralPath 'build.qcow2').Path
$logs=(Resolve-Path -LiteralPath '..\..\outputs-desktop\host').Path
if ($MemoryMiB -lt 10240 -or $MemoryMiB -gt 18432) {throw 'Unexpected VM RAM'}
if ((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory -lt (4096+$MemoryMiB)*1024) {throw 'Not enough host RAM'}
if ((Get-NetTCPConnection -LocalPort 22857 -ErrorAction SilentlyContinue | Where-Object State -eq Listen)) {throw 'SSH port already occupied'}
if ($Create) {
    if (Test-Path -LiteralPath $root) { throw 'Use a new isolated path' }
    if ((Get-Volume -DriveLetter D).SizeRemaining -lt 208GB) {throw 'Insufficient free space on drive D'}
    $null=New-Item -ItemType Directory -Path $root
    & $img create -f qcow2 -F qcow2 -b $base $child 192G
    if ($LASTEXITCODE -ne 0) {throw 'Creating isolated guest failed'}
}
$metadata=& $img info --output=json --backing-chain $child
if ($LASTEXITCODE -ne 0) {throw 'Cannot verify disk metadata'}
$m=$metadata -join [Environment]::NewLine|ConvertFrom-Json
if ($m.Count -ne 3 -or $m[0].'virtual-size' -ne 192GB -or $m[0].'full-backing-filename' -ne $base -or $m[1].'virtual-size' -ne 64GB -or $m[0].'dirty-flag') {throw 'Unexpected disk chain'}
$tag=Get-Date -Format 'yyyyMMdd-HHmmss'
[IO.File]::WriteAllLines((Join-Path $logs "disks-$tag.json"),[string[]]$metadata,[Text.UTF8Encoding]::new($false))
$vmargs=@(
  '-name','enuma-desktop-build','-accel','whpx','-M','pc','-smp','8,sockets=1,cores=8,threads=1','-m',"$MemoryMiB",
  '-drive',"file=$child,format=qcow2,if=virtio,discard=unmap",
  '-drive','file=seed.iso,format=raw,media=cdrom,readonly=on',
  '-device','virtio-rng-pci','-nic','user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:22857-:22',
  '-display','none','-monitor','none','-serial',"file:desktop/console-$tag.log",'-no-reboot'
)
$proc=Start-Process -FilePath $qemu -ArgumentList $vmargs -WorkingDirectory $pwd.Path -WindowStyle Hidden -RedirectStandardError "desktop/err-$tag.log" -RedirectStandardOutput "desktop/out-$tag.log" -PassThru
"PID $($proc.Id) $tag WHPX 8 vCPU $MemoryMiB MiB"

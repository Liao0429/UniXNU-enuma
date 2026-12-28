#!/usr/bin/env python3
"""Collect the generated candidate components, not the complete XNU link closure."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil


GROUPS = {
    "ufs": ("NativeUfs.o", "libShengUfs.a"),
    "ramblock": ("NativeRamBlock.o", "ramblock-bindings.o", "libRamBlock.a"),
    "keystore": ("NativeKeyStoreEvents.late.o", "EnumaKeyStoreProbe.o",
                 "libAppleKeyStoreState.a"),
    "arkv": ("kern_exec.o", "video_console.o", "EnumaDataArkv.o", "EnumaDataArk.o", "EnumaDataArkMetadata.o"),
    "ipc": ("ipc_kmsg.o",),
    "mach-msg": ("mach_msg.o",),
    "debug": ("debug.o",),
    "vm-fault": ("vm_fault.o",),
    "vm-apple-protect": ("vm_apple_protect.o",),
    "bsd-init": ("bsd_init.o",),
    "kdebug": ("kdebug.o",),
    "kern-exit": ("kern_exit.o",),
    "ubc": ("ubc_subr.o",),
    "vm-unix": ("vm_unix.o",),
    "oskext": ("OSKext.cpo",),
    "io-user-client": ("IOUserClient.cpo",),
    "io-memory-descriptor": ("IOMemoryDescriptor.cpo",),
    "iokit-bsd-init": ("IOKitBSDInit.cpo",),
    "pe-init": ("pe_init.o",),
    "sys-ulock": ("sys_ulock.o",),
    "kern-descrip": ("kern_descrip.o",),
    "bind-vfsops": ("bind_vfsops.o",),
    "bind-vnops": ("bind_vnops.o",),
    "vfs-lookup": ("vfs_lookup.o",),
    "vfs-attrlist": ("vfs_attrlist.o",),
    "vfs-syscalls": ("vfs_syscalls.o",),
    "kern-memorystatus": ("kern_memorystatus.o",),
    "vm-compressor": ("vm_compressor.o",),
    "vm-pageout": ("vm_pageout.o",),
    "vm-object": ("vm_object.o",),
    "sched-prim": ("sched_prim.o",),
    "tg-iso": ("thread_group.o", "coalition.o", "task.o"),
    "net-log": ("tcp_log.o", "udp_log.o", "uipc_socket.o"),
    "kern-trustcache": ("kern_trustcache.o",),
    "mac-base": ("mac_base.o",),
    "hvg-sysctl": ("hvg_sysctl.o",),
    "clock": ("clock.o",),
    "thread": ("thread.o",),
    "arm64-cpu": ("cpu.o",),
    "outside-mem": ("pmap.o", "pmap_data.o", "pmap_cs.o", "pmap_iommu.o",
                    "pmap_misc.o", "pmap_ppl_interface.o", "arm_vm_init.o",
                    "machine_routines.o", "sleh.o", "ipc_kobject.o"),
}


def build(output, groups):
    output.mkdir()
    files = []
    for group, names in GROUPS.items():
        for name, source in zip(names, groups[group], strict=True):
            target = output / name
            shutil.copyfile(source, target)
            files.append({"name": name, "sha256": hashlib.sha256(target.read_bytes()).hexdigest()})
    manifest = {"scope": "candidate-components", "link_closure_complete": False, "files": files}
    (output / "components.json").write_text(json.dumps(manifest, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    for group, names in GROUPS.items():
        parser.add_argument("--" + group, type=Path, nargs=len(names), required=True)
    args = parser.parse_args()
    build(args.output.resolve(), {group: getattr(args, group.replace("-", "_")) for group in GROUPS})


if __name__ == "__main__":
    main()

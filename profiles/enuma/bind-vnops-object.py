#!/usr/bin/env python3
"""Rebuild bsd/miscfs/bindfs/bind_vnops.o using native_reported_fsid() for va_fsid/va_fsid64.

Adapted from Kerfand-UniXNU-fuxi/patches/xnu/fuxi-bindfs-vol-uuid.patch (MIT/APSL-2.0).
"""

import argparse
import importlib.util
import os
from pathlib import Path


DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "bsd/miscfs/bindfs/bind_vnops.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("bind_vnops source anchor differs: " + old.splitlines()[0])
    return text.replace(old, new, 1)


def stage(text):
    text = replace_once(
        text,
        '#include "bindfs.h"\n',
        '#include "bindfs.h"\n\nextern fsid_t native_reported_fsid(mount_t mp);\n',
    )
    text = replace_once(
        text,
        "\t\t\t\tVATTR_RETURN(args->a_vap, va_fsid, vfs_statfs(vnode_mount(args->a_vp))->f_fsid.val[0]);\n",
        "\t\t\t\tVATTR_RETURN(args->a_vap, va_fsid, native_reported_fsid(vnode_mount(args->a_vp)).val[0]);\n",
    )
    text = replace_once(
        text,
        "\t\t\t\tVATTR_RETURN(args->a_vap, va_fsid64, vfs_statfs(vnode_mount(args->a_vp))->f_fsid);\n",
        "\t\t\t\tVATTR_RETURN(args->a_vap, va_fsid64, native_reported_fsid(vnode_mount(args->a_vp)));\n",
    )
    return text


def build(headers, output):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    kdebug = load("enuma_kdebug_object", DEVICE / "profiles/enuma/kdebug-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source = output / "bind_vnops.c"
    source.write_text(stage(SOURCE.read_text()))
    cwd, argv = kdebug.command(header_dir, source, output / "bind_vnops.o")
    argv.extend(("-Wno-cast-align", "-iquote", str(header_dir / "source/bsd/miscfs/bindfs")))
    env = dict(os.environ)
    for name in ("CCC_OVERRIDE_OPTIONS", "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH",
                 "OBJC_INCLUDE_PATH", "SDKROOT", "IPHONEOS_DEPLOYMENT_TARGET",
                 "MACOSX_DEPLOYMENT_TARGET"):
        env.pop(name, None)
    env["LC_ALL"] = "C"
    core.run(argv, cwd=cwd, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headers", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.headers.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()

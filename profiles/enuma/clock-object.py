#!/usr/bin/env python3
"""Rebuild osfmk/kern/clock.c with weak enuma_timebase_info_compat hook."""

import argparse
import importlib.util
import os
from pathlib import Path


DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "osfmk/kern/clock.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stage(text):
    anchor = """\tclock_timebase_info(&info);

\tcopyout((void *)&info, out_info_addr, sizeof(info));"""
    if text.count(anchor) != 1:
        raise ValueError("clock.c mach_timebase_info_trap anchor differs")
    replacement = """\tclock_timebase_info(&info);
\tif (enuma_timebase_info_compat != NULL) {
\t\tenuma_timebase_info_compat(&info);
\t}

\tcopyout((void *)&info, out_info_addr, sizeof(info));"""
    decl_anchor = "kern_return_t\nmach_timebase_info_trap("
    if text.count(decl_anchor) != 1:
        raise ValueError("clock.c decl anchor differs")
    text = text.replace(decl_anchor,
                        "__attribute__((weak)) void enuma_timebase_info_compat(mach_timebase_info_t info) { (void)info; }\n\n" + decl_anchor, 1)
    return text.replace(anchor, replacement, 1)


def build(headers, output):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    ipc = load("enuma_ipc_object", DEVICE / "profiles/enuma/ipc-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source = output / "clock.c"
    source.write_text(stage(SOURCE.read_text()))
    cwd, argv = ipc.command(header_dir, source, output / "clock.o")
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

#!/usr/bin/env python3
"""Rebuild osfmk/vm/vm_pageout.o with 4 KiB-scaled free-page reserve/min/target limits.

Fixes Wave 1 #36/#37:
On !XNU_TARGET_OS_OSX with PAGE_SHIFT == 12 (4 KiB pages), XNU 10063's hardcoded
16 KiB-calibrated limits (100/28/1500/2000 pages) shrink to only 512 KiB / 6 MiB / 8 MiB,
causing instant pageout/compressor thrash bursts on 1080p video or 16 MiB Metal BO allocations.
Scale them 4x to 400 / 112 / 6000 / 8000 pages on 4 KiB kernels.
"""

import argparse
import importlib.util
import os
from pathlib import Path


DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "osfmk/vm/vm_pageout.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("vm_pageout source anchor differs: " + old.splitlines()[0])
    return text.replace(old, new, 1)


def stage(text):
    text = replace_once(
        text,
        "#if !XNU_TARGET_OS_OSX\n"
        "#define VM_PAGE_FREE_RESERVED_LIMIT     100\n"
        "#define VM_PAGE_FREE_MIN_LIMIT          1500\n"
        "#define VM_PAGE_FREE_TARGET_LIMIT       2000\n",
        "#if !XNU_TARGET_OS_OSX\n"
        "#if !defined(__ARM_16K_PG__)\n"
        "/* enuma (#36/#37): scale 16 KiB-calibrated free-page limits 4x for 4 KiB kernels. */\n"
        "#define VM_PAGE_FREE_RESERVED_LIMIT     400\n"
        "#define VM_PAGE_FREE_MIN_LIMIT          6000\n"
        "#define VM_PAGE_FREE_TARGET_LIMIT       8000\n"
        "#ifdef COMPRESSOR_FREE_RESERVED_LIMIT\n"
        "#undef COMPRESSOR_FREE_RESERVED_LIMIT\n"
        "#define COMPRESSOR_FREE_RESERVED_LIMIT  112\n"
        "#endif\n"
        "#else\n"
        "#define VM_PAGE_FREE_RESERVED_LIMIT     100\n"
        "#define VM_PAGE_FREE_MIN_LIMIT          1500\n"
        "#define VM_PAGE_FREE_TARGET_LIMIT       2000\n"
        "#endif\n",
    )
    return text


def build(headers, output):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    ipc = load("enuma_ipc_object", DEVICE / "profiles/enuma/ipc-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source = output / "vm_pageout.c"
    source.write_text(stage(SOURCE.read_text()))
    cwd, argv = ipc.command(header_dir, source, output / "vm_pageout.o")
    argv.extend(("-iquote", str(header_dir / "source/osfmk/vm")))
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

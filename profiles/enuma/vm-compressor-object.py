#!/usr/bin/env python3
"""Rebuild osfmk/vm/vm_compressor.o calibrated for enuma's 4 KiB pages and ~7.2 GiB DRAM.

Fixes Wave 1 #36/#37:
1. Scale compressor_thrashing_threshold_per_10msecs (50 -> 200) and
   compressor_thrashing_min_per_10msecs (20 -> 80) when PAGE_SHIFT == 12 so 4 KiB
   kernels match the 16 KiB real-hardware byte throughput (80 / 32 MiB/s) instead of
   triggering false JETSAM_REASON_MEMORY_VMCOMPRESSOR_THRASHING (code=0xb) on video switch.
2. In vm_compressor_set_size() (STARTUP_SUB_KMEM, runs BEFORE ml_adopt_outside_memory()
   in STARTUP_SUB_EARLY_BOOT), include the adopted outside-memory span
   (arm_vm_outside_end - arm_vm_outside_base) in effective_max_mem so the compressor pool
   is sized for ~7.2 GiB rather than being permanently locked to the 2.66 GiB bootstrap window.
"""

import argparse
import importlib.util
import os
from pathlib import Path


DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "osfmk/vm/vm_compressor.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("vm_compressor source anchor differs: " + old.splitlines()[0])
    return text.replace(old, new, 1)


def stage(text):
    text = replace_once(
        text,
        "\tif (compressor_pool_max_size > max_mem) {\n"
        "\t\tcompressor_pool_max_size = max_mem;\n"
        "\t}\n"
        "\n"
        "\tif (vm_compression_limit == 0) {\n"
        "\t\tcompressor_pool_size = max_mem;\n"
        "\t}\n",
        "\t/* enuma (#36/#37): vm_compressor_set_size() runs in STARTUP_SUB_KMEM before\n"
        "\t * ml_adopt_outside_memory() (STARTUP_SUB_EARLY_BOOT). Account for outside DRAM\n"
        "\t * already discovered in arm_vm_init() so the pool tracks full RAM (~7.2 GiB). */\n"
        "\textern pmap_paddr_t arm_vm_outside_base, arm_vm_outside_end;\n"
        "\tuint64_t effective_max_mem = max_mem;\n"
        "\tif (arm_vm_outside_end > arm_vm_outside_base) {\n"
        "\t\tconst uint64_t outside_span = (uint64_t)(arm_vm_outside_end - arm_vm_outside_base);\n"
        "\t\tif (outside_span <= (16ULL * 1024ULL * 1024ULL * 1024ULL)) {\n"
        "\t\t\teffective_max_mem += outside_span;\n"
        "\t\t}\n"
        "\t}\n"
        "\tif (compressor_pool_max_size > effective_max_mem) {\n"
        "\t\tcompressor_pool_max_size = effective_max_mem;\n"
        "\t}\n"
        "\n"
        "\tif (vm_compression_limit == 0) {\n"
        "\t\tcompressor_pool_size = effective_max_mem;\n"
        "\t}\n",
    )
    text = replace_once(
        text,
        "uint32_t compressor_thrashing_threshold_per_10msecs = 50;\n"
        "uint32_t compressor_thrashing_min_per_10msecs = 20;\n",
        "/* enuma (#36/#37): scale 16 KiB-calibrated page counts by 4x on 4 KiB kernels. */\n"
        "#if !defined(__ARM_16K_PG__)\n"
        "uint32_t compressor_thrashing_threshold_per_10msecs = 200;\n"
        "uint32_t compressor_thrashing_min_per_10msecs = 80;\n"
        "#else\n"
        "uint32_t compressor_thrashing_threshold_per_10msecs = 50;\n"
        "uint32_t compressor_thrashing_min_per_10msecs = 20;\n"
        "#endif\n",
    )
    return text


def build(headers, output):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    ipc = load("enuma_ipc_object", DEVICE / "profiles/enuma/ipc-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source = output / "vm_compressor.c"
    source.write_text(stage(SOURCE.read_text()))
    cwd, argv = ipc.command(header_dir, source, output / "vm_compressor.o")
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

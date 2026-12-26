#!/usr/bin/env python3
"""Rebuild candidate vm_apple_protect.o with the reference decrypt-err fix."""

import argparse
import importlib.util
import os
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "osfmk/vm/vm_apple_protect.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("VM apple_protect source anchor differs: " + old.splitlines()[0])
    return text.replace(old, new, 1)


def stage(text, diag_level=1):
    if diag_level == 0:
        return replace_once(text,
            "\t\tif (ret) {\n"
            "\t\t\t/*\n"
            "\t\t\t * Decryption failed.  Abort the fault.\n"
            "\t\t\t */\n"
            "\t\t\tretval = KERN_ABORTED;\n"
            "\t\t}\n",
            "\t\tif (ret) {\n"
            "\t\t\t/*\n"
            "\t\t\t * Decryption failed.  Honor KERN_MEMORY_ERROR as a fatal fault\n"
            "\t\t\t * (SIGBUS) instead of entering an infinite KERN_ABORTED retry loop.\n"
            "\t\t\t */\n"
            "\t\t\tretval = (ret == KERN_MEMORY_ERROR) ? KERN_MEMORY_ERROR : KERN_ABORTED;\n"
            "\t\t}\n")
    text = replace_once(text,
        "int apple_protect_pager_data_request_debug = 0;\n",
        "int apple_protect_pager_data_request_debug = 0;\n"
        "static uint64_t enuma_ap_req_no = 0ULL;\n"
        "static uint64_t enuma_ap_setup_no = 0ULL;\n")
    text = replace_once(text,
        "\tint                     ret;\n",
        "\tint                     ret;\n"
        "\tuint64_t                enuma_dbg_n;\n")
    text = replace_once(text,
        "\tpager = apple_protect_pager_lookup(mem_obj);\n"
        "\tassert(pager->is_ready);\n"
        "\tassert(os_ref_get_count_raw(&pager->ap_pgr_hdr_ref) > 1); /* pager is alive and mapped */\n",
        "\tpager = apple_protect_pager_lookup(mem_obj);\n"
        "\tassert(pager->is_ready);\n"
        "\tassert(os_ref_get_count_raw(&pager->ap_pgr_hdr_ref) > 1); /* pager is alive and mapped */\n"
        "\tenuma_dbg_n = __atomic_fetch_add(&enuma_ap_req_no, 1ULL, __ATOMIC_RELAXED);\n"
        "\tif (enuma_dbg_n < 40ULL) {\n"
        "\t\tprintf(\"enuma-ap: req#%llu mem=0x%llx off=0x%llx len=0x%x bo=0x%llx cbo=0x%llx cs=0x%llx ce=0x%llx cb=0x%llx ops=0x%llx\\n\",\n"
        "\t\t    (unsigned long long)enuma_dbg_n,\n"
        "\t\t    (unsigned long long)(uintptr_t)mem_obj,\n"
        "\t\t    (unsigned long long)offset, (unsigned int)length,\n"
        "\t\t    (unsigned long long)pager->backing_offset,\n"
        "\t\t    (unsigned long long)pager->crypto_backing_offset,\n"
        "\t\t    (unsigned long long)pager->crypto_start,\n"
        "\t\t    (unsigned long long)pager->crypto_end,\n"
        "\t\t    (unsigned long long)(uintptr_t)pager->crypt_info->page_decrypt,\n"
        "\t\t    (unsigned long long)(uintptr_t)pager->crypt_info->crypt_ops);\n"
        "\t}\n")
    text = replace_once(text,
        "\t\t    offset_in_page += 4096) {\n"
        "\t\t\tif (offset + cur_offset + offset_in_page <\n",
        "\t\t    offset_in_page += 4096) {\n"
        "\t\t\tif (enuma_dbg_n < 24ULL) {\n"
        "\t\t\t\tconst vm_offset_t enuma_page_off =\n"
        "\t\t\t\t    offset + cur_offset + offset_in_page;\n"
        "\t\t\t\tprintf(\"enuma-ap: pg#%llu off=0x%llx cs=0x%llx ce=0x%llx in=%d\\n\",\n"
        "\t\t\t\t    (unsigned long long)enuma_dbg_n,\n"
        "\t\t\t\t    (unsigned long long)enuma_page_off,\n"
        "\t\t\t\t    (unsigned long long)pager->crypto_start,\n"
        "\t\t\t\t    (unsigned long long)pager->crypto_end,\n"
        "\t\t\t\t    (enuma_page_off >= pager->crypto_start &&\n"
        "\t\t\t\t    enuma_page_off < pager->crypto_end) ? 1 : 0);\n"
        "\t\t\t}\n"
        "\t\t\tif (offset + cur_offset + offset_in_page <\n")
    text = replace_once(text,
        "\t\t\t\tpager->crypt_info->crypt_ops);\n"
        "\n"
        "\t\t\tif (apple_protect_pager_data_request_debug) {\n",
        "\t\t\t\tpager->crypt_info->crypt_ops);\n"
        "\t\t\tif (enuma_dbg_n < 24ULL) {\n"
        "\t\t\t\tprintf(\"enuma-ap: dec#%llu ret=%d\\n\",\n"
        "\t\t\t\t    (unsigned long long)enuma_dbg_n, ret);\n"
        "\t\t\t}\n"
        "\n"
        "\t\t\tif (apple_protect_pager_data_request_debug) {\n")
    text = replace_once(text,
        "\t\tif (ret) {\n"
        "\t\t\t/*\n"
        "\t\t\t * Decryption failed.  Abort the fault.\n"
        "\t\t\t */\n"
        "\t\t\tretval = KERN_ABORTED;\n"
        "\t\t}\n",
        "\t\tif (ret) {\n"
        "\t\t\t/*\n"
        "\t\t\t * Decryption failed.  Honor KERN_MEMORY_ERROR as a fatal fault\n"
        "\t\t\t * (SIGBUS) instead of entering an infinite KERN_ABORTED retry loop.\n"
        "\t\t\t */\n"
        "\t\t\tretval = (ret == KERN_MEMORY_ERROR) ? KERN_MEMORY_ERROR : KERN_ABORTED;\n"
        "\t\t}\n")
    text = replace_once(text,
        "\tapple_protect_pager_t   pager;\n"
        "\tstruct pager_crypt_info *old_crypt_info, *new_crypt_info;\n",
        "\tapple_protect_pager_t   pager;\n"
        "\tstruct pager_crypt_info *old_crypt_info, *new_crypt_info;\n"
        "\tuint64_t                enuma_sn;\n"
        "\n"
        "\tenuma_sn = __atomic_fetch_add(&enuma_ap_setup_no, 1ULL, __ATOMIC_RELAXED);\n"
        "\tif (enuma_sn < 96ULL) {\n"
        "\t\tprintf(\"enuma-ap: setup#%llu bo=0x%llx boff=0x%llx cbo=0x%llx cs=0x%llx ce=0x%llx cache=%d cb=0x%llx ops=0x%llx\\n\",\n"
        "\t\t    (unsigned long long)enuma_sn,\n"
        "\t\t    (unsigned long long)(uintptr_t)backing_object,\n"
        "\t\t    (unsigned long long)backing_offset,\n"
        "\t\t    (unsigned long long)crypto_backing_offset,\n"
        "\t\t    (unsigned long long)crypto_start,\n"
        "\t\t    (unsigned long long)crypto_end, (int)cache_pager,\n"
        "\t\t    (unsigned long long)(uintptr_t)crypt_info->page_decrypt,\n"
        "\t\t    (unsigned long long)(uintptr_t)crypt_info->crypt_ops);\n"
        "\t}\n")
    return text


def build(headers, output, diag_level=1):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    ipc = load("enuma_ipc_object", DEVICE / "profiles/enuma/ipc-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source = output / "vm_apple_protect.c"
    source.write_text(stage(SOURCE.read_text(), diag_level=diag_level))
    cwd, argv = ipc.command(header_dir, source, output / "vm_apple_protect.o")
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
    parser.add_argument("--diag-level", type=int, choices=(0, 1), default=1)
    args = parser.parse_args()
    build(args.headers.resolve(), args.output.resolve(), diag_level=args.diag_level)


if __name__ == "__main__":
    main()

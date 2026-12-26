#!/usr/bin/env python3
"""Rebuild the candidate's existing process-exit and USTACK observers."""

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess


DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "bsd/kern/kern_exit.c"
PATCH = DEVICE / "patches/xnu/enuma-pid1-observer.patch"
USTACK = DEVICE / "candidates/ustack-symbolize-20261128"
EVENTS = DEVICE / "candidates/crash-observe-20261127/proc-events.h"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("process exit source anchor differs: " + old.splitlines()[0])
    return text.replace(old, new, 1)


def stage(text):
    anchor = "#include <kern/enuma_pid1.h>\n"
    text = replace_once(
        text,
        anchor,
        anchor
        + "#include <kern/clock.h>\n"
        + "#include <mach/arm/thread_status.h>\n"
        + '#include "proc-events.h"\n',
    )
    anchor = "void\nproc_prepareexit(proc_t p, int rv, boolean_t perf_notify)\n{\n"
    prefix = (
        "#ifndef ENUMA_DIAG_LEVEL\n"
        "#define ENUMA_DIAG_LEVEL 2\n"
        "#endif\n"
        '#include "once-report.inc"\n'
        "#if ENUMA_DIAG_LEVEL >= 2\n"
        '#include "ustack.inc"\n'
        "#endif\n\n"
        "extern struct arm_saved_state *find_user_regs(thread_t);\n"
        "extern mach_vm_address_t task_get_all_image_info_addr(task_t);\n\n"
        "#define ENUMA_CRASH_RING_SIZE 8u\n"
        "#define ENUMA_CRASH_BT_MAX    16u\n"
        "#define ENUMA_CRASH_COMM_LEN  20u\n"
        "#define ENUMA_CRASH_MSG_LEN   384u\n\n"
        "struct enuma_crash_entry {\n"
        "\tuint64_t code;\n"
        "\tuint64_t pc;\n"
        "\tuint64_t lr;\n"
        "\tuint64_t bt[ENUMA_CRASH_BT_MAX];\n"
        "\tint32_t  pid;\n"
        "\tuint32_t rv;\n"
        "\tuint32_t sig;\n"
        "\tuint32_t ns;\n"
        "\tuint32_t uptime_s;\n"
        "\tuint32_t bt_count;\n"
        "\tuint32_t flags;\n"
        "\tuint32_t seq;\n"
        "\tchar     comm[ENUMA_CRASH_COMM_LEN];\n"
        "\tuint32_t _pad;\n"
        "\tchar     msg[ENUMA_CRASH_MSG_LEN];\n"
        "};\n"
        '_Static_assert(sizeof(struct enuma_crash_entry) == 592, "enuma_crash_entry size mismatch");\n\n'
        "struct enuma_crash_entry enuma_crash_ring[ENUMA_CRASH_RING_SIZE];\n"
        "volatile uint32_t enuma_crash_count;\n\n"
        "static bool\n"
        "enuma_crash_read_cr_msg(uint64_t slot_va, char *dst, size_t dst_len)\n"
        "{\n"
        "\tif (slot_va == 0ULL || dst == NULL || dst_len < 2u)\n"
        "\t\treturn false;\n"
        "\tuint64_t msg_ptr = 0ULL;\n"
        "\tif (copyin((user_addr_t)slot_va, &msg_ptr, sizeof(msg_ptr)) != 0)\n"
        "\t\treturn false;\n"
        "\tif (msg_ptr < 0x10000ULL)\n"
        "\t\treturn false;\n"
        "\tsize_t copied = 0;\n"
        "\tint rc = copyinstr((user_addr_t)msg_ptr, dst, dst_len, &copied);\n"
        "\tif (rc != 0 && rc != ENAMETOOLONG) {\n"
        "\t\tdst[0] = '\\0';\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tdst[dst_len - 1u] = '\\0';\n"
        "\treturn dst[0] != '\\0';\n"
        "}\n\n"
        "static void\n"
        "enuma_crash_image_str(proc_t p, uint64_t target, char *out, size_t cap)\n"
        "{\n"
        "\tif (out == NULL || cap < 8u)\n"
        "\t\treturn;\n"
        "\tout[0] = '\\0';\n"
        "\tif (target < 0x10000ULL)\n"
        "\t\treturn;\n"
        "\ttask_t t = proc_task(p);\n"
        "\tif (t == TASK_NULL)\n"
        "\t\treturn;\n"
        "\tuint64_t ai = (uint64_t)task_get_all_image_info_addr(t);\n"
        "\tif (ai < 0x10000ULL)\n"
        "\t\treturn;\n"
        "\tstruct { uint32_t version; uint32_t count; uint64_t info_array; } hdr;\n"
        "\tif (copyin((user_addr_t)ai, &hdr, sizeof(hdr)) != 0)\n"
        "\t\treturn;\n"
        "\tif (hdr.info_array < 0x10000ULL || hdr.count == 0u || hdr.count > 8192u)\n"
        "\t\treturn;\n"
        "\tuint64_t best = 0ULL, best_path = 0ULL;\n"
        "\tstruct { uint64_t addr; uint64_t path; uint64_t mod; } ent;\n"
        "\tfor (uint32_t k = 0u; k < hdr.count; ++k) {\n"
        "\t\tif (copyin((user_addr_t)(hdr.info_array + (uint64_t)k * sizeof(ent)), &ent, sizeof(ent)) != 0)\n"
        "\t\t\tbreak;\n"
        "\t\tif (ent.addr == 0ULL || ent.addr > target)\n"
        "\t\t\tcontinue;\n"
        "\t\tif (ent.addr > best) {\n"
        "\t\t\tbest = ent.addr;\n"
        "\t\t\tbest_path = ent.path;\n"
        "\t\t}\n"
        "\t}\n"
        "\tif (best == 0ULL)\n"
        "\t\treturn;\n"
        "\tchar path[128];\n"
        "\tsize_t copied = 0u;\n"
        "\tpath[0] = '\\0';\n"
        "\tif (best_path != 0ULL)\n"
        "\t\t(void)copyinstr((user_addr_t)best_path, path, sizeof(path), &copied);\n"
        "\tconst char *base = path;\n"
        "\tfor (const char *s = path; *s != '\\0'; ++s) {\n"
        "\t\tif (*s == '/')\n"
        "\t\t\tbase = s + 1;\n"
        "\t}\n"
        "\t(void)snprintf(out, cap, \"%.24s:0x%llx+0x%llx\", base[0] ? base : \"?\",\n"
        "\t    (unsigned long long)best, (unsigned long long)(target - best));\n"
        "}\n\n"
        "static bool\n"
        "enuma_crash_is_watched_proc(const char *name)\n"
        "{\n"
        '\treturn strcmp(name, "SpringBoard") == 0 ||\n'
        '\t    strcmp(name, "backboardd") == 0 ||\n'
        '\t    strcmp(name, "audiomxd") == 0 ||\n'
        '\t    strcmp(name, "mediaserverd") == 0 ||\n'
        '\t    strcmp(name, "iconservicesagent") == 0;\n'
        "}\n\n"
        "__attribute__((noinline)) static void\n"
        "enuma_crash_record_cold(proc_t p, int rv)\n"
        "{\n"
        "\tconst int is_sig = WIFSIGNALED(rv) ? 1 : 0;\n"
        "\tconst int is_nz_exit = (!is_sig && WIFEXITED(rv) && WEXITSTATUS(rv) != 0) ? 1 : 0;\n"
        "\tif (!is_sig && !is_nz_exit)\n"
        "\t\treturn;\n\n"
        "\tconst char *name = proc_best_name(p);\n"
        "\tif (name == NULL)\n"
        '\t\tname = "";\n'
        "\tif (!is_sig && !enuma_crash_is_watched_proc(name))\n"
        "\t\treturn;\n\n"
        "\tstruct enuma_crash_entry e;\n"
        "\tbzero(&e, sizeof(e));\n\n"
        "\tsize_t i = 0;\n"
        "\tfor (; i + 1u < ENUMA_CRASH_COMM_LEN && name[i] != '\\0'; ++i)\n"
        "\t\te.comm[i] = name[i];\n"
        "\te.comm[i] = '\\0';\n\n"
        "\te.pid = (int32_t)proc_getpid(p);\n"
        "\te.rv = (uint32_t)rv;\n"
        "\te.sig = is_sig ? (uint32_t)WTERMSIG(rv) : 0u;\n\n"
        "\tif (p->p_exit_reason != OS_REASON_NULL) {\n"
        "\t\te.ns = p->p_exit_reason->osr_namespace;\n"
        "\t\te.code = p->p_exit_reason->osr_code;\n"
        "\t\te.flags |= 2u;\n"
        "\t\tconst char *desc = exit_reason_get_string_desc(p->p_exit_reason);\n"
        "\t\tif (desc != NULL && desc[0] != '\\0') {\n"
        "\t\t\tsize_t m = 0;\n"
        "\t\t\tfor (; m + 1u < ENUMA_CRASH_MSG_LEN && desc[m] != '\\0'; ++m)\n"
        "\t\t\t\te.msg[m] = desc[m];\n"
        "\t\t\te.msg[m] = '\\0';\n"
        "\t\t\te.flags |= 4u;\n"
        "\t\t}\n"
        "\t}\n"
        "\tif (e.sig == 9u && e.ns == 15u)\n"
        "\t\treturn;\n\n"
        "\tuint64_t ticks = 0ULL, ns_up = 0ULL;\n"
        "\tclock_get_uptime(&ticks);\n"
        "\tabsolutetime_to_nanoseconds(ticks, &ns_up);\n"
        "\te.uptime_s = (uint32_t)(ns_up / 1000000000ULL);\n\n"
        "\tif (p == current_proc()) {\n"
        "\t\tstruct arm_saved_state *ss = find_user_regs(current_thread());\n"
        "\t\tif (ss != NULL) {\n"
        "\t\t\te.pc = (uint64_t)get_saved_state_pc(ss);\n"
        "\t\t\te.lr = (uint64_t)get_saved_state_lr(ss);\n"
        "\t\t\te.flags |= 1u;\n"
        "\t\t}\n"
        "\t\tuintptr_t raw_bt[ENUMA_CRASH_BT_MAX];\n"
        "\t\tstruct backtrace_user_info btinfo = BTUINFO_INIT;\n"
        "\t\tunsigned int nframes = backtrace_user(raw_bt, ENUMA_CRASH_BT_MAX, NULL, &btinfo);\n"
        "\t\tif (btinfo.btui_error == 0 && nframes > 0u) {\n"
        "\t\t\tif (nframes > ENUMA_CRASH_BT_MAX)\n"
        "\t\t\t\tnframes = ENUMA_CRASH_BT_MAX;\n"
        "\t\t\te.bt_count = (uint32_t)nframes;\n"
        "\t\t\tfor (unsigned int f = 0u; f < nframes; ++f)\n"
        "\t\t\t\te.bt[f] = (uint64_t)raw_bt[f];\n"
        "\t\t}\n"
        "\t\tif (e.sig == 6u && e.bt_count >= 2u &&\n"
        "\t\t    ((e.bt_count >= 3u && (e.bt[2] - e.bt[1]) == 0x4defb00cULL) ||\n"
        "\t\t     (e.bt[0] - e.bt[1]) == 0x3c14286cULL)) {\n"
        "\t\t\tstatic const uint64_t cr_offs[3] = {\n"
        "\t\t\t\t0x5e132f50ULL, /* CoreFoundation __DATA,__crash_info.message */\n"
        "\t\t\t\t0x5e0c2d40ULL, /* Foundation */\n"
        "\t\t\t\t0x604f1068ULL, /* libc++abi */\n"
        "\t\t\t};\n"
        "\t\t\tfor (unsigned int s = 0u; s < 3u; ++s) {\n"
        "\t\t\t\tif (enuma_crash_read_cr_msg(e.bt[1] + cr_offs[s], e.msg, sizeof(e.msg))) {\n"
        "\t\t\t\t\te.flags |= 4u;\n"
        "\t\t\t\t\tbreak;\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t\t{\n"
        "\t\t\tchar img1[64], img2[64], img3[64], dbg[384];\n"
        "\t\t\tsize_t mo = 0u;\n"
        "\t\t\timg1[0] = img2[0] = img3[0] = dbg[0] = '\\0';\n"
        "\t\t\tif (e.lr != 0ULL)\n"
        "\t\t\t\tenuma_crash_image_str(p, e.lr, img1, sizeof(img1));\n"
        "\t\t\tif (e.bt_count > 1u)\n"
        "\t\t\t\tenuma_crash_image_str(p, e.bt[1], img2, sizeof(img2));\n"
        "\t\t\tif (e.bt_count > 2u)\n"
        "\t\t\t\tenuma_crash_image_str(p, e.bt[2], img3, sizeof(img3));\n"
        "\t\t\tif (e.pc == 0ULL || img1[0] != '\\0') {\n"
        "\t\t\t\tconst unsigned long long r0 = ss != NULL ? (unsigned long long)get_saved_state_reg(ss, 0) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long r1 = ss != NULL ? (unsigned long long)get_saved_state_reg(ss, 1) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long r2 = ss != NULL ? (unsigned long long)get_saved_state_reg(ss, 2) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long r3 = ss != NULL ? (unsigned long long)get_saved_state_reg(ss, 3) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long r8 = ss != NULL ? (unsigned long long)get_saved_state_reg(ss, 8) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long r16 = ss != NULL ? (unsigned long long)get_saved_state_reg(ss, 16) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long r17 = ss != NULL ? (unsigned long long)get_saved_state_reg(ss, 17) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long spv = ss != NULL ? (unsigned long long)get_saved_state_sp(ss) : 0ULL;\n"
        "\t\t\t\tconst unsigned long long fpv = ss != NULL ? (unsigned long long)get_saved_state_fp(ss) : 0ULL;\n"
        "\t\t\t\t(void)snprintf(dbg, sizeof(dbg),\n"
        "\t\t\t\t    \"IMG LR=%s B1=%s B2=%s x0=0x%llx x1=0x%llx x2=0x%llx x3=0x%llx\",\n"
        "\t\t\t\t    img1, img2, img3, r0, r1, r2, r3);\n"
        "\t\t\t\tprintf(\"enuma-crash-img: pid=%d lr=0x%llx pc=0x%llx x8=0x%llx x16=0x%llx x17=0x%llx sp=0x%llx fp=0x%llx LR=%s B1=%s B2=%s\\n\",\n"
        "\t\t\t\t    proc_getpid(p), (unsigned long long)e.lr, (unsigned long long)e.pc,\n"
        "\t\t\t\t    r8, r16, r17, spv, fpv, img1, img2, img3);\n"
        "\t\t\t\t{\n"
        "\t\t\t\t\tchar img4[64];\n"
        "\t\t\t\t\timg4[0] = '\\0';\n"
        "\t\t\t\t\tif (r17 >= 0x10000ULL)\n"
        "\t\t\t\t\t\tenuma_crash_image_str(p, r17, img4, sizeof(img4));\n"
        "\t\t\t\t\tprintf(\"enuma-crash-imp: pid=%d x17=0x%llx img=%s x15=0x%llx\\n\",\n"
        "\t\t\t\t\t    proc_getpid(p), r17, img4, (unsigned long long)get_saved_state_reg(ss, 15));\n"
        "\t\t\t\t}\n"
        "\t\t\t\tif (ss != NULL && e.pc == 0ULL) {\n"
        "\t\t\t\t\tconst unsigned long long g4 = (unsigned long long)get_saved_state_reg(ss, 4);\n"
        "\t\t\t\t\tconst unsigned long long g5 = (unsigned long long)get_saved_state_reg(ss, 5);\n"
        "\t\t\t\t\tconst unsigned long long g6 = (unsigned long long)get_saved_state_reg(ss, 6);\n"
        "\t\t\t\t\tconst unsigned long long g7 = (unsigned long long)get_saved_state_reg(ss, 7);\n"
        "\t\t\t\t\tconst unsigned long long g9 = (unsigned long long)get_saved_state_reg(ss, 9);\n"
        "\t\t\t\t\tconst unsigned long long g10 = (unsigned long long)get_saved_state_reg(ss, 10);\n"
        "\t\t\t\t\tconst unsigned long long g11 = (unsigned long long)get_saved_state_reg(ss, 11);\n"
        "\t\t\t\t\tconst unsigned long long g12 = (unsigned long long)get_saved_state_reg(ss, 12);\n"
        "\t\t\t\t\tconst unsigned long long g13 = (unsigned long long)get_saved_state_reg(ss, 13);\n"
        "\t\t\t\t\tconst unsigned long long g14 = (unsigned long long)get_saved_state_reg(ss, 14);\n"
        "\t\t\t\t\tconst unsigned long long g15 = (unsigned long long)get_saved_state_reg(ss, 15);\n"
        "\t\t\t\t\tconst unsigned long long g18 = (unsigned long long)get_saved_state_reg(ss, 18);\n"
        "\t\t\t\t\tconst unsigned long long g19 = (unsigned long long)get_saved_state_reg(ss, 19);\n"
        "\t\t\t\t\tconst unsigned long long g20 = (unsigned long long)get_saved_state_reg(ss, 20);\n"
        "\t\t\t\t\tconst unsigned long long g21 = (unsigned long long)get_saved_state_reg(ss, 21);\n"
        "\t\t\t\t\tconst unsigned long long g22 = (unsigned long long)get_saved_state_reg(ss, 22);\n"
        "\t\t\t\t\tconst unsigned long long g23 = (unsigned long long)get_saved_state_reg(ss, 23);\n"
        "\t\t\t\t\tconst unsigned long long g24 = (unsigned long long)get_saved_state_reg(ss, 24);\n"
        "\t\t\t\t\tconst unsigned long long g25 = (unsigned long long)get_saved_state_reg(ss, 25);\n"
        "\t\t\t\t\tconst unsigned long long g26 = (unsigned long long)get_saved_state_reg(ss, 26);\n"
        "\t\t\t\t\tconst unsigned long long g27 = (unsigned long long)get_saved_state_reg(ss, 27);\n"
        "\t\t\t\t\tconst unsigned long long g28 = (unsigned long long)get_saved_state_reg(ss, 28);\n"
        "\t\t\t\t\tprintf(\"enuma-crash-gpr: pid=%d x0=%llx x1=%llx x2=%llx x3=%llx x4=%llx x5=%llx x6=%llx x7=%llx\\n\",\n"
        "\t\t\t\t\t    proc_getpid(p), r0, r1, r2, r3, g4, g5, g6, g7);\n"
        "\t\t\t\t\tprintf(\"enuma-crash-gpr: pid=%d x8=%llx x9=%llx x10=%llx x11=%llx x12=%llx x13=%llx x14=%llx x15=%llx x16=%llx x17=%llx\\n\",\n"
        "\t\t\t\t\t    proc_getpid(p), r8, g9, g10, g11, g12, g13, g14, g15, r16, r17);\n"
        "\t\t\t\t\tprintf(\"enuma-crash-gpr: pid=%d x18=%llx x19=%llx x20=%llx x21=%llx x22=%llx x23=%llx x24=%llx x25=%llx x26=%llx x27=%llx x28=%llx fp=%llx sp=%llx lr=%llx\\n\",\n"
        "\t\t\t\t\t    proc_getpid(p), g18, g19, g20, g21, g22, g23, g24, g25, g26, g27, g28, fpv, spv, (unsigned long long)e.lr);\n"
        "\t\t\t\t\tif (e.lr >= 64ULL) {\n"
        "\t\t\t\t\t\tuint32_t code[16];\n"
        "\t\t\t\t\t\tconst uint64_t caddr = (e.lr - 32ULL) & ~3ULL;\n"
        "\t\t\t\t\t\tif (copyin((user_addr_t)caddr, code, sizeof(code)) == 0) {\n"
        "\t\t\t\t\t\t\tprintf(\"enuma-crash-code: pid=%d va=0x%llx %08x %08x %08x %08x %08x %08x %08x %08x\\n\",\n"
        "\t\t\t\t\t\t\t    proc_getpid(p), (unsigned long long)caddr,\n"
        "\t\t\t\t\t\t\t    code[0], code[1], code[2], code[3], code[4], code[5], code[6], code[7]);\n"
        "\t\t\t\t\t\t\tprintf(\"enuma-crash-code: pid=%d va=0x%llx %08x %08x %08x %08x %08x %08x %08x %08x\\n\",\n"
        "\t\t\t\t\t\t\t    proc_getpid(p), (unsigned long long)(caddr + 32ULL),\n"
        "\t\t\t\t\t\t\t    code[8], code[9], code[10], code[11], code[12], code[13], code[14], code[15]);\n"
        "\t\t\t\t\t\t\tconst uint32_t bl_insn = code[7];\n"
        "\t\t\t\t\t\t\tif ((bl_insn & 0xFC000000u) == 0x94000000u) {\n"
        "\t\t\t\t\t\t\t\tint64_t bl_off = (int64_t)(bl_insn & 0x03FFFFFFu);\n"
        "\t\t\t\t\t\t\t\tif (bl_off & 0x02000000LL)\n"
        "\t\t\t\t\t\t\t\t\tbl_off -= 0x04000000LL;\n"
        "\t\t\t\t\t\t\t\tconst uint64_t btgt = (e.lr - 4ULL) + (uint64_t)(bl_off * 4LL);\n"
        "\t\t\t\t\t\t\t\tuint32_t tcode[16];\n"
        "\t\t\t\t\t\t\t\tif (btgt >= 0x10000ULL && copyin((user_addr_t)btgt, tcode, sizeof(tcode)) == 0) {\n"
        "\t\t\t\t\t\t\t\t\tprintf(\"enuma-crash-tgt: pid=%d va=0x%llx %08x %08x %08x %08x %08x %08x %08x %08x\\n\",\n"
        "\t\t\t\t\t\t\t\t\t    proc_getpid(p), (unsigned long long)btgt,\n"
        "\t\t\t\t\t\t\t\t\t    tcode[0], tcode[1], tcode[2], tcode[3], tcode[4], tcode[5], tcode[6], tcode[7]);\n"
        "\t\t\t\t\t\t\t\t\tprintf(\"enuma-crash-tgt: pid=%d va=0x%llx %08x %08x %08x %08x %08x %08x %08x %08x\\n\",\n"
        "\t\t\t\t\t\t\t\t\t    proc_getpid(p), (unsigned long long)(btgt + 32ULL),\n"
        "\t\t\t\t\t\t\t\t\t    tcode[8], tcode[9], tcode[10], tcode[11], tcode[12], tcode[13], tcode[14], tcode[15]);\n"
        "\t\t\t\t\t\t\t\t\tconst uint32_t w0 = tcode[0], w1c = tcode[1], w2 = tcode[2];\n"
        "\t\t\t\t\t\t\t\t\tif ((w0 & 0x9F000000u) == 0x90000000u &&\n"
        "\t\t\t\t\t\t\t\t\t    (w1c & 0xFFC00000u) == 0xF9400000u &&\n"
        "\t\t\t\t\t\t\t\t\t    (w2 & 0xFFFFFC00u) == 0xD61F0000u) {\n"
        "\t\t\t\t\t\t\t\t\t\tint64_t imm = ((int64_t)((w0 >> 5) & 0x7FFFFu) << 2) |\n"
        "\t\t\t\t\t\t\t\t\t\t    (int64_t)((w0 >> 29) & 3u);\n"
        "\t\t\t\t\t\t\t\t\t\tif (imm & 0x100000LL)\n"
        "\t\t\t\t\t\t\t\t\t\t\timm -= 0x200000LL;\n"
        "\t\t\t\t\t\t\t\t\t\tconst uint64_t pg = (btgt & ~0xFFFULL) + ((uint64_t)imm << 12);\n"
        "\t\t\t\t\t\t\t\t\t\tconst uint64_t slot = pg + (uint64_t)(((w1c >> 10) & 0xFFFu) * 8u);\n"
        "\t\t\t\t\t\t\t\t\t\tuint64_t sval = 0ULL;\n"
        "\t\t\t\t\t\t\t\t\t\tif (copyin((user_addr_t)slot, &sval, sizeof(sval)) != 0)\n"
        "\t\t\t\t\t\t\t\t\t\t\tsval = 0ULL;\n"
        "\t\t\t\t\t\t\t\t\t\tprintf(\"enuma-crash-got: pid=%d slot=0x%llx val=0x%llx rt=%u br=%u\\n\",\n"
        "\t\t\t\t\t\t\t\t\t\t    proc_getpid(p), (unsigned long long)slot,\n"
        "\t\t\t\t\t\t\t\t\t\t    (unsigned long long)sval, w1c & 31u, w2 & 31u);\n"
        "\t\t\t\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\t\tconst unsigned long long a0v = r0, a1v = r1, a2v = r2;\n"
        "\t\t\t\t\t\t\tconst unsigned long long a3v = (unsigned long long)get_saved_state_reg(ss, 15);\n"
        "\t\t\t\t\t\t\tconst unsigned long long a4v = r17;\n"
        "\t\t\t\t\t\t\tconst uint64_t argva[5] = { a0v, a1v, a2v, a3v, a4v };\n"
        "\t\t\t\t\t\t\tfor (unsigned int ai = 0u; ai < 5u; ++ai) {\n"
        "\t\t\t\t\t\t\t\tuint32_t abuf[8];\n"
        "\t\t\t\t\t\t\t\tif (argva[ai] >= 0x10000ULL &&\n"
        "\t\t\t\t\t\t\t\t    copyin((user_addr_t)argva[ai], abuf, sizeof(abuf)) == 0) {\n"
        "\t\t\t\t\t\t\t\t\tprintf(\"enuma-crash-arg: pid=%d reg=%u va=0x%llx %08x %08x %08x %08x %08x %08x %08x %08x\\n\",\n"
        "\t\t\t\t\t\t\t\t\t    proc_getpid(p), ai, (unsigned long long)argva[ai],\n"
        "\t\t\t\t\t\t\t\t\t    abuf[0], abuf[1], abuf[2], abuf[3], abuf[4], abuf[5], abuf[6], abuf[7]);\n"
        "\t\t\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\tuint64_t stk[16];\n"
        "\t\t\t\t\t\tif (spv >= 0x10000ULL && copyin((user_addr_t)spv, stk, sizeof(stk)) == 0) {\n"
        "\t\t\t\t\t\t\tprintf(\"enuma-crash-stk: pid=%d sp=0x%llx %llx %llx %llx %llx %llx %llx %llx %llx\\n\",\n"
        "\t\t\t\t\t\t\t    proc_getpid(p), spv,\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[0], (unsigned long long)stk[1],\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[2], (unsigned long long)stk[3],\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[4], (unsigned long long)stk[5],\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[6], (unsigned long long)stk[7]);\n"
        "\t\t\t\t\t\t\tprintf(\"enuma-crash-stk: pid=%d sp=0x%llx %llx %llx %llx %llx %llx %llx %llx %llx\\n\",\n"
        "\t\t\t\t\t\t\t    proc_getpid(p), spv,\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[8], (unsigned long long)stk[9],\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[10], (unsigned long long)stk[11],\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[12], (unsigned long long)stk[13],\n"
        "\t\t\t\t\t\t\t    (unsigned long long)stk[14], (unsigned long long)stk[15]);\n"
        "\t\t\t\t\t\t}\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t\tif (dbg[0] != '\\0') {\n"
        "\t\t\t\twhile (mo + 1u < sizeof(e.msg) && e.msg[mo] != '\\0')\n"
        "\t\t\t\t\t++mo;\n"
        "\t\t\t\tif (mo > 0u && mo + 2u < sizeof(e.msg))\n"
        "\t\t\t\t\te.msg[mo++] = ' ';\n"
        "\t\t\t\t(void)snprintf(e.msg + mo, sizeof(e.msg) - mo, \"%s\", dbg);\n"
        "\t\t\t\te.flags |= 4u;\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n\n"
        "\tconst uint32_t idx = __atomic_fetch_add(&enuma_crash_count, 1u, __ATOMIC_RELAXED);\n"
        "\tconst uint32_t seq_val = idx + 1u;\n"
        "\tstruct enuma_crash_entry *slot = &enuma_crash_ring[idx & (ENUMA_CRASH_RING_SIZE - 1u)];\n"
        "\t__atomic_store_n(&slot->seq, 0u, __ATOMIC_RELEASE);\n"
        "\t*slot = e;\n"
        "\t__atomic_store_n(&slot->seq, seq_val, __ATOMIC_RELEASE);\n"
        "}\n\n"
    )
    observation = """\tif (__builtin_expect(!proc_is_shadow(p) && rv != 0, 0))
\t\tenuma_crash_record_cold(p, rv);
#if ENUMA_DIAG_LEVEL >= 2
	if (!proc_is_shadow(p)) {
		int status = rv;
		int sig = WIFSIGNALED(status) ? WTERMSIG(status) : 0;
		struct enuma_bp_exit_event event;
		if (enuma_bp_capture_exit(p, rv, &event)) {
			enum enuma_bp_proc_slot slot = enuma_bp_classify(event.name);
			enuma_bp_record_exit(&event, slot);
		}
		printf("enuma-exit: pid=%d st=%d sig=%d comm=%s\\n",
		    proc_getpid(p), status, sig, event.name[0] ? event.name : "-");
		enuma_ustack_observe(p, rv, event.name,
		    event.pc, event.pc_valid);
	}
#else
	(void)enuma_once_ustack_publish;
#endif
"""
    return replace_once(text, anchor, prefix + anchor + observation)


def build(headers, output, diag_level=2):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    kdebug = load("enuma_kdebug_object", DEVICE / "profiles/enuma/kdebug-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source_tree = output / "source"
    source = source_tree / "bsd/kern/kern_exit.c"
    source.parent.mkdir(parents=True)
    shutil.copyfile(SOURCE, source)
    patch = PATCH.read_text()
    begin = patch.index("diff --git a/bsd/kern/kern_exit.c b/bsd/kern/kern_exit.c\n")
    end = patch.index("diff --git ", begin + 1)
    subprocess.run(["/usr/bin/patch", "--batch", "--forward", "--fuzz=0", "-p1"],
                   input=patch[begin:end], text=True, cwd=source_tree, check=True)
    source.write_text(stage(source.read_text()))
    shutil.copyfile(EVENTS, source.parent / EVENTS.name)
    for name in ("once-report.inc", "once-report.h", "ustack.inc"):
        shutil.copyfile(USTACK / name, source.parent / name)
    cwd, argv = kdebug.command(header_dir, source, output / "kern_exit.o")
    argv.extend(("-iquote", str(header_dir / "source/bsd/kern"),
                 f"-DENUMA_DIAG_LEVEL={diag_level}"))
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
    parser.add_argument("--diag-level", type=int, choices=(0, 1, 2), default=2)
    args = parser.parse_args()
    build(args.headers.resolve(), args.output.resolve(), diag_level=args.diag_level)


if __name__ == "__main__":
    main()

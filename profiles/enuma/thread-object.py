#!/usr/bin/env python3
"""Rebuild osfmk/kern/thread.c with 2-strike background CPUMON guardrail."""

import argparse
import importlib.util
import os
from pathlib import Path


DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "osfmk/kern/thread.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stage(text):
    a1 = """\ttask_lock(task);
\tif (task->rusage_cpu_flags & TASK_RUSECPU_FLAGS_FATAL_CPUMON) {
\t\tfatal = TRUE;
\t\tsend_exc_resource = TRUE;
\t}"""
    r1 = """\tboolean_t bg_rearm = FALSE;
\t/* Strike-1 self-promoted marker using free bit 0x20 in uint8_t rusage_cpu_flags. */
\tconst uint8_t enuma_cpumon_promoted_bit = 0x20u;
\ttask_lock(task);
\tif (task->rusage_cpu_flags & TASK_RUSECPU_FLAGS_FATAL_CPUMON) {
\t\tif ((task->rusage_cpu_flags & enuma_cpumon_promoted_bit) &&
\t\t    (task->effective_policy.tep_role == TASK_FOREGROUND_APPLICATION || audio_active)) {
\t\t\ttask->rusage_cpu_flags &= (uint8_t)~enuma_cpumon_promoted_bit;
\t\t} else {
\t\t\ttask->rusage_cpu_flags &= (uint8_t)~enuma_cpumon_promoted_bit;
\t\t\tfatal = TRUE;
\t\t\tsend_exc_resource = TRUE;
\t\t}
\t} else if (task_is_app(task) && !task_get_platform_binary(task) &&
\t           task->effective_policy.tep_role != TASK_FOREGROUND_APPLICATION &&
\t           !audio_active) {
\t\tbg_rearm = TRUE;
\t}"""
    if text.count(a1) != 1:
        raise ValueError("thread.c cpumon lock anchor differs")
    text = text.replace(a1, r1, 1)

    a2 = """\tif (fatal) {
#if CONFIG_JETSAM
\t\tjetsam_on_ledger_cpulimit_exceeded();
#else
\t\ttask_terminate_internal(task);
#endif
\t}"""
    r2 = """\tif (fatal) {
\t\textern volatile uint32_t enuma_cpumon_diag[2];
\t\t__atomic_add_fetch(&enuma_cpumon_diag[1], 1u, __ATOMIC_RELAXED);
#if CONFIG_JETSAM
\t\tjetsam_on_ledger_cpulimit_exceeded();
#else
\t\ttask_terminate_internal(task);
#endif
\t} else if (bg_rearm) {
\t\textern volatile uint32_t enuma_cpumon_diag[2];
\t\ttask_lock(task);
\t\tif (task->active && task_is_app(task) && !task_get_platform_binary(task) &&
\t\t    task->effective_policy.tep_role != TASK_FOREGROUND_APPLICATION && !audio_active) {
\t\t\ttask->rusage_cpu_perthr_percentage = 75u;
\t\t\ttask->rusage_cpu_perthr_interval = 60ULL * NSEC_PER_SEC;
\t\t\ttask->rusage_cpu_flags |= (uint8_t)(TASK_RUSECPU_FLAGS_PERTHR_LIMIT |
\t\t\t                                    TASK_RUSECPU_FLAGS_FATAL_CPUMON |
\t\t\t                                    enuma_cpumon_promoted_bit);
\t\t\tthread_t th;
\t\t\tqueue_iterate(&task->threads, th, thread_t, task_threads) {
\t\t\t\tact_set_astledger(th);
\t\t\t}
\t\t\t__atomic_add_fetch(&enuma_cpumon_diag[0], 1u, __ATOMIC_RELAXED);
\t\t\tprintf("enuma cpumon: strike-1 armed 75%%/60s fatal for bg pid=%d\\n", pid);
\t\t}
\t\ttask_unlock(task);
\t}"""
    if text.count(a2) != 1:
        raise ValueError("thread.c cpumon fatal anchor differs")
    decl_anchor = "extern int audio_active;"
    if text.count(decl_anchor) != 1:
        raise ValueError("thread.c audio_active anchor differs")
    text = text.replace(decl_anchor, decl_anchor + "\nvolatile uint32_t enuma_cpumon_diag[2] = {0u, 0u};", 1)
    return text.replace(a2, r2, 1)


def build(headers, output):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    ipc = load("enuma_ipc_object", DEVICE / "profiles/enuma/ipc-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source = output / "thread.c"
    source.write_text(stage(SOURCE.read_text()))
    cwd, argv = ipc.command(header_dir, source, output / "thread.o")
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

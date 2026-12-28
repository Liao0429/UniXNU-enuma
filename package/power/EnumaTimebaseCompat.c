/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Kernel wrapper for per-process 52/1 mach_timebase_info compatibility (enuma, xnu-10063).
 * Hooked weakly from osfmk/kern/clock.c mach_timebase_info_trap().
 */
#include <kern/locks.h>
#include <kern/task.h>
#include <libkern/libkern.h>
#include <mach/mach_time.h>
#include <pexpert/pexpert.h>
#include <sys/proc.h>
#include <sys/sysctl.h>

#include "EnumaTimebaseCompat.h"

extern boolean_t task_get_platform_binary(task_t task);

static LCK_GRP_DECLARE(g_tb_lck_grp, "enuma_tb_compat");
static LCK_MTX_DECLARE(g_tb_lock, &g_tb_lck_grp);

static uint32_t g_tb_mode = ENUMA_TB_MODE_LIST;
static bool g_tb_inited = false;
static char g_tb_procs[ENUMA_TB_LIST_CAP] = ENUMA_TB_DEFAULT_LIST;
static volatile uint32_t g_tb_hits = 0u;
static volatile uint32_t g_tb_skips = 0u;

static void enuma_tb_init_once(void)
{
    if (__atomic_load_n(&g_tb_inited, __ATOMIC_ACQUIRE)) return;
    lck_mtx_lock(&g_tb_lock);
    if (!g_tb_inited) {
        uint32_t arg_mode = g_tb_mode;
        if (PE_parse_boot_argn("enuma-tb-compat", &arg_mode, sizeof(arg_mode))) {
            g_tb_mode = (arg_mode <= ENUMA_TB_MODE_ALL_APPS) ? arg_mode : ENUMA_TB_MODE_LIST;
        }
        char arg_procs[ENUMA_TB_LIST_CAP] = {0};
        if (PE_parse_boot_argn("enuma-tb-procs", arg_procs, sizeof(arg_procs) - 1u) && arg_procs[0]) {
            strlcpy(g_tb_procs, arg_procs, sizeof(g_tb_procs));
        }
        __atomic_store_n(&g_tb_inited, true, __ATOMIC_RELEASE);
    }
    lck_mtx_unlock(&g_tb_lock);
}

void enuma_timebase_info_compat(mach_timebase_info_t info)
{
    if (!info) return;
    enuma_tb_init_once();

    const uint32_t mode = __atomic_load_n(&g_tb_mode, __ATOMIC_RELAXED);
    if (mode == ENUMA_TB_MODE_OFF) return;
    if (info->numer != ENUMA_TB_SRC_NUMER || info->denom != ENUMA_TB_SRC_DENOM) return;

    task_t t = current_task();
    if (!t || task_get_platform_binary(t)) {
        __atomic_add_fetch(&g_tb_skips, 1u, __ATOMIC_RELAXED);
        return;
    }

    bool rewrite = (mode == ENUMA_TB_MODE_ALL_APPS);
    if (!rewrite) {
        struct proc *p = current_proc();
        const char *name = p ? proc_best_name(p) : NULL;
        lck_mtx_lock(&g_tb_lock);
        rewrite = enuma_tb_proc_matches_list(name, g_tb_procs);
        lck_mtx_unlock(&g_tb_lock);
    }

    if (rewrite) {
        info->numer = ENUMA_TB_DST_NUMER;
        info->denom = ENUMA_TB_DST_DENOM;
        __atomic_add_fetch(&g_tb_hits, 1u, __ATOMIC_RELAXED);
    } else {
        __atomic_add_fetch(&g_tb_skips, 1u, __ATOMIC_RELAXED);
    }
}

static int sysctl_enuma_tb_compat(__unused struct sysctl_oid *oidp,
    __unused void *arg1, __unused int arg2, struct sysctl_req *req)
{
    enuma_tb_init_once();
    uint32_t val = __atomic_load_n(&g_tb_mode, __ATOMIC_RELAXED);
    int err = sysctl_handle_int(oidp, &val, 0, req);
    if (!err && req->newptr && val <= ENUMA_TB_MODE_ALL_APPS) {
        __atomic_store_n(&g_tb_mode, val, __ATOMIC_RELEASE);
    }
    return err;
}

static int sysctl_enuma_tb_procs(__unused struct sysctl_oid *oidp,
    __unused void *arg1, __unused int arg2, struct sysctl_req *req)
{
    enuma_tb_init_once();
    char buf[ENUMA_TB_LIST_CAP];
    lck_mtx_lock(&g_tb_lock);
    strlcpy(buf, g_tb_procs, sizeof(buf));
    lck_mtx_unlock(&g_tb_lock);
    int err = sysctl_handle_string(oidp, buf, sizeof(buf), req);
    if (!err && req->newptr) {
        lck_mtx_lock(&g_tb_lock);
        strlcpy(g_tb_procs, buf, sizeof(g_tb_procs));
        lck_mtx_unlock(&g_tb_lock);
    }
    return err;
}

static int sysctl_enuma_tb_stats(__unused struct sysctl_oid *oidp,
    __unused void *arg1, __unused int arg2, struct sysctl_req *req)
{
    enuma_tb_init_once();
    char buf[160];
    uint32_t mode = __atomic_load_n(&g_tb_mode, __ATOMIC_RELAXED);
    uint32_t hits = __atomic_load_n(&g_tb_hits, __ATOMIC_RELAXED);
    uint32_t skips = __atomic_load_n(&g_tb_skips, __ATOMIC_RELAXED);
    lck_mtx_lock(&g_tb_lock);
    snprintf(buf, sizeof(buf), "mode=%u ratio=52/1 hits=%u skips=%u procs=%s",
             mode, hits, skips, g_tb_procs);
    lck_mtx_unlock(&g_tb_lock);
    return sysctl_io_string(req, buf, sizeof(buf), 1, NULL);
}

SYSCTL_PROC(_hw, OID_AUTO, enuma_tb_compat,
    CTLTYPE_INT | CTLFLAG_RW | CTLFLAG_LOCKED, 0, 0,
    sysctl_enuma_tb_compat, "I", "enuma 52/1 mach_timebase_info compat mode");
SYSCTL_PROC(_hw, OID_AUTO, enuma_tb3_procs,
    CTLTYPE_STRING | CTLFLAG_RW | CTLFLAG_LOCKED, 0, 0,
    sysctl_enuma_tb_procs, "A", "enuma 52/1 mach_timebase_info process prefix list");
SYSCTL_PROC(_hw, OID_AUTO, enuma_tb_compat_stats,
    CTLTYPE_STRING | CTLFLAG_RD | CTLFLAG_LOCKED, 0, 0,
    sysctl_enuma_tb_stats, "A", "enuma 52/1 mach_timebase_info stats");

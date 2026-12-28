/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * EnumaBootTiming.h — Ultra-lightweight two-phase boot timing collector (#48).
 *
 * Phase 1 (Progress Bar): Power-on -> PE_INIT (CNTPCT_EL0 @ 19.2 MHz) ->
 *   UFS_READY -> RAMBLOCK_OPEN -> BSD_INIT -> DATA_MOUNT -> NGPU_INSTALL ->
 *   OVERLAYS_DONE -> FIRSTBOOT_PREFS -> LOAD_INIT -> USB_CDC_READY -> BP_STOP
 * Phase 2 (Apple Logo): BP_STOP -> key daemons (launchd, amfid, trustd,
 *   containermanagerd, lsd, enuma-ls-sync, backboardd, SpringBoard) ->
 *   GPU_FIRST_JOB -> FLIP_1 -> FLIP_4 (lock screen ready)
 */
#ifndef ENUMA_BOOT_TIMING_H
#define ENUMA_BOOT_TIMING_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum enuma_boot_mark {
    ENUMA_BM_PE_INIT = 0,
    ENUMA_BM_UFS_READY,
    ENUMA_BM_RAMBLOCK_OPEN,
    ENUMA_BM_BSD_INIT,
    ENUMA_BM_DATA_MOUNT,
    ENUMA_BM_NGPU_INSTALL,
    ENUMA_BM_OVERLAYS_DONE,
    ENUMA_BM_FIRSTBOOT_PREFS,
    ENUMA_BM_LOAD_INIT,
    ENUMA_BM_USB_CDC_READY,
    ENUMA_BM_BP_STOP,
    ENUMA_BM_PROC_LAUNCHD,
    ENUMA_BM_PROC_AMFID,
    ENUMA_BM_PROC_TRUSTD,
    ENUMA_BM_PROC_CONTAINERMGR,
    ENUMA_BM_PROC_LSD,
    ENUMA_BM_PROC_LS_SYNC,
    ENUMA_BM_PROC_BACKBOARDD,
    ENUMA_BM_PROC_SPRINGBOARD,
    ENUMA_BM_GPU_FIRST_JOB,
    ENUMA_BM_FLIP_1,
    ENUMA_BM_FLIP_4,
    ENUMA_BM_COUNT
};

struct enuma_boot_timing_state {
    uint64_t marks_ns[ENUMA_BM_COUNT];
    uint64_t cntpct_at_pe;
    uint32_t proc_pending_mask; /* 8-bit mask for launchd..SpringBoard */
    uint32_t ngpu_files;
    uint32_t ngpu_written;
    uint32_t ngpu_skipped;
};

static inline void enuma_boot_timing_reset(struct enuma_boot_timing_state *st)
{
    if (!st) return;
    for (unsigned i = 0u; i < ENUMA_BM_COUNT; ++i) st->marks_ns[i] = 0u;
    st->cntpct_at_pe = 0u;
    st->proc_pending_mask = 0xFFu;
    st->ngpu_files = 0u;
    st->ngpu_written = 0u;
    st->ngpu_skipped = 0u;
}

static inline void enuma_boot_timing_mark(struct enuma_boot_timing_state *st,
                                          unsigned id, uint64_t now_ns)
{
    if (!st || id >= ENUMA_BM_COUNT) return;
    if (__builtin_expect(st->marks_ns[id] == 0u, 0)) {
        st->marks_ns[id] = now_ns ? now_ns : 1u;
    }
}

static inline uint32_t enuma_boot_timing_tenths(uint64_t ns)
{
    return (uint32_t)((ns + 50000000ULL) / 100000000ULL);
}

static inline uint64_t enuma_boot_timing_cntpct_to_ns(uint64_t ticks_19m2)
{
    /* SM8250 CNTPCT_EL0 runs at 19.2 MHz (1250 / 24 ns per tick). */
    uint64_t sec = ticks_19m2 / 19200000ULL;
    uint64_t rem = ticks_19m2 % 19200000ULL;
    return sec * 1000000000ULL + (rem * 1250ULL + 12ULL) / 24ULL;
}

static inline const char *enuma_boot_mark_name(unsigned id)
{
    static const char *const kNames[ENUMA_BM_COUNT] = {
        "PE_INIT", "UFS_READY", "RAMBLOCK_OPEN", "BSD_INIT",
        "DATA_MOUNT", "NGPU_INSTALL", "OVERLAYS_DONE", "FIRSTBOOT_PREFS",
        "LOAD_INIT", "USB_CDC_READY", "BP_STOP",
        "launchd", "amfid", "trustd", "containermanagerd",
        "lsd", "enuma-ls-sync", "backboardd", "SpringBoard",
        "GPU_FIRST_JOB", "FLIP_1", "FLIP_4",
    };
    return (id < ENUMA_BM_COUNT) ? kNames[id] : "?";
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_BOOT_TIMING_H */

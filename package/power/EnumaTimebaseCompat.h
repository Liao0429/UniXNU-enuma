/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Per-process 52/1 mach_timebase_info compatibility helper for enuma (SM8250-AC).
 * SM8250-AC CNTVCT_EL0 runs at 19.2 MHz (numer=625, denom=12), which overflows
 * 32-bit uint32_t math in certain games (e.g. "Resident Evil").
 *
 * Adapted from nx789j-hakios-ios26 @ e28ebdd (timebase-compat-32bit-w59.patch).
 */
#ifndef ENUMA_TIMEBASE_COMPAT_H
#define ENUMA_TIMEBASE_COMPAT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ENUMA_TB_MODE_OFF       0u
#define ENUMA_TB_MODE_LIST      1u
#define ENUMA_TB_MODE_ALL_APPS  2u

#define ENUMA_TB_SRC_NUMER      625u
#define ENUMA_TB_SRC_DENOM      12u
#define ENUMA_TB_DST_NUMER      52u
#define ENUMA_TB_DST_DENOM      1u

#define ENUMA_TB_LIST_CAP       256u
#define ENUMA_TB_DEFAULT_LIST   "Resident Evil"

static inline bool enuma_tb_proc_matches_list(const char *proc_name, const char *csv_list)
{
    if (!proc_name || !proc_name[0] || !csv_list || !csv_list[0]) return false;

    const char *p = csv_list;
    while (*p) {
        while (*p == ' ' || *p == '\t' || *p == ',') ++p;
        if (!*p) break;

        const char *start = p;
        while (*p && *p != ',') ++p;
        const char *end = p;
        while (end > start && (end[-1] == ' ' || end[-1] == '\t')) --end;

        size_t pat_len = (size_t)(end - start);
        if (pat_len > 0u) {
            bool match = true;
            for (size_t i = 0u; i < pat_len; ++i) {
                char a = proc_name[i];
                char b = start[i];
                if (a == '\0' || a != b) {
                    match = false;
                    break;
                }
            }
            if (match) return true;
        }
        if (*p == ',') ++p;
    }
    return false;
}

static inline bool enuma_tb_should_rewrite(
    uint32_t mode,
    bool is_platform_binary,
    uint32_t numer,
    uint32_t denom,
    const char *proc_name,
    const char *csv_list)
{
    if (mode == ENUMA_TB_MODE_OFF || is_platform_binary) return false;
    if (numer != ENUMA_TB_SRC_NUMER || denom != ENUMA_TB_SRC_DENOM) return false;
    if (mode == ENUMA_TB_MODE_ALL_APPS) return true;
    if (mode == ENUMA_TB_MODE_LIST) return enuma_tb_proc_matches_list(proc_name, csv_list);
    return false;
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_TIMEBASE_COMPAT_H */

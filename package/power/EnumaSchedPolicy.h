/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Pure C11 lockless scheduling & cpufreq framing policy for enuma (SM8250-AC):
 *   - 4x A55 (E: cpu0..3) + 3x A77 (Gold: cpu4..6) + 1x A77 Prime (cpu7)
 *   - Dual-gate Prime promotion (touch/GPU render lease OR >=40ms compute burst)
 *   - Panel-dark hard invariant (never wake Prime 7 while panel is dark)
 *   - Background/utility Prime isolation with UT 11..20 burst relaxation
 *   - Heavy-framing filter so light 60Hz cursor/idle ticks don't pin Prime at 92%
 *   - Connectivity daemon Thread Group isolation name matching
 *
 * Adapted from:
 *   - pubglite55-UniXNU-nuwa sheng-edge-prime-cpu.patch (seqlock GPU lease, BG iso)
 *   - nx789j-hakios-ios26 Wave-46/54/56/66/69 (dual-gate compute lease)
 *   - UniXNU-upstream arm64-connectivity-tg-isolation.patch (32-slot conn TG table)
 */
#ifndef ENUMA_SCHED_POLICY_H
#define ENUMA_SCHED_POLICY_H

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ENUMA_SCHED_PRIME_CPU         7u
#define ENUMA_SCHED_GOLD_FIRST_CPU    4u
#define ENUMA_SCHED_GOLD_LAST_CPU     6u
#define ENUMA_SCHED_GPU_LEASE_SLOTS   8u
#define ENUMA_SCHED_GPU_LEASE_NS      250000000ULL /* 250 ms */
#define ENUMA_SCHED_COMPUTE_LEASE_NS  300000000ULL /* 300 ms */
#define ENUMA_SCHED_COMPUTE_TICKS     5u           /* 5 x 8 ms = 40 ms */
#define ENUMA_SCHED_BG_ISO_PRI        20u          /* default block <= 20 on Prime */
#define ENUMA_SCHED_BG_BURST_ISO_PRI  10u          /* during burst block <= 10 (allow UT 11..20) */
#define ENUMA_SCHED_RT_PRI            97u          /* never block RT threads */
#define ENUMA_SCHED_DEFAULT_PRI       31u          /* BASEPRI_DEFAULT */
#define ENUMA_SCHED_FG_PRI            37u          /* UI/foreground threshold */
#define ENUMA_SCHED_CONN_TG_SLOTS     32u

struct enuma_gpu_lease_slot {
    uint32_t seq;         /* odd = writer active */
    uint32_t pad;
    uint64_t tid;
    uint64_t expires_ns;
};

struct enuma_gpu_lease_table {
    struct enuma_gpu_lease_slot slots[ENUMA_SCHED_GPU_LEASE_SLOTS];
};

static inline void enuma_gpu_lease_note(struct enuma_gpu_lease_table *tbl,
                                        uint64_t tid,
                                        uint64_t now_ns,
                                        uint64_t ttl_ns)
{
    if (!tbl || tid == 0u) return;
    uint64_t expires = (UINT64_MAX - now_ns < ttl_ns) ? UINT64_MAX : (now_ns + ttl_ns);
    uint32_t pick = 0u;
    uint64_t oldest = UINT64_MAX;
    for (uint32_t i = 0u; i < ENUMA_SCHED_GPU_LEASE_SLOTS; ++i) {
        if (tbl->slots[i].tid == tid) {
            pick = i;
            break;
        }
        if (tbl->slots[i].expires_ns <= now_ns) {
            pick = i;
            break;
        }
        if (tbl->slots[i].expires_ns < oldest) {
            oldest = tbl->slots[i].expires_ns;
            pick = i;
        }
    }
    struct enuma_gpu_lease_slot *s = &tbl->slots[pick];
    uint32_t seq = s->seq;
    if ((seq & 1u) != 0u) ++seq;
    s->seq = seq + 1u;
    s->tid = tid;
    s->expires_ns = expires;
    s->seq = seq + 2u;
}

static inline bool enuma_gpu_lease_active(const struct enuma_gpu_lease_table *tbl,
                                          uint64_t now_ns)
{
    if (!tbl) return false;
    for (uint32_t i = 0u; i < ENUMA_SCHED_GPU_LEASE_SLOTS; ++i) {
        uint32_t seq0 = tbl->slots[i].seq;
        if ((seq0 & 1u) != 0u) continue; /* skip in-flight writer */
        uint64_t tid = tbl->slots[i].tid;
        uint64_t exp = tbl->slots[i].expires_ns;
        uint32_t seq1 = tbl->slots[i].seq;
        if (seq0 == seq1 && tid != 0u && now_ns < exp) {
            return true;
        }
    }
    return false;
}

static inline bool enuma_prime_bg_blocked(uint32_t pri,
                                          bool bg_iso_en,
                                          bool burst_active)
{
    if (!bg_iso_en || pri >= ENUMA_SCHED_RT_PRI) return false;
    uint32_t max_blocked = burst_active ? ENUMA_SCHED_BG_BURST_ISO_PRI : ENUMA_SCHED_BG_ISO_PRI;
    return pri <= max_blocked;
}

/*
 * Dual-gate decision for picking idle Prime CPU 7.
 *   panel_dark=true HARD-BLOCKS Prime wakeup to preserve 0 mA deep sleep.
 *   Gate 1 (interactive): touch_boost OR gpu_lease -> pri >= 37 (FG/UI).
 *   Gate 2 (compute):     compute_burst_active     -> pri >= 31 (includes BASEPRI_DEFAULT=31) && pri < 97.
 */
static inline bool enuma_prime_dual_gate_pick(uint32_t pri,
                                              bool panel_dark,
                                              bool touch_boost,
                                              bool gpu_lease,
                                              bool compute_burst,
                                              bool bg_iso_en,
                                              bool prime_idle)
{
    if (panel_dark || !prime_idle) return false;
    bool burst = touch_boost || gpu_lease || compute_burst;
    if (enuma_prime_bg_blocked(pri, bg_iso_en, burst)) return false;
    if (pri >= ENUMA_SCHED_RT_PRI) return true;
    if ((touch_boost || gpu_lease) && pri >= ENUMA_SCHED_FG_PRI) return true;
    if (compute_burst && pri >= ENUMA_SCHED_DEFAULT_PRI && pri < ENUMA_SCHED_RT_PRI) return true;
    return false;
}

static inline bool enuma_prime_should_override_hint(uint32_t hint_cpu,
                                                    uint32_t pri,
                                                    bool panel_dark,
                                                    bool burst_active,
                                                    bool bg_iso_en)
{
    if (hint_cpu != ENUMA_SCHED_PRIME_CPU) return false;
    if (pri >= ENUMA_SCHED_RT_PRI) return false;
    if (panel_dark) return true;
    if (enuma_prime_bg_blocked(pri, bg_iso_en, burst_active)) return true;
    if (!burst_active && pri < ENUMA_SCHED_FG_PRI) return true;
    return false;
}

static inline bool enuma_prime_should_upmigrate(uint32_t cur_cpu,
                                                uint32_t pri,
                                                bool panel_dark,
                                                bool compute_burst,
                                                bool prime_idle,
                                                bool bg_iso_en)
{
    if (panel_dark || !compute_burst || !prime_idle) return false;
    if (cur_cpu < ENUMA_SCHED_GOLD_FIRST_CPU || cur_cpu > ENUMA_SCHED_GOLD_LAST_CPU) return false;
    if (enuma_prime_bg_blocked(pri, bg_iso_en, true)) return false;
    return pri >= ENUMA_SCHED_DEFAULT_PRI && pri < ENUMA_SCHED_RT_PRI;
}

/* Distinguish real heavy framing from light 60Hz idle/cursor ticks. */
static inline bool enuma_cpufreq_heavy_framing(uint32_t u1_permille,
                                               uint32_t u2_permille,
                                               uint32_t sum_util_permille,
                                               bool touch_boost)
{
    if (u1_permille >= 400u || u2_permille >= 350u || sum_util_permille >= 1800u) {
        return true;
    }
    if (touch_boost && (u1_permille >= 200u || u2_permille >= 150u)) {
        return true;
    }
    return false;
}

/* Exact basename match for connectivity daemons isolated into STRICT_TIMERS TG. */
static inline bool enuma_conn_tg_match_name(const char *comm)
{
    if (!comm || comm[0] == '\0') return false;
    static const char *const kNames[] = {
        "airportd",
        "wifid",
        "bluetoothd",
        "sharingd",
        "wifip2pd",
        "mDNSResponder",
        "configd",
        "coreaudiod",
    };
    const size_t n = sizeof(kNames) / sizeof(kNames[0]);
    for (size_t i = 0u; i < n; ++i) {
        if (strcmp(comm, kNames[i]) == 0) return true;
    }
    return false;
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_SCHED_POLICY_H */

/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#include <assert.h>
#include <stdio.h>

#include "EnumaSchedPolicy.h"

static void test_dual_gate_and_panel_dark(void)
{
    /* Idle bright screen: never wake Prime 7 for default/FG */
    assert(!enuma_prime_dual_gate_pick(31u, false, false, false, false, true, true));
    assert(!enuma_prime_dual_gate_pick(47u, false, false, false, false, true, true));
    /* RT always allowed when screen is bright */
    assert(enuma_prime_dual_gate_pick(97u, false, false, false, false, true, true));

    /* Gate 1: touch or GPU lease promotes FG (>=37), not pri 31 */
    assert(!enuma_prime_dual_gate_pick(31u, false, true, false, false, true, true));
    assert(enuma_prime_dual_gate_pick(37u, false, true, false, false, true, true));
    assert(enuma_prime_dual_gate_pick(47u, false, false, true, false, true, true));

    /* Gate 2: compute burst promotes pri 31..96 (includes BASEPRI_DEFAULT=31) */
    assert(enuma_prime_dual_gate_pick(31u, false, false, false, true, true, true));
    assert(enuma_prime_dual_gate_pick(60u, false, false, false, true, true, true));
    assert(!enuma_prime_dual_gate_pick(20u, false, false, false, true, true, true));

    /* Panel-dark HARD invariant: blocks all non-RT and even RT wakeups */
    assert(!enuma_prime_dual_gate_pick(47u, true, true, true, true, true, true));
    assert(!enuma_prime_dual_gate_pick(31u, true, true, true, true, true, true));
    assert(!enuma_prime_dual_gate_pick(97u, true, true, true, true, true, true));

    /* Busy Prime never picked */
    assert(!enuma_prime_dual_gate_pick(47u, false, true, true, true, true, false));

    printf("PASS: test_dual_gate_and_panel_dark\n");
}

static void test_bg_iso_and_hint_override(void)
{
    /* Normal: block <= 20; burst: block <= 10 (allow UT 11..20) */
    assert(enuma_prime_bg_blocked(20u, true, false));
    assert(enuma_prime_bg_blocked(4u, true, false));
    assert(!enuma_prime_bg_blocked(21u, true, false));
    assert(!enuma_prime_bg_blocked(15u, true, true));
    assert(enuma_prime_bg_blocked(10u, true, true));
    assert(!enuma_prime_bg_blocked(4u, false, false));
    assert(!enuma_prime_bg_blocked(97u, true, false));

    /* Hint override on Prime 7 */
    assert(enuma_prime_should_override_hint(7u, 47u, true, true, true));   /* panel dark */
    assert(enuma_prime_should_override_hint(7u, 20u, false, false, true)); /* BG normal */
    assert(!enuma_prime_should_override_hint(7u, 15u, false, true, true)); /* UT burst OK */
    assert(!enuma_prime_should_override_hint(5u, 20u, true, false, true)); /* non-Prime untouched */
    assert(!enuma_prime_should_override_hint(7u, 97u, true, false, true)); /* RT untouched */

    /* AST_QUANTUM upmigrate Gold (4..6) -> idle Prime (7) */
    assert(enuma_prime_should_upmigrate(4u, 31u, false, true, true, true));
    assert(enuma_prime_should_upmigrate(6u, 50u, false, true, true, true));
    assert(!enuma_prime_should_upmigrate(3u, 31u, false, true, true, true)); /* E cluster */
    assert(!enuma_prime_should_upmigrate(5u, 31u, true, true, true, true));  /* dark */
    assert(!enuma_prime_should_upmigrate(5u, 31u, false, false, true, true));/* no burst */
    assert(!enuma_prime_should_upmigrate(5u, 31u, false, true, false, true));/* busy */

    printf("PASS: test_bg_iso_and_hint_override\n");
}

static void test_gpu_lease_seqlock(void)
{
    struct enuma_gpu_lease_table tbl = {};
    assert(!enuma_gpu_lease_active(&tbl, 1000ULL));

    enuma_gpu_lease_note(&tbl, 42ULL, 1000ULL, ENUMA_SCHED_GPU_LEASE_NS);
    assert(enuma_gpu_lease_active(&tbl, 1000ULL));
    assert(enuma_gpu_lease_active(&tbl, 1000ULL + ENUMA_SCHED_GPU_LEASE_NS - 1ULL));
    assert(!enuma_gpu_lease_active(&tbl, 1000ULL + ENUMA_SCHED_GPU_LEASE_NS));

    /* Odd seq writer in progress must be skipped cleanly */
    enuma_gpu_lease_note(&tbl, 99ULL, 5000ULL, ENUMA_SCHED_GPU_LEASE_NS);
    tbl.slots[0].seq |= 1u;
    assert(enuma_gpu_lease_active(&tbl, 5000ULL)); /* slot 1 still valid */
    tbl.slots[1].seq |= 1u;
    assert(!enuma_gpu_lease_active(&tbl, 5000ULL)); /* both skipped */

    /* Overflow-safe expiry */
    tbl.slots[0].seq &= ~1u;
    enuma_gpu_lease_note(&tbl, 7ULL, UINT64_MAX - 10ULL, ENUMA_SCHED_GPU_LEASE_NS);
    assert(enuma_gpu_lease_active(&tbl, UINT64_MAX - 1ULL));

    printf("PASS: test_gpu_lease_seqlock\n");
}

static void test_heavy_framing_and_conn_tg(void)
{
    assert(!enuma_cpufreq_heavy_framing(100u, 80u, 400u, false));
    assert(!enuma_cpufreq_heavy_framing(150u, 100u, 600u, true));
    assert(enuma_cpufreq_heavy_framing(200u, 0u, 200u, true));
    assert(enuma_cpufreq_heavy_framing(400u, 0u, 400u, false));
    assert(enuma_cpufreq_heavy_framing(0u, 350u, 350u, false));
    assert(enuma_cpufreq_heavy_framing(100u, 100u, 1800u, false));

    assert(enuma_conn_tg_match_name("airportd"));
    assert(enuma_conn_tg_match_name("wifid"));
    assert(enuma_conn_tg_match_name("bluetoothd"));
    assert(enuma_conn_tg_match_name("sharingd"));
    assert(enuma_conn_tg_match_name("wifip2pd"));
    assert(enuma_conn_tg_match_name("mDNSResponder"));
    assert(enuma_conn_tg_match_name("configd"));
    assert(enuma_conn_tg_match_name("coreaudiod"));
    assert(!enuma_conn_tg_match_name("SpringBoard"));
    assert(!enuma_conn_tg_match_name("WindowServer"));
    assert(!enuma_conn_tg_match_name(""));
    assert(!enuma_conn_tg_match_name(NULL));

    printf("PASS: test_heavy_framing_and_conn_tg\n");
}

int main(void)
{
    test_dual_gate_and_panel_dark();
    test_bg_iso_and_hint_override();
    test_gpu_lease_seqlock();
    test_heavy_framing_and_conn_tg();
    printf("ALL SCHED POLICY TESTS PASS\n");
    return 0;
}

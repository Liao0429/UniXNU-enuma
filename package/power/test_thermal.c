// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host unit tests for SM8250 TSENS v2.4 decoder, 6-tier hysteresis & +/-1 OPP GPU glider.
#include "EnumaThermal.h"

#include <assert.h>
#include <stdio.h>

static void test_tsens_decode(void)
{
    int32_t dc = 0;
    assert(enuma_tsens_decode_status(350u, &dc) == 0);
    assert(enuma_tsens_decode_status(SM8250_TSENS_STATUS_VALID | 352u, &dc) == 1);
    assert(dc == 352);
    assert(enuma_tsens_decode_status(SM8250_TSENS_STATUS_VALID | 0u, &dc) == 1);
    assert(dc == 0);
    assert(enuma_tsens_decode_status(SM8250_TSENS_STATUS_VALID | 0x3CEu, &dc) == 1);
    assert(dc == -50);
    assert(enuma_tsens_decode_status(SM8250_TSENS_STATUS_VALID | 0x20Cu, &dc) == 0);
    printf("PASS: test_tsens_decode\n");
}

static void test_hysteresis_transitions(void)
{
    uint32_t lvl = 0u;
    lvl = enuma_thermal_eval_level(lvl, 380, 360, 390, 300);
    assert(lvl == 0u);
    lvl = enuma_thermal_eval_level(lvl, 739, 700, 739, 350);
    assert(lvl == 0u);
    lvl = enuma_thermal_eval_level(lvl, 740, 700, 740, 350);
    assert(lvl == 1u);
    lvl = enuma_thermal_eval_level(lvl, 700, 700, 700, 350);
    assert(lvl == 1u);
    lvl = enuma_thermal_eval_level(lvl, 689, 680, 689, 350);
    assert(lvl == 0u);

    lvl = enuma_thermal_eval_level(lvl, 930, 800, 930, 380);
    assert(lvl == 4u);
    lvl = enuma_thermal_eval_level(lvl, 865, 750, 865, 380);
    assert(lvl == 3u);
    lvl = enuma_thermal_eval_level(lvl, 500, 500, 500, 500);
    assert(lvl == 5u);
    lvl = enuma_thermal_eval_level(lvl, 500, 500, 500, 485);
    assert(lvl == 5u);
    lvl = enuma_thermal_eval_level(lvl, 500, 500, 500, 399);
    assert(lvl == 0u);

    struct enuma_thermal_ceilings c = {};
    enuma_thermal_get_ceilings(0u, &c);
    assert(c.gpu_max_perf == 7u && c.allow_boost == 1u && c.cpu_max_khz[2] == 0u);
    enuma_thermal_get_ceilings(1u, &c);
    assert(c.gpu_max_perf == 6u && c.cpu_max_khz[0] == 1612800u && c.cpu_max_khz[2] == 2649600u);
    enuma_thermal_get_ceilings(4u, &c);
    assert(c.gpu_max_perf == 2u && c.allow_boost == 0u && c.cpu_max_khz[2] == 1248000u);
    enuma_thermal_get_ceilings(5u, &c);
    assert(c.gpu_max_perf == 1u && c.allow_boost == 0u && c.chg_max_fcc_ma == 500u);
    printf("PASS: test_hysteresis_transitions\n");
}

static void test_gpu_glide(void)
{
    struct enuma_thermal_glide g = { 7u, 1000u };
    /* Within 500ms window -> hold */
    assert(enuma_thermal_glide_gpu_perf(&g, 3u, 3u, 1200u) == 7u);
    /* Non-monotonic timestamp -> safe hold */
    assert(enuma_thermal_glide_gpu_perf(&g, 3u, 3u, 900u) == 7u);
    /* Step down by 1 OPP per 500ms */
    assert(enuma_thermal_glide_gpu_perf(&g, 3u, 3u, 1400u) == 6u);
    assert(enuma_thermal_glide_gpu_perf(&g, 3u, 3u, 1900u) == 5u);
    assert(enuma_thermal_glide_gpu_perf(&g, 3u, 3u, 2400u) == 4u);
    assert(enuma_thermal_glide_gpu_perf(&g, 3u, 3u, 2900u) == 3u);
    assert(enuma_thermal_glide_gpu_perf(&g, 3u, 3u, 3400u) == 3u);
    /* Step up smoothly */
    assert(enuma_thermal_glide_gpu_perf(&g, 7u, 0u, 3900u) == 4u);
    /* L5 critical bypasses glide immediately */
    assert(enuma_thermal_glide_gpu_perf(&g, 1u, 5u, 3950u) == 1u);
    printf("PASS: test_gpu_glide\n");
}

int main(void)
{
    test_tsens_decode();
    test_hysteresis_transitions();
    test_gpu_glide();
    printf("ALL THERMAL UNIT TESTS PASSED\n");
    return 0;
}

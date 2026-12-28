/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#include <assert.h>
#include <stdio.h>
#include "EnumaBootTiming.h"

int main(void)
{
    struct enuma_boot_timing_state st;
    enuma_boot_timing_reset(&st);
    assert(st.proc_pending_mask == 0xFFu);
    assert(st.marks_ns[ENUMA_BM_PE_INIT] == 0u);

    /* First-write-wins latching */
    enuma_boot_timing_mark(&st, ENUMA_BM_PE_INIT, 1250000000ULL);
    enuma_boot_timing_mark(&st, ENUMA_BM_PE_INIT, 9999000000ULL);
    assert(st.marks_ns[ENUMA_BM_PE_INIT] == 1250000000ULL);

    /* Zero timestamp encodes as 1 ns sentinel */
    enuma_boot_timing_mark(&st, ENUMA_BM_BSD_INIT, 0ULL);
    assert(st.marks_ns[ENUMA_BM_BSD_INIT] == 1ULL);

    /* Out-of-bounds is ignored */
    enuma_boot_timing_mark(&st, ENUMA_BM_COUNT, 123ULL);

    /* Rounding to 0.1s */
    assert(enuma_boot_timing_tenths(1250000000ULL) == 13u);
    assert(enuma_boot_timing_tenths(51400000000ULL) == 514u);
    assert(enuma_boot_timing_tenths(0ULL) == 0u);

    /* 19.2 MHz CNTPCT conversion (nanoseconds, exact split avoids overflow) */
    uint64_t one_sec = enuma_boot_timing_cntpct_to_ns(19200000ULL);
    assert(one_sec == 1000000000ULL);
    uint64_t half_sec = enuma_boot_timing_cntpct_to_ns(9600000ULL);
    assert(half_sec == 500000000ULL);
    uint64_t one_day = enuma_boot_timing_cntpct_to_ns(86400ULL * 19200000ULL);
    assert(one_day == 86400000000000ULL);

    assert(enuma_boot_mark_name(ENUMA_BM_FLIP_4)[0] == 'F');
    printf("PASS: test_boot_timing\n");
    return 0;
}

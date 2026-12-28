/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#include <assert.h>
#include <stdio.h>

#include "EnumaTimebaseCompat.h"

int main(void)
{
    /* Default list mode: matches prefix, skips platform & non-matching */
    assert(enuma_tb_should_rewrite(ENUMA_TB_MODE_LIST, false, 625u, 12u, "Resident Evil 4", ENUMA_TB_DEFAULT_LIST));
    assert(enuma_tb_should_rewrite(ENUMA_TB_MODE_LIST, false, 625u, 12u, "Resident Evil", "Foo, Resident Evil ,Bar"));
    assert(!enuma_tb_should_rewrite(ENUMA_TB_MODE_LIST, true, 625u, 12u, "Resident Evil", ENUMA_TB_DEFAULT_LIST));
    assert(!enuma_tb_should_rewrite(ENUMA_TB_MODE_LIST, false, 625u, 12u, "SpringBoard", ENUMA_TB_DEFAULT_LIST));
    assert(!enuma_tb_should_rewrite(ENUMA_TB_MODE_LIST, false, 125u, 3u, "Resident Evil", ENUMA_TB_DEFAULT_LIST));
    assert(!enuma_tb_should_rewrite(ENUMA_TB_MODE_OFF, false, 625u, 12u, "Resident Evil", ENUMA_TB_DEFAULT_LIST));
    assert(enuma_tb_should_rewrite(ENUMA_TB_MODE_ALL_APPS, false, 625u, 12u, "AnyGame", ""));
    assert(!enuma_tb_should_rewrite(ENUMA_TB_MODE_ALL_APPS, true, 625u, 12u, "backboardd", ""));
    printf("PASS test_timebase_compat\n");
    return 0;
}

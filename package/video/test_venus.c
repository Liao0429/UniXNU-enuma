// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host ASan+UBSan unit test for SM8250-AC Venus core HFI helpers.
#include "EnumaVenusCore.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    struct enuma_venus_ctx ctx;
    enuma_venus_init_ctx(&ctx);
    assert(ctx.state == ENUMA_VENUS_OFF);
    assert(ctx.pas_id == 0x09u);
    assert(ctx.core_hz == 200000000u);
    assert(ctx.ahb_hz == 200000000u);

    uint8_t buf[32];
    size_t len = 0u;
    assert(enuma_venus_encode_sys_init(buf, 8u, ENUMA_HFI_ARCH_TYPE_V5, &len) == -1);
    assert(enuma_venus_encode_sys_init(buf, sizeof(buf), ENUMA_HFI_ARCH_TYPE_V5, &len) == 0);
    assert(len == ENUMA_HFI_SYS_INIT_PKT_BYTES);

    /* Craft valid SYS_INIT_DONE response */
    uint8_t resp[16];
    memset(resp, 0, sizeof(resp));
    resp[0] = 16u; /* size */
    resp[4] = 0x01u; resp[5] = 0x00u; resp[6] = 0x02u; resp[7] = 0x00u; /* ENUMA_HFI_MSG_SYS_INIT_DONE */
    uint32_t err_type = 0xFFFFFFFFu;
    assert(enuma_venus_parse_sys_init_done(resp, sizeof(resp), &err_type) == 0);
    assert(err_type == 0u);

    /* Bad error code */
    resp[8] = 5u;
    assert(enuma_venus_parse_sys_init_done(resp, sizeof(resp), &err_type) == -4);
    assert(err_type == 5u);

    /* Truncated / wrong type */
    assert(enuma_venus_parse_sys_init_done(resp, 8u, &err_type) == -1);
    resp[0] = 32u;
    assert(enuma_venus_parse_sys_init_done(resp, sizeof(resp), &err_type) == -2);

    /* Firmware bounds checks */
    assert(enuma_venus_validate_fw_bounds(0u, 1024u) == -1);
    assert(enuma_venus_validate_fw_bounds(32u, 1024u) == -2);
    assert(enuma_venus_validate_fw_bounds(2048u, 1024u) == -1);
    assert(enuma_venus_validate_fw_bounds(640u * 1024u, 5u * 1024u * 1024u) == 0);

    printf("ALL VENUS CORE UNIT TESTS PASSED\n");
    return 0;
}

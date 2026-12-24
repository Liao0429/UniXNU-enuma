// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8250-AC (kona) Venus 5.x HFI packet & state-machine implementation.
#include "EnumaVenusCore.h"
#include <string.h>

static void put_le32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static uint32_t get_le32(const uint8_t *p)
{
    return (uint32_t)p[0] |
           ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

void enuma_venus_init_ctx(struct enuma_venus_ctx *ctx)
{
    if (!ctx) {
        return;
    }
    memset(ctx, 0, sizeof(*ctx));
    ctx->state = ENUMA_VENUS_OFF;
    ctx->pas_id = ENUMA_VENUS_PAS_ID;
    ctx->core_hz = ENUMA_VENUS_CORE_FREQ_HZ;
    ctx->ahb_hz = ENUMA_VENUS_AHB_FREQ_HZ;
}

int enuma_venus_encode_sys_init(uint8_t *out, size_t cap, uint32_t arch_type, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SYS_INIT_PKT_BYTES) {
        return -1;
    }
    put_le32(out + 0, ENUMA_HFI_SYS_INIT_PKT_BYTES);
    put_le32(out + 4, ENUMA_HFI_CMD_SYS_INIT);
    put_le32(out + 8, arch_type);
    if (out_len) {
        *out_len = ENUMA_HFI_SYS_INIT_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_parse_sys_init_done(const uint8_t *buf, size_t len, uint32_t *out_err_type)
{
    if (!buf || len < 12u) {
        return -1;
    }
    const uint32_t pkt_sz = get_le32(buf + 0);
    const uint32_t pkt_type = get_le32(buf + 4);
    const uint32_t err_type = get_le32(buf + 8);
    if (pkt_sz < 12u || pkt_sz > len) {
        return -2;
    }
    if (pkt_type != ENUMA_HFI_MSG_SYS_INIT_DONE) {
        return -3;
    }
    if (out_err_type) {
        *out_err_type = err_type;
    }
    return (err_type == 0u) ? 0 : -4;
}

int enuma_venus_validate_fw_bounds(size_t fw_size, size_t region_size)
{
    if (fw_size == 0u || region_size == 0u || fw_size > region_size) {
        return -1;
    }
    /* Reject absurdly small headers (< 64B ELF) */
    if (fw_size < 64u) {
        return -2;
    }
    return 0;
}

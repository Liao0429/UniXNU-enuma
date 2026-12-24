// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8250-AC (kona) Venus 5.x video codec minimal bring-up & HFI packet helpers.
// Hardware evidence from enuma fdt-live.dts:
//   - qcom,venus@aab0000 (compatible = "qcom,pil-tz-generic", reg = 0xaab0000..0xaab2000)
//   - qcom,pas-id = 0x09
//   - qcom,videocc@abf0000 (reg = 0xabf0000..0xac00000, xo/core/ahb @ 200 MHz)
// Strictly gated behind boot-arg enuma-venus=1 (default 0 / disabled).
#ifndef ENUMA_VENUS_CORE_H
#define ENUMA_VENUS_CORE_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ENUMA_VENUS_BASE_PHYS       0x0AAB0000ULL
#define ENUMA_VENUS_REG_SIZE        0x00002000ULL
#define ENUMA_VENUS_PAS_ID          0x09u

#define ENUMA_VIDEOCC_BASE_PHYS     0x0ABF0000ULL
#define ENUMA_VIDEOCC_REG_SIZE      0x00010000ULL
#define ENUMA_VENUS_CORE_FREQ_HZ    200000000u  /* 0x0bebc200 from fdt-live.dts */
#define ENUMA_VENUS_AHB_FREQ_HZ     200000000u

/* Minimal HFI packet types (Qualcomm Venus HFI v4/v5) */
#define ENUMA_HFI_CMD_SYS_INIT          0x00010001u
#define ENUMA_HFI_CMD_SYS_PC_PREP       0x00010002u
#define ENUMA_HFI_CMD_SYS_GET_PROPERTY  0x00010005u
#define ENUMA_HFI_MSG_SYS_INIT_DONE     0x00020001u
#define ENUMA_HFI_MSG_SYS_PROPERTY_INFO 0x00020002u

#define ENUMA_HFI_SYS_INIT_PKT_BYTES    12u
#define ENUMA_HFI_ARCH_TYPE_V5          0u

enum enuma_venus_state {
    ENUMA_VENUS_OFF = 0,
    ENUMA_VENUS_CLK_ON = 1,
    ENUMA_VENUS_FW_LOADED = 2,
    ENUMA_VENUS_HFI_READY = 3,
    ENUMA_VENUS_ERR = -1
};

struct enuma_hfi_sys_init_pkt {
    uint32_t size;
    uint32_t packet_type;
    uint32_t arch_type;
};

struct enuma_venus_ctx {
    int state;
    uint32_t last_err;
    uint32_t pas_id;
    uint32_t core_hz;
    uint32_t ahb_hz;
    uint32_t init_done_ok;
};

void enuma_venus_init_ctx(struct enuma_venus_ctx *ctx);
int enuma_venus_encode_sys_init(uint8_t *out, size_t cap, uint32_t arch_type, size_t *out_len);
int enuma_venus_parse_sys_init_done(const uint8_t *buf, size_t len, uint32_t *out_err_type);
int enuma_venus_validate_fw_bounds(size_t fw_size, size_t region_size);

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_VENUS_CORE_H */

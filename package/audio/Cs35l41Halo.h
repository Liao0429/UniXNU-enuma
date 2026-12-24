// SPDX-License-Identifier: BSD-2-Clause-Patent
// CS35L41 Halo DSP firmware loader & runtime control for enuma (Xiaomi Pad 5 Pro 5G).
#ifndef ENUMA_CS35L41_HALO_H
#define ENUMA_CS35L41_HALO_H

#include "Cs35l41Amp.h"

#ifdef __cplusplus
extern "C" {
#endif

// CS35L41 Halo DSP memory & control registers.
#define CS35L41_DSP1_XM_PACKED_BASE     0x02000000u
#define CS35L41_DSP1_XM_UNPACKED_BASE   0x02800000u
#define CS35L41_DSP1_YM_PACKED_BASE     0x02C00000u
#define CS35L41_DSP1_YM_UNPACKED_BASE   0x03400000u
#define CS35L41_DSP1_PM_PACKED_BASE     0x03800000u

#define CS35L41_DSP1_CORE_SOFT_RESET    0x02B80010u
#define CS35L41_DSP1_SCRATCH1           0x02B805C0u
#define CS35L41_DSP1_CCM_CORE_CONTROL   0x02BC1000u
#define CS35L41_DSP1_MPU_BANK_BASE      0x02BC3000u
#define CS35L41_DSP1_MPU_LOCK_CONFIG    0x02BC3140u

#define CS35L41_REG_DSP1RX1_INPUT       0x00004C40u
#define CS35L41_REG_DSP1RX2_INPUT       0x00004C44u
#define CS35L41_REG_DSP1RX3_INPUT       0x00004C48u
#define CS35L41_REG_DSP1RX4_INPUT       0x00004C4Cu
#define CS35L41_REG_DSP1RX5_INPUT       0x00004C50u
#define CS35L41_REG_DSP1RX6_INPUT       0x00004C54u

#define CS35L41_INPUT_SRC_ASPRX1        0x08u
#define CS35L41_INPUT_SRC_ASPRX2        0x09u
#define CS35L41_INPUT_SRC_VMON          0x18u
#define CS35L41_INPUT_SRC_IMON          0x19u
#define CS35L41_INPUT_SRC_VPMON         0x28u
#define CS35L41_INPUT_SRC_VBSTMON       0x29u
#define CS35L41_INPUT_SRC_DSP1TX1       0x32u

#define CS35L41_HALO_ALG_FW_CSPL        0x400A4u
#define CS35L41_HALO_ALG_CSPL           0xCDu

#define CS35L41_HALO_TRANSFER_BYTES     28u /* 4-byte reg addr + 28-byte data <= 32B EnumaGeniI2c limit */

#define CS35L41_HALO_ERR_NOFW           (-2)
#define CS35L41_HALO_ERR_ALG            (-71)
#define CS35L41_HALO_ERR_STATE          (-110)

struct cs35l41_halo_seg {
    uint8_t kind;
    uint32_t reg;
    const uint8_t *data;
    size_t len;
};

struct cs35l41_halo_coeff {
    uint16_t kind;
    uint32_t alg_id;
    uint32_t offset;
    const uint8_t *data;
    size_t len;
};

struct cs35l41_halo_tuning {
    const char *prefix;
    const struct cs35l41_halo_coeff *coeffs;
    uint32_t coeff_count;
};

struct cs35l41_halo_bundle {
    uint8_t available;
    uint32_t halo_state_word;
    uint32_t cspl_state_word;
    uint32_t cspl_error_word;
    uint32_t cal_ambient_word;
    uint32_t ch_bal_word;
    const struct cs35l41_halo_seg *segs;
    uint32_t seg_count;
    const struct cs35l41_halo_tuning *tunings;
    uint32_t tuning_count;
};

extern const struct cs35l41_halo_bundle enuma_cs35l41_halo_bundle;

int cs35l41_halo_load_and_start_one(struct cs35l41_amp *amp,
                                    const struct cs35l41_halo_bundle *bundle);

unsigned cs35l41_halo_load_and_start_all(struct cs35l41_amp amps[ENUMA_CS35L41_COUNT],
                                         const struct cs35l41_halo_bundle *bundle,
                                         uint32_t *out_fail_mask,
                                         int *out_first_rc);

#ifdef __cplusplus
}
#endif

#endif // ENUMA_CS35L41_HALO_H

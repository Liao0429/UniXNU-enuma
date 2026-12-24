// SPDX-License-Identifier: BSD-2-Clause-Patent
// CS35L41 Halo DSP firmware loader & runtime start for enuma (Xiaomi Pad 5 Pro 5G).
// Adapted from UniXNU-sheng/package/ShengCs35Halo.c (BSD-2-Clause-Patent).
#include "Cs35l41Halo.h"
#include <string.h>

static void halo_put_be32(uint8_t *dst, uint32_t v)
{
    dst[0] = (uint8_t)((v >> 24) & 0xFFu);
    dst[1] = (uint8_t)((v >> 16) & 0xFFu);
    dst[2] = (uint8_t)((v >> 8) & 0xFFu);
    dst[3] = (uint8_t)(v & 0xFFu);
}

static int halo_write_block(const struct cs35l41_amp *amp, uint32_t reg,
                            const uint8_t *data, size_t len)
{
    uint8_t pkt[4u + CS35L41_HALO_TRANSFER_BYTES];
    size_t off = 0u;
    if (!amp || !amp->bus || !amp->bus->i2c_write || (len & 3u) != 0u) {
        return CS35L41_ERR_PARAM;
    }
    while (off < len) {
        size_t chunk = len - off;
        if (chunk > CS35L41_HALO_TRANSFER_BYTES) {
            chunk = CS35L41_HALO_TRANSFER_BYTES;
        }
        halo_put_be32(&pkt[0], reg + (uint32_t)off);
        memcpy(&pkt[4], data + off, chunk);
        int rc = amp->bus->i2c_write(amp->bus->ctx, amp->board.bus_id,
                                     amp->board.i2c_addr, pkt, 4u + chunk, 0);
        if (rc != 0) {
            return CS35L41_ERR_IO;
        }
        off += chunk;
    }
    return CS35L41_OK;
}

static void halo_delay_ms(const struct cs35l41_amp *amp, unsigned ms)
{
    if (amp && amp->bus && amp->bus->delay_us) {
        amp->bus->delay_us(amp->bus->ctx, ms * 1000u);
    }
}

struct halo_alg_entry {
    uint32_t id;
    uint32_t xm_base;
    uint32_t ym_base;
};

static int halo_read_alg_table(const struct cs35l41_amp *amp,
                               struct halo_alg_entry *out_algs,
                               unsigned max_algs,
                               unsigned *out_count)
{
    uint32_t hdr[10];
    for (unsigned i = 0u; i < 10u; ++i) {
        int rc = cs35l41_reg_read32(amp, CS35L41_DSP1_XM_UNPACKED_BASE + i * 4u, &hdr[i]);
        if (rc != CS35L41_OK) return rc;
    }
    uint32_t n_algs = hdr[9];
    if (n_algs == 0u || n_algs > 32u || (n_algs + 1u) > max_algs) {
        return CS35L41_HALO_ERR_ALG;
    }
    // Firmware owns the first algorithm entry in the 40-byte header (hdr[3..8]).
    out_algs[0].id = hdr[3];
    out_algs[0].xm_base = hdr[5];
    out_algs[0].ym_base = hdr[7];
    uint32_t base = CS35L41_DSP1_XM_UNPACKED_BASE + 40u;
    for (unsigned i = 0u; i < n_algs; ++i) {
        uint32_t w[6];
        for (unsigned j = 0u; j < 6u; ++j) {
            int rc = cs35l41_reg_read32(amp, base + i * 24u + j * 4u, &w[j]);
            if (rc != CS35L41_OK) return rc;
        }
        out_algs[i + 1u].id = w[0];
        out_algs[i + 1u].xm_base = w[2];
        out_algs[i + 1u].ym_base = w[4]; // w[3] is xm_words, w[4] is ym_base
    }
    uint32_t trailer = 0u;
    int rc = cs35l41_reg_read32(amp, base + n_algs * 24u, &trailer);
    if (rc != CS35L41_OK || trailer != 0x00BEDEADu) {
        return CS35L41_HALO_ERR_ALG;
    }
    *out_count = n_algs + 1u;
    return CS35L41_OK;
}

static const struct halo_alg_entry *halo_find_alg(const struct halo_alg_entry *algs,
                                                  unsigned count, uint32_t id)
{
    for (unsigned i = 0u; i < count; ++i) {
        if (algs[i].id == id) return &algs[i];
    }
    return NULL;
}

static const struct cs35l41_halo_tuning *halo_find_tuning(const struct cs35l41_halo_bundle *bundle,
                                                          const char *prefix)
{
    if (!bundle || !prefix) return NULL;
    for (uint32_t i = 0u; i < bundle->tuning_count; ++i) {
        if (bundle->tunings[i].prefix && strcmp(bundle->tunings[i].prefix, prefix) == 0) {
            return &bundle->tunings[i];
        }
    }
    return NULL;
}

static int halo_coeff_reg(const struct halo_alg_entry *alg, uint16_t kind, uint32_t off,
                          uint32_t *out_reg)
{
    uint32_t reg = 0u;
    switch (kind) {
    case 5:
        reg = CS35L41_DSP1_XM_UNPACKED_BASE + (alg->xm_base * 4u) + off;
        break;
    case 6:
        reg = CS35L41_DSP1_YM_UNPACKED_BASE + (alg->ym_base * 4u) + off;
        break;
    case 0x11:
        reg = CS35L41_DSP1_XM_PACKED_BASE + ((alg->xm_base * 3u + off) & ~3u);
        break;
    case 0x12:
        reg = CS35L41_DSP1_YM_PACKED_BASE + ((alg->ym_base * 3u + off) & ~3u);
        break;
    default:
        return CS35L41_ERR_PARAM;
    }
    *out_reg = reg;
    return CS35L41_OK;
}

static int halo_unlock_and_open_mpu(const struct cs35l41_amp *amp)
{
    int rc = cs35l41_reg_write32(amp, CS35L41_DSP1_MPU_LOCK_CONFIG, 0x00005555u);
    if (rc != CS35L41_OK) return rc;
    rc = cs35l41_reg_write32(amp, CS35L41_DSP1_MPU_LOCK_CONFIG, 0x0000AAAAu);
    if (rc != CS35L41_OK) return rc;
    for (uint32_t bank = 0u; bank < 4u; ++bank) {
        uint32_t b = CS35L41_DSP1_MPU_BANK_BASE + bank * 24u;
        (void)cs35l41_reg_write32(amp, b + 0u, 0xFFFFFFFFu);
        (void)cs35l41_reg_write32(amp, b + 4u, 0xFFFFFFFFu);
        (void)cs35l41_reg_write32(amp, b + 8u, 0xFFFFFFFFu);
        (void)cs35l41_reg_write32(amp, b + 12u, 0xFFFFFFFFu);
        (void)cs35l41_reg_write32(amp, b + 20u, 0xFFFFFFFFu);
    }
    (void)cs35l41_reg_write32(amp, 0x02BC3104u, 0u);
    (void)cs35l41_reg_write32(amp, 0x02BC310Cu, 0u);
    (void)cs35l41_reg_write32(amp, 0x02BC3114u, 0u);
    return cs35l41_reg_write32(amp, CS35L41_DSP1_MPU_LOCK_CONFIG, 0u);
}

int cs35l41_halo_load_and_start_one(struct cs35l41_amp *amp,
                                    const struct cs35l41_halo_bundle *bundle)
{
    if (!amp || !amp->probed) return CS35L41_ERR_PARAM;
    if (!bundle || !bundle->available || bundle->seg_count == 0u) return CS35L41_HALO_ERR_NOFW;

    const struct cs35l41_halo_tuning *tuning = halo_find_tuning(bundle, amp->board.prefix);
    if (!tuning) return CS35L41_HALO_ERR_NOFW;

    // Ensure amp is muted & DAC detached before touching DSP memory.
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DAC_PCM1_SRC, 0u);
    (void)cs35l41_reg_update_bits(amp, CS35L41_REG_PWR_CTRL2, CS35L41_AMP_EN_MASK, 0u);

    // Enable DSP clock and stop/reset Halo core.
    int rc = cs35l41_reg_write32(amp, CS35L41_REG_DSP_CLK_CTRL, 0x3u);
    if (rc != CS35L41_OK) goto fail;
    rc = cs35l41_reg_write32(amp, CS35L41_DSP1_CCM_CORE_CONTROL, 0x80u);
    if (rc != CS35L41_OK) goto fail;
    rc = cs35l41_reg_update_bits(amp, CS35L41_DSP1_CORE_SOFT_RESET, 1u, 1u);
    if (rc != CS35L41_OK) goto fail;

    // Write all WMFW firmware segments.
    for (uint32_t i = 0u; i < bundle->seg_count; ++i) {
        rc = halo_write_block(amp, bundle->segs[i].reg, bundle->segs[i].data, bundle->segs[i].len);
        if (rc != CS35L41_OK) goto fail;
    }

    // Read algorithm table from XM unpacked base.
    struct halo_alg_entry algs[16];
    unsigned alg_count = 0u;
    rc = halo_read_alg_table(amp, algs, 16u, &alg_count);
    if (rc != CS35L41_OK) goto fail;

    const struct halo_alg_entry *fw_alg = halo_find_alg(algs, alg_count, CS35L41_HALO_ALG_FW_CSPL);
    const struct halo_alg_entry *cspl_alg = halo_find_alg(algs, alg_count, CS35L41_HALO_ALG_CSPL);
    if (!fw_alg || !cspl_alg) { rc = CS35L41_HALO_ERR_ALG; goto fail; }

    // Relocate and write per-speaker WMDR tuning coefficients.
    for (uint32_t i = 0u; i < tuning->coeff_count; ++i) {
        const struct cs35l41_halo_coeff *c = &tuning->coeffs[i];
        const struct halo_alg_entry *a = halo_find_alg(algs, alg_count, c->alg_id);
        if (!a) { rc = CS35L41_HALO_ERR_ALG; goto fail; }
        uint32_t reg = 0u;
        rc = halo_coeff_reg(a, c->kind, c->offset, &reg);
        if (rc != CS35L41_OK) goto fail;
        rc = halo_write_block(amp, reg, c->data, c->len);
        if (rc != CS35L41_OK) goto fail;
    }

    // Clear HALO_STATE and seed CAL_AMBIENT = 30 degC.
    uint32_t halo_state_reg = CS35L41_DSP1_XM_UNPACKED_BASE + (fw_alg->xm_base + bundle->halo_state_word) * 4u;
    uint32_t cal_amb_reg = CS35L41_DSP1_XM_UNPACKED_BASE + (cspl_alg->xm_base + bundle->cal_ambient_word) * 4u;
    (void)cs35l41_reg_write32(amp, halo_state_reg, 0u);
    (void)cs35l41_reg_write32(amp, cal_amb_reg, 30u);

    // Route ASP RX1/RX2 + VMON/IMON/VPMON/VBSTMON into DSP1RX1..6.
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DSP1RX1_INPUT, CS35L41_INPUT_SRC_ASPRX1);
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DSP1RX2_INPUT, CS35L41_INPUT_SRC_ASPRX2);
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DSP1RX3_INPUT, CS35L41_INPUT_SRC_VBSTMON);
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DSP1RX4_INPUT, CS35L41_INPUT_SRC_IMON);
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DSP1RX5_INPUT, CS35L41_INPUT_SRC_VMON);
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DSP1RX6_INPUT, CS35L41_INPUT_SRC_VPMON);

    // Open MPU and start Halo core.
    rc = halo_unlock_and_open_mpu(amp);
    if (rc != CS35L41_OK) goto fail;
    rc = cs35l41_reg_update_bits(amp, CS35L41_DSP1_CCM_CORE_CONTROL, 0x281u, 0x281u);
    if (rc != CS35L41_OK) goto fail;

    // Poll HALO_STATE == 2 (up to 100 ms).
    uint32_t state = 0u;
    int booted = 0;
    for (unsigned t = 0u; t < 100u; ++t) {
        if (cs35l41_reg_read32(amp, halo_state_reg, &state) == CS35L41_OK && state == 2u) {
            booted = 1;
            break;
        }
        halo_delay_ms(amp, 1u);
    }
    if (!booted) {
        rc = CS35L41_HALO_ERR_STATE;
        goto fail;
    }

    // Route DAC from DSP1TX1 (0x32), enable stock Class-H tracking & 8.5 dB gain (-5 dB noise floor, -3 dB max w/ -4 dBFS HAL).
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DAC_PCM1_SRC, CS35L41_INPUT_SRC_DSP1TX1);
    (void)cs35l41_reg_update_bits(amp, CS35L41_REG_PWR_CTRL3,
                                  CS35L41_CLASS_H_EN_BIT, CS35L41_CLASS_H_EN_BIT);
    (void)cs35l41_reg_update_bits(amp, CS35L41_REG_AMP_GAIN_CTRL,
                                  (0x1Fu << 5) | CS35L41_AMP_GAIN_ZC_BIT,
                                  (0x05u << 5) | CS35L41_AMP_GAIN_ZC_BIT);
    amp->halo_active = 1u;
    return CS35L41_OK;

fail:
    // Safe fallback to DSP-bypass ASPRX1 on every failure path.
    (void)cs35l41_reg_write32(amp, CS35L41_DSP1_CCM_CORE_CONTROL, 0x80u);
    (void)cs35l41_reg_write32(amp, CS35L41_REG_DAC_PCM1_SRC, CS35L41_INPUT_SRC_ASPRX1);
    amp->halo_active = 0u;
    return rc;
}

unsigned cs35l41_halo_load_and_start_all(struct cs35l41_amp amps[ENUMA_CS35L41_COUNT],
                                         const struct cs35l41_halo_bundle *bundle,
                                         uint32_t *out_fail_mask,
                                         int *out_first_rc)
{
    unsigned ok = 0u;
    uint32_t fail_mask = 0u;
    int first_rc = CS35L41_OK;
    if (!amps) {
        if (out_fail_mask) *out_fail_mask = 0xFFu;
        if (out_first_rc) *out_first_rc = CS35L41_ERR_PARAM;
        return 0u;
    }
    for (unsigned i = 0u; i < ENUMA_CS35L41_COUNT; ++i) {
        if (!amps[i].probed) {
            fail_mask |= (1u << i);
            continue;
        }
        int rc = cs35l41_halo_load_and_start_one(&amps[i], bundle);
        if (rc == CS35L41_OK) {
            ++ok;
        } else {
            fail_mask |= (1u << i);
            if (first_rc == CS35L41_OK) first_rc = rc;
        }
    }
    if (out_fail_mask) *out_fail_mask = fail_mask;
    if (out_first_rc) *out_first_rc = first_rc;
    return ok;
}

// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host unit tests for Stage 2 PM8150 SPMI RTC offset persistence (EnumaRtcCore.h).
#include "EnumaRtcCore.h"

#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

struct mock_spmi_ctx {
    uint16_t expected_apid;
    uint8_t  ctrl;
    const uint32_t *seq;
    size_t seq_len;
    size_t read_idx;
    int fail_at_call;
    int calls;
    int bad_apid_seen;
    int bad_reg_seen;
};

static int mock_spmi_read(void *vctx, uint16_t apid, uint8_t reg, uint8_t *out_val)
{
    struct mock_spmi_ctx *ctx = (struct mock_spmi_ctx *)vctx;
    if (apid != ctx->expected_apid) {
        ctx->bad_apid_seen = 1;
        return -1;
    }
    if (ctx->fail_at_call >= 0 && ctx->calls == ctx->fail_at_call) {
        ctx->calls++;
        return -1;
    }
    ctx->calls++;

    if (reg == ENUMA_RTC_PMIC_CTRL) {
        *out_val = ctx->ctrl;
        return 0;
    }
    if (reg < ENUMA_RTC_PMIC_RDATA0 || reg > ENUMA_RTC_PMIC_RDATA3) {
        ctx->bad_reg_seen = 1;
        return -1;
    }

    size_t idx = ctx->read_idx;
    if (idx >= ctx->seq_len)
        idx = ctx->seq_len - 1u;
    const uint32_t val = ctx->seq[idx];
    const unsigned byte_idx = (unsigned)(reg - ENUMA_RTC_PMIC_RDATA0);
    *out_val = (uint8_t)((val >> (byte_idx * 8u)) & 0xFFu);
    if (byte_idx == 3u)
        ctx->read_idx++;
    return 0;
}

struct mock_arbiter_ctx {
    uint32_t version;
    uint32_t features;
    uint32_t apid_map[16];
    uint32_t cnfg_own[16];
};

static uint32_t mock_core_rd32(void *vctx, uint32_t off)
{
    const struct mock_arbiter_ctx *ctx = (const struct mock_arbiter_ctx *)vctx;
    if (off == ENUMA_RTC_SPMI_CORE_VER_OFF)
        return ctx->version;
    if (off == ENUMA_RTC_SPMI_CORE_FEAT_OFF)
        return ctx->features;
    if (off >= ENUMA_RTC_SPMI_APID_MAP_OFF &&
        off < ENUMA_RTC_SPMI_APID_MAP_OFF + (uint32_t)(sizeof(ctx->apid_map))) {
        return ctx->apid_map[(off - ENUMA_RTC_SPMI_APID_MAP_OFF) / 4u];
    }
    return 0u;
}

static uint32_t mock_cnfg_rd32(void *vctx, uint32_t off)
{
    const struct mock_arbiter_ctx *ctx = (const struct mock_arbiter_ctx *)vctx;
    if (off >= ENUMA_RTC_SPMI_CNFG_OWN_OFF &&
        off < ENUMA_RTC_SPMI_CNFG_OWN_OFF + (uint32_t)(sizeof(ctx->cnfg_own))) {
        return ctx->cnfg_own[(off - ENUMA_RTC_SPMI_CNFG_OWN_OFF) / 4u];
    }
    return 0u;
}

static void test_record_layout(void)
{
    assert(sizeof(enuma_rtc_offset_record_t) == 32u);
    assert(offsetof(enuma_rtc_offset_record_t, magic) == 0u);
    assert(offsetof(enuma_rtc_offset_record_t, version) == 8u);
    assert(offsetof(enuma_rtc_offset_record_t, saved_raw) == 12u);
    assert(offsetof(enuma_rtc_offset_record_t, offset_sec) == 16u);
    assert(offsetof(enuma_rtc_offset_record_t, reserved) == 24u);
    assert(offsetof(enuma_rtc_offset_record_t, crc32) == 28u);
    printf("PASS: test_record_layout\n");
}

static void test_crc32_vector(void)
{
    static const uint8_t vec[] = {'1', '2', '3', '4', '5', '6', '7', '8', '9'};
    assert(enuma_rtc_crc32(vec, sizeof(vec)) == 0xCBF43926u);
    assert(enuma_rtc_crc32(vec, 0u) == 0x00000000u);
    assert(enuma_rtc_crc32(NULL, 0u) == 0x00000000u);
    assert(enuma_rtc_crc32(NULL, 4u) == 0x00000000u);
    printf("PASS: test_crc32_vector\n");
}

static void test_encode_decode_and_rejects(void)
{
    uint8_t buf[32];
    enuma_rtc_offset_record_t rec;

    const uint32_t raw = 123456u;
    const int64_t offset = 1734374400LL - (int64_t)raw;
    assert(enuma_rtc_record_encode(raw, offset, buf) == ENUMA_RTC_OK);
    assert(enuma_rtc_record_decode(buf, &rec) == ENUMA_RTC_OK);
    assert(rec.magic == ENUMA_RTC_RECORD_MAGIC);
    assert(rec.version == ENUMA_RTC_RECORD_VERSION);
    assert(rec.saved_raw == raw);
    assert(rec.offset_sec == offset);
    assert(rec.reserved == 0u);
    assert(rec.crc32 == enuma_rtc_crc32(buf, 28u));

    // Negative offset roundtrip
    uint8_t neg_buf[32];
    const int64_t neg_off = -265625600LL;
    assert(enuma_rtc_record_encode(2000000000u, neg_off, neg_buf) == ENUMA_RTC_OK);
    assert(enuma_rtc_record_decode(neg_buf, &rec) == ENUMA_RTC_OK);
    assert(rec.saved_raw == 2000000000u);
    assert(rec.offset_sec == neg_off);

    // Corrupt every single byte [0..31] -> must be rejected
    for (size_t i = 0u; i < 32u; ++i) {
        uint8_t bad[32];
        memcpy(bad, buf, 32u);
        bad[i] ^= 0x01u;
        assert(enuma_rtc_record_decode(bad, &rec) < 0);
    }

    // Bad magic even with valid CRC32
    {
        uint8_t bad[32];
        memcpy(bad, buf, 32u);
        enuma_rtc_put_le64(bad + 0u, 0x4241444D41474943ULL);
        enuma_rtc_put_le32(bad + 28u, enuma_rtc_crc32(bad, 28u));
        assert(enuma_rtc_record_decode(bad, &rec) == ENUMA_RTC_ERR_MAGIC);
    }

    // Bad version even with valid CRC32
    {
        uint8_t bad[32];
        memcpy(bad, buf, 32u);
        enuma_rtc_put_le32(bad + 8u, 2u);
        enuma_rtc_put_le32(bad + 28u, enuma_rtc_crc32(bad, 28u));
        assert(enuma_rtc_record_decode(bad, &rec) == ENUMA_RTC_ERR_VERSION);

        enuma_rtc_put_le32(bad + 8u, 0u);
        enuma_rtc_put_le32(bad + 28u, enuma_rtc_crc32(bad, 28u));
        assert(enuma_rtc_record_decode(bad, &rec) == ENUMA_RTC_ERR_VERSION);
    }

    // Non-zero reserved even with valid CRC32
    {
        uint8_t bad[32];
        memcpy(bad, buf, 32u);
        enuma_rtc_put_le32(bad + 24u, 1u);
        enuma_rtc_put_le32(bad + 28u, enuma_rtc_crc32(bad, 28u));
        assert(enuma_rtc_record_decode(bad, &rec) == ENUMA_RTC_ERR_RESERVED);
    }

    // NULL argument checks
    assert(enuma_rtc_record_encode(0u, 0, NULL) == ENUMA_RTC_ERR_PARAM);
    assert(enuma_rtc_record_decode(NULL, &rec) == ENUMA_RTC_ERR_PARAM);
    assert(enuma_rtc_record_decode(buf, NULL) == ENUMA_RTC_ERR_PARAM);
    printf("PASS: test_encode_decode_and_rejects\n");
}

static void test_compute_restore(void)
{
    uint8_t buf[32];
    int64_t wall = 0;
    int64_t off = 0;

    // 1. Monotonic restore across reboot (boot_raw >= saved_raw)
    const uint32_t saved_raw = 100000u;
    const int64_t saved_wall = 1734374400LL;  // 2024-12-16T18:40:00Z
    const int64_t saved_off = saved_wall - (int64_t)saved_raw;
    assert(enuma_rtc_record_encode(saved_raw, saved_off, buf) == ENUMA_RTC_OK);

    assert(enuma_rtc_compute_restore(buf, saved_raw, &wall, &off) == ENUMA_RTC_OK);
    assert(wall == saved_wall);
    assert(off == saved_off);

    const uint32_t boot_raw = saved_raw + 86400u;
    assert(enuma_rtc_compute_restore(buf, boot_raw, &wall, &off) == ENUMA_RTC_OK);
    assert(wall == saved_wall + 86400LL);
    assert(wall > saved_wall);
    assert(off == saved_off);

    // Negative offset monotonic restore
    {
        uint8_t nbuf[32];
        const uint32_t n_saved_raw = 2000000000u;
        const int64_t n_off = saved_wall - (int64_t)n_saved_raw;
        assert(enuma_rtc_record_encode(n_saved_raw, n_off, nbuf) == ENUMA_RTC_OK);
        assert(enuma_rtc_compute_restore(nbuf, n_saved_raw + 300u, &wall, NULL) == ENUMA_RTC_OK);
        assert(wall == saved_wall + 300LL);
    }

    // 2. Battery-drain counter reset (boot_raw < saved_raw)
    assert(enuma_rtc_compute_restore(buf, saved_raw - 1u, &wall, &off) == ENUMA_RTC_ERR_COUNTER_RESET);
    assert(enuma_rtc_compute_restore(buf, 0u, &wall, &off) == ENUMA_RTC_ERR_COUNTER_RESET);

    // 3. Out-of-range wall clock rejected (< 2023-01-01 and > 2040-01-01)
    {
        uint8_t b_low[32];
        assert(enuma_rtc_record_encode(100u, ENUMA_RTC_WALL_MIN_SEC - 1LL - 100LL, b_low) == ENUMA_RTC_OK);
        assert(enuma_rtc_compute_restore(b_low, 100u, &wall, &off) == ENUMA_RTC_ERR_RANGE);
        // Advancing by 1s lands exactly on ENUMA_RTC_WALL_MIN_SEC -> accepted
        assert(enuma_rtc_compute_restore(b_low, 101u, &wall, &off) == ENUMA_RTC_OK);
        assert(wall == ENUMA_RTC_WALL_MIN_SEC);

        uint8_t b_high[32];
        assert(enuma_rtc_record_encode(100u, ENUMA_RTC_WALL_MAX_SEC - 100LL, b_high) == ENUMA_RTC_OK);
        assert(enuma_rtc_compute_restore(b_high, 100u, &wall, &off) == ENUMA_RTC_OK);
        assert(wall == ENUMA_RTC_WALL_MAX_SEC);
        // Advancing by 1s exceeds ENUMA_RTC_WALL_MAX_SEC -> rejected
        assert(enuma_rtc_compute_restore(b_high, 101u, &wall, &off) == ENUMA_RTC_ERR_RANGE);
    }

    printf("PASS: test_compute_restore\n");
}

static void test_should_save(void)
{
    int64_t new_off = 0;
    const uint32_t raw = 50000u;
    const int64_t valid_wall = 1734374400LL;
    const int64_t expected_off = valid_wall - (int64_t)raw;

    // Invalid wall clocks ignored even on first save
    assert(enuma_rtc_should_save(0, 0, raw, 0LL, &new_off) == 0);
    assert(enuma_rtc_should_save(0, 0, raw, ENUMA_RTC_WALL_MIN_SEC - 1LL, &new_off) == 0);
    assert(enuma_rtc_should_save(0, 0, raw, ENUMA_RTC_WALL_MAX_SEC + 1LL, &new_off) == 0);

    // First save (!has_offset)
    assert(enuma_rtc_should_save(0, 0, raw, valid_wall, &new_off) == 1);
    assert(new_off == expected_off);

    // Boundary valid wall timestamps
    assert(enuma_rtc_should_save(0, 0, raw, ENUMA_RTC_WALL_MIN_SEC, &new_off) == 1);
    assert(enuma_rtc_should_save(0, 0, raw, ENUMA_RTC_WALL_MAX_SEC, &new_off) == 1);

    // < 2s jitter ignored (0s, +1s, -1s)
    assert(enuma_rtc_should_save(1, expected_off, raw, valid_wall, &new_off) == 0);
    assert(enuma_rtc_should_save(1, expected_off, raw, valid_wall + 1LL, &new_off) == 0);
    assert(enuma_rtc_should_save(1, expected_off, raw, valid_wall - 1LL, &new_off) == 0);

    // >= 2s NTP jump triggers save (+2s, -2s, +3600s)
    assert(enuma_rtc_should_save(1, expected_off, raw, valid_wall + 2LL, &new_off) == 1);
    assert(new_off == expected_off + 2LL);

    assert(enuma_rtc_should_save(1, expected_off, raw, valid_wall - 2LL, &new_off) == 1);
    assert(new_off == expected_off - 2LL);

    assert(enuma_rtc_should_save(1, expected_off, raw, valid_wall + 3600LL, &new_off) == 1);
    assert(new_off == expected_off + 3600LL);

    printf("PASS: test_should_save\n");
}

static void test_spmi_find_apid_and_read_counter(void)
{
    // 1. APID scan: prefers EE0 over non-EE0 for PPID 0x060
    {
        struct mock_arbiter_ctx arb;
        memset(&arb, 0, sizeof(arb));
        arb.version = 0x50000000u;
        arb.features = 16u;
        arb.apid_map[3] = (0x008u << 8);  // PON
        arb.apid_map[7] = (ENUMA_RTC_PPID_RTC_RW << 8);
        arb.cnfg_own[7] = 2u;  // EE2
        arb.apid_map[11] = (ENUMA_RTC_PPID_RTC_RW << 8);
        arb.cnfg_own[11] = 0u; // EE0

        uint16_t apid = 0u;
        uint8_t ee = 0xFFu;
        assert(enuma_rtc_find_apid(mock_core_rd32, &arb, mock_cnfg_rd32, &arb,
                                   ENUMA_RTC_PPID_RTC_RW, &apid, &ee) == ENUMA_RTC_OK);
        assert(apid == 11u);
        assert(ee == 0u);

        // Missing PPID -> ENUMA_RTC_ERR_NOT_FOUND
        assert(enuma_rtc_find_apid(mock_core_rd32, &arb, mock_cnfg_rd32, &arb,
                                   0x210u, &apid, &ee) == ENUMA_RTC_ERR_NOT_FOUND);

        // Invalid SPMI version -> ENUMA_RTC_ERR_NOT_FOUND
        arb.version = 0x20000000u;
        assert(enuma_rtc_find_apid(mock_core_rd32, &arb, mock_cnfg_rd32, &arb,
                                   ENUMA_RTC_PPID_RTC_RW, &apid, &ee) == ENUMA_RTC_ERR_NOT_FOUND);
    }

    uint32_t raw = 0u;
    uint8_t ctrl = 0u;

    // 2. Normal counter read (CTRL & 0x80)
    {
        const uint32_t seq[] = {1734374400u, 1734374400u};
        struct mock_spmi_ctx ctx = {11u, ENUMA_RTC_PMIC_CTRL_EN, seq, 2u, 0u, -1, 0, 0, 0};
        assert(enuma_rtc_read_counter(mock_spmi_read, &ctx, 11u, &raw, &ctrl) == ENUMA_RTC_OK);
        assert(raw == 1734374400u);
        assert(ctrl == ENUMA_RTC_PMIC_CTRL_EN);
        assert(ctx.bad_apid_seen == 0);
        assert(ctx.bad_reg_seen == 0);
    }

    // 3. Clean 1-second tick between prev and next -> (next - prev) == 1u <= 1u -> succeeds with next
    {
        const uint32_t seq[] = {0x000000FFu, 0x00000100u};
        struct mock_spmi_ctx ctx = {11u, 0x81u, seq, 2u, 0u, -1, 0, 0, 0};
        assert(enuma_rtc_read_counter(mock_spmi_read, &ctx, 11u, &raw, &ctrl) == ENUMA_RTC_OK);
        assert(raw == 0x00000100u);
        assert(ctrl == 0x81u);
    }

    // 4. Stopped RTC (CTRL bit7 == 0) -> rejected
    {
        const uint32_t seq[] = {100u, 100u};
        struct mock_spmi_ctx ctx = {11u, 0x7Fu, seq, 2u, 0u, -1, 0, 0, 0};
        assert(enuma_rtc_read_counter(mock_spmi_read, &ctx, 11u, &raw, &ctrl) == ENUMA_RTC_ERR_STOPPED);
        assert(ctrl == 0x7Fu);
    }

    // 5. Rollover glitch across 0x48..0x4B on attempt 1 (0x000000FF -> 0x00000000 torn),
    //    then clean read on attempt 2 -> retry succeeds
    {
        const uint32_t seq[] = {0x000000FFu, 0x00000000u, 0x00000100u, 0x00000100u};
        struct mock_spmi_ctx ctx = {11u, ENUMA_RTC_PMIC_CTRL_EN, seq, 4u, 0u, -1, 0, 0, 0};
        assert(enuma_rtc_read_counter(mock_spmi_read, &ctx, 11u, &raw, NULL) == ENUMA_RTC_OK);
        assert(raw == 0x00000100u);
        assert(ctx.read_idx == 4u);
    }

    // 6. Persistent mismatch across all 4 attempts -> ENUMA_RTC_ERR_UNSTABLE
    {
        const uint32_t seq[] = {10u, 20u, 30u, 40u, 50u, 60u, 70u, 80u};
        struct mock_spmi_ctx ctx = {11u, ENUMA_RTC_PMIC_CTRL_EN, seq, 8u, 0u, -1, 0, 0, 0};
        assert(enuma_rtc_read_counter(mock_spmi_read, &ctx, 11u, &raw, NULL) == ENUMA_RTC_ERR_UNSTABLE);
    }

    // 7. SPMI I/O error -> ENUMA_RTC_ERR_IO
    {
        const uint32_t seq[] = {100u, 100u};
        struct mock_spmi_ctx ctx = {11u, ENUMA_RTC_PMIC_CTRL_EN, seq, 2u, 0u, 3, 0, 0, 0};
        assert(enuma_rtc_read_counter(mock_spmi_read, &ctx, 11u, &raw, NULL) == ENUMA_RTC_ERR_IO);
    }

    printf("PASS: test_spmi_find_apid_and_read_counter\n");
}

int main(void)
{
    test_record_layout();
    test_crc32_vector();
    test_encode_decode_and_rejects();
    test_compute_restore();
    test_should_save();
    test_spmi_find_apid_and_read_counter();
    printf("ALL STAGE2 RTC UNIT TESTS PASSED\n");
    return 0;
}

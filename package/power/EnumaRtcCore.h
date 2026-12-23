// SPDX-License-Identifier: BSD-2-Clause-Patent
// Pure C11 core helpers for Qualcomm PM8150 SPMI RTC (PPID 0x060) wall-clock
// offset persistence on enuma (SM8250-AC, XNU 10063, pure arm64).
// Hardware RTC is strictly read-only; zero kernel-only dependencies.
#ifndef ENUMA_RTC_CORE_H
#define ENUMA_RTC_CORE_H

#include <limits.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// SM8250 SPMI Arbiter v5 register windows (Observer-only; never map CHNLS).
#define ENUMA_RTC_SPMI_CORE_PHYS     0x0C440000ULL
#define ENUMA_RTC_SPMI_CNFG_PHYS     0x0C40A000ULL
#define ENUMA_RTC_SPMI_OBSRVR_PHYS   0x0E600000ULL
#define ENUMA_RTC_SPMI_OBSRVR_STRIDE 0x80u
#define ENUMA_RTC_SPMI_CORE_VER_OFF  0x0000u
#define ENUMA_RTC_SPMI_CORE_FEAT_OFF 0x0004u
#define ENUMA_RTC_SPMI_CNFG_OWN_OFF  0x0700u
#define ENUMA_RTC_SPMI_APID_MAP_OFF  0x0900u
#define ENUMA_RTC_SPMI_APID_MAX      512u
#define ENUMA_RTC_SPMI_OP_EXT_READL  1u

// Qualcomm PM8150 SPMI RTC (SID=0, PID=0x60 -> PPID=0x060, read-only hardware counter).
#define ENUMA_RTC_PPID_RTC_RW        0x060u
#define ENUMA_RTC_PMIC_CTRL          0x46u
#define ENUMA_RTC_PMIC_CTRL_EN       0x80u
#define ENUMA_RTC_PMIC_RDATA0        0x48u
#define ENUMA_RTC_PMIC_RDATA1        0x49u
#define ENUMA_RTC_PMIC_RDATA2        0x4Au
#define ENUMA_RTC_PMIC_RDATA3        0x4Bu

#define ENUMA_RTC_MAX_ATTEMPTS      4u

// 32-byte deterministic little-endian offset persistence record.
#define ENUMA_RTC_RECORD_MAGIC      0x454E554D41525443ULL  // "ENUMARTC"
#define ENUMA_RTC_RECORD_VERSION    1u
#define ENUMA_RTC_RECORD_SIZE       32u
#define ENUMA_RTC_CRC32_POLY        0xEDB88320u

// Wall-clock validity bounds: [2023-01-01T00:00:00Z, 2040-01-01T00:00:00Z].
#define ENUMA_RTC_WALL_MIN_SEC      1672531200LL
#define ENUMA_RTC_WALL_MAX_SEC      2208988800LL

#define ENUMA_RTC_OFFSET_PATH       "/private/var/db/unixnu-rtc-offset"
#define ENUMA_RTC_OFFSET_TMP_PATH   "/private/var/db/unixnu-rtc-offset.tmp"

// Status / error codes.
#define ENUMA_RTC_OK                 0
#define ENUMA_RTC_ERR_PARAM         -1
#define ENUMA_RTC_ERR_MAGIC         -2
#define ENUMA_RTC_ERR_VERSION       -3
#define ENUMA_RTC_ERR_RESERVED      -4
#define ENUMA_RTC_ERR_CRC           -5
#define ENUMA_RTC_ERR_RANGE         -6
// Returned when boot_raw < rec.saved_raw (e.g. battery drain reset the PMIC counter)
// so the caller can safely discard the stale offset and wait for a fresh clock sync.
#define ENUMA_RTC_ERR_COUNTER_RESET -7
#define ENUMA_RTC_ERR_IO            -8
#define ENUMA_RTC_ERR_STOPPED       -9
#define ENUMA_RTC_ERR_UNSTABLE      -10
#define ENUMA_RTC_ERR_NOT_FOUND     -11

typedef struct enuma_rtc_offset_record {
    uint64_t magic;
    uint32_t version;
    uint32_t saved_raw;
    int64_t  offset_sec;
    uint32_t reserved;
    uint32_t crc32;
} enuma_rtc_offset_record_t;

#ifdef __cplusplus
static_assert(sizeof(enuma_rtc_offset_record_t) == 32u,
              "enuma_rtc_offset_record_t must be exactly 32 bytes");
#else
_Static_assert(sizeof(enuma_rtc_offset_record_t) == 32u,
               "enuma_rtc_offset_record_t must be exactly 32 bytes");
#endif

// Shared telemetry snapshot exported by enuma_rtc_get_telemetry().
struct enuma_rtc_telemetry {
    uint32_t restored;
    uint32_t saves;
    uint32_t errs;
    uint32_t raw;
    int64_t  offset;
    uint32_t valid;
    uint32_t apid;
};

// Strictly read-only injectable callbacks (ZERO write callbacks).
typedef int (*enuma_rtc_spmi_read_fn)(void *ctx, uint16_t apid, uint8_t reg, uint8_t *out_val);
typedef uint32_t (*enuma_rtc_mmio_rd32_fn)(void *ctx, uint32_t off);

static inline uint32_t enuma_rtc_get_le32(const uint8_t *p)
{
    return (uint32_t)p[0] |
           ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

static inline uint64_t enuma_rtc_get_le64(const uint8_t *p)
{
    return (uint64_t)enuma_rtc_get_le32(p) |
           ((uint64_t)enuma_rtc_get_le32(p + 4u) << 32);
}

static inline void enuma_rtc_put_le32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static inline void enuma_rtc_put_le64(uint8_t *p, uint64_t v)
{
    enuma_rtc_put_le32(p, (uint32_t)(v & 0xFFFFFFFFu));
    enuma_rtc_put_le32(p + 4u, (uint32_t)((v >> 32) & 0xFFFFFFFFu));
}

// IEEE 802.3 CRC32 (reflected polynomial 0xEDB88320).
static inline uint32_t enuma_rtc_crc32(const uint8_t *data, size_t len)
{
    if (!data && len > 0u)
        return 0u;
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0u; i < len; ++i) {
        crc ^= (uint32_t)data[i];
        for (unsigned bit = 0u; bit < 8u; ++bit) {
            const uint32_t mask = (uint32_t)-(int32_t)(crc & 1u);
            crc = (crc >> 1) ^ (ENUMA_RTC_CRC32_POLY & mask);
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

// Deterministic little-endian serialization of the 32-byte RTC offset record.
static inline int enuma_rtc_record_encode(uint32_t raw_sec, int64_t offset_sec, uint8_t out[32])
{
    if (!out)
        return ENUMA_RTC_ERR_PARAM;

    enuma_rtc_put_le64(out + 0u, ENUMA_RTC_RECORD_MAGIC);
    enuma_rtc_put_le32(out + 8u, ENUMA_RTC_RECORD_VERSION);
    enuma_rtc_put_le32(out + 12u, raw_sec);
    enuma_rtc_put_le64(out + 16u, (uint64_t)offset_sec);
    enuma_rtc_put_le32(out + 24u, 0u);
    const uint32_t crc = enuma_rtc_crc32(out, 28u);
    enuma_rtc_put_le32(out + 28u, crc);
    return ENUMA_RTC_OK;
}

// Validates magic, version == 1, reserved == 0, and IEEE CRC32 over bytes [0..27].
static inline int enuma_rtc_record_decode(const uint8_t in[32], enuma_rtc_offset_record_t *out)
{
    if (!in || !out)
        return ENUMA_RTC_ERR_PARAM;

    const uint64_t magic = enuma_rtc_get_le64(in + 0u);
    if (magic != ENUMA_RTC_RECORD_MAGIC)
        return ENUMA_RTC_ERR_MAGIC;

    const uint32_t version = enuma_rtc_get_le32(in + 8u);
    if (version != ENUMA_RTC_RECORD_VERSION)
        return ENUMA_RTC_ERR_VERSION;

    const uint32_t saved_raw = enuma_rtc_get_le32(in + 12u);
    const int64_t offset_sec = (int64_t)enuma_rtc_get_le64(in + 16u);
    const uint32_t reserved = enuma_rtc_get_le32(in + 24u);
    if (reserved != 0u)
        return ENUMA_RTC_ERR_RESERVED;

    const uint32_t stored_crc = enuma_rtc_get_le32(in + 28u);
    const uint32_t calc_crc = enuma_rtc_crc32(in, 28u);
    if (stored_crc != calc_crc)
        return ENUMA_RTC_ERR_CRC;

    out->magic = magic;
    out->version = version;
    out->saved_raw = saved_raw;
    out->offset_sec = offset_sec;
    out->reserved = reserved;
    out->crc32 = stored_crc;
    return ENUMA_RTC_OK;
}

// Decodes record and computes restored wall clock = (int64_t)boot_raw + rec.offset_sec.
// Rejects battery-drain counter resets (boot_raw < rec.saved_raw -> ENUMA_RTC_ERR_COUNTER_RESET)
// and out-of-range wall-clock values outside [ENUMA_RTC_WALL_MIN_SEC, ENUMA_RTC_WALL_MAX_SEC].
static inline int enuma_rtc_compute_restore(const uint8_t in[32],
                                            uint32_t boot_raw,
                                            int64_t *out_wall_sec,
                                            int64_t *out_offset_sec)
{
    if (!in || !out_wall_sec)
        return ENUMA_RTC_ERR_PARAM;

    enuma_rtc_offset_record_t rec;
    const int rc = enuma_rtc_record_decode(in, &rec);
    if (rc != ENUMA_RTC_OK)
        return rc;

    if (boot_raw < rec.saved_raw)
        return ENUMA_RTC_ERR_COUNTER_RESET;

    const int64_t raw64 = (int64_t)boot_raw;
    if (rec.offset_sec > INT64_MAX - raw64)
        return ENUMA_RTC_ERR_RANGE;

    const int64_t wall = raw64 + rec.offset_sec;
    if (wall < ENUMA_RTC_WALL_MIN_SEC || wall > ENUMA_RTC_WALL_MAX_SEC)
        return ENUMA_RTC_ERR_RANGE;

    *out_wall_sec = wall;
    if (out_offset_sec)
        *out_offset_sec = rec.offset_sec;
    return ENUMA_RTC_OK;
}

// Decides whether the current wall-clock offset should be persisted.
// Requires cur_wall within [ENUMA_RTC_WALL_MIN_SEC, ENUMA_RTC_WALL_MAX_SEC].
// Triggers if !has_offset OR |cand - cur_offset| >= 2 seconds.
static inline int enuma_rtc_should_save(int has_offset,
                                        int64_t cur_offset,
                                        uint32_t cur_raw,
                                        int64_t cur_wall,
                                        int64_t *new_offset_out)
{
    if (cur_wall < ENUMA_RTC_WALL_MIN_SEC || cur_wall > ENUMA_RTC_WALL_MAX_SEC)
        return 0;

    const int64_t cand = cur_wall - (int64_t)cur_raw;
    if (!has_offset) {
        if (new_offset_out)
            *new_offset_out = cand;
        return 1;
    }

    const uint64_t abs_diff = (cand >= cur_offset)
        ? ((uint64_t)cand - (uint64_t)cur_offset)
        : ((uint64_t)cur_offset - (uint64_t)cand);
    if (abs_diff >= 2ULL) {
        if (new_offset_out)
            *new_offset_out = cand;
        return 1;
    }
    return 0;
}

// Scans SM8250 SPMI Arbiter v5 APID_MAP (CORE+0x900) for target_ppid (e.g. 0x060),
// preferring EE0 ownership in CNFG+0x700 when available. Strictly read-only.
static inline int enuma_rtc_find_apid(enuma_rtc_mmio_rd32_fn core_rd,
                                    void *core_ctx,
                                    enuma_rtc_mmio_rd32_fn cnfg_rd,
                                    void *cnfg_ctx,
                                    uint16_t target_ppid,
                                    uint16_t *out_apid,
                                    uint8_t *out_ee)
{
    if (!core_rd || !out_apid)
        return ENUMA_RTC_ERR_PARAM;

    const uint32_t ver = core_rd(core_ctx, ENUMA_RTC_SPMI_CORE_VER_OFF);
    if (ver < 0x50000000u || ver >= 0x70000000u)
        return ENUMA_RTC_ERR_NOT_FOUND;

    const uint32_t apids = core_rd(core_ctx, ENUMA_RTC_SPMI_CORE_FEAT_OFF) & 0x7FFu;
    if (apids == 0u || apids > ENUMA_RTC_SPMI_APID_MAX)
        return ENUMA_RTC_ERR_NOT_FOUND;

    int32_t matched = -1;
    uint8_t matched_ee = 0u;
    int matched_ee0 = 0;

    for (uint32_t i = 0u; i < apids; ++i) {
        const uint32_t map_val = core_rd(core_ctx, ENUMA_RTC_SPMI_APID_MAP_OFF + 4u * i);
        if (map_val == 0u || ((map_val >> 8) & 0xFFFu) != (uint32_t)target_ppid)
            continue;
        const uint8_t ee = cnfg_rd
            ? (uint8_t)(cnfg_rd(cnfg_ctx, ENUMA_RTC_SPMI_CNFG_OWN_OFF + 4u * i) & 0x7u)
            : 0u;
        const int is_ee0 = (ee == 0u) ? 1 : 0;
        if (matched < 0 || (!matched_ee0 && is_ee0)) {
            matched = (int32_t)i;
            matched_ee = ee;
            matched_ee0 = is_ee0;
        }
    }

    if (matched < 0)
        return ENUMA_RTC_ERR_NOT_FOUND;

    *out_apid = (uint16_t)matched;
    if (out_ee)
        *out_ee = matched_ee;
    return ENUMA_RTC_OK;
}

// Reads PM8150 RTC_CTRL (0x46) & RDATA0..3 (0x48..0x4B) strictly read-only.
// Verifies RTC_CTRL & 0x80 and uses (uint32_t)(next - prev) <= 1u rollover guard
// across up to ENUMA_RTC_MAX_ATTEMPTS (4) retries.
static inline int enuma_rtc_read_counter(enuma_rtc_spmi_read_fn spmi_read,
                                       void *ctx,
                                       uint16_t apid,
                                       uint32_t *out_raw,
                                       uint8_t *out_ctrl)
{
    if (!spmi_read || !out_raw)
        return ENUMA_RTC_ERR_PARAM;

    uint8_t last_ctrl = 0u;
    int saw_enabled = 0;
    for (unsigned attempt = 0u; attempt < ENUMA_RTC_MAX_ATTEMPTS; ++attempt) {
        uint8_t ctrl = 0u;
        if (spmi_read(ctx, apid, ENUMA_RTC_PMIC_CTRL, &ctrl) != 0)
            return ENUMA_RTC_ERR_IO;
        last_ctrl = ctrl;
        if (out_ctrl)
            *out_ctrl = ctrl;
        if ((ctrl & ENUMA_RTC_PMIC_CTRL_EN) == 0u) {
            /* Retry transient Observer glitch on shared EE1 RTC_RW peripheral. */
            continue;
        }
        saw_enabled = 1;

        uint8_t b1[4] = {0u, 0u, 0u, 0u};
        uint8_t b2[4] = {0u, 0u, 0u, 0u};

        for (unsigned i = 0u; i < 4u; ++i) {
            if (spmi_read(ctx, apid, (uint8_t)(ENUMA_RTC_PMIC_RDATA0 + i), &b1[i]) != 0)
                return ENUMA_RTC_ERR_IO;
        }
        for (unsigned i = 0u; i < 4u; ++i) {
            if (spmi_read(ctx, apid, (uint8_t)(ENUMA_RTC_PMIC_RDATA0 + i), &b2[i]) != 0)
                return ENUMA_RTC_ERR_IO;
        }

        const uint32_t prev = enuma_rtc_get_le32(b1);
        const uint32_t next = enuma_rtc_get_le32(b2);
        if ((uint32_t)(next - prev) <= 1u) {
            *out_raw = next;
            return ENUMA_RTC_OK;
        }
    }

    if (out_ctrl)
        *out_ctrl = last_ctrl;
    return saw_enabled ? ENUMA_RTC_ERR_UNSTABLE : ENUMA_RTC_ERR_STOPPED;
}

// ---------------------------------------------------------------------------
// Legacy Wave-8/13 compatibility declarations (kept so EnumaRtcCore.c and
// EnumaUsbCdc.cpp remain compilable prior to Stage 2 profile/CDC wiring).
// ---------------------------------------------------------------------------
#define ENUMA_RTC_MIN_VALID_EPOCH  1577836800LL
#define ENUMA_RTC_OFFSET_BUF_CAP   32u
#define ENUMA_PMIC_RTC_RDATA0      ENUMA_RTC_PMIC_RDATA0

typedef int (*enuma_rtc_read_reg_fn)(void *ctx, uint8_t reg, uint8_t *out);

struct enuma_rtc_diag_snap {
    int32_t  apid;
    int32_t  ee;
    uint32_t ctrl;
    uint32_t raw;
    int64_t  offset;
    int64_t  wall;
    uint32_t restored;
    uint32_t saves;
    uint32_t errs;
};

uint32_t enuma_rtc_decode_le32(const uint8_t bytes[4]);
int enuma_rtc_double_read_raw(enuma_rtc_read_reg_fn read_reg, void *ctx, uint32_t *out_raw);
int64_t enuma_rtc_raw_to_wall(uint32_t raw_secs, int64_t offset_secs);
int64_t enuma_rtc_compute_offset(int64_t new_wall_secs, uint32_t raw_secs);
int enuma_rtc_wall_is_valid(int64_t wall_secs);
size_t enuma_rtc_format_offset(int64_t offset_secs, char *buf, size_t cap);
int enuma_rtc_parse_offset(const char *buf, size_t len, int64_t *out_offset);

#ifdef __cplusplus
}
#endif

#endif  // ENUMA_RTC_CORE_H

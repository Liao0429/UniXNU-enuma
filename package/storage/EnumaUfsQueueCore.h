/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Pure C core for Xiaomi Pad 5 Pro 5G (enuma, SM8250-AC) UFSHCI 3.0
 * 31-slot concurrent zero-copy PRDT queue management.
 *
 * Adapted from:
 *   - nx789j-hakios-ios26 @ redwood_ufshc.c (31-slot pool, write fairness cap)
 *   - Kerfand-UniXNU-fuxi @ ShengUfs.patch (WC UTRL/UCD, 192-PRD zero-copy,
 *     non-coherent cache op ordering)
 *   - UniXNU-sheng @ RootCommands.h (FIFO slot fairness, BUSY/TASK_SET_FULL retry)
 */
#ifndef ENUMA_UFS_QUEUE_CORE_H
#define ENUMA_UFS_QUEUE_CORE_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ENUMA_UFS_MAX_SLOTS         32u
#define ENUMA_UFS_ADMIN_SLOT        0u
#define ENUMA_UFS_UCD_STRIDE        4096u
#define ENUMA_UFS_RSP_OFFSET        512u
#define ENUMA_UFS_PRDT_OFFSET       1024u
#define ENUMA_UFS_MAX_PRDS          ((ENUMA_UFS_UCD_STRIDE - ENUMA_UFS_PRDT_OFFSET) / 16u) /* 192 */
#define ENUMA_UFS_PRD_MAX_BYTES     (256u * 1024u)
#define ENUMA_UFS_PAGE_BYTES        4096u
/* Cap per-slot transfer at ENUMA_UFS_MAX_PRDS * 4 KiB (768 KiB) so worst-case
 * 4 KiB page fragmentation (256 segments/MiB) never overflows 192 PRDT entries. */
#define ENUMA_UFS_XFER_MAX_BYTES    (ENUMA_UFS_MAX_PRDS * ENUMA_UFS_PAGE_BYTES)

#define ENUMA_UFS_DIR_NONE          0u
#define ENUMA_UFS_DIR_WRITE         1u
#define ENUMA_UFS_DIR_READ          2u

#define ENUMA_UFS_SCSI_GOOD         0x00u
#define ENUMA_UFS_SCSI_CHECK_COND   0x02u
#define ENUMA_UFS_SCSI_BUSY         0x08u
#define ENUMA_UFS_SCSI_TASK_FULL    0x28u

#define ENUMA_UFS_UPIU_CMD_RSP      0x21u
#define ENUMA_UFS_UPIU_QUERY_RSP    0x36u
#define ENUMA_UFS_RSP_UNDERFLOW     0x20u
#define ENUMA_UFS_RSP_OVERFLOW      0x40u

#define ENUMA_UFS_FATAL_IS_MASK     (0x00071880u) /* UIC/DFES/UTPES/HCFES/HCS/SBF matching SM8250-AC */
#define ENUMA_UFS_WAIT_QD_SLEEP     6u

enum enuma_ufs_wait_mode {
    ENUMA_UFS_WAIT_MODE_PACED = 0,
    ENUMA_UFS_WAIT_MODE_SPIN  = 1,
    ENUMA_UFS_WAIT_MODE_SLEEP = 2,
};

enum enuma_ufs_wait_step {
    ENUMA_UFS_WAIT_PAUSE = 0,
    ENUMA_UFS_WAIT_SPIN  = 1,
    ENUMA_UFS_WAIT_SLEEP = 2,
};

struct enuma_ufs_rsp_info {
    uint32_t ocs;
    uint8_t  upiu_type;
    uint8_t  response;
    uint8_t  flags;
    uint8_t  lun;
    uint8_t  task_tag;
    uint8_t  scsi_status;
    uint32_t residual;
    uint8_t  sense_key;
    uint8_t  asc;
    uint8_t  ascq;
    bool     has_sense;
    bool     ok;
};

struct enuma_ufs_prdt_entry {
    uint32_t base_lo;
    uint32_t base_hi;
    uint32_t reserved;
    uint32_t byte_count_m1; /* bytes - 1 */
};

struct enuma_ufs_dma_limits {
    uint64_t owned_base;
    uint64_t owned_end;
    uint64_t dma_limit;
};

static inline uint32_t enuma_ufs_write_slot_cap(uint32_t pool_slots)
{
    if (pool_slots == 0u) return 0u;
    uint32_t cap = pool_slots / 2u;
    if (cap == 0u) cap = 1u;
    if (cap > 16u) cap = 16u;
    return cap;
}

static inline uint32_t enuma_ufs_pool_mask(uint32_t total_slots)
{
    if (total_slots > ENUMA_UFS_MAX_SLOTS) total_slots = ENUMA_UFS_MAX_SLOTS;
    if (total_slots <= 1u) return 0u;
    uint32_t mask = 0u;
    for (uint32_t s = 1u; s < total_slots; ++s) {
        mask |= (1u << s);
    }
    return mask;
}

/*
 * Build zero-copy PRDT entries directly into WC descriptor memory.
 * Returns number of PRD entries written (1..ENUMA_UFS_MAX_PRDS),
 * or 0 if the buffer must fall back to bounce-buffer DMA.
 */
static inline uint32_t enuma_ufs_build_prdt(
    uint64_t va,
    uint64_t bytes,
    const struct enuma_ufs_dma_limits *lim,
    uint64_t (*vtophys_fn)(void *ctx, uint64_t va),
    void *ctx,
    volatile uint32_t *prdt_words)
{
    if (!lim || !vtophys_fn || !prdt_words) return 0u;
    if (!bytes || (va & (ENUMA_UFS_PAGE_BYTES - 1u)) != 0u ||
        (bytes & (ENUMA_UFS_PAGE_BYTES - 1u)) != 0u ||
        bytes > ENUMA_UFS_XFER_MAX_BYTES) {
        return 0u;
    }

    uint32_t count = 0u;
    uint64_t cur_pa = 0u;
    uint64_t cur_len = 0u;

    for (uint64_t off = 0u; off < bytes; off += ENUMA_UFS_PAGE_BYTES) {
        uint64_t pa = vtophys_fn(ctx, va + off);
        if (!pa || (pa & (ENUMA_UFS_PAGE_BYTES - 1u)) != 0u) return 0u;
        if (pa < lim->owned_base || pa >= lim->owned_end ||
            (lim->owned_end - pa) < ENUMA_UFS_PAGE_BYTES) {
            return 0u;
        }
        if (pa >= lim->dma_limit || (lim->dma_limit - pa) < ENUMA_UFS_PAGE_BYTES) {
            return 0u;
        }

        if (cur_len != 0u &&
            pa == cur_pa + cur_len &&
            (cur_len + ENUMA_UFS_PAGE_BYTES) <= ENUMA_UFS_PRD_MAX_BYTES) {
            cur_len += ENUMA_UFS_PAGE_BYTES;
        } else {
            if (cur_len != 0u) {
                if (count >= ENUMA_UFS_MAX_PRDS) return 0u;
                prdt_words[count * 4u + 0u] = (uint32_t)(cur_pa & 0xffffffffULL);
                prdt_words[count * 4u + 1u] = (uint32_t)(cur_pa >> 32);
                prdt_words[count * 4u + 2u] = 0u;
                prdt_words[count * 4u + 3u] = (uint32_t)(cur_len - 1u);
                ++count;
            }
            cur_pa = pa;
            cur_len = ENUMA_UFS_PAGE_BYTES;
        }
    }

    if (cur_len != 0u) {
        if (count >= ENUMA_UFS_MAX_PRDS) return 0u;
        prdt_words[count * 4u + 0u] = (uint32_t)(cur_pa & 0xffffffffULL);
        prdt_words[count * 4u + 1u] = (uint32_t)(cur_pa >> 32);
        prdt_words[count * 4u + 2u] = 0u;
        prdt_words[count * 4u + 3u] = (uint32_t)(cur_len - 1u);
        ++count;
    }

    return count;
}

struct enuma_ufs_slot_pool {
    uint32_t total_slots;      /* 1..32, slot 0 reserved for admin/panic */
    uint32_t pool_slots;       /* total_slots - 1 */
    uint32_t valid_mask;       /* bits 1..(total_slots-1) minus quarantined */
    uint32_t free_mask;        /* free bits within valid_mask */
    uint32_t quarantined_mask; /* timed-out/fatal slots never reissued */
    uint32_t write_inflight;   /* active write slots */
    uint32_t write_cap;        /* max concurrent writes */
    uint32_t busy_count;       /* total active pooled slots */
    uint32_t peak_busy;        /* high-water mark */
    uint32_t next_hint;        /* round-robin hint in 1..total_slots-1 */
};

static inline void enuma_ufs_slot_pool_init(struct enuma_ufs_slot_pool *p, uint32_t total_slots)
{
    if (!p) return;
    if (total_slots > ENUMA_UFS_MAX_SLOTS) total_slots = ENUMA_UFS_MAX_SLOTS;
    if (total_slots < 1u) total_slots = 1u;
    p->total_slots = total_slots;
    p->pool_slots = total_slots - 1u;
    p->valid_mask = enuma_ufs_pool_mask(total_slots);
    p->free_mask = p->valid_mask;
    p->quarantined_mask = 0u;
    p->write_inflight = 0u;
    p->write_cap = enuma_ufs_write_slot_cap(p->pool_slots);
    p->busy_count = 0u;
    p->peak_busy = 0u;
    p->next_hint = (total_slots > 1u) ? 1u : 0u;
}

static inline uint32_t enuma_ufs_slot_busy_count(const struct enuma_ufs_slot_pool *p)
{
    return p ? p->busy_count : 0u;
}

/* Permanently retire a slot whose hardware completion timed out or faulted. */
static inline bool enuma_ufs_slot_quarantine(struct enuma_ufs_slot_pool *p, uint32_t slot, bool is_write)
{
    if (!p || slot == 0u || slot >= p->total_slots) return false;
    uint32_t bit = (1u << slot);
    if ((p->valid_mask & bit) == 0u) return false;
    p->valid_mask &= ~bit;
    p->free_mask &= ~bit;
    p->quarantined_mask |= bit;
    if (p->busy_count > 0u) --p->busy_count;
    if (is_write && p->write_inflight > 0u) --p->write_inflight;
    return true;
}

/* Non-blocking slot acquire respecting write fairness cap. Returns 0 on failure, else slot 1..31. */
static inline uint32_t enuma_ufs_slot_try_take(struct enuma_ufs_slot_pool *p, bool is_write)
{
    if (!p || p->free_mask == 0u || p->total_slots <= 1u) return 0u;
    if (is_write && p->write_inflight >= p->write_cap) return 0u;

    uint32_t start = p->next_hint;
    if (start < 1u || start >= p->total_slots) start = 1u;
    for (uint32_t i = 0u; i < p->pool_slots; ++i) {
        uint32_t s = start + i;
        if (s >= p->total_slots) s = 1u + (s - p->total_slots);
        uint32_t bit = (1u << s);
        if (p->free_mask & bit) {
            p->free_mask &= ~bit;
            ++p->busy_count;
            if (p->busy_count > p->peak_busy) p->peak_busy = p->busy_count;
            if (is_write) ++p->write_inflight;
            p->next_hint = (s + 1u < p->total_slots) ? (s + 1u) : 1u;
            return s;
        }
    }
    return 0u;
}

static inline bool enuma_ufs_slot_free(struct enuma_ufs_slot_pool *p, uint32_t slot, bool is_write)
{
    if (!p || slot == 0u || slot >= p->total_slots) return false;
    uint32_t bit = (1u << slot);
    if ((p->valid_mask & bit) == 0u || (p->free_mask & bit) != 0u) return false;
    p->free_mask |= bit;
    if (p->busy_count > 0u) --p->busy_count;
    if (is_write && p->write_inflight > 0u) --p->write_inflight;
    return true;
}

static inline bool enuma_ufs_scsi_should_retry(uint8_t scsi_status, uint32_t attempt, uint32_t max_retries)
{
    return attempt < max_retries &&
           (scsi_status == ENUMA_UFS_SCSI_BUSY || scsi_status == ENUMA_UFS_SCSI_TASK_FULL);
}

static inline uint32_t enuma_ufs_irq_done_mask(uint32_t outstanding, uint32_t dbr)
{
    return outstanding & ~dbr;
}

static inline uint64_t enuma_ufs_adaptive_spin_ticks(uint64_t base_ticks, uint32_t busy_slots)
{
    return (busy_slots >= ENUMA_UFS_WAIT_QD_SLEEP) ? 0u : base_ticks;
}

static inline enum enuma_ufs_wait_step enuma_ufs_wait_decide(
    enum enuma_ufs_wait_mode mode,
    bool irq_mode,
    bool can_block,
    bool preempt_pending,
    uint64_t elapsed_ticks,
    uint64_t eff_spin_ticks)
{
    if (!irq_mode || !can_block) {
        return ENUMA_UFS_WAIT_PAUSE;
    }
    if (mode == ENUMA_UFS_WAIT_MODE_SLEEP) {
        return ENUMA_UFS_WAIT_SLEEP;
    }
    if (mode == ENUMA_UFS_WAIT_MODE_SPIN) {
        return ENUMA_UFS_WAIT_SPIN;
    }
    if (preempt_pending || elapsed_ticks >= eff_spin_ticks) {
        return ENUMA_UFS_WAIT_SLEEP;
    }
    return ENUMA_UFS_WAIT_SPIN;
}

/* Validate UFSHCI UTRD OCS + Response UPIU header, residual, and SCSI sense. */
static inline bool enuma_ufs_validate_response(
    uint32_t ocs,
    const uint8_t *rsp,
    uint32_t rsp_len,
    uint8_t expected_type,
    uint8_t expected_lun,
    uint8_t expected_tag,
    struct enuma_ufs_rsp_info *out)
{
    struct enuma_ufs_rsp_info tmp;
    tmp.ocs = ocs;
    tmp.upiu_type = 0u;
    tmp.response = 0u;
    tmp.flags = 0u;
    tmp.lun = 0u;
    tmp.task_tag = 0u;
    tmp.scsi_status = 0u;
    tmp.residual = 0u;
    tmp.sense_key = 0u;
    tmp.asc = 0u;
    tmp.ascq = 0u;
    tmp.has_sense = false;
    tmp.ok = false;

    if (!rsp || rsp_len < 32u || (ocs & 0xffu) != 0u) {
        if (out) *out = tmp;
        return false;
    }

    tmp.upiu_type   = rsp[0];
    tmp.flags       = rsp[1];
    tmp.lun         = rsp[2];
    tmp.task_tag    = rsp[3];
    tmp.response    = rsp[6];
    tmp.scsi_status = rsp[7];
    tmp.residual = ((uint32_t)rsp[12] << 24) | ((uint32_t)rsp[13] << 16) |
                   ((uint32_t)rsp[14] << 8)  |  (uint32_t)rsp[15];

    if (tmp.upiu_type != expected_type ||
        tmp.lun != expected_lun ||
        tmp.task_tag != expected_tag ||
        tmp.response != 0u) {
        if (out) *out = tmp;
        return false;
    }

    if (rsp_len >= 34u) {
        uint32_t seg_len = ((uint32_t)rsp[10] << 8) | (uint32_t)rsp[11];
        if (seg_len >= 2u && 32u + seg_len <= rsp_len) {
            uint32_t sense_len = ((uint32_t)rsp[32] << 8) | (uint32_t)rsp[33];
            const uint8_t *sd = rsp + 34;
            if (sense_len >= 14u && 34u + sense_len <= rsp_len) {
                uint8_t fmt = sd[0] & 0x7fu;
                if (fmt == 0x70u || fmt == 0x71u) {
                    tmp.has_sense = true;
                    tmp.sense_key = sd[2] & 0x0fu;
                    tmp.asc = sd[12];
                    tmp.ascq = sd[13];
                } else if (fmt == 0x72u || fmt == 0x73u) {
                    tmp.has_sense = true;
                    tmp.sense_key = sd[1] & 0x0fu;
                    tmp.asc = sd[2];
                    tmp.ascq = sd[3];
                }
            }
        }
    }

    if ((tmp.flags & (ENUMA_UFS_RSP_UNDERFLOW | ENUMA_UFS_RSP_OVERFLOW)) != 0u ||
        tmp.residual != 0u ||
        tmp.scsi_status != ENUMA_UFS_SCSI_GOOD) {
        if (out) *out = tmp;
        return false;
    }

    tmp.ok = true;
    if (out) *out = tmp;
    return true;
}

/* ============================================================================
 * Wave 3 (#46): UFSHCI UTRIACR (0x4C) hardware interrupt aggregation & bench
 * ============================================================================ */
#define ENUMA_UFS_UTRIACR_IAEN      (1u << 31)
#define ENUMA_UFS_UTRIACR_IAPWEN    (1u << 24)
#define ENUMA_UFS_UTRIACR_IACT      (1u << 20)
#define ENUMA_UFS_UTRIACR_CTR       (1u << 16)
#define ENUMA_UFS_UTRIACR_IACTH_MAX 31u
#define ENUMA_UFS_UTRIACR_IATOV_MAX 255u
#define ENUMA_UFS_IA_LOW_QD_THRESH  4u

static inline uint32_t enuma_ufs_utriacr_cfg(uint32_t iacth, uint32_t iatoval)
{
    if (iacth == 0u) iacth = 1u;
    if (iacth > ENUMA_UFS_UTRIACR_IACTH_MAX) iacth = ENUMA_UFS_UTRIACR_IACTH_MAX;
    if (iatoval > ENUMA_UFS_UTRIACR_IATOV_MAX) iatoval = ENUMA_UFS_UTRIACR_IATOV_MAX;
    return ENUMA_UFS_UTRIACR_IAEN | ENUMA_UFS_UTRIACR_IAPWEN |
           ENUMA_UFS_UTRIACR_CTR | (iacth << 8) | iatoval;
}

static inline uint32_t enuma_ufs_utriacr_reset(void)
{
    /* Do NOT set IAPWEN when resetting counter/timer from ISR. */
    return ENUMA_UFS_UTRIACR_IAEN | ENUMA_UFS_UTRIACR_CTR;
}

/* Low-QD (busy < 4) or SYNC/FUA/admin sets UTRD DW0[24]=1 to bypass UTRIACR
 * for zero added latency; high-QD clears it so hardware coalesces SPI 297. */
static inline bool enuma_ufs_utrd_want_irq(uint32_t busy_slots, bool force_immediate)
{
    if (force_immediate) return true;
    return busy_slots < ENUMA_UFS_IA_LOW_QD_THRESH;
}

struct enuma_ufs_bench_result {
    uint32_t ok;
    uint32_t seq_mbps_x10;
    uint32_t seq_qd8_mbps_x10;
    uint32_t rand4k_qd1_iops;
    uint32_t rand4k_qd1_avg_us;
    uint32_t rand4k_qd16_iops;
    uint32_t rand4k_qd16_mbps_x10;
    uint32_t elapsed_ms;
};

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_UFS_QUEUE_CORE_H */

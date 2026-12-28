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

#define ENUMA_UFS_SCSI_BUSY         0x08u
#define ENUMA_UFS_SCSI_TASK_FULL    0x28u

#define ENUMA_UFS_FATAL_IS_MASK     (0x0003f780u) /* SBF/HCFES/DFES/UTPES/UCCS/ULSS/UE/UPMS */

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
    uint32_t total_slots;     /* 1..32, slot 0 reserved for admin/panic */
    uint32_t pool_slots;      /* total_slots - 1 */
    uint32_t valid_mask;      /* bits 1..(total_slots-1) */
    uint32_t free_mask;       /* free bits within valid_mask */
    uint32_t write_inflight;  /* active write slots */
    uint32_t write_cap;       /* max concurrent writes */
    uint32_t busy_count;      /* total active pooled slots */
    uint32_t peak_busy;       /* high-water mark */
    uint32_t next_hint;       /* round-robin hint in 1..total_slots-1 */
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
    p->write_inflight = 0u;
    p->write_cap = enuma_ufs_write_slot_cap(p->pool_slots);
    p->busy_count = 0u;
    p->peak_busy = 0u;
    p->next_hint = (total_slots > 1u) ? 1u : 0u;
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

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_UFS_QUEUE_CORE_H */

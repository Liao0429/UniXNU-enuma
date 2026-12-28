/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "EnumaUfsQueueCore.h"

struct mock_map {
    uint64_t base_va;
    uint64_t pas[256];
    uint32_t count;
};

static uint64_t mock_vtophys(void *ctx, uint64_t va)
{
    const struct mock_map *m = (const struct mock_map *)ctx;
    if (va < m->base_va) return 0u;
    uint64_t idx = (va - m->base_va) / ENUMA_UFS_PAGE_BYTES;
    if (idx >= m->count) return 0u;
    return m->pas[idx];
}

static void test_prdt_packing(void)
{
    struct enuma_ufs_dma_limits lim = {
        .owned_base = 0x80000000ULL,
        .owned_end  = 0x200000000ULL,
        .dma_limit  = 0x1000000000ULL, /* 36-bit SMMU IDR2 */
    };
    uint32_t prdt[ENUMA_UFS_MAX_PRDS * 4u];
    struct mock_map m;
    memset(&m, 0, sizeof(m));
    m.base_va = 0xfffffff010000000ULL;

    /* Invalid alignments / zero / oversize */
    assert(enuma_ufs_build_prdt(m.base_va + 1u, 4096u, &lim, mock_vtophys, &m, prdt) == 0u);
    assert(enuma_ufs_build_prdt(m.base_va, 0u, &lim, mock_vtophys, &m, prdt) == 0u);
    assert(enuma_ufs_build_prdt(m.base_va, 4097u, &lim, mock_vtophys, &m, prdt) == 0u);
    assert(enuma_ufs_build_prdt(m.base_va, ENUMA_UFS_XFER_MAX_BYTES + 4096u, &lim, mock_vtophys, &m, prdt) == 0u);

    /* Contiguous 256 KiB -> 1 PRD */
    m.count = 64u;
    for (uint32_t i = 0u; i < 64u; ++i) m.pas[i] = 0x100000000ULL + (uint64_t)i * 4096u;
    memset(prdt, 0, sizeof(prdt));
    assert(enuma_ufs_build_prdt(m.base_va, 256u * 1024u, &lim, mock_vtophys, &m, prdt) == 1u);
    assert(prdt[0] == 0x00000000u && prdt[1] == 0x00000001u && prdt[3] == (256u * 1024u - 1u));

    /* Contiguous 260 KiB -> 2 PRDs (256 KiB + 4 KiB) */
    m.count = 65u;
    m.pas[64] = 0x100000000ULL + 64ULL * 4096u;
    assert(enuma_ufs_build_prdt(m.base_va, 260u * 1024u, &lim, mock_vtophys, &m, prdt) == 2u);
    assert(prdt[3] == (256u * 1024u - 1u));
    assert(prdt[7] == (4096u - 1u));

    /* Contiguous 768 KiB (max xfer cap) -> 3 PRDs (256 + 256 + 256 KiB) */
    m.count = 192u;
    for (uint32_t i = 0u; i < 192u; ++i) m.pas[i] = 0x120000000ULL + (uint64_t)i * 4096u;
    assert(enuma_ufs_build_prdt(m.base_va, 768u * 1024u, &lim, mock_vtophys, &m, prdt) == 3u);
    assert(ENUMA_UFS_XFER_MAX_BYTES == 768u * 1024u);

    /* 1 MiB exceeds 768 KiB worst-case 4 KiB PRDT cap -> rejected cleanly */
    m.count = 256u;
    for (uint32_t i = 0u; i < 256u; ++i) m.pas[i] = 0x120000000ULL + (uint64_t)i * 4096u;
    assert(enuma_ufs_build_prdt(m.base_va, 1024u * 1024u, &lim, mock_vtophys, &m, prdt) == 0u);

    /* Worst-case discontiguous 192 pages -> 192 PRDs (exact limit) */
    for (uint32_t i = 0u; i < 192u; ++i) m.pas[i] = 0x140000000ULL + (uint64_t)i * 8192u;
    assert(enuma_ufs_build_prdt(m.base_va, 192u * 4096u, &lim, mock_vtophys, &m, prdt) == 192u);
    uint64_t sum = 0u;
    for (uint32_t i = 0u; i < 192u; ++i) sum += (uint64_t)prdt[i * 4u + 3u] + 1u;
    assert(sum == 192u * 4096u);

    /* 193 discontiguous pages -> overflow rejected cleanly */
    m.pas[192] = 0x140000000ULL + 192ULL * 8192u;
    assert(enuma_ufs_build_prdt(m.base_va, 193u * 4096u, &lim, mock_vtophys, &m, prdt) == 0u);

    /* Out-of-owned / unaligned / zero PA rejected */
    m.count = 4u;
    m.pas[0] = 0x70000000ULL; /* below owned_base */
    assert(enuma_ufs_build_prdt(m.base_va, 4096u, &lim, mock_vtophys, &m, prdt) == 0u);
    m.pas[0] = 0x100000100ULL; /* unaligned */
    assert(enuma_ufs_build_prdt(m.base_va, 4096u, &lim, mock_vtophys, &m, prdt) == 0u);
    m.pas[0] = 0ULL;
    assert(enuma_ufs_build_prdt(m.base_va, 4096u, &lim, mock_vtophys, &m, prdt) == 0u);

    printf("PASS test_prdt_packing\n");
}

static void test_slot_pool_fairness(void)
{
    struct enuma_ufs_slot_pool pool;
    enuma_ufs_slot_pool_init(&pool, 32u);
    assert(pool.pool_slots == 31u);
    assert(pool.write_cap == 15u); /* 31 / 2 = 15, >= 16 read slots reserved */
    assert((pool.valid_mask & 1u) == 0u);

    uint32_t wslots[32];
    for (uint32_t i = 0u; i < 15u; ++i) {
        uint32_t s = enuma_ufs_slot_try_take(&pool, true);
        assert(s >= 1u && s <= 31u);
        wslots[i] = s;
    }
    /* 16th write MUST fail while reads still succeed! */
    assert(enuma_ufs_slot_try_take(&pool, true) == 0u);

    uint32_t rslots[32];
    for (uint32_t i = 0u; i < 16u; ++i) {
        uint32_t s = enuma_ufs_slot_try_take(&pool, false);
        assert(s >= 1u && s <= 31u);
        rslots[i] = s;
    }
    /* Now all 31 slots busy */
    assert(enuma_ufs_slot_try_take(&pool, false) == 0u);
    assert(pool.peak_busy == 31u);

    /* Reject double-free and slot 0 */
    assert(!enuma_ufs_slot_free(&pool, 0u, false));
    assert(enuma_ufs_slot_free(&pool, wslots[0], true));
    assert(!enuma_ufs_slot_free(&pool, wslots[0], true));

    /* Free remaining */
    for (uint32_t i = 1u; i < 15u; ++i) assert(enuma_ufs_slot_free(&pool, wslots[i], true));
    for (uint32_t i = 0u; i < 16u; ++i) assert(enuma_ufs_slot_free(&pool, rslots[i], false));
    assert(pool.busy_count == 0u);
    assert(pool.write_inflight == 0u);
    assert(pool.free_mask == pool.valid_mask);

    printf("PASS test_slot_pool_fairness\n");
}

static void test_scsi_retry(void)
{
    assert(enuma_ufs_scsi_should_retry(ENUMA_UFS_SCSI_BUSY, 0u, 50u));
    assert(enuma_ufs_scsi_should_retry(ENUMA_UFS_SCSI_TASK_FULL, 49u, 50u));
    assert(!enuma_ufs_scsi_should_retry(ENUMA_UFS_SCSI_BUSY, 50u, 50u));
    assert(!enuma_ufs_scsi_should_retry(0x02u, 0u, 50u)); /* CHECK CONDITION */
    printf("PASS test_scsi_retry\n");
}

int main(void)
{
    test_prdt_packing();
    test_slot_pool_fairness();
    test_scsi_retry();
    printf("ALL UFS QUEUE TESTS PASS\n");
    return 0;
}

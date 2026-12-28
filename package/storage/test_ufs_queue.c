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

    /* Out-of-owned / above dma_limit / unaligned / zero PA rejected */
    m.count = 4u;
    m.pas[0] = 0x70000000ULL;
    assert(enuma_ufs_build_prdt(m.base_va, 4096u, &lim, mock_vtophys, &m, prdt) == 0u);
    m.pas[0] = 0x1000000000ULL; /* >= dma_limit */
    assert(enuma_ufs_build_prdt(m.base_va, 4096u, &lim, mock_vtophys, &m, prdt) == 0u);
    m.pas[0] = 0x100000100ULL;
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
    assert(pool.write_cap == 15u);
    assert((pool.valid_mask & 1u) == 0u);
    assert(pool.quarantined_mask == 0u);

    uint32_t wslots[32];
    for (uint32_t i = 0u; i < 15u; ++i) {
        uint32_t s = enuma_ufs_slot_try_take(&pool, true);
        assert(s >= 1u && s <= 31u);
        wslots[i] = s;
    }
    assert(enuma_ufs_slot_try_take(&pool, true) == 0u);

    uint32_t rslots[32];
    for (uint32_t i = 0u; i < 16u; ++i) {
        uint32_t s = enuma_ufs_slot_try_take(&pool, false);
        assert(s >= 1u && s <= 31u);
        rslots[i] = s;
    }
    assert(enuma_ufs_slot_try_take(&pool, false) == 0u);
    assert(pool.peak_busy == 31u);
    assert(enuma_ufs_slot_busy_count(&pool) == 31u);

    assert(!enuma_ufs_slot_free(&pool, 0u, false));
    assert(enuma_ufs_slot_free(&pool, wslots[0], true));
    assert(!enuma_ufs_slot_free(&pool, wslots[0], true));

    for (uint32_t i = 1u; i < 15u; ++i) assert(enuma_ufs_slot_free(&pool, wslots[i], true));
    for (uint32_t i = 0u; i < 16u; ++i) assert(enuma_ufs_slot_free(&pool, rslots[i], false));
    assert(pool.busy_count == 0u);
    assert(pool.write_inflight == 0u);
    assert(pool.free_mask == pool.valid_mask);

    printf("PASS test_slot_pool_fairness\n");
}

static void test_slot_quarantine(void)
{
    struct enuma_ufs_slot_pool pool;
    enuma_ufs_slot_pool_init(&pool, 32u);

    uint32_t q = enuma_ufs_slot_try_take(&pool, true);
    assert(q >= 1u && q <= 31u);
    assert(pool.busy_count == 1u && pool.write_inflight == 1u);

    /* Quarantine timed-out slot: must never be freed or reallocated. */
    assert(enuma_ufs_slot_quarantine(&pool, q, true));
    assert(!enuma_ufs_slot_quarantine(&pool, q, true)); /* idempotent reject */
    assert(!enuma_ufs_slot_quarantine(&pool, 0u, false));
    assert(!enuma_ufs_slot_free(&pool, q, true));
    assert(pool.busy_count == 0u && pool.write_inflight == 0u);
    assert((pool.quarantined_mask & (1u << q)) != 0u);
    assert((pool.valid_mask & (1u << q)) == 0u);

    uint32_t taken[32];
    uint32_t n = 0u;
    for (;;) {
        uint32_t s = enuma_ufs_slot_try_take(&pool, false);
        if (!s) break;
        assert(s != q);
        taken[n++] = s;
    }
    assert(n == 30u);
    for (uint32_t i = 0u; i < n; ++i) assert(enuma_ufs_slot_free(&pool, taken[i], false));

    printf("PASS test_slot_quarantine\n");
}

static void test_wait_decide(void)
{
    assert(enuma_ufs_adaptive_spin_ticks(200u, 1u) == 200u);
    assert(enuma_ufs_adaptive_spin_ticks(200u, 5u) == 200u);
    assert(enuma_ufs_adaptive_spin_ticks(200u, 6u) == 0u);
    assert(enuma_ufs_adaptive_spin_ticks(200u, 31u) == 0u);

    /* !irq_mode or !can_block always yields PAUSE */
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_PACED, false, true, false, 0u, 200u) == ENUMA_UFS_WAIT_PAUSE);
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_PACED, true, false, false, 0u, 200u) == ENUMA_UFS_WAIT_PAUSE);
    /* Explicit modes */
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_SLEEP, true, true, false, 0u, 200u) == ENUMA_UFS_WAIT_SLEEP);
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_SPIN, true, true, true, 999u, 0u) == ENUMA_UFS_WAIT_SPIN);
    /* Paced mode transitions */
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_PACED, true, true, false, 50u, 200u) == ENUMA_UFS_WAIT_SPIN);
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_PACED, true, true, true, 50u, 200u) == ENUMA_UFS_WAIT_SLEEP);
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_PACED, true, true, false, 200u, 200u) == ENUMA_UFS_WAIT_SLEEP);
    assert(enuma_ufs_wait_decide(ENUMA_UFS_WAIT_MODE_PACED, true, true, false, 0u, 0u) == ENUMA_UFS_WAIT_SLEEP);

    printf("PASS test_wait_decide\n");
}

static void test_irq_done_mask_and_ooo(void)
{
    uint32_t outstanding = (1u << 1) | (1u << 4) | (1u << 7) | (1u << 15);
    /* Early ISR while all still in DBR -> 0 done */
    assert(enuma_ufs_irq_done_mask(outstanding, outstanding) == 0u);
    /* Out-of-order completion of slots 7 and 15 */
    uint32_t dbr = (1u << 1) | (1u << 4);
    assert(enuma_ufs_irq_done_mask(outstanding, dbr) == ((1u << 7) | (1u << 15)));
    /* Unrelated slot 0 cleared in DBR must not report in outstanding mask */
    assert(enuma_ufs_irq_done_mask(outstanding, dbr | (1u << 2)) == ((1u << 7) | (1u << 15)));
    /* All completed */
    assert(enuma_ufs_irq_done_mask(outstanding, 0u) == outstanding);

    printf("PASS test_irq_done_mask_and_ooo\n");
}

static void test_validate_response(void)
{
    uint8_t rsp[64];
    struct enuma_ufs_rsp_info info;

    /* Healthy command response */
    memset(rsp, 0, sizeof(rsp));
    rsp[0] = ENUMA_UFS_UPIU_CMD_RSP;
    rsp[2] = 0u; /* LUN 0 */
    rsp[3] = 5u; /* tag 5 */
    assert(enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 0u, 5u, &info));
    assert(info.ok && info.scsi_status == 0u && !info.has_sense);

    /* Bad OCS */
    assert(!enuma_ufs_validate_response(0x0fu, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 0u, 5u, &info));
    /* Wrong tag / LUN / UPIU type */
    assert(!enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 0u, 6u, &info));
    assert(!enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 1u, 5u, &info));
    assert(!enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_QUERY_RSP, 0u, 5u, &info));

    /* Underflow / nonzero residual */
    rsp[1] = ENUMA_UFS_RSP_UNDERFLOW;
    assert(!enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 0u, 5u, &info));
    rsp[1] = 0u;
    rsp[15] = 16u;
    assert(!enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 0u, 5u, &info));
    rsp[15] = 0u;

    /* CHECK CONDITION with fixed sense (0x70) */
    rsp[7] = ENUMA_UFS_SCSI_CHECK_COND;
    rsp[10] = 0u; rsp[11] = 20u; /* data segment len = 20 */
    rsp[32] = 0u; rsp[33] = 18u; /* sense len = 18 */
    rsp[34] = 0x70u; rsp[36] = 0x05u; rsp[46] = 0x21u; rsp[47] = 0x00u;
    assert(!enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 0u, 5u, &info));
    assert(info.has_sense && info.sense_key == 0x05u && info.asc == 0x21u && info.ascq == 0x00u);

    /* Descriptor sense (0x72) */
    memset(rsp + 34, 0, 20);
    rsp[34] = 0x72u; rsp[35] = 0x03u; rsp[36] = 0x11u; rsp[37] = 0x04u;
    assert(!enuma_ufs_validate_response(0u, rsp, sizeof(rsp), ENUMA_UFS_UPIU_CMD_RSP, 0u, 5u, &info));
    assert(info.has_sense && info.sense_key == 0x03u && info.asc == 0x11u && info.ascq == 0x04u);

    printf("PASS test_validate_response\n");
}

static void test_scsi_retry(void)
{
    assert(enuma_ufs_scsi_should_retry(ENUMA_UFS_SCSI_BUSY, 0u, 50u));
    assert(enuma_ufs_scsi_should_retry(ENUMA_UFS_SCSI_TASK_FULL, 49u, 50u));
    assert(!enuma_ufs_scsi_should_retry(ENUMA_UFS_SCSI_BUSY, 50u, 50u));
    assert(!enuma_ufs_scsi_should_retry(ENUMA_UFS_SCSI_CHECK_COND, 0u, 50u));
    printf("PASS test_scsi_retry\n");
}

static void test_utriacr_and_irq_bypass(void)
{
    uint32_t cfg = enuma_ufs_utriacr_cfg(6u, 2u);
    assert(cfg == 0x81010602u);
    assert((cfg & ENUMA_UFS_UTRIACR_IAEN) != 0u);
    assert((cfg & ENUMA_UFS_UTRIACR_IAPWEN) != 0u);
    assert((cfg & ENUMA_UFS_UTRIACR_CTR) != 0u);
    assert(((cfg >> 8) & 0x1Fu) == 6u);
    assert((cfg & 0xFFu) == 2u);

    /* Clamping bounds */
    uint32_t clamped = enuma_ufs_utriacr_cfg(99u, 999u);
    assert(((clamped >> 8) & 0x1Fu) == 31u);
    assert((clamped & 0xFFu) == 255u);
    uint32_t mincfg = enuma_ufs_utriacr_cfg(0u, 0u);
    assert(((mincfg >> 8) & 0x1Fu) == 1u);

    /* Reset must NOT set IAPWEN */
    uint32_t rst = enuma_ufs_utriacr_reset();
    assert(rst == 0x80010000u);
    assert((rst & ENUMA_UFS_UTRIACR_IAPWEN) == 0u);

    /* Low-QD / SYNC / FUA bypass; high-QD coalesces */
    assert(enuma_ufs_utrd_want_irq(0u, false) == true);
    assert(enuma_ufs_utrd_want_irq(3u, false) == true);
    assert(enuma_ufs_utrd_want_irq(4u, false) == false);
    assert(enuma_ufs_utrd_want_irq(16u, false) == false);
    assert(enuma_ufs_utrd_want_irq(16u, true) == true);

    printf("PASS test_utriacr_and_irq_bypass\n");
}

int main(void)
{
    test_prdt_packing();
    test_slot_pool_fairness();
    test_slot_quarantine();
    test_wait_decide();
    test_irq_done_mask_and_ooo();
    test_validate_response();
    test_scsi_retry();
    test_utriacr_and_irq_bypass();
    printf("ALL UFS QUEUE TESTS PASS\n");
    return 0;
}

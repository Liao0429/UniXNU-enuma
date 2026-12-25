// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8250-AC (kona) Venus 5.x Stage 1 kernel bring-up driver.
// Loads /image/venus.mdt + .bXX read-only from UFS LUN 4 modem_a/modem_b,
// enables VIDEOCC GDSCs, executes TrustZone PAS 0x09 auth & reset,
// attaches GIC SPI 206 IRQ, and initializes HFI Gen1 queues (SYS_INIT).
// Strictly gated behind boot-arg enuma-venus=1 (default 0 / disabled).

#include "EnumaVenus.h"
#include "EnumaVenusCore.h"
#include "EnumaVenusTestFrame.h"
#include "J716fFat16.h"
#include "Sm8250LpassAudio.h"

#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <kern/thread.h>
#include <libkern/OSAtomic.h>
#include <pexpert/pexpert.h>
#include <string.h>

extern "C" {
int native_ufs_part_find(const char *name, uint32_t *lun, uint64_t *first, uint64_t *blocks)
    __attribute__((weak_import));
int native_ufs_part_read(uint32_t lun, uint64_t lba, uint32_t blocks, void *dst)
    __attribute__((weak_import));
IOReturn armcpu_spi_attach(uint32_t intid, bool edge, void (*fn)(void *), void *ctx,
                           uint32_t *readback, uint64_t *router)
    __attribute__((weak_import));
void enuma_wait_lockscreen_flips(uint32_t min_flips, uint32_t timeout_ms)
    __attribute__((weak_import));
extern volatile uint32_t enuma_audio_diag[8] __attribute__((weak_import));
int vt_paravirt_attach(void) __attribute__((weak_import));

volatile uint32_t enuma_venus_diag[8] = {0};
char enuma_venus_fw_ver[64] = "(none)";
}

namespace {

static volatile uint32_t g_venus_irq_count = 0u;
static void *g_gcc_va = nullptr;
static void *g_vidc_va = nullptr;
static void *g_videocc_va = nullptr;
static IOMemoryDescriptor *g_gcc_desc = nullptr;
static IOMemoryMap *g_gcc_map = nullptr;
static IOMemoryDescriptor *g_vidc_desc = nullptr;
static IOMemoryMap *g_vidc_map = nullptr;
static IOMemoryDescriptor *g_videocc_desc = nullptr;
static IOMemoryMap *g_videocc_map = nullptr;
static IOMemoryDescriptor *g_pil_desc = nullptr;
static IOMemoryMap *g_pil_map = nullptr;
static void *g_pil_va = nullptr;
static IOBufferMemoryDescriptor *g_hfi_buf = nullptr;
static uint8_t *g_hfi_va = nullptr;
static uint64_t g_hfi_pa = 0ULL;
static IOLock *g_venus_lock = nullptr;

static inline uint32_t venus_le32(const uint8_t *p)
{
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

static inline uint16_t venus_le16(const uint8_t *p)
{
    return static_cast<uint16_t>(p[0]) |
           static_cast<uint16_t>(static_cast<uint16_t>(p[1]) << 8);
}

static inline uint32_t mmio_rd32(void *base, uint32_t off)
{
    return *reinterpret_cast<volatile uint32_t *>(static_cast<uint8_t *>(base) + off);
}

static inline void mmio_wr32(void *base, uint32_t off, uint32_t val)
{
    *reinterpret_cast<volatile uint32_t *>(static_cast<uint8_t *>(base) + off) = val;
}

static void venus_dcache_clean_inv(const void *va, size_t len)
{
    if (!va || len == 0u) return;
    uintptr_t start = reinterpret_cast<uintptr_t>(va) & ~static_cast<uintptr_t>(63u);
    uintptr_t end = (reinterpret_cast<uintptr_t>(va) + len + 63u) & ~static_cast<uintptr_t>(63u);
    for (uintptr_t p = start; p < end; p += 64u) {
        __asm__ volatile("dc civac, %0" : : "r"(p) : "memory");
    }
    __asm__ volatile("dsb sy" : : : "memory");
}

static void venus_delay_us(void *, uint32_t us)
{
    IODelay(us);
}

static bool venus_map_mmio(uint64_t phys, uint64_t size,
                           IOMemoryDescriptor **out_desc,
                           IOMemoryMap **out_map,
                           void **out_va)
{
    *out_desc = IOMemoryDescriptor::withPhysicalAddress(phys, size, kIODirectionInOut);
    if (!*out_desc) return false;
    *out_map = (*out_desc)->map(kIOMapInhibitCache);
    if (!*out_map) {
        OSSafeReleaseNULL(*out_desc);
        return false;
    }
    *out_va = reinterpret_cast<void *>((*out_map)->getVirtualAddress());
    if (!*out_va) {
        OSSafeReleaseNULL(*out_map);
        OSSafeReleaseNULL(*out_desc);
        return false;
    }
    return true;
}

static bool venus_map_dram_wc(uint64_t phys, uint64_t size,
                              IOMemoryDescriptor **out_desc,
                              IOMemoryMap **out_map,
                              void **out_va)
{
    IODeviceMemory *mem = IODeviceMemory::withRange(phys, size);
    if (!mem) return false;
    *out_desc = mem;
    *out_map = mem->map(kIOMapAnywhere | kIOMapWriteCombineCache);
    if (!*out_map) {
        OSSafeReleaseNULL(*out_desc);
        return false;
    }
    *out_va = reinterpret_cast<void *>((*out_map)->getVirtualAddress());
    if (!*out_va) {
        OSSafeReleaseNULL(*out_map);
        OSSafeReleaseNULL(*out_desc);
        return false;
    }
    return true;
}

static int venus_ufs_read_cb(void *ctx, uint64_t lba4k, uint32_t count4k, uint8_t *dst)
{
    const uint32_t lun = *static_cast<const uint32_t *>(ctx);
    return native_ufs_part_read(lun, lba4k, count4k, dst) ? J716F_FAT_OK : J716F_FAT_ERR_IO;
}

static int load_venus_mbn_from_modem(uint8_t **out_buf, size_t *out_len)
{
    if (!out_buf || !out_len) return -1;
    *out_buf = nullptr;
    *out_len = 0u;
    if (!&native_ufs_part_find || !&native_ufs_part_read) return -2;

    uint32_t lun = 0u;
    uint64_t first = 0u, blocks = 0u;
    if (!native_ufs_part_find("modem_a", &lun, &first, &blocks) &&
        !native_ufs_part_find("modem_b", &lun, &first, &blocks)) {
        IOLog("EnumaVenus: modem_a/modem_b GPT not found\n");
        return -3;
    }

    J716fFat16Vol vol = {};
    int frc = j716f_fat16_mount(&vol, venus_ufs_read_cb, &lun, first, blocks);
    if (frc != J716F_FAT_OK) {
        IOLog("EnumaVenus: modem FAT16 mount failed rc=%d lun=%u\n", frc, lun);
        return -4;
    }

    J716fFat16File mdt = {};
    frc = j716f_fat16_find(&vol, "/image/venus.mdt", &mdt);
    if (frc != J716F_FAT_OK || mdt.size < 52u || mdt.size > 65536u) {
        IOLog("EnumaVenus: /image/venus.mdt missing/bad rc=%d sz=%u\n", frc, mdt.size);
        return -5;
    }

    uint8_t *hdr = static_cast<uint8_t *>(IOMallocData(mdt.size));
    if (!hdr) return -6;
    frc = j716f_fat16_read(&vol, &mdt, 0u, hdr, mdt.size);
    if (frc != J716F_FAT_OK || hdr[0] != 0x7fu || hdr[1] != 'E' ||
        hdr[2] != 'L' || hdr[3] != 'F' || hdr[4] != 1u) {
        IOFreeData(hdr, mdt.size);
        return -7;
    }

    const uint32_t phoff = venus_le32(hdr + 28u);
    const uint16_t phentsize = venus_le16(hdr + 42u);
    const uint16_t phnum = venus_le16(hdr + 44u);
    if (phentsize < 32u || phnum == 0u || phnum > 32u ||
        uint64_t(phoff) + uint64_t(phentsize) * phnum > mdt.size) {
        IOFreeData(hdr, mdt.size);
        return -8;
    }

    uint64_t max_end = mdt.size;
    for (uint16_t i = 0u; i < phnum; ++i) {
        const uint8_t *ph = hdr + phoff + uint32_t(i) * phentsize;
        const uint32_t off = venus_le32(ph + 4u);
        const uint32_t fsz = venus_le32(ph + 16u);
        if (fsz == 0u) continue;
        const uint64_t end = uint64_t(off) + fsz;
        if (end > max_end) max_end = end;
    }
    if (enuma_venus_validate_fw_bounds(static_cast<size_t>(max_end), ENUMA_VENUS_PIL_SIZE) != 0) {
        IOFreeData(hdr, mdt.size);
        return -9;
    }

    uint8_t *buf = static_cast<uint8_t *>(IOMallocData(static_cast<size_t>(max_end)));
    if (!buf) {
        IOFreeData(hdr, mdt.size);
        return -10;
    }
    memset(buf, 0, static_cast<size_t>(max_end));
    memcpy(buf, hdr, mdt.size);

    bool ok = true;
    for (uint16_t i = 0u; i < phnum; ++i) {
        const uint8_t *ph = hdr + phoff + uint32_t(i) * phentsize;
        const uint32_t off = venus_le32(ph + 4u);
        const uint32_t fsz = venus_le32(ph + 16u);
        if (fsz == 0u) continue;
        char bname[32];
        snprintf(bname, sizeof(bname), "/image/venus.b%02u", unsigned(i));
        J716fFat16File bf = {};
        if (j716f_fat16_find(&vol, bname, &bf) != J716F_FAT_OK || bf.size < fsz ||
            j716f_fat16_read(&vol, &bf, 0u, buf + off, fsz) != J716F_FAT_OK) {
            IOLog("EnumaVenus: failed reading %s (need=%u got=%u)\n", bname, fsz, bf.size);
            ok = false;
            break;
        }
    }
    IOFreeData(hdr, mdt.size);
    if (!ok) {
        IOFreeData(buf, static_cast<size_t>(max_end));
        return -11;
    }
    *out_buf = buf;
    *out_len = static_cast<size_t>(max_end);
    IOLog("EnumaVenus: loaded Venus ELF read-only from LUN%u modem (%u segs, %zu B)\n",
          lun, unsigned(phnum), *out_len);
    return 0;
}

static void venus_irq_isr(void *)
{
    __atomic_fetch_add(&g_venus_irq_count, 1u, __ATOMIC_RELAXED);
    enuma_venus_diag[3] = __atomic_load_n(&g_venus_irq_count, __ATOMIC_RELAXED);
    if (g_vidc_va) {
        /* Iris2/V6 (SM8250): read status, write CPU_CS_A2HSOFTINTCLR=1 unconditionally,
         * and do NOT write WRAPPER_INTR_CLEAR per upstream Linux venus_isr(). */
        (void)mmio_rd32(g_vidc_va, ENUMA_VIDC_WRAPPER_INTR_STATUS);
        mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_A2HSOFTINTCLR, 1u);
    }
}

static bool enable_cbcr(void *cc_va, uint32_t off)
{
    uint32_t v = mmio_rd32(cc_va, off);
    if (v == 0xFFFFFFFFu) return false;
    mmio_wr32(cc_va, off, v | ENUMA_CBCR_CLK_ENABLE);
    for (uint32_t i = 0u; i < 2000u; ++i) {
        uint32_t cur = mmio_rd32(cc_va, off);
        if (cur != 0xFFFFFFFFu && (cur & ENUMA_CBCR_CLK_OFF) == 0u) {
            return true;
        }
        IODelay(10u);
    }
    return false;
}

static bool enable_gdsc(void *cc_va, uint32_t off)
{
    uint32_t v = mmio_rd32(cc_va, off);
    if (v == 0xFFFFFFFFu) return false;
    v &= ~1u; /* clear SW_COLLAPSE */
    mmio_wr32(cc_va, off, v);
    for (uint32_t i = 0u; i < 500u; ++i) {
        uint32_t cur = mmio_rd32(cc_va, off);
        if (cur != 0xFFFFFFFFu && (cur & ENUMA_GDSCR_PWR_ON) != 0u) {
            return true; /* PWR_ON */
        }
        IODelay(10u);
    }
    return false;
}

static void venus_bringup_worker(void *, wait_result_t)
{
    /* Wait until lockscreen is fully live so COM4 and boot are never impacted */
    if (&enuma_wait_lockscreen_flips) {
        enuma_wait_lockscreen_flips(15u, 180000u);
    } else {
        IOSleep(20000u);
    }
    IOSleep(2000u);

    IOLog("EnumaVenus: starting Stage 1 bring-up (enuma-venus=1, Iris2/V6)\n");

    if (!venus_map_mmio(ENUMA_GCC_BASE_PHYS, 0x00020000ULL,
                        &g_gcc_desc, &g_gcc_map, &g_gcc_va) ||
        !venus_map_mmio(ENUMA_VIDEOCC_BASE_PHYS, ENUMA_VIDEOCC_REG_SIZE,
                        &g_videocc_desc, &g_videocc_map, &g_videocc_va) ||
        !venus_map_mmio(ENUMA_VIDC_BASE_PHYS, ENUMA_VIDC_REG_SIZE,
                        &g_vidc_desc, &g_vidc_map, &g_vidc_va)) {
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-20);
        IOLog("EnumaVenus: failed to map GCC/VIDEOCC/VIDC MMIO\n");
        return;
    }

    /* 1a. Enable GCC video branch clocks FIRST (fail-closed: never touch VIDEOCC while gated!) */
    bool gcc_ahb = enable_cbcr(g_gcc_va, ENUMA_GCC_VIDEO_AHB_CBCR);
    bool gcc_xo = enable_cbcr(g_gcc_va, ENUMA_GCC_VIDEO_XO_CBCR);
    bool gcc_axi = enable_cbcr(g_gcc_va, ENUMA_GCC_VIDEO_AXI0_CBCR);
    uint32_t r_gahb = mmio_rd32(g_gcc_va, ENUMA_GCC_VIDEO_AHB_CBCR);
    uint32_t r_gxo  = mmio_rd32(g_gcc_va, ENUMA_GCC_VIDEO_XO_CBCR);
    uint32_t r_gaxi = mmio_rd32(g_gcc_va, ENUMA_GCC_VIDEO_AXI0_CBCR);
    IOLog("EnumaVenus: GCC ahb=%d(0x%08x) xo=%d(0x%08x) axi0=%d(0x%08x)\n",
          gcc_ahb ? 1 : 0, r_gahb, gcc_xo ? 1 : 0, r_gxo, gcc_axi ? 1 : 0, r_gaxi);
    if (!gcc_ahb || !gcc_xo) {
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-21);
        enuma_venus_diag[6] = r_gahb;
        IOLog("EnumaVenus: fail-closed abort before VIDEOCC (GCC gated)\n");
        return;
    }

    /* 1b. Enable VIDEOCC AHB/XO clocks, MVS0C/MVS0 GDSCs & branch clocks (fail-closed before VIDC!) */
    bool v_ahb = enable_cbcr(g_videocc_va, ENUMA_VIDEOCC_AHB_CBCR);
    bool v_xo  = enable_cbcr(g_videocc_va, ENUMA_VIDEOCC_XO_CBCR);
    bool c_on  = enable_gdsc(g_videocc_va, ENUMA_VIDEOCC_MVS0C_GDSCR);
    bool c_clk = enable_cbcr(g_videocc_va, ENUMA_VIDEOCC_MVS0C_CBCR);
    bool m_on  = enable_gdsc(g_videocc_va, ENUMA_VIDEOCC_MVS0_GDSCR);
    bool m_clk = enable_cbcr(g_videocc_va, ENUMA_VIDEOCC_MVS0_CBCR);
    uint32_t r_mvs0c_g = mmio_rd32(g_videocc_va, ENUMA_VIDEOCC_MVS0C_GDSCR);
    uint32_t r_mvs0_g  = mmio_rd32(g_videocc_va, ENUMA_VIDEOCC_MVS0_GDSCR);
    IOLog("EnumaVenus: VIDEOCC ahb=%d xo=%d mvs0c=%d/%d(0x%08x) mvs0=%d/%d(0x%08x)\n",
          v_ahb ? 1 : 0, v_xo ? 1 : 0, c_on ? 1 : 0, c_clk ? 1 : 0, r_mvs0c_g,
          m_on ? 1 : 0, m_clk ? 1 : 0, r_mvs0_g);
    if (!c_on || !c_clk) {
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-22);
        enuma_venus_diag[6] = r_mvs0c_g;
        IOLog("EnumaVenus: fail-closed abort before VIDC (MVS0C off)\n");
        return;
    }
    enuma_venus_diag[0] = static_cast<uint32_t>(ENUMA_VENUS_CLK_ON);

    /* 2. Load Venus firmware read-only from UFS LUN 4 modem_a/modem_b */
    uint8_t *mbn = nullptr;
    size_t mbn_len = 0u;
    int fw_rc = load_venus_mbn_from_modem(&mbn, &mbn_len);
    enuma_venus_diag[2] = static_cast<uint32_t>(fw_rc == 0 ? mbn_len : fw_rc);
    if (fw_rc != 0 || !mbn) {
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(fw_rc);
        return;
    }

    /* Plan ELF32 PT_LOAD segments directly (Venus MDT has empty msz=0 placeholder PT_LOADs
     * at indices 11/13/15/17 that Sm8250LpassAudio's pil_elf_plan_segments rejects with -71). */
    const uint32_t e_phoff = venus_le32(mbn + 28u);
    const uint16_t e_phentsz = venus_le16(mbn + 42u);
    const uint16_t e_phnum = venus_le16(mbn + 44u);
    if (e_phentsz < 32u || e_phnum == 0u || e_phnum > 32u ||
        uint64_t(e_phoff) + uint64_t(e_phentsz) * e_phnum > mbn_len) {
        IOFreeData(mbn, mbn_len);
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-30);
        return;
    }

    uint64_t min_pa = ~0ULL;
    uint64_t max_pa = 0ULL;
    const uint64_t ehdr_bytes = uint64_t(e_phoff) + uint64_t(e_phentsz) * e_phnum;
    uint64_t hash_off = 0ULL;
    uint64_t hash_bytes = 0ULL;
    for (uint16_t i = 0u; i < e_phnum; ++i) {
        const uint8_t *ph = mbn + e_phoff + uint32_t(i) * e_phentsz;
        const uint32_t p_type = venus_le32(ph + 0u);
        const uint32_t p_off = venus_le32(ph + 4u);
        const uint32_t p_pa = venus_le32(ph + 12u);
        const uint32_t p_fsz = venus_le32(ph + 16u);
        const uint32_t p_msz = venus_le32(ph + 20u);
        const uint32_t p_fl = venus_le32(ph + 24u);
        if (p_type == 0u && ((p_fl >> 24) & 0x7u) == 2u) { /* QCOM_PBT_TYPE_HASH */
            hash_off = p_off;
            hash_bytes = p_fsz;
            continue;
        }
        if (p_type != 1u || (p_fsz == 0u && p_msz == 0u)) continue;
        if (p_fsz > p_msz) {
            IOFreeData(mbn, mbn_len);
            enuma_venus_diag[0] = 0xFFFFFFFFu;
            enuma_venus_diag[1] = static_cast<uint32_t>(-30);
            return;
        }
        if (p_pa < min_pa) min_pa = p_pa;
        uint64_t end = (uint64_t(p_pa) + uint64_t(p_msz) + 0xFFFull) & ~0xFFFull;
        if (end > max_pa) max_pa = end;
    }
    if (min_pa >= max_pa || (max_pa - min_pa) > ENUMA_VENUS_PIL_SIZE) {
        IOFreeData(mbn, mbn_len);
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-30);
        IOLog("EnumaVenus: ELF span invalid min=0x%llx max=0x%llx\n",
              static_cast<unsigned long long>(min_pa),
              static_cast<unsigned long long>(max_pa));
        return;
    }

    if (!venus_map_dram_wc(ENUMA_VENUS_PIL_PHYS, ENUMA_VENUS_PIL_SIZE,
                           &g_pil_desc, &g_pil_map, &g_pil_va)) {
        IOFreeData(mbn, mbn_len);
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-31);
        return;
    }

    /* 3. Build contiguous .mdt metadata buffer (ehdr + phdrs + hash segment) for TZ PAS 0x09 */
    uint8_t *pil_bytes = static_cast<uint8_t *>(g_pil_va);
    memset(pil_bytes, 0, ENUMA_VENUS_PIL_SIZE);
    size_t mdt_len = static_cast<size_t>(ehdr_bytes + hash_bytes);
    if (mdt_len == 0u || hash_off + hash_bytes > mbn_len) {
        IOFreeData(mbn, mbn_len);
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-32);
        return;
    }

    IOBufferMemoryDescriptor *mdt_buf = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
        kernel_task, kIODirectionOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone,
        static_cast<mach_vm_size_t>(mdt_len), 0x00000000FFFFF000ULL);
    if (!mdt_buf || mdt_buf->prepare(kIODirectionOut) != kIOReturnSuccess) {
        if (mdt_buf) mdt_buf->release();
        IOFreeData(mbn, mbn_len);
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-32);
        return;
    }
    uint8_t *meta_va = static_cast<uint8_t *>(mdt_buf->getBytesNoCopy());
    IOByteCount meta_seg_len = 0;
    uint64_t mdt_pa = static_cast<uint64_t>(mdt_buf->getPhysicalSegment(0, &meta_seg_len, kIOMemoryMapperNone));
    memset(meta_va, 0, mdt_len);
    memcpy(meta_va, mbn, static_cast<size_t>(ehdr_bytes));
    if (hash_bytes > 0u) {
        memcpy(meta_va + ehdr_bytes, mbn + hash_off, static_cast<size_t>(hash_bytes));
    }
    venus_dcache_clean_inv(meta_va, mdt_len);

    int64_t smc_r0 = 0;
    uint64_t smc_r1 = 0;
    struct sm8250_pas_ops pas = {nullptr, sm8250_tz_smc_default, venus_delay_us};
    int pas_rc = sm8250_pas_call_ex(&pas, TZ_PIL_INIT_ID, TZ_PIL_INIT_ARGINFO,
                                    ENUMA_VENUS_PAS_ID, mdt_pa, 0u, &smc_r0, &smc_r1);
    enuma_venus_diag[7] = static_cast<uint32_t>(pas_rc);
    IOLog("EnumaVenus: PAS_INIT(0x09) rc=%d r0=%lld r1=0x%llx mdt_pa=0x%llx len=%zu\n",
          pas_rc, static_cast<long long>(smc_r0), static_cast<unsigned long long>(smc_r1),
          static_cast<unsigned long long>(mdt_pa), mdt_len);

    if (pas_rc == 0) {
        pas_rc = sm8250_pas_call_ex(&pas, TZ_PIL_MEM_ID, TZ_PIL_MEM_ARGINFO,
                                    ENUMA_VENUS_PAS_ID, ENUMA_VENUS_PIL_PHYS,
                                    ENUMA_VENUS_PIL_SIZE, &smc_r0, &smc_r1);
        enuma_venus_diag[7] = static_cast<uint32_t>(pas_rc);
        IOLog("EnumaVenus: PAS_MEM(0x09) rc=%d r0=%lld r1=0x%llx\n",
              pas_rc, static_cast<long long>(smc_r0), static_cast<unsigned long long>(smc_r1));
    }

    if (pas_rc == 0) {
        for (uint16_t i = 0u; i < e_phnum; ++i) {
            const uint8_t *ph = mbn + e_phoff + uint32_t(i) * e_phentsz;
            const uint32_t p_type = venus_le32(ph + 0u);
            const uint32_t p_off = venus_le32(ph + 4u);
            const uint32_t p_pa = venus_le32(ph + 12u);
            const uint32_t p_fsz = venus_le32(ph + 16u);
            const uint32_t p_msz = venus_le32(ph + 20u);
            if (p_type != 1u || (p_fsz == 0u && p_msz == 0u)) continue;
            const uint64_t dst_off = uint64_t(p_pa) - min_pa;
            if (p_fsz > 0u && uint64_t(p_off) + p_fsz <= mbn_len &&
                dst_off + p_fsz <= ENUMA_VENUS_PIL_SIZE) {
                memcpy(pil_bytes + dst_off, mbn + p_off, p_fsz);
            }
            if (p_msz > p_fsz && dst_off + p_msz <= ENUMA_VENUS_PIL_SIZE) {
                memset(pil_bytes + dst_off + p_fsz, 0, p_msz - p_fsz);
            }
        }
        __asm__ volatile("dsb sy" : : : "memory");
        OSSafeReleaseNULL(g_pil_map);
        OSSafeReleaseNULL(g_pil_desc);
        g_pil_va = nullptr;
        enuma_venus_diag[0] = static_cast<uint32_t>(ENUMA_VENUS_FW_LOADED);

        pas_rc = sm8250_pas_call_ex(&pas, TZ_PIL_AUTH_RESET_ID, TZ_PIL_AUTH_ARGINFO,
                                    ENUMA_VENUS_PAS_ID, 0u, 0u, nullptr, nullptr);
        enuma_venus_diag[7] = static_cast<uint32_t>(pas_rc);
        IOLog("EnumaVenus: PAS_AUTH_AND_RESET(0x09) rc=%d\n", pas_rc);
    }

    mdt_buf->complete(kIODirectionOut);
    mdt_buf->release();
    IOFreeData(mbn, mbn_len);

    if (pas_rc != 0) {
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(pas_rc);
        return;
    }

    /* 4. Attach Venus GIC SPI 206 IRQ (6-arg ABI matching EnumaDpuSmmu / EnumaGpuStage1) */
    if (&armcpu_spi_attach) {
        uint32_t irq_rb = 0u;
        uint64_t irq_router = 0u;
        IOReturn irc = armcpu_spi_attach(ENUMA_VIDC_GIC_INTID, false, venus_irq_isr,
                                         nullptr, &irq_rb, &irq_router);
        IOLog("EnumaVenus: armcpu_spi_attach(%u) rc=0x%x rb=0x%x router=0x%llx\n",
              ENUMA_VIDC_GIC_INTID, irc, irq_rb, static_cast<unsigned long long>(irq_router));
    }

    /* 5. Allocate 2 MiB physically contiguous so UC_REGION_ADDR is guaranteed 1 MiB-aligned */
    constexpr size_t kHfiAllocBytes = 0x00200000u; /* 2 MiB */
    g_hfi_buf = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
        kernel_task, kIODirectionInOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone,
        static_cast<mach_vm_size_t>(kHfiAllocBytes), 0x00000000FFFFF000ULL);
    if (!g_hfi_buf || g_hfi_buf->prepare(kIODirectionInOut) != kIOReturnSuccess) {
        if (g_hfi_buf) { g_hfi_buf->release(); g_hfi_buf = nullptr; }
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-40);
        return;
    }
    uint8_t *raw_va = static_cast<uint8_t *>(g_hfi_buf->getBytesNoCopy());
    IOByteCount hfi_seg_len = 0;
    uint64_t raw_pa = static_cast<uint64_t>(g_hfi_buf->getPhysicalSegment(0, &hfi_seg_len, kIOMemoryMapperNone));
    uint64_t hfi_pa = (raw_pa + 0xFFFFFULL) & ~0xFFFFFULL;
    uint64_t align_off = hfi_pa - raw_pa;
    uint8_t *hfi_va = raw_va ? (raw_va + align_off) : nullptr;
    if (!hfi_va || raw_pa == 0ULL || hfi_seg_len < kHfiAllocBytes ||
        hfi_pa + ENUMA_HFI_UC_REGION_SIZE > 0xE0000000ULL) {
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-40);
        IOLog("EnumaVenus: invalid HFI DMA raw=0x%llx aligned=0x%llx seg=%llu\n",
              static_cast<unsigned long long>(raw_pa),
              static_cast<unsigned long long>(hfi_pa),
              static_cast<unsigned long long>(hfi_seg_len));
        return;
    }
    if (enuma_hfi_init_queue_table(hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES,
                                   static_cast<uint32_t>(hfi_pa)) != 0) {
        enuma_venus_diag[0] = 0xFFFFFFFFu;
        enuma_venus_diag[1] = static_cast<uint32_t>(-41);
        return;
    }
    /* 5b. Read-only SMMU-500 check for venus_ns (SID 0x2100) & GFSR */
    {
        IOMemoryDescriptor *smmu_desc = nullptr;
        IOMemoryMap *smmu_map = nullptr;
        void *smmu_va = nullptr;
        if (venus_map_mmio(ENUMA_APPS_SMMU_PHYS, ENUMA_APPS_SMMU_SIZE,
                           &smmu_desc, &smmu_map, &smmu_va)) {
            uint32_t idr0 = mmio_rd32(smmu_va, 0x20u);
            uint32_t gfsr = mmio_rd32(smmu_va, 0x48u);
            uint32_t num_smr = idr0 & 0xFFu;
            if (num_smr == 0u || num_smr > 128u) num_smr = 128u;
            bool exids = (idr0 & (1u << 8)) != 0u;
            uint32_t id_bits = exids ? 0xFFFFu : 0x7FFFu;
            bool found = false;
            uint32_t f_slot = 0u, f_smr = 0u, f_s2cr = 0u;
            for (uint32_t i = 0u; i < num_smr; ++i) {
                uint32_t smr = mmio_rd32(smmu_va, 0x800u + i * 4u);
                uint32_t s2cr = mmio_rd32(smmu_va, 0xC00u + i * 4u);
                bool valid = exids ? ((s2cr & (1u << 10)) != 0u) : ((smr & (1u << 31)) != 0u);
                if (!valid) continue;
                uint32_t id = smr & id_bits;
                uint32_t mask = (smr >> 16) & id_bits;
                if ((id & ~mask) == (ENUMA_VENUS_SMMU_NS_SID & ~mask)) {
                    found = true;
                    f_slot = i;
                    f_smr = smr;
                    f_s2cr = s2cr;
                    break;
                }
            }
            enuma_venus_diag[5] = (gfsr != 0u ? gfsr : (found ? 0u : 0xDEAD2100u));
            IOLog("EnumaVenus: SMMU venus_ns(0x2100) found=%d slot=%u smr=0x%08x s2cr=0x%08x gfsr=0x%08x\n",
                  found ? 1 : 0, f_slot, f_smr, f_s2cr, gfsr);
            OSSafeReleaseNULL(smmu_map);
            OSSafeReleaseNULL(smmu_desc);
        }
    }

    uint64_t sfr_pa = hfi_pa + ENUMA_HFI_SFR_OFFSET;
    g_hfi_va = hfi_va;
    g_hfi_pa = hfi_pa;
    venus_dcache_clean_inv(hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);

    /* 6. Apply sm8250_reg_preset & program HFI V6/Iris2 registers matching Linux venus_run() */
    mmio_wr32(g_vidc_va, 0x000B0088u, 0u);
    mmio_wr32(g_vidc_va, ENUMA_VIDC_UC_REGION_ADDR, static_cast<uint32_t>(hfi_pa));
    mmio_wr32(g_vidc_va, ENUMA_VIDC_UC_REGION_SIZE, ENUMA_HFI_UC_REGION_SIZE);
    mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_SCIACMDARG2, static_cast<uint32_t>(hfi_pa));
    mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_SCIACMDARG1, 1u);
    mmio_wr32(g_vidc_va, ENUMA_VIDC_SFR_ADDR, static_cast<uint32_t>(sfr_pa));

    uint32_t mask_val = mmio_rd32(g_vidc_va, ENUMA_VIDC_WRAPPER_INTR_MASK);
    mask_val &= ~(ENUMA_VIDC_WRAPPER_INTR_A2H_BIT | ENUMA_VIDC_WRAPPER_INTR_WDT_BIT);
    mmio_wr32(g_vidc_va, ENUMA_VIDC_WRAPPER_INTR_MASK, mask_val);
    mmio_wr32(g_vidc_va, ENUMA_VIDC_CTRL_INIT, ENUMA_VIDC_CTRL_INIT_READY);

    uint32_t ctrl_st = 0u;
    for (uint32_t i = 0u; i < 500u; ++i) {
        IOSleep(5u);
        ctrl_st = mmio_rd32(g_vidc_va, ENUMA_VIDC_CPU_CS_SCIACMDARG0);
        if (ctrl_st != 0u) break;
    }
    mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_H2XSOFTINTEN, 1u);
    mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_X2RPMH, 0u);
    enuma_venus_diag[6] = ctrl_st;
    uint32_t tz_cpu_st = mmio_rd32(g_vidc_va, 0x000C0010u);
    IOLog("EnumaVenus: CTRL_STATUS=0x%08x tz_cpu=0x%08x hfi_pa=0x%llx irq=%u\n",
          ctrl_st, tz_cpu_st, static_cast<unsigned long long>(hfi_pa), g_venus_irq_count);

    if ((ctrl_st & ENUMA_VIDC_CTRL_STATUS_READY) == 0u || (ctrl_st & 0xFEu) == 4u) {
        enuma_venus_diag[0] = static_cast<uint32_t>(ENUMA_VENUS_FW_LOADED);
        enuma_venus_diag[1] = static_cast<uint32_t>(-42);
        return;
    }

    /* 7. Send HFI_CMD_SYS_INIT FIRST, wait for SYS_INIT_DONE before GET_PROPERTY (no race) */
    uint8_t pkt[32];
    size_t pkt_len = 0u;
    if (enuma_venus_encode_sys_init(pkt, sizeof(pkt), 1u /* HFI_VIDEO_ARCH_OX */, &pkt_len) == 0 &&
        enuma_hfi_queue_write(hfi_va, ENUMA_HFI_IFACEQ_CMD_IDX, pkt, pkt_len) == 0) {
        venus_dcache_clean_inv(hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES + ENUMA_HFI_IFACEQ_QUEUE_SIZE);
        mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_H2ASOFTINT, 1u);
    }

    /* 8. Poll MSG queue for SYS_INIT_DONE (cap=4096B for Iris2 capabilities) */
    bool init_ok = false;
    bool sent_pwr_ctrl = false;
    bool sent_get_prop = false;
    bool got_ver = false;
    static uint8_t rx[4096];
    uint32_t msg_cnt = 0u;
    uint32_t last_type = 0u, last_sz = 0u, last_err_w = 0u;
    for (uint32_t i = 0u; i < 150u; ++i) {
        IOSleep(10u);
        venus_dcache_clean_inv(hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);
        size_t rx_len = 0u;
        int rrc = 0;
        while ((rrc = enuma_hfi_queue_read(hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX, rx, sizeof(rx), &rx_len)) == 0) {
            msg_cnt++;
            last_sz = venus_le32(rx + 0u);
            last_type = venus_le32(rx + 4u);
            last_err_w = (rx_len >= 12u) ? venus_le32(rx + 8u) : 0u;
            uint32_t err_type = 0u;
            if (enuma_venus_parse_sys_init_done(rx, rx_len, &err_type) == 0) {
                init_ok = true;
                enuma_venus_diag[4] = 1u;
                enuma_venus_diag[0] = static_cast<uint32_t>(ENUMA_VENUS_HFI_READY);
                uint32_t cs_init = mmio_rd32(g_vidc_va, ENUMA_VIDC_CPU_CS_SCIACMDARG0);
                snprintf(enuma_venus_fw_ver, sizeof(enuma_venus_fw_ver),
                         "cs_i=0x%x/sz=%zu", cs_init, rx_len);
                IOLog("EnumaVenus: HFI_MSG_SYS_INIT_DONE OK (sz=%zu cs=0x%x)\n", rx_len, cs_init);
                if (!sent_pwr_ctrl &&
                    enuma_venus_encode_sys_power_control(pkt, sizeof(pkt), 0u, &pkt_len) == 0 &&
                    enuma_hfi_queue_write(hfi_va, ENUMA_HFI_IFACEQ_CMD_IDX, pkt, pkt_len) == 0) {
                    sent_pwr_ctrl = true;
                    venus_dcache_clean_inv(hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES + ENUMA_HFI_IFACEQ_QUEUE_SIZE);
                    mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_H2ASOFTINT, 1u);
                }
                if (!sent_get_prop &&
                    enuma_venus_encode_sys_get_property(pkt, sizeof(pkt),
                                                        ENUMA_HFI_PROP_SYS_IMAGE_VERSION, &pkt_len) == 0 &&
                    enuma_hfi_queue_write(hfi_va, ENUMA_HFI_IFACEQ_CMD_IDX, pkt, pkt_len) == 0) {
                    sent_get_prop = true;
                    venus_dcache_clean_inv(hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES + ENUMA_HFI_IFACEQ_QUEUE_SIZE);
                    mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_H2ASOFTINT, 1u);
                }
            } else {
                char ver[64];
                if (enuma_venus_parse_sys_image_version(rx, rx_len, ver, sizeof(ver)) == 0) {
                    strlcpy(enuma_venus_fw_ver, ver, sizeof(enuma_venus_fw_ver));
                    got_ver = true;
                    IOLog("EnumaVenus: FW version='%s'\n", enuma_venus_fw_ver);
                } else {
                    uint32_t cs_m = mmio_rd32(g_vidc_va, ENUMA_VIDC_CPU_CS_SCIACMDARG0);
                    snprintf(enuma_venus_fw_ver, sizeof(enuma_venus_fw_ver),
                             "m=0x%x/%zu/w2=0x%x/cs=0x%x", last_type, rx_len, last_err_w, cs_m);
                    IOLog("EnumaVenus: MSG type=0x%08x sz=%zu w2=0x%08x cs=0x%x\n",
                          last_type, rx_len, last_err_w, cs_m);
                }
            }
        }
        if (rrc < 0) {
            struct enuma_hfi_queue_header *mqh = enuma_hfi_get_qhdr(hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX);
            snprintf(enuma_venus_fw_ver, sizeof(enuma_venus_fw_ver),
                     "qerr=%d r=%u w=%u", rrc, mqh ? mqh->read_idx : 0u, mqh ? mqh->write_idx : 0u);
            break;
        }
        if (init_ok && got_ver) break;
    }

    if (!init_ok) {
        enuma_venus_diag[1] = static_cast<uint32_t>(-43);
        if (enuma_venus_fw_ver[0] == '(') {
            struct enuma_hfi_queue_header *mqh = enuma_hfi_get_qhdr(hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX);
            snprintf(enuma_venus_fw_ver, sizeof(enuma_venus_fw_ver),
                     "n=%u t=0x%x s=%u e=%u r=%u w=%u",
                     msg_cnt, last_type, last_sz, last_err_w,
                     mqh ? mqh->read_idx : 0u, mqh ? mqh->write_idx : 0u);
        }
        IOLog("EnumaVenus: SYS_INIT_DONE timeout (irq=%u %s)\n", g_venus_irq_count, enuma_venus_fw_ver);
    }
}

} // namespace

extern "C" int enuma_venus_run_self_test(char *out_buf, int out_cap)
{
    if (!out_buf || out_cap <= 0) return -1;
    if (enuma_venus_diag[0] != static_cast<uint32_t>(ENUMA_VENUS_HFI_READY) || !g_hfi_va || !g_vidc_va) {
        snprintf(out_buf, static_cast<size_t>(out_cap), "VENUS_TEST err=not_ready st=%d",
                 static_cast<int32_t>(enuma_venus_diag[0]));
        return -19;
    }
    if (!g_venus_lock) g_venus_lock = IOLockAlloc();
    IOLockLock(g_venus_lock);

    auto send_cmd = [](const uint8_t *pkt, size_t len) -> int {
        venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES);
        int rc = enuma_hfi_queue_write(g_hfi_va, ENUMA_HFI_IFACEQ_CMD_IDX, pkt, len);
        if (rc == 0) {
            struct enuma_hfi_queue_header *mq = enuma_hfi_get_qhdr(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX);
            if (mq) mq->rx_req = 1u;
            venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES + ENUMA_HFI_IFACEQ_QUEUE_SIZE);
            mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_H2ASOFTINT, 1u);
            __asm__ volatile("dsb sy" : : : "memory");
        }
        return rc;
    };

    uint32_t last_seen_type = 0u;
    char msg_trace[128];
    size_t tr_pos = 0u;
    bool record_trace = false;
    msg_trace[0] = '\0';
    auto trace_msg = [&msg_trace, &tr_pos, &record_trace](uint32_t mt, uint32_t ew, uint32_t d1) {
        if (!record_trace || tr_pos + 26u >= sizeof(msg_trace)) return;
        int n = (mt == ENUMA_HFI_MSG_EVENT_NOTIFY)
            ? snprintf(msg_trace + tr_pos, sizeof(msg_trace) - tr_pos,
                       "%s%x:%x/%x", tr_pos ? " " : "", mt, ew, d1)
            : snprintf(msg_trace + tr_pos, sizeof(msg_trace) - tr_pos,
                       "%s%x:%x", tr_pos ? " " : "", mt, ew);
        if (n > 0) tr_pos += static_cast<size_t>(n);
    };
    auto wait_msg = [&last_seen_type, &trace_msg](uint32_t want_type, uint32_t timeout_ms, uint32_t *out_err, uint32_t *out_filled) -> int {
        static uint8_t rx_buf[4096];
        for (uint32_t elapsed = 0u; elapsed < timeout_ms; elapsed += 5u) {
            venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);
            size_t rx_len = 0u;
            while (enuma_hfi_queue_read(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX, rx_buf, sizeof(rx_buf), &rx_len) == 0) {
                venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES);
                if (rx_len < 12u) continue;
                uint32_t msg_type = venus_le32(rx_buf + 4u);
                uint32_t ew = (rx_len >= 16u) ? venus_le32(rx_buf + 12u) : 0u;
                uint32_t d1 = (rx_len >= 20u) ? venus_le32(rx_buf + 16u) : 0u;
                last_seen_type = msg_type;
                trace_msg(msg_type, ew, d1);
                if (msg_type == want_type) {
                    if (out_err) *out_err = ew;
                    if (out_filled && rx_len >= 28u) *out_filled = venus_le32(rx_buf + 24u);
                    return 0;
                }
            }
            IOSleep(5u);
        }
        return -110;
    };

    uint8_t pkt[64];
    size_t plen = 0u;
    uint32_t cycles_ok = 0u;
    int last_rc = 0;

    /* 1. 10x H.264 decoder SESSION_INIT / SESSION_END cycle */
    for (uint32_t c = 0u; c < 10u; ++c) {
        const uint32_t sid = 0x100u + c;
        uint32_t err_w = 0u;
        if (enuma_venus_encode_session_init(pkt, sizeof(pkt), sid, ENUMA_HFI_SESSION_TYPE_DEC,
                                            ENUMA_HFI_VIDEO_CODEC_H264, &plen) != 0) {
            last_rc = -1;
            break;
        }
        int sc = send_cmd(pkt, plen);
        if (sc != 0) {
            last_rc = -200 + sc;
            break;
        }
        last_rc = wait_msg(ENUMA_HFI_MSG_SYS_SESSION_INIT_DONE, 1500u, &err_w, nullptr);
        if (last_rc != 0 || err_w != 0u) {
            if (last_rc == 0) last_rc = static_cast<int>(err_w ? err_w : 1u);
            break;
        }
        if (enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SYS_SESSION_END, sid, &plen) != 0 ||
            send_cmd(pkt, plen) != 0) {
            last_rc = -2;
            break;
        }
        last_rc = wait_msg(ENUMA_HFI_MSG_SYS_SESSION_END_DONE, 500u, &err_w, nullptr);
        if (last_rc != 0 || err_w != 0u) {
            if (last_rc == 0) last_rc = static_cast<int>(err_w ? err_w : 2u);
            break;
        }
        cycles_ok++;
    }

    /* 2. Single-frame H.264 Annex-B IDR submit test (SM8250 Iris2/V6 dual-port UBWC DPB + linear NV12 OPB) */
    uint32_t ebd_rc = 0xFFFFFFFFu, fbd_rc = 0xFFFFFFFFu, fbd_bytes = 0u, fbd_off = 0u, nz_bytes = 0u, ny_bytes = 0u, nuv_bytes = 0u, out_crc = 0u;
    int load_rc = -1, start_rc = -1;
    uint32_t evt_seen = 0u, evt_id = 0u;
    uint32_t intbuf_alloc = 0u;
    uint32_t dbg_in_pa = 0u, dbg_dpb_pa = 0u, dbg_out_pa = 0u;
    struct IntBufRec {
        IOBufferMemoryDescriptor *bmd;
        uint32_t type;
        uint32_t size;
        uint32_t pa;
    };
    if (cycles_ok == 10u) {
        const uint32_t sid = 0x200u;
        uint32_t err_w = 0u;
        IntBufRec int_bufs[24] = {};
        uint32_t int_bmd_cnt = 0u;
        if (enuma_venus_encode_session_init(pkt, sizeof(pkt), sid, ENUMA_HFI_SESSION_TYPE_DEC,
                                            ENUMA_HFI_VIDEO_CODEC_H264, &plen) == 0 &&
            send_cmd(pkt, plen) == 0 &&
            wait_msg(ENUMA_HFI_MSG_SYS_SESSION_INIT_DONE, 1000u, &err_w, nullptr) == 0 && err_w == 0u) {
            record_trace = true;
            /* SM8250 Iris2/V6 sequence matching upstream Linux vdec_start_output() */
            if (enuma_venus_encode_set_u32_prop(pkt, sizeof(pkt), sid, ENUMA_HFI_PROP_PARAM_WORK_MODE,
                                                1u /* VIDC_WORK_MODE_1 for <=720p */, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_u32_prop(pkt, sizeof(pkt), sid, ENUMA_HFI_PROP_PARAM_WORK_ROUTE,
                                                4u /* num_vpp_pipes */, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_frame_size(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_INPUT,
                                                  320u, 240u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_uncompressed_fmt(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT,
                                                        ENUMA_HFI_COLOR_FORMAT_NV12_UBWC, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_multistream(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT,
                                                   0u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_multistream(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT2,
                                                   1u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_uncompressed_fmt(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT2,
                                                        ENUMA_HFI_COLOR_FORMAT_NV12, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_plane_constraints(pkt, sizeof(pkt), sid,
                                                         ENUMA_HFI_BUFFER_OUTPUT2, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_frame_size(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT,
                                                  320u, 240u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_frame_size(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT2,
                                                  320u, 240u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_buf_count(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_INPUT,
                                                 4u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_buf_count(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT,
                                                 4u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_buf_count(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT2,
                                                 4u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_buf_size(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT,
                                                262144u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            if (enuma_venus_encode_set_buf_size(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT2,
                                                262144u, &plen) == 0) {
                (void)send_cmd(pkt, plen);
            }
            (void)wait_msg(0xFFFFFFFFu, 30u, nullptr, nullptr);

            /* Query HFI_PROPERTY_CONFIG_BUFFER_REQUIREMENTS and allocate internal buffers (0x4..0x8) */
            if (enuma_venus_encode_session_get_prop(pkt, sizeof(pkt), sid,
                                                    ENUMA_HFI_PROP_CONFIG_BUFFER_REQUIREMENTS, &plen) == 0 &&
                send_cmd(pkt, plen) == 0) {
                static uint8_t prop_rx[4096];
                bool got_bufreq = false;
                for (uint32_t elapsed = 0u; elapsed < 500u && !got_bufreq; elapsed += 5u) {
                    venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);
                    size_t rx_len = 0u;
                    while (enuma_hfi_queue_read(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX,
                                                prop_rx, sizeof(prop_rx), &rx_len) == 0) {
                        venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES);
                        if (rx_len < 12u) continue;
                        uint32_t mt = venus_le32(prop_rx + 4u);
                        uint32_t ew = (rx_len >= 16u) ? venus_le32(prop_rx + 12u) : 0u;
                        uint32_t d1 = (rx_len >= 20u) ? venus_le32(prop_rx + 16u) : 0u;
                        last_seen_type = mt;
                        trace_msg(mt, ew, d1);
                        if (mt == ENUMA_HFI_MSG_SESSION_PROPERTY_INFO && rx_len >= 24u) {
                            uint32_t prop_id = venus_le32(prop_rx + 16u);
                            if (prop_id == ENUMA_HFI_PROP_CONFIG_BUFFER_REQUIREMENTS) {
                                got_bufreq = true;
                                size_t pos = 20u;
                                while (pos + 32u <= rx_len && int_bmd_cnt < 16u) {
                                    uint32_t btype = venus_le32(prop_rx + pos + 0u);
                                    uint32_t bsize = venus_le32(prop_rx + pos + 4u);
                                    uint32_t bcnt  = venus_le32(prop_rx + pos + 20u);
                                    if (bcnt == 0u) bcnt = 1u;
                                    if (bcnt > 4u) bcnt = 4u;
                                    if (btype >= ENUMA_HFI_BUFFER_INTERNAL_PERSIST &&
                                        btype <= ENUMA_HFI_BUFFER_INTERNAL_SCRATCH_2 &&
                                        bsize > 0u && bsize <= 0x01000000u) {
                                        IOLog("EnumaVenus: intbuf type=0x%x size=%u cnt=%u\n", btype, bsize, bcnt);
                                        size_t alloc_sz = (size_t(bsize) + 4095u) & ~size_t(4095u);
                                        for (uint32_t bi = 0u; bi < bcnt && int_bmd_cnt < 16u; ++bi) {
                                            IOBufferMemoryDescriptor *bm = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
                                                kernel_task, kIODirectionInOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone,
                                                static_cast<mach_vm_size_t>(alloc_sz), 0x00000000FFFFF000ULL);
                                            if (bm && bm->prepare(kIODirectionInOut) == kIOReturnSuccess) {
                                                IOByteCount seg = 0;
                                                uint64_t pa = bm->getPhysicalSegment(0, &seg, kIOMemoryMapperNone);
                                                void *va = bm->getBytesNoCopy();
                                                if (pa != 0ULL && va && seg >= alloc_sz) {
                                                    memset(va, 0, alloc_sz);
                                                    venus_dcache_clean_inv(va, alloc_sz);
                                                    if (enuma_venus_encode_set_buffer(pkt, sizeof(pkt), sid, btype,
                                                                                      bsize, static_cast<uint32_t>(pa),
                                                                                      &plen) == 0) {
                                                        (void)send_cmd(pkt, plen);
                                                    }
                                                    int_bufs[int_bmd_cnt++] = { bm, btype, bsize, static_cast<uint32_t>(pa) };
                                                    intbuf_alloc++;
                                                } else {
                                                    bm->complete(kIODirectionInOut);
                                                    bm->release();
                                                }
                                            } else if (bm) {
                                                bm->release();
                                            }
                                        }
                                    }
                                    pos += 32u;
                                }
                            }
                        }
                    }
                    if (!got_bufreq) IOSleep(5u);
                }
            }

            /* Ensure MVS0 GDSC and branch clock are enabled before LOAD_RESOURCES */
            if (g_videocc_va) {
                (void)enable_gdsc(g_videocc_va, ENUMA_VIDEOCC_MVS0_GDSCR);
                (void)enable_cbcr(g_videocc_va, ENUMA_VIDEOCC_MVS0_CBCR);
            }
            if (enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SESSION_LOAD_RESOURCES, sid, &plen) == 0 &&
                send_cmd(pkt, plen) == 0) {
                load_rc = wait_msg(ENUMA_HFI_MSG_SESSION_LOAD_RES_DONE, 2000u, &err_w, nullptr);
                if (load_rc == 0 && err_w != 0u) load_rc = static_cast<int>(err_w);
            }
            if (load_rc == 0 &&
                enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SESSION_START, sid, &plen) == 0 &&
                send_cmd(pkt, plen) == 0) {
                start_rc = wait_msg(ENUMA_HFI_MSG_SESSION_START_DONE, 1000u, &err_w, nullptr);
                if (start_rc == 0 && err_w != 0u) start_rc = static_cast<int>(err_w);
            }

            if (start_rc == 0) {
                constexpr uint32_t kSlotSize = 262144u;
                constexpr uint32_t kNumSlots = 8u;
                constexpr uint32_t kPoolSize = kSlotSize * kNumSlots; /* 2 MiB */
                IOBufferMemoryDescriptor *in_bmd = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
                    kernel_task, kIODirectionOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone,
                    65536u, 0x00000000FFFFF000ULL);
                IOBufferMemoryDescriptor *dpb_bmd = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
                    kernel_task, kIODirectionInOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone,
                    kPoolSize, 0x00000000FFFFF000ULL);
                IOBufferMemoryDescriptor *out_bmd = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
                    kernel_task, kIODirectionInOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone,
                    kPoolSize, 0x00000000FFFFF000ULL);
                if (in_bmd && dpb_bmd && out_bmd &&
                    in_bmd->prepare(kIODirectionOut) == kIOReturnSuccess &&
                    dpb_bmd->prepare(kIODirectionInOut) == kIOReturnSuccess &&
                    out_bmd->prepare(kIODirectionInOut) == kIOReturnSuccess) {
                    IOByteCount iseg = 0, dseg = 0, oseg = 0;
                    uint64_t in_pa = in_bmd->getPhysicalSegment(0, &iseg, kIOMemoryMapperNone);
                    uint64_t dpb_pa = dpb_bmd->getPhysicalSegment(0, &dseg, kIOMemoryMapperNone);
                    uint64_t out_pa = out_bmd->getPhysicalSegment(0, &oseg, kIOMemoryMapperNone);
                    dbg_in_pa = static_cast<uint32_t>(in_pa);
                    dbg_dpb_pa = static_cast<uint32_t>(dpb_pa);
                    dbg_out_pa = static_cast<uint32_t>(out_pa);
                    uint8_t *in_va = static_cast<uint8_t *>(in_bmd->getBytesNoCopy());
                    uint8_t *dpb_va = static_cast<uint8_t *>(dpb_bmd->getBytesNoCopy());
                    uint8_t *out_va = static_cast<uint8_t *>(out_bmd->getBytesNoCopy());
                    memcpy(in_va, kEnVenusTestH264, sizeof(kEnVenusTestH264));
                    memset(dpb_va, 0, kPoolSize);
                    memset(out_va, 0, kPoolSize);
                    venus_dcache_clean_inv(in_va, 65536u);
                    venus_dcache_clean_inv(dpb_va, kPoolSize);
                    venus_dcache_clean_inv(out_va, kPoolSize);

                    auto queue_pool = [&](uint32_t tag_base) {
                        for (uint32_t si = 0u; si < kNumSlots; ++si) {
                            if (enuma_venus_encode_ftb_stream(pkt, sizeof(pkt), sid, 0u,
                                                              static_cast<uint32_t>(dpb_pa + si * kSlotSize),
                                                              kSlotSize, tag_base + si, &plen) == 0) {
                                (void)send_cmd(pkt, plen);
                            }
                            if (enuma_venus_encode_ftb_stream(pkt, sizeof(pkt), sid, 1u,
                                                              static_cast<uint32_t>(out_pa + si * kSlotSize),
                                                              kSlotSize, tag_base + 10u + si, &plen) == 0) {
                                (void)send_cmd(pkt, plen);
                            }
                        }
                    };
                    /* Per Linux vdec_start_output(): submit ONLY ETB before SEQUENCE_CHANGED */
                    if (enuma_venus_encode_etb(pkt, sizeof(pkt), sid, static_cast<uint32_t>(in_pa),
                                               65536u, sizeof(kEnVenusTestH264), 1u, 0x10u, &plen) == 0) {
                        (void)send_cmd(pkt, plen);
                    }
                    uint32_t fbd_tag = 0u;
                    bool reconf_done = false;
                    static uint8_t rx_buf[4096];
                    for (uint32_t elapsed = 0u; elapsed < 2500u; elapsed += 5u) {
                        venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);
                        size_t rx_len = 0u;
                        while (enuma_hfi_queue_read(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX,
                                                    rx_buf, sizeof(rx_buf), &rx_len) == 0) {
                            venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES);
                            if (rx_len < 12u) continue;
                            uint32_t mt = venus_le32(rx_buf + 4u);
                            uint32_t ew = (rx_len >= 16u) ? venus_le32(rx_buf + 12u) : 0u;
                            uint32_t d1 = (rx_len >= 20u) ? venus_le32(rx_buf + 16u) : 0u;
                            last_seen_type = mt;
                            trace_msg(mt, ew, d1);
                            if (mt == ENUMA_HFI_MSG_SESSION_EBD) {
                                ebd_rc = (rx_len >= 16u) ? venus_le32(rx_buf + 12u) : 0u;
                            } else if (mt == ENUMA_HFI_MSG_SESSION_FBD) {
                                /* struct hfi_msg_session_fbd_uncompressed_plane0_pkt */
                                uint32_t sid_out = (rx_len >= 16u) ? venus_le32(rx_buf + 12u) : 0u;
                                uint32_t rc_out = (rx_len >= 24u) ? venus_le32(rx_buf + 20u) : 0u;
                                uint32_t fl_out = (rx_len >= 56u) ? venus_le32(rx_buf + 52u) : 0u;
                                uint32_t off_out = (rx_len >= 60u) ? venus_le32(rx_buf + 56u) : 0u;
                                uint32_t tag_out = (rx_len >= 84u) ? venus_le32(rx_buf + 80u) : 0u;
                                if ((sid_out == 1u && fl_out > 0u) || fbd_rc == 0xFFFFFFFFu || (fbd_bytes == 0u && fl_out > 0u)) {
                                    fbd_rc = rc_out;
                                    fbd_bytes = fl_out;
                                    fbd_off = off_out;
                                    fbd_tag = tag_out;
                                }
                            } else if (mt == ENUMA_HFI_MSG_EVENT_NOTIFY) {
                                evt_seen++;
                                evt_id = ew;
                                if (!reconf_done && (evt_id == 0x1000001u || evt_id == 0x1000002u || evt_id == 0x1000003u)) {
                                    reconf_done = true;
                                    /* Per Linux vdec_start_capture() exact order:
                                     * 1) Keep 320x240 (do NOT shrink to 128x128); set num_bufs & buf_size BEFORE intbufs_realloc */
                                    if (enuma_venus_encode_set_buf_count(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_INPUT,
                                                                         4u, &plen) == 0) {
                                        (void)send_cmd(pkt, plen);
                                    }
                                    if (enuma_venus_encode_set_buf_count(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT,
                                                                         kNumSlots, &plen) == 0) {
                                        (void)send_cmd(pkt, plen);
                                    }
                                    if (enuma_venus_encode_set_buf_count(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT2,
                                                                         kNumSlots, &plen) == 0) {
                                        (void)send_cmd(pkt, plen);
                                    }
                                    if (enuma_venus_encode_set_buf_size(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT,
                                                                        kSlotSize, &plen) == 0) {
                                        (void)send_cmd(pkt, plen);
                                    }
                                    if (enuma_venus_encode_set_buf_size(pkt, sizeof(pkt), sid, ENUMA_HFI_BUFFER_OUTPUT2,
                                                                        kSlotSize, &plen) == 0) {
                                        (void)send_cmd(pkt, plen);
                                    }
                                    /* 2) Release existing SCRATCH* (0x6..0x8) BEFORE re-allocating; keep PERSIST* (0x4..0x5). */
                                    for (uint32_t bi = 0u; bi < int_bmd_cnt; ++bi) {
                                        if (!int_bufs[bi].bmd || !enuma_venus_reconf_should_release(int_bufs[bi].type)) {
                                            continue;
                                        }
                                        if (enuma_venus_encode_release_buffer(pkt, sizeof(pkt), sid,
                                                                              int_bufs[bi].type, int_bufs[bi].size,
                                                                              int_bufs[bi].pa, 1u, &plen) == 0 &&
                                            send_cmd(pkt, plen) == 0) {
                                            (void)wait_msg(ENUMA_HFI_MSG_SESSION_REL_BUF_DONE, 500u, nullptr, nullptr);
                                        }
                                        int_bufs[bi].bmd->complete(kIODirectionInOut);
                                        int_bufs[bi].bmd->release();
                                        int_bufs[bi].bmd = nullptr;
                                        int_bufs[bi].type = 0u;
                                        int_bufs[bi].size = 0u;
                                        int_bufs[bi].pa = 0u;
                                    }
                                    /* 3) Re-query BUFFER_REQUIREMENTS & re-allocate SCRATCH* buffers (0x6..0x8). */
                                    if (enuma_venus_encode_session_get_prop(pkt, sizeof(pkt), sid,
                                                                            ENUMA_HFI_PROP_CONFIG_BUFFER_REQUIREMENTS, &plen) == 0 &&
                                        send_cmd(pkt, plen) == 0) {
                                        static uint8_t re_rx[4096];
                                        bool got_re = false;
                                        for (uint32_t re = 0u; re < 500u && !got_re; re += 5u) {
                                            venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);
                                            size_t rlen = 0u;
                                            while (enuma_hfi_queue_read(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX,
                                                                        re_rx, sizeof(re_rx), &rlen) == 0) {
                                                venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES);
                                                if (rlen < 12u) continue;
                                                uint32_t rmt = venus_le32(re_rx + 4u);
                                                uint32_t rew = (rlen >= 16u) ? venus_le32(re_rx + 12u) : 0u;
                                                uint32_t rd1 = (rlen >= 20u) ? venus_le32(re_rx + 16u) : 0u;
                                                trace_msg(rmt, rew, rd1);
                                                if (rmt == ENUMA_HFI_MSG_SESSION_PROPERTY_INFO && rlen >= 24u &&
                                                    venus_le32(re_rx + 16u) == ENUMA_HFI_PROP_CONFIG_BUFFER_REQUIREMENTS) {
                                                    got_re = true;
                                                    size_t pos = 20u;
                                                    while (pos + 32u <= rlen && int_bmd_cnt < 24u) {
                                                        uint32_t btype = venus_le32(re_rx + pos + 0u);
                                                        uint32_t bsize = venus_le32(re_rx + pos + 4u);
                                                        uint32_t bcnt = venus_le32(re_rx + pos + 20u);
                                                        if (enuma_venus_reconf_should_release(btype) &&
                                                            bsize > 0u && bsize <= 0x01000000u) {
                                                            if (bcnt == 0u) bcnt = 1u;
                                                            if (bcnt > 4u) bcnt = 4u;
                                                            size_t alloc_sz = (size_t(bsize) + 4095u) & ~size_t(4095u);
                                                            for (uint32_t bi = 0u; bi < bcnt && int_bmd_cnt < 24u; ++bi) {
                                                                IOBufferMemoryDescriptor *bm = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
                                                                    kernel_task, kIODirectionInOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone,
                                                                    static_cast<mach_vm_size_t>(alloc_sz), 0x00000000FFFFF000ULL);
                                                                if (bm && bm->prepare(kIODirectionInOut) == kIOReturnSuccess) {
                                                                    IOByteCount seg = 0;
                                                                    uint64_t pa = bm->getPhysicalSegment(0, &seg, kIOMemoryMapperNone);
                                                                    void *va = bm->getBytesNoCopy();
                                                                    if (pa != 0ULL && va && seg >= alloc_sz) {
                                                                        memset(va, 0, alloc_sz);
                                                                        venus_dcache_clean_inv(va, alloc_sz);
                                                                        if (enuma_venus_encode_set_buffer(pkt, sizeof(pkt), sid, btype,
                                                                                                          bsize, static_cast<uint32_t>(pa),
                                                                                                          &plen) == 0) {
                                                                            (void)send_cmd(pkt, plen);
                                                                        }
                                                                        int_bufs[int_bmd_cnt++] = { bm, btype, bsize, static_cast<uint32_t>(pa) };
                                                                        intbuf_alloc++;
                                                                    } else {
                                                                        bm->complete(kIODirectionInOut);
                                                                        bm->release();
                                                                    }
                                                                } else if (bm) {
                                                                    bm->release();
                                                                }
                                                            }
                                                        }
                                                        pos += 32u;
                                                    }
                                                }
                                            }
                                            if (!got_re) IOSleep(5u);
                                        }
                                    }
                                    /* 4) Continue, queue 8 DPB + 8 OPB buffers, and flush EOS */
                                    if (enuma_venus_encode_session_cmd(pkt, sizeof(pkt),
                                                                       ENUMA_HFI_CMD_SESSION_CONTINUE,
                                                                       sid, &plen) == 0) {
                                        (void)send_cmd(pkt, plen);
                                    }
                                    queue_pool(30u);
                                    if (enuma_venus_encode_etb(pkt, sizeof(pkt), sid, static_cast<uint32_t>(in_pa),
                                                               65536u, 0u, 2u, 0x01u, &plen) == 0) {
                                        (void)send_cmd(pkt, plen);
                                    }
                                }
                            }
                        }
                        if (ebd_rc != 0xFFFFFFFFu && fbd_rc != 0xFFFFFFFFu && fbd_bytes > 0u) break;
                        IOSleep(5u);
                    }
                    venus_dcache_clean_inv(out_va, kPoolSize);
                    /* Select matching OPB slot by tag, or fall back to first non-zero slot */
                    uint32_t slot_idx = 0u;
                    if (fbd_tag >= 20u && fbd_tag < 20u + kNumSlots) slot_idx = fbd_tag - 20u;
                    else if (fbd_tag >= 40u && fbd_tag < 40u + kNumSlots) slot_idx = fbd_tag - 40u;
                    uint8_t *slot_va = out_va + slot_idx * kSlotSize;
                    size_t off = (fbd_off < kSlotSize) ? fbd_off : 0u;
                    size_t max_len = kSlotSize - off;
                    size_t span = (fbd_bytes > 0u && fbd_bytes <= max_len) ? fbd_bytes : max_len;
                    for (size_t k = 0u; k < span; ++k) {
                        if (slot_va[off + k] != 0u) nz_bytes++;
                    }
                    if (nz_bytes == 0u) {
                        for (uint32_t si = 0u; si < kNumSlots; ++si) {
                            uint32_t cnt = 0u;
                            for (size_t k = 0u; k < kSlotSize; ++k) {
                                if (out_va[si * kSlotSize + k] != 0u) cnt++;
                            }
                            if (cnt > nz_bytes) {
                                nz_bytes = cnt;
                                slot_va = out_va + si * kSlotSize;
                                off = 0u;
                                span = kSlotSize;
                            }
                        }
                    }
                    if (nz_bytes > 0u) {
                        const size_t y_bytes = 320u * 240u;
                        const size_t uv_bytes = (320u * 240u) / 2u;
                        for (size_t k = 0u; k < y_bytes && k < span; ++k) {
                            if (slot_va[off + k] != 0u) ny_bytes++;
                        }
                        for (size_t k = y_bytes; k < y_bytes + uv_bytes && k < span; ++k) {
                            if (slot_va[off + k] != 0u) nuv_bytes++;
                        }
                        out_crc = enuma_venus_crc32(slot_va + off, span);
                    }
                    in_bmd->complete(kIODirectionOut);
                    dpb_bmd->complete(kIODirectionInOut);
                    out_bmd->complete(kIODirectionInOut);
                }
                if (in_bmd) in_bmd->release();
                if (dpb_bmd) dpb_bmd->release();
                if (out_bmd) out_bmd->release();
            }

            (void)enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SESSION_STOP, sid, &plen);
            (void)send_cmd(pkt, plen);
            (void)wait_msg(ENUMA_HFI_MSG_SESSION_STOP_DONE, 300u, nullptr, nullptr);
            (void)enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SESSION_RELEASE_RES, sid, &plen);
            (void)send_cmd(pkt, plen);
            (void)wait_msg(ENUMA_HFI_MSG_SESSION_REL_RES_DONE, 300u, nullptr, nullptr);
            (void)enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SYS_SESSION_END, sid, &plen);
            (void)send_cmd(pkt, plen);
            (void)wait_msg(ENUMA_HFI_MSG_SYS_SESSION_END_DONE, 300u, nullptr, nullptr);
            for (uint32_t i = 0u; i < int_bmd_cnt; ++i) {
                if (int_bufs[i].bmd) {
                    int_bufs[i].bmd->complete(kIODirectionInOut);
                    int_bufs[i].bmd->release();
                    int_bufs[i].bmd = nullptr;
                }
            }
        }
    }

    venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);
    struct enuma_hfi_queue_header *cqh = enuma_hfi_get_qhdr(g_hfi_va, ENUMA_HFI_IFACEQ_CMD_IDX);
    struct enuma_hfi_queue_header *mqh = enuma_hfi_get_qhdr(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX);
    uint32_t ctrl_now = mmio_rd32(g_vidc_va, ENUMA_VIDC_CPU_CS_SCIACMDARG0);
    char sfr_str[68];
    sfr_str[0] = '\0';
    if (ctrl_now == 0x3u && g_hfi_va) {
        const uint8_t *sfr = g_hfi_va + ENUMA_HFI_SFR_OFFSET + 4u;
        size_t sp = 0u;
        while (sp < 64u && sfr[sp] != 0u) {
            uint8_t ch = sfr[sp];
            sfr_str[sp] = (ch >= 0x20u && ch <= 0x7Eu) ? static_cast<char>(ch) : ' ';
            sp++;
        }
        sfr_str[sp] = '\0';
    }
    IOLockUnlock(g_venus_lock);
    if (sfr_str[0] != '\0') {
        uint32_t m0_g = g_videocc_va ? mmio_rd32(g_videocc_va, ENUMA_VIDEOCC_MVS0_GDSCR) : 0u;
        uint32_t m0_c = g_videocc_va ? mmio_rd32(g_videocc_va, ENUMA_VIDEOCC_MVS0_CBCR) : 0u;
        snprintf(out_buf, static_cast<size_t>(out_cap),
                 "VENUS_TEST cyc=%u/10 last=%d ib=%u ld=%d st=%d ebd=%u fbd=%u b=%u off=%u nz=%u ny=%u nuv=%u crc=0x%08x evt=%u(0x%x) mt=0x%x irq=%u c=%u/%u m=%u/%u cs=0x%x m0=0x%x/%x pa=0x%x/%x/%x tr=[%s] sfr=[%s]",
                 cycles_ok, last_rc, intbuf_alloc, load_rc, start_rc, ebd_rc, fbd_rc, fbd_bytes, fbd_off, nz_bytes, ny_bytes, nuv_bytes, out_crc,
                 evt_seen, evt_id, last_seen_type, g_venus_irq_count,
                 cqh ? cqh->read_idx : 0u, cqh ? cqh->write_idx : 0u,
                 mqh ? mqh->read_idx : 0u, mqh ? mqh->write_idx : 0u,
                 ctrl_now, m0_g, m0_c, dbg_in_pa, dbg_dpb_pa, dbg_out_pa, msg_trace, sfr_str);
    } else {
        snprintf(out_buf, static_cast<size_t>(out_cap),
                 "VENUS_TEST cyc=%u/10 last=%d ib=%u ld=%d st=%d ebd=%u fbd=%u b=%u off=%u nz=%u ny=%u nuv=%u crc=0x%08x evt=%u(0x%x) mt=0x%x irq=%u c=%u/%u m=%u/%u cs=0x%x tr=[%s]",
                 cycles_ok, last_rc, intbuf_alloc, load_rc, start_rc, ebd_rc, fbd_rc, fbd_bytes, fbd_off, nz_bytes, ny_bytes, nuv_bytes, out_crc,
                 evt_seen, evt_id, last_seen_type, g_venus_irq_count,
                 cqh ? cqh->read_idx : 0u, cqh ? cqh->write_idx : 0u,
                 mqh ? mqh->read_idx : 0u, mqh ? mqh->write_idx : 0u,
                 ctrl_now, msg_trace);
    }
    return (cycles_ok == 10u) ? 0 : -1;
}

extern "C" int enuma_venus_is_ready(void)
{
    return (enuma_venus_diag[0] == static_cast<uint32_t>(ENUMA_VENUS_HFI_READY) &&
            g_hfi_va != nullptr && g_vidc_va != nullptr) ? 1 : 0;
}

extern "C" void enuma_venus_dcache_sync(const void *va, uint32_t len)
{
    venus_dcache_clean_inv(va, static_cast<size_t>(len));
}

extern "C" int enuma_venus_send_cmd(const uint8_t *pkt, uint32_t len)
{
    if (!enuma_venus_is_ready() || !pkt || len == 0u) return -19;
    if (!g_venus_lock) g_venus_lock = IOLockAlloc();
    IOLockLock(g_venus_lock);
    venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES);
    int rc = enuma_hfi_queue_write(g_hfi_va, ENUMA_HFI_IFACEQ_CMD_IDX, pkt, static_cast<size_t>(len));
    if (rc == 0) {
        struct enuma_hfi_queue_header *mq = enuma_hfi_get_qhdr(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX);
        if (mq) mq->rx_req = 1u;
        venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES + ENUMA_HFI_IFACEQ_QUEUE_SIZE);
        mmio_wr32(g_vidc_va, ENUMA_VIDC_CPU_CS_H2ASOFTINT, 1u);
        __asm__ volatile("dsb sy" : : : "memory");
    }
    IOLockUnlock(g_venus_lock);
    return rc;
}

extern "C" int enuma_venus_read_msg(uint8_t *out_pkt, uint32_t cap, uint32_t *out_len)
{
    if (!enuma_venus_is_ready() || !out_pkt || cap < 4u) return -19;
    if (!g_venus_lock) g_venus_lock = IOLockAlloc();
    IOLockLock(g_venus_lock);
    venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_TOTAL_MEM_BYTES);
    size_t rlen = 0u;
    int rc = enuma_hfi_queue_read(g_hfi_va, ENUMA_HFI_IFACEQ_MSG_IDX, out_pkt, static_cast<size_t>(cap), &rlen);
    if (rc == 0) {
        venus_dcache_clean_inv(g_hfi_va, ENUMA_HFI_QUEUE_TABLE_BYTES);
        if (out_len) *out_len = static_cast<uint32_t>(rlen);
    }
    IOLockUnlock(g_venus_lock);
    return rc;
}

extern "C" void enuma_venus_start(void)
{
    static uint32_t s_started = 0u;
    if (!OSCompareAndSwap(0u, 1u, &s_started)) {
        return;
    }
    uint32_t enabled = 0u;
    if (!PE_parse_boot_argn("enuma-venus", &enabled, sizeof(enabled)) || enabled == 0u) {
        return;
    }
    /* Publish VideoToolbox paravirtualization driver early before mediaserverd starts */
    if (&vt_paravirt_attach) {
        (void)vt_paravirt_attach();
    }
    thread_t th = THREAD_NULL;
    if (kernel_thread_start(venus_bringup_worker, nullptr, &th) == KERN_SUCCESS && th) {
        thread_deallocate(th);
    }
}

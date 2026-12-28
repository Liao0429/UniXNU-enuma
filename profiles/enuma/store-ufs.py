#!/usr/bin/env python3
"""Build the enabled Data-store ShengUfs archive from the pinned r64 source."""

import argparse
import importlib.util
from pathlib import Path
import runpy
import shlex
import shutil
import sys


DEVICE = Path(__file__).resolve().parents[2]
STORE = DEVICE / "candidates/enuma-data-store-20261201"
_PINNED_UNIXNU = DEVICE.parent / ".bk-cache/pinned-unixnu"
BASE = _PINNED_UNIXNU if _PINNED_UNIXNU.is_dir() else DEVICE.parent.parent / "UniXNU"
SOURCE = DEVICE / "candidates/shengufs-r64-source-20261129/Source"


def load_core():
    path = DEVICE / "scripts/enuma-core-node-20261202.py"
    spec = importlib.util.spec_from_file_location("enuma_core_node", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def patch_ufs_poll_spin(text, replace_once):
    """Replace per-poll IODelay(2) with a 250us busy-spin followed by IODelay(20)."""
    text = replace_once(
        text,
        "struct HardwareTransferPort {\n"
        "  uint64_t deadline;\n"
        "  uint32_t doorbell () { return read32 (gHost.hc, 0x58); }\n"
        "  uint32_t interrupt () { return read32 (gHost.hc, 0x20); }\n"
        "  uint32_t completedOcs () {\n"
        "    cacheInvalidate (gHost.virt, 64);\n"
        "    return *reinterpret_cast<volatile uint32_t *> (gHost.virt + 8) & 0xff;\n"
        "  }\n"
        "  bool expired () { return mach_absolute_time () >= deadline; }\n"
        "  void delay () { IODelay (2); }\n"
        "};\n",
        "struct HardwareTransferPort {\n"
        "  uint64_t deadline;\n"
        "  uint64_t spinUntil;\n"
        "  uint32_t doorbell () { return read32 (gHost.hc, 0x58); }\n"
        "  uint32_t interrupt () { return read32 (gHost.hc, 0x20); }\n"
        "  uint32_t completedOcs () {\n"
        "    cacheInvalidate (gHost.virt, 64);\n"
        "    return *reinterpret_cast<volatile uint32_t *> (gHost.virt + 8) & 0xff;\n"
        "  }\n"
        "  bool expired () { return mach_absolute_time () >= deadline; }\n"
        "  void delay () {\n"
        "    if (mach_absolute_time () < spinUntil) {\n"
        "      __asm__ volatile (\"yield\" ::: \"memory\");\n"
        "      return;\n"
        "    }\n"
        "    IODelay (4);\n"
        "  }\n"
        "};\n",
    )
    text = replace_once(
        text,
        "  clock_interval_to_deadline (timeoutUs, kMicrosecondScale, &port.deadline);\n",
        "  clock_interval_to_deadline (timeoutUs, kMicrosecondScale, &port.deadline);\n"
        "  clock_interval_to_deadline (1000, kMicrosecondScale, &port.spinUntil);\n",
    )
    text = replace_once(
        text,
        "  uint32_t completedOcs () {\n"
        "    cacheInvalidate (gHost.virt, 64);\n"
        "    return *reinterpret_cast<volatile uint32_t *> (gHost.virt + 8) & 0xff;\n"
        "  }\n",
        "  uint32_t completedOcs () {\n"
        "    if (gUfsWcReady) { __asm__ volatile (\"dsb sy\" ::: \"memory\"); return *reinterpret_cast<volatile uint32_t *> (gUfsWcVirt + 8) & 0xff; }\n"
        "    cacheInvalidate (gHost.virt, 64);\n"
        "    return *reinterpret_cast<volatile uint32_t *> (gHost.virt + 8) & 0xff;\n"
        "  }\n",
    )
    text = replace_once(
        text,
        "  gRootDiagnostic.type = gHost.virt[kUcdOffset];\n"
        "  gRootDiagnostic.lun = gHost.virt[kUcdOffset + 2];\n"
        "  gRootDiagnostic.opcode = gHost.virt[kUcdOffset + (gRootDiagnostic.type == 1 ? 16 : 12)];\n",
        "  uint8_t *slot0Ucd = enumaUfsSlot0Ucd ();\n"
        "  gRootDiagnostic.type = slot0Ucd[0];\n"
        "  gRootDiagnostic.lun = slot0Ucd[2];\n"
        "  gRootDiagnostic.opcode = slot0Ucd[gRootDiagnostic.type == 1 ? 16 : 12];\n",
    )
    text = replace_once(
        text,
        "  uint8_t *utrd = gHost.virt;\n"
        "  uint64_t ucdPhys = gHost.phys + kUcdOffset;\n",
        "  uint8_t *utrd = enumaUfsSlot0Utrd ();\n"
        "  uint64_t ucdPhys = enumaUfsSlot0UcdPhys ();\n",
    )
    text = replace_once(
        text,
        "    uint32_t *prd = reinterpret_cast<uint32_t *> (gHost.virt + kUcdOffset + kPrdtOffset);\n",
        "    uint32_t *prd = reinterpret_cast<uint32_t *> (slot0Ucd + kPrdtOffset);\n",
    )
    text = replace_once(
        text,
        "  cacheCivac (gHost.virt, 64);\n"
        "  cacheCivac (gHost.virt + kUcdOffset, kPrdtOffset + kMaxPrdtEntries * 16);\n",
        "  if (gUfsWcReady) { __asm__ volatile (\"dsb sy\" ::: \"memory\"); }\n"
        "  else { cacheCivac (gHost.virt, 64); cacheCivac (gHost.virt + kUcdOffset, kPrdtOffset + kMaxPrdtEntries * 16); }\n",
    )
    text = replace_once(
        text,
        "  cacheInvalidate (gHost.virt + kUcdOffset + kRspOffset, 512);\n"
        "  if (direction == 2 && dataBytes) cacheInvalidate (gHost.virt + kDataOffset, dataBytes);\n"
        "  gRootDiagnostic.response = loadBe32 (gHost.virt + kUcdOffset + kRspOffset);\n",
        "  if (!gUfsWcReady) cacheInvalidate (slot0Ucd + kRspOffset, 512);\n"
        "  else __asm__ volatile (\"dsb sy\" ::: \"memory\");\n"
        "  if (direction == 2 && dataBytes) cacheInvalidate (gHost.virt + kDataOffset, dataBytes);\n"
        "  gRootDiagnostic.response = loadBe32 (slot0Ucd + kRspOffset);\n",
    )
    text = replace_once(
        text,
        "  uint32_t *words = reinterpret_cast<uint32_t *> (gHost.virt + kUcdOffset);\n",
        "  uint32_t *words = reinterpret_cast<uint32_t *> (enumaUfsSlot0Ucd ());\n",
    )
    text = text.replace("gHost.virt + kUcdOffset + kRspOffset", "enumaUfsSlot0Ucd () + kRspOffset")
    text = text.replace("gHost.virt[kUcdOffset + 3]", "enumaUfsSlot0Ucd ()[3]")
    text = text.replace("gHost.virt + kUcdOffset", "enumaUfsSlot0Ucd ()")
    # Slot-0 coexistence with concurrent pooled slots 1..31:
    # check only slot 0 doorbell bit and let enumaUfsIsr own IS.UTRCS W1C when IRQ mode is active.
    text = text.replace(
        "  if (read32 (gHost.hc, 0x58) != 0) {\n",
        "  if ((read32 (gHost.hc, 0x58) & (gUfsPoolActive ? 1u : 0xffffffffu)) != 0) {\n",
    )
    text = replace_once(
        text,
        "  hostWrite (0x20, 1);  // Acknowledge completion only; preserve error evidence.\n",
        "  if (!gUfsIrqMode) hostWrite (0x20, 1);  // Acknowledge completion only; preserve error evidence.\n",
    )
    return text


def patch_ufs_part_readonly(text, replace_once):
    """Append read-only GPT locator & 4K reader for LUN 4 modem_a/modem_b (from pdx203 NativeUfs.cpp, BSD-2-Clause-Patent)."""
    part_code = r'''
// ---- Read-only access to firmware partitions (e.g. LUN 4 modem_a/modem_b for ADSP ELF) ----
static const uint8_t kPartLuns[] = { 4, 0, 5, 1, 2, 3 };
static inline uint32_t partLe32 (const uint8_t *p) {
  return uint32_t (p[0]) | (uint32_t (p[1]) << 8) | (uint32_t (p[2]) << 16) | (uint32_t (p[3]) << 24);
}
static inline uint64_t partLe64 (const uint8_t *p) {
  return uint64_t (partLe32 (p)) | (uint64_t (partLe32 (p + 4)) << 32);
}

extern "C" int native_ufs_part_find (const char *name, uint32_t *lun, uint64_t *first, uint64_t *blocks)
{
  if (!gHost.ready || !name || !name[0] || strlen (name) > 36) return 0;
  struct PartCacheEntry { char name[37]; uint32_t lun; uint64_t first; uint64_t blocks; };
  static PartCacheEntry sCache[6] = {};
  static unsigned sCacheCount = 0;
  for (unsigned i = 0; i < sCacheCount; ++i) {
    if (strcmp (sCache[i].name, name) == 0) {
      if (lun) *lun = sCache[i].lun;
      if (first) *first = sCache[i].first;
      if (blocks) *blocks = sCache[i].blocks;
      return 1;
    }
  }
  uint8_t *block = static_cast<uint8_t *> (IOMallocData (4096));
  if (!block) return 0;
  int found = 0;
  for (unsigned l = 0; l < sizeof kPartLuns && !found; l++) {
    const uint8_t unit = kPartLuns[l];
    if (hostRead4k (unit, 1, 1, block) != kIOReturnSuccess || memcmp (block, "EFI PART", 8)) continue;
    const uint64_t entriesLba = partLe64 (block + 72);
    const uint32_t count = partLe32 (block + 80), size = partLe32 (block + 84);
    if (size < 128 || size > 4096 || (size & (size - 1)) || count > 1024 || !entriesLba) continue;
    const uint32_t perBlock = 4096 / size;
    for (uint32_t index = 0; index < count && !found; index += perBlock) {
      if (hostRead4k (unit, entriesLba + index / perBlock, 1, block) != kIOReturnSuccess) break;
      for (uint32_t k = 0; k < perBlock && index + k < count && !found; k++) {
        const uint8_t *entry = block + k * size;
        const uint64_t start = partLe64 (entry + 32), end = partLe64 (entry + 40);
        if (!start || end < start) continue;
        unsigned c = 0;
        while (c < 36 && name[c] && entry[56 + 2 * c] == uint8_t (name[c]) && !entry[57 + 2 * c]) c++;
        if (name[c] || (c < 36 && (entry[56 + 2 * c] || entry[57 + 2 * c]))) continue;
        if (lun) *lun = unit;
        if (first) *first = start;
        if (blocks) *blocks = end - start + 1;
        if (sCacheCount < 6) {
          PartCacheEntry &e = sCache[sCacheCount++];
          strlcpy (e.name, name, sizeof (e.name));
          e.lun = unit;
          e.first = start;
          e.blocks = end - start + 1;
        }
        found = 1;
      }
    }
  }
  IOFreeData (block, 4096);
  return found;
}

extern "C" int native_ufs_part_read (uint32_t lun, uint64_t lba, uint32_t blocks, void *dst)
{
  if (!gHost.ready || !dst || !blocks || lun > 7) return 0;
  uint8_t *out = static_cast<uint8_t *> (dst);
  while (blocks) {
    const uint32_t chunk = blocks > kDataMax / 4096 ? static_cast<uint32_t> (kDataMax / 4096) : blocks;
    if (hostRead4k (uint8_t (lun), lba, chunk, out) != kIOReturnSuccess) return 0;
    out += chunk * 4096ULL;
    lba += chunk;
    blocks -= chunk;
  }
  return 1;
}
'''
    anchor = "// One read-only window of the root image as a block device:"
    return replace_once(text, anchor, part_code + "\n" + anchor)


def patch_ufs_readv_4slot(text, replace_once):
    """Upgrade UFS to 31-slot cross-thread async concurrent WC pool + GICv3 SPI 297 IRQ completion."""
    readv_code = r'''
// ---- Wave 2 (#39): 31-slot cross-thread async concurrent WC UTP pipeline + GICv3 SPI 297 IRQ ----
#include "EnumaUfsQueueCore.h"
extern "C" IOReturn armcpu_spi_attach (uint32_t intid, bool edge, void (*handler)(void *),
                                       void *context, uint32_t *readback, uint64_t *router)
                                       __attribute__((weak_import));
extern "C" IOReturn armcpu_spi_mask (uint32_t intid, bool masked) __attribute__((weak_import));

struct NativeUfsStoreRun { uint64_t rel; uint32_t blocks; void *dst; };
extern "C" volatile uint32_t native_ufs_readv_enabled = 1;
extern "C" volatile uint32_t native_ufs_readv_ops = 0;
extern "C" volatile uint32_t native_ufs_readv_batches = 0;
extern "C" volatile uint32_t native_ufs_zc_ops = 0;
extern "C" volatile uint32_t native_ufs_slots = 8;
extern "C" volatile uint32_t native_ufs_peak_batch = 0;
extern "C" volatile uint32_t native_ufs_writev_ops = 0;
extern "C" volatile uint32_t native_ufs_irq_mode = 0;
extern "C" volatile uint32_t native_ufs_irq_count = 0;
extern "C" volatile uint32_t native_ufs_sleep_count = 0;
extern "C" volatile uint32_t native_ufs_peak_busy = 0;
extern "C" volatile uint32_t native_ufs_write_zc_ops = 0;
extern "C" volatile uint32_t native_ufs_bounce_ops = 0;
extern "C" volatile uint32_t enuma_ufs_link_diag[8] = {}; /* [0]=txGear [1]=rxGear [2]=lanes [3]=hsSeries [4]=wbEn [5]=iaCfg [6]=iaResets [7]=validMask */

enum : uint32_t {
  kEnumaUfsIrq = 297u, // SM8250-AC SPI 265 + 32 (level-high)
  kReadvUcdBytes = 512,
  kReadvRspOff = 64,
  kReadvPrdtOff = 464,
  kReadvSlotDataBytes = 65536,
  kZcPoolBytes = (1u + ENUMA_UFS_MAX_SLOTS) * ENUMA_UFS_UCD_STRIDE, // 132 KiB: 4 KiB UTRL + 32 x 4 KiB UCD
  kUfsMaxScsiRetries = 50u,
  kUfsMaxAsyncErrLogs = 16u,
};

struct UfsSlotWaiter {
  bool isWrite;
  bool granted;
  uint32_t slot;
  UfsSlotWaiter *next;
};

static IOBufferMemoryDescriptor *gUfsWcBuf = nullptr;
static IOMemoryDescriptor *gUfsWcDevMem = nullptr;
static IOMemoryMap *gUfsWcMap = nullptr;
static uint32_t gUfsTotalSlots = 1;
static uint32_t gUfsPoolSlots = 0;
static uint32_t gUfsWcTried = 0;
static uint64_t gUfsDmaLimit = 0x1000000000ULL; // 36-bit SM8250 default

static IOLock *gSlotLock = nullptr;
static struct enuma_ufs_slot_pool gSlotPool;
static UfsSlotWaiter *gSlotWaitHead = nullptr;
static UfsSlotWaiter *gSlotWaitTail = nullptr;
static volatile uint32_t gUfsOutstanding = 0u;
static volatile uint32_t gUfsSlotGen[ENUMA_UFS_MAX_SLOTS] = {};
static volatile uint32_t gUfsAsyncErrLogs = 0u;
static volatile bool gUfsIrqTried = false;
static volatile bool gUfsIaEnabled = false;
static volatile uint32_t gUfsLinkProbed = 0u;

/* Read-only UniPro DME_GET helper. Never poisons gHost; caller must hold StoreTransportGuard or ensure idle UIC. */
static bool enumaUfsDmeGet (uint16_t attr, uint32_t *outVal) {
  if (!gHost.hc || !gHost.ready || gHost.poisoned || !outVal) return false;
  if ((read32 (gHost.hc, 0x34) & (1u << 3)) == 0u) return false; // HCS.UCRDY
  write32 (gHost.hc, 0x20, (1u << 10)); // Clear stale IS.UCCS
  write32 (gHost.hc, 0x94, static_cast<uint32_t> (attr) << 16); // UICCMDARG1 = MIBattr[31:16] | GenSelIndex[15:0]=0
  write32 (gHost.hc, 0x98, 0u);
  write32 (gHost.hc, 0x9c, 0u);
  __asm__ volatile ("dsb sy" ::: "memory");
  write32 (gHost.hc, 0x90, 0x01u); // UIC_CMD_DME_GET
  uint64_t deadline = 0u;
  clock_interval_to_deadline (20000u, kMicrosecondScale, &deadline);
  while ((read32 (gHost.hc, 0x20) & (1u << 10)) == 0u) {
    if (mach_absolute_time () >= deadline) return false;
    IODelay (10);
  }
  const uint32_t res = read32 (gHost.hc, 0x98) & 0xffu;
  const uint32_t val = read32 (gHost.hc, 0x9c);
  write32 (gHost.hc, 0x20, (1u << 10)); // Clear IS.UCCS
  if (res != 0u) return false;
  *outVal = val;
  return true;
}

static void enumaUfsProbeLinkTelemetry (void) {
  if (__atomic_exchange_n (&gUfsLinkProbed, 1u, __ATOMIC_ACQ_REL)) return;
  uint32_t mask = 0u, v = 0u;
  if (enumaUfsDmeGet (0x1568u, &v)) { enuma_ufs_link_diag[0] = v; mask |= (1u << 0); } // PA_TxGear
  if (enumaUfsDmeGet (0x1583u, &v)) { enuma_ufs_link_diag[1] = v; mask |= (1u << 1); } // PA_RxGear
  if (enumaUfsDmeGet (0x1560u, &v)) { enuma_ufs_link_diag[2] = v; mask |= (1u << 2); } // PA_ActiveTxDataLanes
  if (enumaUfsDmeGet (0x156au, &v)) { enuma_ufs_link_diag[3] = v; mask |= (1u << 3); } // PA_HSSeries
  enuma_ufs_link_diag[7] = mask;
  IOLog ("[enuma ufs] link diag mask=0x%x txG=%u rxG=%u lanes=%u hs=%u\n",
         mask, enuma_ufs_link_diag[0], enuma_ufs_link_diag[1],
         enuma_ufs_link_diag[2], enuma_ufs_link_diag[3]);
}

static uint64_t enumaUfsVtophysCb (void *, uint64_t va) {
  return static_cast<uint64_t> (ml_vtophys (static_cast<vm_offset_t> (va)));
}

static inline void enumaUfsCacheCleanRange (const void *va, size_t len) {
  if (!va || !len) return;
  const uintptr_t start = reinterpret_cast<uintptr_t> (va) & ~uintptr_t (63u);
  const uintptr_t end = (reinterpret_cast<uintptr_t> (va) + len + 63u) & ~uintptr_t (63u);
  for (uintptr_t p = start; p < end; p += 64u) {
    __asm__ volatile ("dc cvac, %0" :: "r"(p) : "memory");
  }
  __asm__ volatile ("dsb sy" ::: "memory");
}

static void enumaUfsWakeAllSlots (void) {
  for (uint32_t s = 1u; s < ENUMA_UFS_MAX_SLOTS; ++s) {
    __atomic_add_fetch (&gUfsSlotGen[s], 1u, __ATOMIC_RELEASE);
    thread_wakeup (const_cast<uint32_t *> (&gUfsSlotGen[s]));
  }
  thread_wakeup (&gSlotWaitHead);
}

/* Lockless GICv3 SPI 297 level-high ISR. Never allocates, never locks, never logs. */
static void enumaUfsIsr (void *) {
  if (!gHost.hc) return;
  const uint32_t is = read32 (gHost.hc, 0x20);
  if (is & ENUMA_UFS_FATAL_IS_MASK) {
    write32 (gHost.hc, 0x24, 0u); // Mask IE immediately to stop level storm.
    __asm__ volatile ("dsb sy" ::: "memory");
    gHost.poisoned = true;
    gHost.ready = false;
    enumaUfsWakeAllSlots ();
    return;
  }
  if ((is & 1u) == 0u) return;
  // Level-triggered order invariant: W1C IS.UTRCS + dsb sy BEFORE reading UTRLDBR.
  write32 (gHost.hc, 0x20, 1u);
  if (__atomic_load_n (&gUfsIaEnabled, __ATOMIC_RELAXED)) {
    write32 (gHost.hc, 0x4c, enuma_ufs_utriacr_reset ());
    __atomic_add_fetch (&enuma_ufs_link_diag[6], 1u, __ATOMIC_RELAXED);
  }
  __asm__ volatile ("dsb sy" ::: "memory");
  const uint32_t dbr = read32 (gHost.hc, 0x58);
  const uint32_t outstanding = __atomic_load_n (&gUfsOutstanding, __ATOMIC_ACQUIRE);
  uint32_t done = enuma_ufs_irq_done_mask (outstanding, dbr);
  __atomic_add_fetch (&native_ufs_irq_count, 1u, __ATOMIC_RELAXED);
  while (done) {
    const uint32_t s = static_cast<uint32_t> (__builtin_ctz (done));
    done &= ~(1u << s);
    __atomic_add_fetch (&gUfsSlotGen[s], 1u, __ATOMIC_RELEASE);
    thread_wakeup (const_cast<uint32_t *> (&gUfsSlotGen[s]));
  }
}

static void enumaUfsInitConcurrentLocked (uint32_t entries) {
  if (!gSlotLock) {
    gSlotLock = IOLockAlloc ();
    if (!gSlotLock) return;
  }
  enuma_ufs_slot_pool_init (&gSlotPool, entries);
  __atomic_store_n (&gUfsPoolActive, true, __ATOMIC_RELEASE);

  if (gUfsIrqTried) return;
  gUfsIrqTried = true;
  uint32_t irqArg = 1u;
  PE_parse_boot_argn ("enuma-ufs-irq", &irqArg, sizeof (irqArg));
  if (!irqArg || !&armcpu_spi_attach) return;

  uint32_t rb = 0u;
  uint64_t router = 0u;
  const IOReturn irc = armcpu_spi_attach (kEnumaUfsIrq, false, enumaUfsIsr, nullptr, &rb, &router);
  if (irc != kIOReturnSuccess) {
    IOLog ("[enuma ufs] SPI %u attach failed rc=0x%x, using poll fallback\n", kEnumaUfsIrq, irc);
    return;
  }
  enumaUfsProbeLinkTelemetry ();
  uint32_t iaArg = 0u; /* Default OFF: SM8250 UFSHCI 3.0 UTRIACR CTR re-asserts SPI 297 (2.7-6.9x IRQ/op). */
  PE_parse_boot_argn ("enuma-ufs-ia", &iaArg, sizeof (iaArg));
  const uint32_t iaCfg = iaArg ? enuma_ufs_utriacr_cfg (6u, 2u) : 0u;
  hostWrite (0x4c, iaCfg); // UTRIACR: IAEN|IAPWEN|CTR|IACTH=6|IATOVAL=2 (~80us)
  __atomic_store_n (&gUfsIaEnabled, iaArg != 0u, __ATOMIC_RELEASE);
  enuma_ufs_link_diag[5] = iaCfg;
  hostWrite (0x20, 1u); // Clear stale UTRCS before unmask
  hostWrite (0x24, 1u); // IE = UTRCE only
  __asm__ volatile ("dsb sy" ::: "memory");
  if (&armcpu_spi_mask) (void)armcpu_spi_mask (kEnumaUfsIrq, false);
  __atomic_store_n (&gUfsIrqMode, true, __ATOMIC_RELEASE);
  __atomic_store_n (&native_ufs_irq_mode, 1u, __ATOMIC_RELEASE);
  IOLog ("[enuma ufs] async 31-slot IRQ mode enabled: SPI %u (level-high) rb=0x%x router=0x%llx ia=0x%x\n",
         kEnumaUfsIrq, rb, static_cast<unsigned long long> (router), iaCfg);
}

static bool enumaUfsTryInitWcPoolLocked () {
  if (gUfsWcReady) {
    if (!__atomic_load_n (&gUfsPoolActive, __ATOMIC_ACQUIRE)) {
      enumaUfsInitConcurrentLocked (gUfsTotalSlots);
    }
    return true;
  }
  (void)gUfsWcBuf; (void)gUfsWcDevMem; (void)gUfsWcMap;
  if (gUfsWcTried) return false;
  uint32_t zcArg = 1u;
  PE_parse_boot_argn ("enuma-ufs-zc", &zcArg, sizeof (zcArg));
  if (!zcArg) { gUfsWcTried = 1u; return false; }
  if (!gHost.ready || gHost.poisoned || !gHost.hc || !gHost.phys) return false;
  if (read32 (gHost.hc, 0x58) != 0) return false;
  gUfsWcTried = 1u;

  const uint32_t cap = read32 (gHost.hc, 0x00);
  uint32_t entries = (cap & 0x1fu) + 1u;
  if (entries > ENUMA_UFS_MAX_SLOTS) entries = ENUMA_UFS_MAX_SLOTS;
  if (entries <= 8u) return false;
  const uint64_t capLimit = (cap & (1u << 24)) ? 0x1000000000ULL : 0x100000000ULL;
  if (capLimit < gUfsDmaLimit) gUfsDmaLimit = capLimit;

  IOBufferMemoryDescriptor *buf = IOBufferMemoryDescriptor::inTaskWithPhysicalMask (
      kernel_task,
      static_cast<IOOptionBits> (kIODirectionInOut) | static_cast<IOOptionBits> (kIOMemoryPhysicallyContiguous),
      kZcPoolBytes,
      (gUfsDmaLimit - 1ULL) & ~4095ULL);
  if (!buf) return false;
  if (buf->prepare () != kIOReturnSuccess) { buf->release (); return false; }
  IOByteCount segLen = 0;
  const uint64_t pa = static_cast<uint64_t> (buf->getPhysicalSegment (0, &segLen, kIOMemoryMapperNone));
  if (!pa || (pa & 4095ULL) || segLen < kZcPoolBytes || pa >= gUfsDmaLimit || gUfsDmaLimit - pa < kZcPoolBytes) {
    buf->complete (); buf->release (); return false;
  }
  void *cachedVa = buf->getBytesNoCopy ();
  if (!cachedVa) { buf->complete (); buf->release (); return false; }
  bzero (cachedVa, kZcPoolBytes);
  cacheCivac (cachedVa, kZcPoolBytes);
  __asm__ volatile ("dsb sy" ::: "memory");

  IOMemoryDescriptor *dm = IODeviceMemory::withRange (pa, kZcPoolBytes);
  IOMemoryMap *mp = dm ? dm->map (kIOMapAnywhere | kIOMapWriteCombineCache) : nullptr;
  if (!mp || !mp->getVirtualAddress ()) {
    if (mp) mp->release ();
    if (dm) dm->release ();
    buf->complete (); buf->release ();
    return false;
  }
  uint8_t *wcVa = reinterpret_cast<uint8_t *> (mp->getVirtualAddress ());

  // Safely switch UTRLBA/UTRLBAU while controller queue is completely idle.
  const uint32_t oldLo = read32 (gHost.hc, 0x50);
  const uint32_t oldHi = read32 (gHost.hc, 0x54);
  hostWrite (0x60, 0); // UTRLRSR = 0
  IODelay (10);
  hostWrite (0x50, static_cast<uint32_t> (pa & 0xffffffffULL));
  hostWrite (0x54, static_cast<uint32_t> (pa >> 32));
  __asm__ volatile ("dsb sy" ::: "memory");
  hostWrite (0x60, 1); // UTRLRSR = 1
  if (read32 (gHost.hc, 0x50) != static_cast<uint32_t> (pa & 0xffffffffULL) ||
      read32 (gHost.hc, 0x54) != static_cast<uint32_t> (pa >> 32)) {
    hostWrite (0x60, 0);
    hostWrite (0x50, oldLo);
    hostWrite (0x54, oldHi);
    hostWrite (0x60, 1);
    mp->release (); dm->release (); buf->complete (); buf->release ();
    return false;
  }

  gUfsWcBuf = buf;
  gUfsWcDevMem = dm;
  gUfsWcMap = mp;
  gUfsWcVirt = wcVa;
  gUfsWcPhys = pa;
  gUfsTotalSlots = entries;
  gUfsPoolSlots = entries - 1u;
  gUfsWcReady = true;
  __atomic_store_n (&native_ufs_slots, gUfsPoolSlots, __ATOMIC_RELEASE);
  IOLog ("[enuma ufs] WC zero-copy pool ready: %u slots (132 KiB pa=0x%llx)\n",
         gUfsPoolSlots, static_cast<unsigned long long> (pa));
  enumaUfsInitConcurrentLocked (entries);
  return true;
}

static bool enumaUfsEnsureConcurrent (void) {
  if (__atomic_load_n (&gUfsPoolActive, __ATOMIC_ACQUIRE)) return true;
  StoreTransportGuard guard (publishedStoreLock ());
  if (!guard || !gHost.ready || gHost.poisoned) return false;
  if (!enumaUfsTryInitWcPoolLocked ()) return false;
  return __atomic_load_n (&gUfsPoolActive, __ATOMIC_ACQUIRE);
}

static uint32_t enumaUfsSlotTake (bool isWrite, bool wait) {
  if (!gSlotLock) return 0u;
  IOLockLock (gSlotLock);
  if (gHost.poisoned || !gHost.ready) {
    IOLockUnlock (gSlotLock);
    return 0u;
  }
  if (!gSlotWaitHead) {
    const uint32_t s = enuma_ufs_slot_try_take (&gSlotPool, isWrite);
    if (s) {
      const uint32_t pk = gSlotPool.peak_busy;
      if (pk > __atomic_load_n (&native_ufs_peak_busy, __ATOMIC_RELAXED)) {
        __atomic_store_n (&native_ufs_peak_busy, pk, __ATOMIC_RELAXED);
      }
      IOLockUnlock (gSlotLock);
      return s;
    }
  }
  if (!wait) {
    IOLockUnlock (gSlotLock);
    return 0u;
  }
  UfsSlotWaiter w = { isWrite, false, 0u, nullptr };
  if (gSlotWaitTail) gSlotWaitTail->next = &w;
  else gSlotWaitHead = &w;
  gSlotWaitTail = &w;
  while (!w.granted && !gHost.poisoned && gHost.ready) {
    assert_wait (&w, THREAD_UNINT);
    IOLockUnlock (gSlotLock);
    thread_block (THREAD_CONTINUE_NULL);
    IOLockLock (gSlotLock);
  }
  if (!w.granted) {
    // Unlink waiter on poison/failure.
    UfsSlotWaiter **pp = &gSlotWaitHead;
    UfsSlotWaiter *prev = nullptr;
    while (*pp) {
      if (*pp == &w) {
        *pp = w.next;
        if (gSlotWaitTail == &w) gSlotWaitTail = prev;
        break;
      }
      prev = *pp;
      pp = &(*pp)->next;
    }
  }
  IOLockUnlock (gSlotLock);
  return w.granted ? w.slot : 0u;
}

static void enumaUfsSlotGive (uint32_t slot, bool isWrite, bool quarantine) {
  if (!gSlotLock || slot == 0u) return;
  IOLockLock (gSlotLock);
  if (quarantine) (void)enuma_ufs_slot_quarantine (&gSlotPool, slot, isWrite);
  else (void)enuma_ufs_slot_free (&gSlotPool, slot, isWrite);

  // Wake FIFO waiters whose acquire succeeds under write fairness cap.
  UfsSlotWaiter **pp = &gSlotWaitHead;
  UfsSlotWaiter *prev = nullptr;
  while (*pp) {
    UfsSlotWaiter *cur = *pp;
    const uint32_t ns = enuma_ufs_slot_try_take (&gSlotPool, cur->isWrite);
    if (ns == 0u) {
      prev = cur;
      pp = &cur->next;
      continue;
    }
    const uint32_t pk = gSlotPool.peak_busy;
    if (pk > __atomic_load_n (&native_ufs_peak_busy, __ATOMIC_RELAXED)) {
      __atomic_store_n (&native_ufs_peak_busy, pk, __ATOMIC_RELAXED);
    }
    *pp = cur->next;
    if (gSlotWaitTail == cur) gSlotWaitTail = prev;
    cur->slot = ns;
    cur->granted = true;
    thread_wakeup (cur);
  }
  IOLockUnlock (gSlotLock);
}

static uint32_t enumaUfsBusySlots (void) {
  const uint32_t m = __atomic_load_n (&gUfsOutstanding, __ATOMIC_RELAXED);
  return static_cast<uint32_t> (__builtin_popcount (m));
}

static IOReturn enumaUfsSlotIssue (uint32_t slot, uint8_t lun, uint32_t dir, uint8_t opcode,
                                   uint64_t lba, uint32_t blocks, void *buf, bool fua,
                                   uint64_t *outDeadline) {
  if (slot == 0u || slot >= gUfsTotalSlots) return kIOReturnBadArgument;
  if (gHost.poisoned || !gHost.ready) return kIOReturnNotReady;
  const bool isWrite = (dir == ENUMA_UFS_DIR_WRITE);
  const bool hasData = (dir != ENUMA_UFS_DIR_NONE && blocks > 0u);
  const uint32_t dataBytes = hasData ? (blocks * 4096U) : 0u;

  uint8_t *ucd = gUfsWcVirt + (slot + 1u) * ENUMA_UFS_UCD_STRIDE;
  const uint64_t ucdPhys = gUfsWcPhys + (slot + 1u) * ENUMA_UFS_UCD_STRIDE;
  uint32_t prds = 0u;
  if (hasData) {
    if (!buf || dataBytes > ENUMA_UFS_XFER_MAX_BYTES || lba > 0xffffffffULL - (blocks - 1u)) {
      return kIOReturnBadArgument;
    }
    const struct enuma_ufs_dma_limits lim = { 0x80000000ULL, 0x400000000ULL, gUfsDmaLimit };
    volatile uint32_t *prdtWords = reinterpret_cast<volatile uint32_t *> (ucd + ENUMA_UFS_PRDT_OFFSET);
    prds = enuma_ufs_build_prdt (reinterpret_cast<uint64_t> (buf), dataBytes, &lim,
                                 enumaUfsVtophysCb, nullptr, prdtWords);
    if (prds == 0u) return kIOReturnNotAligned;
  }

  volatile uint32_t *u32 = reinterpret_cast<volatile uint32_t *> (ucd);
  for (unsigned w = 0; w < 16u; ++w) u32[w] = 0u;
  volatile uint32_t *r32 = reinterpret_cast<volatile uint32_t *> (ucd + ENUMA_UFS_RSP_OFFSET);
  for (unsigned w = 0; w < 16u; ++w) r32[w] = 0u;

  ucd[0] = 0x01; // COMMAND UPIU
  ucd[1] = (dir == ENUMA_UFS_DIR_WRITE) ? 0x20 : (dir == ENUMA_UFS_DIR_READ) ? 0x40 : 0x00;
  ucd[2] = lun;
  ucd[3] = static_cast<uint8_t> (slot);
  putBe32 (ucd + 12, dataBytes);
  ucd[16] = opcode;
  if (opcode == 0x2A && fua) ucd[17] = 0x08; // WRITE(10) FUA bit
  if (opcode == 0x28 || opcode == 0x2A || opcode == 0x35) {
    ucd[18] = static_cast<uint8_t> (lba >> 24);
    ucd[19] = static_cast<uint8_t> (lba >> 16);
    ucd[20] = static_cast<uint8_t> (lba >> 8);
    ucd[21] = static_cast<uint8_t> (lba);
    ucd[23] = static_cast<uint8_t> (blocks >> 8);
    ucd[24] = static_cast<uint8_t> (blocks);
  }

  const bool irqMode = __atomic_load_n (&gUfsIrqMode, __ATOMIC_ACQUIRE);
  const bool iaMode = __atomic_load_n (&gUfsIaEnabled, __ATOMIC_RELAXED);
  const bool wantIrq = irqMode && (!iaMode || enuma_ufs_utrd_want_irq (enumaUfsBusySlots () + 1u, fua || opcode == 0x35u));
  volatile uint32_t *utrd = reinterpret_cast<volatile uint32_t *> (gUfsWcVirt + slot * 32u);
  utrd[0] = 0x10000000U | (dir << 25) | (wantIrq ? (1u << 24) : 0u);
  utrd[1] = 0u;
  utrd[2] = 0x0fU;
  utrd[3] = 0u;
  utrd[4] = static_cast<uint32_t> (ucdPhys);
  utrd[5] = static_cast<uint32_t> (ucdPhys >> 32);
  utrd[6] = (512U >> 2) | ((ENUMA_UFS_RSP_OFFSET >> 2) << 16);
  utrd[7] = prds | ((ENUMA_UFS_PRDT_OFFSET >> 2) << 16);

  if (hasData) {
    if (isWrite) enumaUfsCacheCleanRange (buf, dataBytes);
    else cacheCivac (buf, dataBytes);
  }
  __asm__ volatile ("dsb sy" ::: "memory");

  const uint32_t bit = (1u << slot);
  __atomic_or_fetch (&gUfsOutstanding, bit, __ATOMIC_RELEASE);
  clock_interval_to_deadline (2000000, kMicrosecondScale, outDeadline);
  write32 (gHost.hc, 0x58, bit);
  __asm__ volatile ("dsb sy" ::: "memory");
  return kIOReturnSuccess;
}

static IOReturn enumaUfsSlotAwait (uint32_t slot, uint8_t lun, uint32_t dir,
                                   uint32_t dataBytes, void *buf, uint64_t deadline,
                                   uint8_t *outScsi, bool *outQuarantine) {
  const uint32_t bit = (1u << slot);
  if (outScsi) *outScsi = 0u;
  if (outQuarantine) *outQuarantine = false;

  uint64_t baseTicks = 0u;
  nanoseconds_to_absolutetime (200ULL * NSEC_PER_USEC, &baseTicks);
  const uint64_t t0 = mach_absolute_time ();
  const bool irqMode = __atomic_load_n (&gUfsIrqMode, __ATOMIC_ACQUIRE);

  for (;;) {
    if (gHost.poisoned) {
      __atomic_and_fetch (&gUfsOutstanding, ~bit, __ATOMIC_RELEASE);
      if (outQuarantine) *outQuarantine = true;
      return kIOReturnIOError;
    }
    if (!irqMode && (read32 (gHost.hc, 0x20) & ENUMA_UFS_FATAL_IS_MASK)) {
      gHost.poisoned = true;
      gHost.ready = false;
      __atomic_and_fetch (&gUfsOutstanding, ~bit, __ATOMIC_RELEASE);
      if (outQuarantine) *outQuarantine = true;
      return kIOReturnIOError;
    }
    if ((read32 (gHost.hc, 0x58) & bit) == 0u) {
      __asm__ volatile ("dsb sy" ::: "memory");
      const uint32_t ocsPre = *reinterpret_cast<volatile uint32_t *> (gUfsWcVirt + slot * 32u + 8u) & 0xffu;
      if (ocsPre != 0x0fu) break;
    }
    const uint64_t now = mach_absolute_time ();
    if (now >= deadline) {
      write32 (gHost.hc, 0x24, 0u);
      __asm__ volatile ("dsb sy" ::: "memory");
      gHost.poisoned = true;
      gHost.ready = false;
      __atomic_and_fetch (&gUfsOutstanding, ~bit, __ATOMIC_RELEASE);
      if (outQuarantine) *outQuarantine = true;
      enumaUfsWakeAllSlots ();
      return kIOReturnTimeout;
    }
    const uint64_t effSpin = enuma_ufs_adaptive_spin_ticks (baseTicks, enumaUfsBusySlots ());
    const enum enuma_ufs_wait_step step = enuma_ufs_wait_decide (
        ENUMA_UFS_WAIT_MODE_PACED, irqMode, true, false, now - t0, effSpin);
    if (step == ENUMA_UFS_WAIT_SLEEP) {
      const uint32_t seen = __atomic_load_n (&gUfsSlotGen[slot], __ATOMIC_ACQUIRE);
      assert_wait_timeout (const_cast<uint32_t *> (&gUfsSlotGen[slot]),
                           THREAD_UNINT, 1000u, NSEC_PER_USEC);
      if (__atomic_load_n (&gUfsSlotGen[slot], __ATOMIC_ACQUIRE) != seen ||
          (read32 (gHost.hc, 0x58) & bit) == 0u ||
          gHost.poisoned) {
        clear_wait (current_thread (), THREAD_AWAKENED);
      } else {
        __atomic_add_fetch (&native_ufs_sleep_count, 1u, __ATOMIC_RELAXED);
        thread_block (THREAD_CONTINUE_NULL);
      }
    } else if (step == ENUMA_UFS_WAIT_SPIN) {
      __asm__ volatile ("wfe" ::: "memory");
    } else {
      __asm__ volatile ("yield" ::: "memory");
    }
  }

  __atomic_and_fetch (&gUfsOutstanding, ~bit, __ATOMIC_RELEASE);
  __asm__ volatile ("dsb sy" ::: "memory");
  const uint32_t ocs = *reinterpret_cast<volatile uint32_t *> (gUfsWcVirt + slot * 32u + 8u) & 0xffu;
  const uint8_t *rsp = gUfsWcVirt + (slot + 1u) * ENUMA_UFS_UCD_STRIDE + ENUMA_UFS_RSP_OFFSET;
  struct enuma_ufs_rsp_info ri;
  if (!enuma_ufs_validate_response (ocs, rsp, 512u, ENUMA_UFS_UPIU_CMD_RSP,
                                    lun, static_cast<uint8_t> (slot), &ri)) {
    if (outScsi) *outScsi = ri.scsi_status;
    if (ocs == 0u && ri.upiu_type != ENUMA_UFS_UPIU_CMD_RSP) {
      if (outQuarantine) *outQuarantine = true;
    }
    const uint32_t logged = __atomic_fetch_add (&gUfsAsyncErrLogs, 1u, __ATOMIC_RELAXED);
    if (logged < kUfsMaxAsyncErrLogs) {
      IOLog ("[enuma ufs] slot=%u err ocs=0x%x type=0x%x scsi=0x%x res=%u sense=%u/%02x/%02x/%02x\n",
             slot, ocs, ri.upiu_type, ri.scsi_status, ri.residual,
             ri.has_sense ? 1u : 0u, ri.sense_key, ri.asc, ri.ascq);
    }
    return kIOReturnIOError;
  }
  // Strict non-coherent DMA: invalidate only after successful READ; NEVER invalidate after WRITE.
  if (dir == ENUMA_UFS_DIR_READ && dataBytes && buf) {
    cacheInvalidate (buf, dataBytes);
  }
  return kIOReturnSuccess;
}

static bool enumaUfsBounceTransfer (StoreWindow window, uint64_t rel, uint32_t blocks,
                                    void *dst, const void *src, bool fua) {
  __atomic_add_fetch (&native_ufs_bounce_ops, 1u, __ATOMIC_RELAXED);
  return windowTransfer (window, rel, blocks, dst, src, fua);
}

static bool enumaUfsExecIo (uint64_t rel, uint32_t blocks, void *dst, const void *src, bool fua) {
  if ((!dst && !src) || !blocks) return false;
  if (!enumaUfsEnsureConcurrent ()) {
    return enumaUfsBounceTransfer (StoreWindow::Data, rel, blocks, dst, src, fua);
  }
  const bool isWrite = (src != nullptr);
  const uint32_t dir = isWrite ? ENUMA_UFS_DIR_WRITE : ENUMA_UFS_DIR_READ;
  const uint8_t opcode = isWrite ? 0x2Au : 0x28u;
  const uint32_t maxChunk = ENUMA_UFS_XFER_MAX_BYTES / 4096U;
  const uint64_t epoch0 = __atomic_load_n (&gStoreEpoch, __ATOMIC_ACQUIRE);

  uint8_t *curDst = static_cast<uint8_t *> (dst);
  const uint8_t *curSrc = static_cast<const uint8_t *> (src);
  while (blocks) {
    if (epoch0 != __atomic_load_n (&gStoreEpoch, __ATOMIC_ACQUIRE) ||
        !gStoreGeometry.valid || !gStoreGeometry.ownerVerified ||
        (isWrite && (!gStoreGeometry.storeBound || !gStoreOpen)) ||
        rel >= gStoreRegionBlocks) {
      return false;
    }
    uint32_t chunk = (blocks > maxChunk) ? maxChunk : blocks;
    if (chunk > gStoreRegionBlocks - rel) return false;
    const uint64_t lba = gStoreRegionFirst + rel;
    void *buf = isWrite ? const_cast<uint8_t *> (curSrc) : curDst;

    IOReturn rc = kIOReturnIOError;
    for (uint32_t attempt = 0u; attempt <= kUfsMaxScsiRetries; ++attempt) {
      const uint32_t slot = enumaUfsSlotTake (isWrite, true);
      if (!slot) return false;
      uint64_t deadline = 0u;
      rc = enumaUfsSlotIssue (slot, 0u, dir, opcode, lba, chunk, buf, fua, &deadline);
      if (rc == kIOReturnNotAligned) {
        enumaUfsSlotGive (slot, isWrite, false);
        break;
      }
      if (rc != kIOReturnSuccess) {
        enumaUfsSlotGive (slot, isWrite, false);
        return false;
      }
      uint8_t scsi = 0u;
      bool quarantine = false;
      rc = enumaUfsSlotAwait (slot, 0u, dir, chunk * 4096U, buf, deadline, &scsi, &quarantine);
      enumaUfsSlotGive (slot, isWrite, quarantine);
      if (rc == kIOReturnSuccess) break;
      if (quarantine || !enuma_ufs_scsi_should_retry (scsi, attempt, kUfsMaxScsiRetries)) {
        return false;
      }
      const uint32_t shift = (attempt < 4u) ? attempt : 4u;
      IODelay (50u << shift);
    }
    if (rc == kIOReturnNotAligned) {
      if (!enumaUfsBounceTransfer (StoreWindow::Data, rel, chunk,
                                   isWrite ? nullptr : curDst,
                                   isWrite ? curSrc : nullptr, fua)) {
        return false;
      }
    } else if (rc == kIOReturnSuccess) {
      __atomic_add_fetch (&native_ufs_zc_ops, 1u, __ATOMIC_RELAXED);
      if (isWrite) __atomic_add_fetch (&native_ufs_write_zc_ops, 1u, __ATOMIC_RELAXED);
    } else {
      return false;
    }
    rel += chunk;
    if (isWrite) curSrc += chunk * 4096ULL;
    else curDst += chunk * 4096ULL;
    blocks -= chunk;
  }
  return true;
}

static bool enumaUfsExecSync (void) {
  if (!enumaUfsEnsureConcurrent ()) {
    StoreTransportGuard guard (publishedStoreLock ());
    return guard && gStoreGeometry.valid && gStoreGeometry.ownerVerified &&
           storeWriteAllowedLocked () && hostSyncCacheLocked () == kIOReturnSuccess;
  }
  if (!gStoreGeometry.valid || !gStoreGeometry.ownerVerified ||
      !gStoreGeometry.storeBound || !gStoreOpen) {
    return false;
  }
  for (uint32_t attempt = 0u; attempt <= kUfsMaxScsiRetries; ++attempt) {
    const uint32_t slot = enumaUfsSlotTake (true, true);
    if (!slot) return false;
    uint64_t deadline = 0u;
    IOReturn rc = enumaUfsSlotIssue (slot, 0u, ENUMA_UFS_DIR_NONE, 0x35u, 0u, 0u, nullptr, false, &deadline);
    if (rc != kIOReturnSuccess) {
      enumaUfsSlotGive (slot, true, false);
      return false;
    }
    uint8_t scsi = 0u;
    bool quarantine = false;
    rc = enumaUfsSlotAwait (slot, 0u, ENUMA_UFS_DIR_NONE, 0u, nullptr, deadline, &scsi, &quarantine);
    enumaUfsSlotGive (slot, true, quarantine);
    if (rc == kIOReturnSuccess) return true;
    if (quarantine || !enuma_ufs_scsi_should_retry (scsi, attempt, kUfsMaxScsiRetries)) return false;
    IODelay (50u << ((attempt < 4u) ? attempt : 4u));
  }
  return false;
}

extern "C" int native_ufs_store_readv (const NativeUfsStoreRun *runs, uint32_t count)
{
  if (!gStoreRegionBlocks || !runs || !count || count > 31) return 0;
  if (!__atomic_load_n (&native_ufs_readv_enabled, __ATOMIC_ACQUIRE) || count == 1 ||
      !enumaUfsEnsureConcurrent ()) {
    for (uint32_t i = 0; i < count; ++i) {
      if (!enumaUfsExecIo (runs[i].rel, runs[i].blocks, runs[i].dst, nullptr, false)) return 0;
    }
    return 1;
  }

  const uint32_t maxChunk = ENUMA_UFS_XFER_MAX_BYTES / 4096U;
  uint32_t slots[ENUMA_UFS_MAX_SLOTS] = {};
  uint64_t deadlines[ENUMA_UFS_MAX_SLOTS] = {};
  uint64_t rels[ENUMA_UFS_MAX_SLOTS] = {};
  uint32_t blks[ENUMA_UFS_MAX_SLOTS] = {};
  void *dsts[ENUMA_UFS_MAX_SLOTS] = {};
  bool issued[ENUMA_UFS_MAX_SLOTS] = {};
  bool needFallback[ENUMA_UFS_MAX_SLOTS] = {};
  uint32_t n = 0u;

  for (uint32_t i = 0; i < count; ++i) {
    uint64_t rel = runs[i].rel;
    uint32_t rem = runs[i].blocks;
    uint8_t *dst = static_cast<uint8_t *> (runs[i].dst);
    if (!dst || !rem || rel >= gStoreRegionBlocks || rem > gStoreRegionBlocks - rel) return 0;
    while (rem && n < ENUMA_UFS_MAX_SLOTS - 1u) {
      const uint32_t chunk = (rem > maxChunk) ? maxChunk : rem;
      rels[n] = rel;
      blks[n] = chunk;
      dsts[n] = dst;
      // First run blocks to guarantee forward progress; runs 2..N try non-blocking to prevent AB-BA deadlock.
      slots[n] = enumaUfsSlotTake (false, n == 0u);
      if (slots[n]) {
        IOReturn irc = enumaUfsSlotIssue (slots[n], 0u, ENUMA_UFS_DIR_READ, 0x28u,
                                          gStoreRegionFirst + rel, chunk, dst, false, &deadlines[n]);
        if (irc == kIOReturnSuccess) {
          issued[n] = true;
        } else {
          enumaUfsSlotGive (slots[n], false, false);
          slots[n] = 0u;
          needFallback[n] = true;
        }
      } else {
        needFallback[n] = true;
      }
      ++n;
      rel += chunk; dst += chunk * 4096ULL; rem -= chunk;
    }
    if (rem) {
      // Spill beyond 31 chunks sequentially after draining current batch.
      if (!enumaUfsExecIo (rel, rem, dst, nullptr, false)) return 0;
    }
  }

  uint32_t inflight = 0u;
  bool allOk = true;
  for (uint32_t i = 0; i < n; ++i) {
    if (!issued[i]) continue;
    ++inflight;
    uint8_t scsi = 0u;
    bool quarantine = false;
    IOReturn rc = enumaUfsSlotAwait (slots[i], 0u, ENUMA_UFS_DIR_READ, blks[i] * 4096U,
                                     dsts[i], deadlines[i], &scsi, &quarantine);
    enumaUfsSlotGive (slots[i], false, quarantine);
    if (rc != kIOReturnSuccess) {
      if (quarantine) allOk = false;
      else needFallback[i] = true;
    }
  }
  if (inflight) {
    __atomic_add_fetch (&native_ufs_readv_batches, 1u, __ATOMIC_RELAXED);
    __atomic_add_fetch (&native_ufs_readv_ops, inflight, __ATOMIC_RELAXED);
    __atomic_add_fetch (&native_ufs_zc_ops, inflight, __ATOMIC_RELAXED);
    uint32_t prevPk = __atomic_load_n (&native_ufs_peak_batch, __ATOMIC_RELAXED);
    if (inflight > prevPk) __atomic_store_n (&native_ufs_peak_batch, inflight, __ATOMIC_RELAXED);
  }
  if (!allOk) return 0;
  for (uint32_t i = 0; i < n; ++i) {
    if (needFallback[i] && !enumaUfsExecIo (rels[i], blks[i], dsts[i], nullptr, false)) return 0;
  }
  return 1;
}

extern "C" int native_ufs_store_writev (const NativeUfsStoreRun *runs, uint32_t count)
{
  if (!gStoreRegionBlocks || !runs || !count || count > 31) return 0;
  // No StoreTransportGuard here: eliminates self-deadlock on bounce fallback.
  for (uint32_t i = 0; i < count; ++i) {
    if (!enumaUfsExecIo (runs[i].rel, runs[i].blocks, nullptr, runs[i].dst, true)) return 0;
    __atomic_add_fetch (&native_ufs_writev_ops, 1u, __ATOMIC_RELAXED);
  }
  return 1;
}

/* Strictly read-only UFS benchmark via READ(10) inside [0, min(gStoreRegionBlocks, 65536)). */
extern "C" int enuma_ufs_bench_run (struct enuma_ufs_bench_result *out)
{
  if (!out) return 0;
  bzero (out, sizeof (*out));
  if (!gHost.ready || gHost.poisoned || !gStoreRegionBlocks || gStoreRegionBlocks < 2048u) return 0;
  const uint64_t span = (gStoreRegionBlocks < 65536u) ? gStoreRegionBlocks : 65536u;
  constexpr uint32_t kBufBytes = 16u * 65536u; // 1 MiB page-aligned
  uint8_t *buf = static_cast<uint8_t *> (IOMallocAligned (kBufBytes, 4096u));
  if (!buf) return 0;

  uint64_t tStart = mach_absolute_time (), t0 = 0u, t1 = 0u, ns = 0u;
  bool ok = true;

  // 1) Seq 64 KiB QD=1 (16 MiB)
  t0 = mach_absolute_time ();
  for (uint32_t i = 0; i < 256u && ok; ++i) {
    const uint64_t rel = (uint64_t (i) * 16u) % (span - 16u);
    ok = enumaUfsExecIo (rel, 16u, buf, nullptr, false);
  }
  t1 = mach_absolute_time ();
  absolutetime_to_nanoseconds (t1 - t0, &ns);
  if (ok && ns >= 1000ULL) out->seq_mbps_x10 = static_cast<uint32_t> (160000000ULL / (ns / 1000ULL));

  // 2) Seq 64 KiB QD=8 (16 MiB)
  t0 = mach_absolute_time ();
  for (uint32_t b = 0; b < 32u && ok; ++b) {
    NativeUfsStoreRun runs[8];
    for (uint32_t j = 0; j < 8u; ++j) {
      runs[j].rel = (uint64_t (b * 8u + j) * 16u) % (span - 16u);
      runs[j].blocks = 16u;
      runs[j].dst = buf + j * 65536u;
    }
    ok = (native_ufs_store_readv (runs, 8u) != 0);
  }
  t1 = mach_absolute_time ();
  absolutetime_to_nanoseconds (t1 - t0, &ns);
  if (ok && ns >= 1000ULL) out->seq_qd8_mbps_x10 = static_cast<uint32_t> (160000000ULL / (ns / 1000ULL));

  // 3) Rand 4K QD=1 (512 ops)
  uint32_t rng = 0x51a7c3d9u;
  t0 = mach_absolute_time ();
  for (uint32_t i = 0; i < 512u && ok; ++i) {
    rng = rng * 1664525u + 1013904223u;
    ok = enumaUfsExecIo (rng % (span - 1u), 1u, buf, nullptr, false);
  }
  t1 = mach_absolute_time ();
  absolutetime_to_nanoseconds (t1 - t0, &ns);
  if (ok && ns) {
    out->rand4k_qd1_iops = static_cast<uint32_t> ((512ULL * 1000000000ULL) / ns);
    out->rand4k_qd1_avg_us = static_cast<uint32_t> (ns / (512ULL * 1000ULL));
  }

  // 4) Rand 4K QD=16 (1024 ops)
  t0 = mach_absolute_time ();
  for (uint32_t b = 0; b < 64u && ok; ++b) {
    NativeUfsStoreRun runs[16];
    for (uint32_t j = 0; j < 16u; ++j) {
      rng = rng * 1664525u + 1013904223u;
      runs[j].rel = rng % (span - 1u);
      runs[j].blocks = 1u;
      runs[j].dst = buf + j * 4096u;
    }
    ok = (native_ufs_store_readv (runs, 16u) != 0);
  }
  t1 = mach_absolute_time ();
  absolutetime_to_nanoseconds (t1 - t0, &ns);
  if (ok && ns >= 1000ULL) {
    out->rand4k_qd16_iops = static_cast<uint32_t> ((1024ULL * 1000000000ULL) / ns);
    out->rand4k_qd16_mbps_x10 = static_cast<uint32_t> (40000000ULL / (ns / 1000ULL));
  }

  absolutetime_to_nanoseconds (mach_absolute_time () - tStart, &ns);
  out->elapsed_ms = static_cast<uint32_t> (ns / 1000000ULL);
  out->ok = ok ? 1u : 0u;
  IOFreeAligned (buf, kBufBytes);
  return ok ? 1 : 0;
}
'''
    text = replace_once(
        text,
        "    rel += chunk;\n"
        "    blocks -= chunk;\n"
        "  }\n"
        "  return true;\n"
        "}\n",
        "    rel += chunk;\n"
        "    blocks -= chunk;\n"
        "  }\n"
        "  return true;\n"
        "}\n"
        "static bool enumaUfsExecIo (uint64_t rel, uint32_t blocks, void *dst, const void *src, bool fua);\n",
    )
    anchor = 'extern "C" int native_ufs_store_write_cached (uint64_t rel, uint32_t blocks, const void *src)'
    text = replace_once(text, anchor, readv_code + "\n" + anchor)
    # Route read/write/write_cached/sync through concurrent enumaUfsExecIo / enumaUfsExecSync.
    text = replace_once(
        text,
        "  return windowTransfer (StoreWindow::Data, rel, blocks, dst, nullptr);\n",
        "  return enumaUfsExecIo (rel, blocks, dst, nullptr, false);\n",
    )
    text = replace_once(
        text,
        "  const bool ok = windowTransfer (StoreWindow::Data, rel, blocks, nullptr, src, true);\n",
        "  const bool ok = enumaUfsExecIo (rel, blocks, nullptr, src, true);\n",
    )
    text = replace_once(
        text,
        "  return windowTransfer (StoreWindow::Data, rel, blocks, nullptr, src, false);\n",
        "  return enumaUfsExecIo (rel, blocks, nullptr, src, false);\n",
    )
    text = replace_once(
        text,
        'extern "C" int native_ufs_store_sync (void)\n'
        '{\n'
        '  StoreTransportGuard guard (publishedStoreLock ());\n'
        '  const bool ok = guard && gStoreGeometry.valid && gStoreGeometry.ownerVerified &&\n'
        '                  storeWriteAllowedLocked () && hostSyncCacheLocked () == kIOReturnSuccess;\n',
        'extern "C" int native_ufs_store_sync (void)\n'
        '{\n'
        '  const bool ok = enumaUfsExecSync ();\n',
    )
    return text


def stage(source):
    candidate = runpy.run_path(str(STORE / "build.py"))
    live = runpy.run_path(str(STORE / "live.py"))
    native = source / "native/NativeUfs.cpp"
    commands = source / "headers/RootCommands.h"
    native_text = live["stage_ufs"](candidate["stage"](native.read_text()),
                                    candidate["replace_once"])
    # Forward declarations for RootCommands.h slot-0 WC pool redirection (defined by patch_ufs_readv_4slot).
    native_text = candidate["replace_once"](
        native_text,
        '#include "RootCommands.h"',
        'static bool gUfsWcReady = false;\n'
        'static volatile bool gUfsPoolActive = false;\n'
        'static volatile bool gUfsIrqMode = false;\n'
        'static uint8_t *gUfsWcVirt = nullptr;\n'
        'static uint64_t gUfsWcPhys = 0;\n'
        'static inline uint8_t *enumaUfsSlot0Utrd () { return gUfsWcReady ? gUfsWcVirt : gHost.virt; }\n'
        'static inline uint8_t *enumaUfsSlot0Ucd () { return gUfsWcReady ? (gUfsWcVirt + 4096u) : (gHost.virt + kUcdOffset); }\n'
        'static inline uint64_t enumaUfsSlot0UcdPhys () { return gUfsWcReady ? (gUfsWcPhys + 4096u) : (gHost.phys + kUcdOffset); }\n'
        '#include "RootCommands.h"',
    )
    native_text = patch_ufs_part_readonly(native_text, candidate["replace_once"])
    native_text = patch_ufs_readv_4slot(native_text, candidate["replace_once"])
    native.write_text(native_text)
    commands.write_text(patch_ufs_poll_spin(
        candidate["stage_commands"](commands.read_text()),
        candidate["replace_once"]))


def build(headers, output):
    core = load_core()
    work = output.parent / "store-ufs-work"
    work.mkdir()
    header_dir = work / "headers"
    core.unpack_headers(headers, header_dir)
    storage = core.storage_headers(work, header_dir)
    source = work / "Source"
    shutil.copytree(SOURCE, source)
    stage(source)
    verified = BASE / "kits/VerifiedRoot/include"
    policy = BASE / "drivers/VirtioMmioBlock"
    flags = [*core.stable_flags(output.parent),
             "-DXNU_ENUMA_DATA_STORE=1", "-I", str(STORE)]
    core.run([sys.executable, "-B", DEVICE / "scripts/rebuild-sheng-ufs-generated-20261202.py",
              "--xnu-source", header_dir / "source", "--headers", header_dir,
              "--source", source, "--toolchain", core.CLANG, "--ar", core.AR,
              "--storage-headers", storage, "--include", verified, "--include", policy,
              "--include", DEVICE / "package/storage",
              "--cflags", shlex.join(flags), "--no-expect-sha256", "--output-dir", output])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headers", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.headers.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()

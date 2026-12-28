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
    """Upgrade UFS readv/writev to 16-31 slot zero-copy concurrent WC descriptor pool."""
    readv_code = r'''
// ---- Wave 2A (#33): 31-slot zero-copy concurrent WC UTP pipeline (slot 0 admin, slots 1..31 I/O) ----
#include "EnumaUfsQueueCore.h"
struct NativeUfsStoreRun { uint64_t rel; uint32_t blocks; void *dst; };
extern "C" volatile uint32_t native_ufs_readv_enabled = 1;
extern "C" volatile uint32_t native_ufs_readv_ops = 0;
extern "C" volatile uint32_t native_ufs_readv_batches = 0;
extern "C" volatile uint32_t native_ufs_zc_ops = 0;
extern "C" volatile uint32_t native_ufs_slots = 8;
extern "C" volatile uint32_t native_ufs_peak_batch = 0;
extern "C" volatile uint32_t native_ufs_writev_ops = 0;

enum : uint32_t {
  kReadvSlots = 8,
  kReadvUcdBytes = 512,
  kReadvRspOff = 64,
  kReadvPrdtOff = 464,
  kReadvSlotDataBytes = 65536,
  kZcPoolBytes = (1u + ENUMA_UFS_MAX_SLOTS) * ENUMA_UFS_UCD_STRIDE, // 132 KiB: 4 KiB UTRL + 32 x 4 KiB UCD
};

static IOBufferMemoryDescriptor *gUfsWcBuf = nullptr;
static IOMemoryDescriptor *gUfsWcDevMem = nullptr;
static IOMemoryMap *gUfsWcMap = nullptr;
static uint32_t gUfsTotalSlots = 1;
static uint32_t gUfsPoolSlots = 0;
static uint32_t gUfsWcTried = 0;
static uint64_t gUfsDmaLimit = 0x1000000000ULL; // 36-bit SM8250 default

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

static bool enumaUfsTryInitWcPoolLocked () {
  if (gUfsWcReady) return true;
  (void)gUfsWcBuf; (void)gUfsWcDevMem; (void)gUfsWcMap; (void)gUfsTotalSlots;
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
  return true;
}

static IOReturn hostZcBatchLocked (uint8_t lun, uint32_t dir, const uint64_t *lbas,
                                   const uint32_t *blocks, void *const *bufs, uint32_t count)
{
  const bool isWrite = (dir == ENUMA_UFS_DIR_WRITE);
  if (!count || count > gUfsPoolSlots) return kIOReturnBadArgument;
  if (read32 (gHost.hc, 0x58) != 0) {
    gHost.poisoned = true; gHost.ready = false;
    return recordTransport (kIOReturnBusy, 15);
  }
  if (read32 (gHost.hc, 0x20) & kUfsFatalStatus) {
    gHost.poisoned = true; gHost.ready = false;
    return recordTransport (kIOReturnIOError, 15);
  }

  const struct enuma_ufs_dma_limits lim = {
    0x80000000ULL, 0x400000000ULL, gUfsDmaLimit
  };

  uint32_t prdCounts[ENUMA_UFS_MAX_SLOTS] = {};
  uint32_t mask = 0;
  for (uint32_t i = 0; i < count; ++i) {
    const uint32_t slot = i + 1u; // slots 1..31
    const uint32_t dataBytes = blocks[i] * 4096U;
    if (!blocks[i] || dataBytes > ENUMA_UFS_XFER_MAX_BYTES || !bufs[i] ||
        lbas[i] > 0xffffffffULL - (blocks[i] - 1)) {
      return kIOReturnBadArgument;
    }
    uint8_t *ucd = gUfsWcVirt + (slot + 1u) * ENUMA_UFS_UCD_STRIDE;
    const uint64_t ucdPhys = gUfsWcPhys + (slot + 1u) * ENUMA_UFS_UCD_STRIDE;
    volatile uint32_t *prdtWords = reinterpret_cast<volatile uint32_t *> (ucd + ENUMA_UFS_PRDT_OFFSET);

    const uint32_t prds = enuma_ufs_build_prdt (
        reinterpret_cast<uint64_t> (bufs[i]), dataBytes, &lim, enumaUfsVtophysCb, nullptr, prdtWords);
    if (prds == 0u) return kIOReturnNotAligned;
    prdCounts[i] = prds;

    // Zero UPIU + response header (32-bit WC stores).
    volatile uint32_t *u32 = reinterpret_cast<volatile uint32_t *> (ucd);
    for (unsigned w = 0; w < 16u; ++w) u32[w] = 0u;
    volatile uint32_t *r32 = reinterpret_cast<volatile uint32_t *> (ucd + ENUMA_UFS_RSP_OFFSET);
    for (unsigned w = 0; w < 16u; ++w) r32[w] = 0u;

    ucd[0] = 0x01; // COMMAND UPIU
    ucd[1] = isWrite ? 0x20 : 0x40; // W : R
    ucd[2] = lun;
    ucd[3] = static_cast<uint8_t> (slot);
    putBe32 (ucd + 12, dataBytes);
    ucd[16] = isWrite ? 0x2A : 0x28; // WRITE(10) / READ(10)
    ucd[18] = static_cast<uint8_t> (lbas[i] >> 24);
    ucd[19] = static_cast<uint8_t> (lbas[i] >> 16);
    ucd[20] = static_cast<uint8_t> (lbas[i] >> 8);
    ucd[21] = static_cast<uint8_t> (lbas[i]);
    ucd[23] = static_cast<uint8_t> (blocks[i] >> 8);
    ucd[24] = static_cast<uint8_t> (blocks[i]);

    volatile uint32_t *utrd = reinterpret_cast<volatile uint32_t *> (gUfsWcVirt + slot * 32u);
    utrd[0] = 0x10000000U | (dir << 25);
    utrd[1] = 0u;
    utrd[2] = 0x0fU;
    utrd[3] = 0u;
    utrd[4] = static_cast<uint32_t> (ucdPhys);
    utrd[5] = static_cast<uint32_t> (ucdPhys >> 32);
    utrd[6] = (512U >> 2) | ((ENUMA_UFS_RSP_OFFSET >> 2) << 16);
    utrd[7] = prds | ((ENUMA_UFS_PRDT_OFFSET >> 2) << 16);

    if (isWrite) enumaUfsCacheCleanRange (bufs[i], dataBytes);
    else cacheCivac (bufs[i], dataBytes);
    mask |= (1u << slot);
  }
  __asm__ volatile ("dsb sy" ::: "memory");
  hostWrite (0x20, 1);
  uint64_t deadline = 0, spinUntil = 0;
  clock_interval_to_deadline (1000000, kMicrosecondScale, &deadline);
  clock_interval_to_deadline (1000, kMicrosecondScale, &spinUntil);
  hostWrite (0x58, mask);
  __asm__ volatile ("dsb sy" ::: "memory");

  uint32_t db = mask;
  while (db) {
    if (read32 (gHost.hc, 0x20) & kUfsFatalStatus) {
      gHost.poisoned = true; gHost.ready = false;
      return recordTransport (kIOReturnIOError, 15);
    }
    db = read32 (gHost.hc, 0x58) & mask;
    if (!db) break;
    if (mach_absolute_time () >= deadline) {
      gHost.poisoned = true; gHost.ready = false;
      return recordTransport (kIOReturnTimeout, 15);
    }
    if (mach_absolute_time () < spinUntil) {
      __asm__ volatile ("yield" ::: "memory");
    } else {
      IODelay (4);
    }
  }
  __asm__ volatile ("dsb sy" ::: "memory");

  IOReturn rc = kIOReturnSuccess;
  for (uint32_t i = 0; i < count; ++i) {
    const uint32_t slot = i + 1u;
    const uint32_t ocs = *reinterpret_cast<volatile uint32_t *> (gUfsWcVirt + slot * 32u + 8u) & 0xffu;
    const uint8_t *rsp = gUfsWcVirt + (slot + 1u) * ENUMA_UFS_UCD_STRIDE + ENUMA_UFS_RSP_OFFSET;
    if (ocs != 0 || rsp[0] != 0x21 || rsp[2] != lun || rsp[3] != static_cast<uint8_t> (slot)) {
      gRootDiagnostic.ocs = ocs;
      rc = kIOReturnIOError;
      continue;
    }
    const uint32_t scsi = (uint32_t (rsp[6]) << 8) | rsp[7];
    const uint32_t residual = loadBe32 (rsp + 12);
    if (scsi != 0 || (rsp[1] & 0x60) || residual != 0) {
      gRootDiagnostic.scsi = scsi;
      gRootDiagnostic.residual = residual;
      rc = kIOReturnIOError;
      continue;
    }
    // Strict non-coherent DMA: invalidate only after READ; NEVER invalidate after WRITE.
    if (!isWrite) {
      cacheInvalidate (bufs[i], blocks[i] * 4096U);
    }
  }
  if (rc == kIOReturnSuccess) {
    uint32_t prevPk = __atomic_load_n (&native_ufs_peak_batch, __ATOMIC_RELAXED);
    if (count > prevPk) __atomic_store_n (&native_ufs_peak_batch, count, __ATOMIC_RELAXED);
    __atomic_fetch_add (&native_ufs_zc_ops, count, __ATOMIC_RELAXED);
    if (isWrite) __atomic_fetch_add (&native_ufs_writev_ops, count, __ATOMIC_RELAXED);
    else {
      __atomic_fetch_add (&native_ufs_readv_batches, 1u, __ATOMIC_RELAXED);
      __atomic_fetch_add (&native_ufs_readv_ops, count, __ATOMIC_RELAXED);
    }
  }
  return rc;
}

static IOReturn hostRead4kBatch (uint8_t lun, const uint64_t *lbas, const uint32_t *blocks,
                                  void *const *dsts, uint32_t count)
{
  if (!count || count > ENUMA_UFS_MAX_SLOTS - 1u) return kIOReturnBadArgument;
  StoreTransportGuard guard (publishedStoreLock ());
  if (!guard || !gStoreGeometry.valid || !gStoreGeometry.ownerVerified ||
      !gHost.ready || gHost.poisoned || !gHost.virt || !gHost.phys) {
    return kIOReturnNotReady;
  }
  if (enumaUfsTryInitWcPoolLocked () && count <= gUfsPoolSlots) {
    IOReturn zrc = hostZcBatchLocked (lun, ENUMA_UFS_DIR_READ, lbas, blocks, dsts, count);
    if (zrc == kIOReturnSuccess) return kIOReturnSuccess;
    if (zrc != kIOReturnNotAligned) return zrc;
    // Unaligned / out-of-range VA: fall through to bounce-buffer path cleanly.
  }
  if (count > kReadvSlots) return kIOReturnBadArgument;
  if (read32 (gHost.hc, 0x58) != 0) {
    gHost.poisoned = true; gHost.ready = false;
    return recordTransport (kIOReturnBusy, 15);
  }
  if (read32 (gHost.hc, 0x20) & kUfsFatalStatus) {
    gHost.poisoned = true; gHost.ready = false;
    return recordTransport (kIOReturnIOError, 15);
  }

  uint32_t mask = 0;
  for (uint32_t i = 0; i < count; ++i) {
    const uint32_t slot = i + 1u;
    const uint32_t dataBytes = blocks[i] * 4096U;
    if (!blocks[i] || dataBytes > kReadvSlotDataBytes || !dsts[i] ||
        lbas[i] > 0xffffffffULL - (blocks[i] - 1)) {
      return kIOReturnBadArgument;
    }
    uint8_t *ucd = gUfsWcReady ? (gUfsWcVirt + (slot + 1u) * ENUMA_UFS_UCD_STRIDE)
                               : (gHost.virt + kUcdOffset + i * kReadvUcdBytes);
    const uint64_t ucdPhys = gUfsWcReady ? (gUfsWcPhys + (slot + 1u) * ENUMA_UFS_UCD_STRIDE)
                                         : (gHost.phys + kUcdOffset + i * kReadvUcdBytes);
    const uint64_t dataPhys = gHost.phys + kDataOffset + i * kReadvSlotDataBytes;
    const uint32_t rspOff = gUfsWcReady ? ENUMA_UFS_RSP_OFFSET : kReadvRspOff;
    const uint32_t prdtOff = gUfsWcReady ? ENUMA_UFS_PRDT_OFFSET : kReadvPrdtOff;
    bzero (ucd, 512);
    ucd[0] = 0x01; ucd[1] = 0x40; ucd[2] = lun; ucd[3] = static_cast<uint8_t> (slot);
    putBe32 (ucd + 12, dataBytes);
    ucd[16] = 0x28;
    ucd[18] = static_cast<uint8_t> (lbas[i] >> 24);
    ucd[19] = static_cast<uint8_t> (lbas[i] >> 16);
    ucd[20] = static_cast<uint8_t> (lbas[i] >> 8);
    ucd[21] = static_cast<uint8_t> (lbas[i]);
    ucd[23] = static_cast<uint8_t> (blocks[i] >> 8);
    ucd[24] = static_cast<uint8_t> (blocks[i]);
    volatile uint32_t *prd = reinterpret_cast<volatile uint32_t *> (ucd + prdtOff);
    prd[0] = static_cast<uint32_t> (dataPhys);
    prd[1] = static_cast<uint32_t> (dataPhys >> 32);
    prd[2] = 0; prd[3] = dataBytes - 1u;
    volatile uint32_t *utrd = reinterpret_cast<volatile uint32_t *> (
        (gUfsWcReady ? gUfsWcVirt : gHost.virt) + slot * 32u);
    for (unsigned w = 0; w < 8; ++w) utrd[w] = 0;
    utrd[0] = 0x10000000U | (2U << 25);
    utrd[2] = 0x0fU;
    utrd[4] = static_cast<uint32_t> (ucdPhys);
    utrd[5] = static_cast<uint32_t> (ucdPhys >> 32);
    utrd[6] = (400U >> 2) | ((rspOff >> 2) << 16);
    utrd[7] = 1U | ((prdtOff >> 2) << 16);
    if (!gUfsWcReady) cacheCivac (ucd, 512);
    mask |= (1u << slot);
  }
  if (!gUfsWcReady) cacheCivac (gHost.virt, 512);
  else __asm__ volatile ("dsb sy" ::: "memory");
  hostWrite (0x20, 1);
  uint64_t deadline = 0, spinUntil = 0;
  clock_interval_to_deadline (1000000, kMicrosecondScale, &deadline);
  clock_interval_to_deadline (1000, kMicrosecondScale, &spinUntil);
  hostWrite (0x58, mask);
  uint32_t db = mask;
  while (db) {
    if (read32 (gHost.hc, 0x20) & kUfsFatalStatus) {
      gHost.poisoned = true; gHost.ready = false;
      return recordTransport (kIOReturnIOError, 15);
    }
    db = read32 (gHost.hc, 0x58) & mask;
    if (!db) break;
    if (mach_absolute_time () >= deadline) {
      gHost.poisoned = true; gHost.ready = false;
      return recordTransport (kIOReturnTimeout, 15);
    }
    if (mach_absolute_time () < spinUntil) __asm__ volatile ("yield" ::: "memory");
    else IODelay (4);
  }
  if (!gUfsWcReady) cacheInvalidate (gHost.virt, 512);
  else __asm__ volatile ("dsb sy" ::: "memory");
  IOReturn rc = kIOReturnSuccess;
  for (uint32_t i = 0; i < count; ++i) {
    const uint32_t slot = i + 1u;
    const uint32_t ocs = *reinterpret_cast<volatile uint32_t *> (
        (gUfsWcReady ? gUfsWcVirt : gHost.virt) + slot * 32u + 8u) & 0xffu;
    uint8_t *ucd = gUfsWcReady ? (gUfsWcVirt + (slot + 1u) * ENUMA_UFS_UCD_STRIDE)
                               : (gHost.virt + kUcdOffset + i * kReadvUcdBytes);
    const uint32_t rspOff = gUfsWcReady ? ENUMA_UFS_RSP_OFFSET : kReadvRspOff;
    const uint8_t *rsp = ucd + rspOff;
    if (!gUfsWcReady) cacheInvalidate (rsp, 400);
    if (ocs != 0 || rsp[0] != 0x21 || rsp[2] != lun || rsp[3] != static_cast<uint8_t> (slot)) {
      gRootDiagnostic.ocs = ocs; rc = kIOReturnIOError; continue;
    }
    const uint32_t scsi = (uint32_t (rsp[6]) << 8) | rsp[7];
    const uint32_t residual = loadBe32 (rsp + 12);
    if (scsi != 0 || (rsp[1] & 0x60) || residual != 0) {
      gRootDiagnostic.scsi = scsi; gRootDiagnostic.residual = residual; rc = kIOReturnIOError; continue;
    }
    const uint32_t dataBytes = blocks[i] * 4096U;
    uint8_t *src = gHost.virt + kDataOffset + i * kReadvSlotDataBytes;
    cacheInvalidate (src, dataBytes);
    memcpy (dsts[i], src, dataBytes);
  }
  __atomic_fetch_add (&native_ufs_readv_batches, 1u, __ATOMIC_RELAXED);
  __atomic_fetch_add (&native_ufs_readv_ops, count, __ATOMIC_RELAXED);
  return rc;
}

extern "C" int native_ufs_store_readv (const NativeUfsStoreRun *runs, uint32_t count)
{
  if (!gStoreRegionBlocks || !runs || !count || count > 31) return 0;
  if (!__atomic_load_n (&native_ufs_readv_enabled, __ATOMIC_ACQUIRE) || count == 1) {
    for (uint32_t i = 0; i < count; ++i) {
      if (!native_ufs_store_read (runs[i].rel, runs[i].blocks, runs[i].dst)) return 0;
    }
    return 1;
  }

  const uint32_t maxSlots = gUfsWcReady ? gUfsPoolSlots : kReadvSlots;
  const uint32_t maxChunk = gUfsWcReady ? (ENUMA_UFS_XFER_MAX_BYTES / 4096U) : (kReadvSlotDataBytes / 4096U);
  uint64_t lbas[ENUMA_UFS_MAX_SLOTS];
  uint32_t blks[ENUMA_UFS_MAX_SLOTS];
  void *dsts[ENUMA_UFS_MAX_SLOTS];
  uint32_t n = 0;

  for (uint32_t i = 0; i < count; ++i) {
    uint64_t rel = runs[i].rel;
    uint32_t rem = runs[i].blocks;
    uint8_t *dst = static_cast<uint8_t *> (runs[i].dst);
    if (!dst || !rem || rel >= gStoreRegionBlocks || rem > gStoreRegionBlocks - rel) return 0;
    while (rem) {
      const uint32_t chunk = (rem > maxChunk) ? maxChunk : rem;
      lbas[n] = gStoreRegionFirst + rel;
      blks[n] = chunk;
      dsts[n] = dst;
      n++;
      if (n == maxSlots) {
        if (hostRead4kBatch (0, lbas, blks, dsts, n) != kIOReturnSuccess) {
          for (uint32_t j = 0; j < n; ++j) {
            if (!native_ufs_store_read (lbas[j] - gStoreRegionFirst, blks[j], dsts[j])) return 0;
          }
        }
        n = 0;
      }
      rel += chunk; dst += chunk * 4096ULL; rem -= chunk;
    }
  }
  if (n > 0) {
    if (hostRead4kBatch (0, lbas, blks, dsts, n) != kIOReturnSuccess) {
      for (uint32_t j = 0; j < n; ++j) {
        if (!native_ufs_store_read (lbas[j] - gStoreRegionFirst, blks[j], dsts[j])) return 0;
      }
    }
  }
  return 1;
}

extern "C" int native_ufs_store_writev (const NativeUfsStoreRun *runs, uint32_t count)
{
  if (!gStoreRegionBlocks || !runs || !count || count > 31) return 0;
  StoreTransportGuard guard (publishedStoreLock ());
  if (!guard || !gStoreGeometry.valid || !gStoreGeometry.ownerVerified ||
      !gHost.ready || gHost.poisoned || !enumaUfsTryInitWcPoolLocked ()) {
    for (uint32_t i = 0; i < count; ++i) {
      if (!native_ufs_store_write (runs[i].rel, runs[i].blocks, runs[i].dst)) return 0;
    }
    return 1;
  }
  const uint32_t wCap = enuma_ufs_write_slot_cap (gUfsPoolSlots);
  uint64_t lbas[ENUMA_UFS_MAX_SLOTS];
  uint32_t blks[ENUMA_UFS_MAX_SLOTS];
  void *srcs[ENUMA_UFS_MAX_SLOTS];
  uint32_t n = 0;
  for (uint32_t i = 0; i < count; ++i) {
    uint64_t rel = runs[i].rel;
    uint32_t rem = runs[i].blocks;
    uint8_t *src = static_cast<uint8_t *> (runs[i].dst);
    if (!src || !rem || rel >= gStoreRegionBlocks || rem > gStoreRegionBlocks - rel) return 0;
    while (rem) {
      const uint32_t chunk = (rem > (ENUMA_UFS_XFER_MAX_BYTES / 4096U)) ? (ENUMA_UFS_XFER_MAX_BYTES / 4096U) : rem;
      lbas[n] = gStoreRegionFirst + rel; blks[n] = chunk; srcs[n] = src; n++;
      if (n == wCap) {
        IOReturn rc = hostZcBatchLocked (0, ENUMA_UFS_DIR_WRITE, lbas, blks, srcs, n);
        if (rc == kIOReturnNotAligned) {
          for (uint32_t j = 0; j < n; ++j) {
            if (!native_ufs_store_write (lbas[j] - gStoreRegionFirst, blks[j], srcs[j])) return 0;
          }
        } else if (rc != kIOReturnSuccess) {
          return 0;
        }
        n = 0;
      }
      rel += chunk; src += chunk * 4096ULL; rem -= chunk;
    }
  }
  if (n > 0) {
    IOReturn rc = hostZcBatchLocked (0, ENUMA_UFS_DIR_WRITE, lbas, blks, srcs, n);
    if (rc == kIOReturnNotAligned) {
      for (uint32_t j = 0; j < n; ++j) {
        if (!native_ufs_store_write (lbas[j] - gStoreRegionFirst, blks[j], srcs[j])) return 0;
      }
    } else if (rc != kIOReturnSuccess) {
      return 0;
    }
  }
  return 1;
}
'''
    anchor = 'extern "C" int native_ufs_store_write_cached (uint64_t rel, uint32_t blocks, const void *src)'
    return replace_once(text, anchor, readv_code + "\n" + anchor)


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

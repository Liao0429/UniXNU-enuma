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
    """Add 4-slot concurrent UTP READ(10) pipeline native_ufs_store_readv (slots 1..4)."""
    readv_code = r'''
// ---- 4-slot concurrent UTP READ(10) pipeline (slots 1..4; slot 0 stays dedicated to hostSubmit) ----
struct NativeUfsStoreRun { uint64_t rel; uint32_t blocks; void *dst; };
extern "C" volatile uint32_t native_ufs_readv_enabled = 1;
extern "C" volatile uint32_t native_ufs_readv_ops = 0;
extern "C" volatile uint32_t native_ufs_readv_batches = 0;

enum : uint32_t {
  kReadvSlots = 8,
  kReadvUcdBytes = 512,           // 8 x 512B inside gHost.virt + kUcdOffset (4096..8191)
  kReadvRspOff = 64,              // 400B response window at 64..463 (CMD RSP UPIU <= 512B; keep 448B fits 32B+sense)
  kReadvPrdtOff = 464,            // 16B PRDT at 464..479 (< 512B per slot)
  kReadvSlotDataBytes = 65536,    // 8 x 64 KiB == kDataMax (512 KiB) inside gHost.virt + kDataOffset
};

static IOReturn hostRead4kBatch (uint8_t lun, const uint64_t *lbas, const uint32_t *blocks,
                                  void *const *dsts, uint32_t count)
{
  if (!count || count > kReadvSlots) return kIOReturnBadArgument;
  StoreTransportGuard guard (publishedStoreLock ());
  if (!guard || !gStoreGeometry.valid || !gStoreGeometry.ownerVerified ||
      !gHost.ready || gHost.poisoned || !gHost.virt || !gHost.phys) {
    return kIOReturnNotReady;
  }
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
    const uint32_t slot = i + 1u; // UTRD slots 1..4
    const uint32_t dataBytes = blocks[i] * 4096U;
    if (!blocks[i] || dataBytes > kReadvSlotDataBytes || !dsts[i] ||
        lbas[i] > 0xffffffffULL - (blocks[i] - 1)) {
      return kIOReturnBadArgument;
    }
    uint8_t *ucd = gHost.virt + kUcdOffset + i * kReadvUcdBytes;
    const uint64_t ucdPhys = gHost.phys + kUcdOffset + i * kReadvUcdBytes;
    const uint64_t dataPhys = gHost.phys + kDataOffset + i * kReadvSlotDataBytes;
    bzero (ucd, 512);

    ucd[0] = 0x01;   // COMMAND UPIU
    ucd[1] = 0x40;   // R: data in
    ucd[2] = lun;
    ucd[3] = static_cast<uint8_t> (slot); // task tag = slot
    putBe32 (ucd + 12, dataBytes);
    ucd[16] = 0x28;  // READ(10)
    ucd[18] = static_cast<uint8_t> (lbas[i] >> 24);
    ucd[19] = static_cast<uint8_t> (lbas[i] >> 16);
    ucd[20] = static_cast<uint8_t> (lbas[i] >> 8);
    ucd[21] = static_cast<uint8_t> (lbas[i]);
    ucd[23] = static_cast<uint8_t> (blocks[i] >> 8);
    ucd[24] = static_cast<uint8_t> (blocks[i]);

    uint32_t *prd = reinterpret_cast<uint32_t *> (ucd + kReadvPrdtOff);
    prd[0] = static_cast<uint32_t> (dataPhys);
    prd[1] = static_cast<uint32_t> (dataPhys >> 32);
    prd[2] = 0;
    prd[3] = dataBytes - 1u;

    uint32_t *utrd = reinterpret_cast<uint32_t *> (gHost.virt + slot * 32u);
    for (unsigned w = 0; w < 8; ++w) utrd[w] = 0;
    utrd[0] = 0x10000000U | (2U << 25); // SCSI, device -> host
    utrd[2] = 0x0fU;
    utrd[4] = static_cast<uint32_t> (ucdPhys);
    utrd[5] = static_cast<uint32_t> (ucdPhys >> 32);
    utrd[6] = (400U >> 2) | ((kReadvRspOff >> 2) << 16);
    utrd[7] = 1U | ((kReadvPrdtOff >> 2) << 16);

    cacheCivac (ucd, 512);
    mask |= (1u << slot);
  }
  cacheCivac (gHost.virt, 512); // UTRD slots 0..15
  hostWrite (0x20, 1);          // ack completion only
  uint64_t deadline = 0, spinUntil = 0;
  clock_interval_to_deadline (1000000, kMicrosecondScale, &deadline);
  clock_interval_to_deadline (1000, kMicrosecondScale, &spinUntil);
  hostWrite (0x58, mask);       // ring all N slots at once!

  uint32_t db = mask;
  while (db) {
    const uint32_t is = read32 (gHost.hc, 0x20);
    if (is & kUfsFatalStatus) {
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

  cacheInvalidate (gHost.virt, 512);
  IOReturn rc = kIOReturnSuccess;
  for (uint32_t i = 0; i < count; ++i) {
    const uint32_t slot = i + 1u;
    const uint32_t ocs = *reinterpret_cast<volatile uint32_t *> (gHost.virt + slot * 32u + 8u) & 0xffu;
    uint8_t *ucd = gHost.virt + kUcdOffset + i * kReadvUcdBytes;
    const uint8_t *rsp = ucd + kReadvRspOff;
    cacheInvalidate (rsp, 400);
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
  if (!gStoreRegionBlocks || !runs || !count || count > 16) return 0;
  if (!__atomic_load_n (&native_ufs_readv_enabled, __ATOMIC_ACQUIRE) || count == 1) {
    for (uint32_t i = 0; i < count; ++i) {
      if (!native_ufs_store_read (runs[i].rel, runs[i].blocks, runs[i].dst)) return 0;
    }
    return 1;
  }

  // Split runs into <=128 KiB (32-block) sub-reads and issue up to 4 concurrently per batch.
  uint64_t lbas[kReadvSlots];
  uint32_t blks[kReadvSlots];
  void *dsts[kReadvSlots];
  uint32_t n = 0;
  const uint32_t maxChunk = kReadvSlotDataBytes / 4096U;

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
      if (n == kReadvSlots) {
        if (hostRead4kBatch (0, lbas, blks, dsts, n) != kIOReturnSuccess) {
          // Fallback once serially before failing if batch setup had transient NO_MEMORY.
          for (uint32_t j = 0; j < n; ++j) {
            if (!native_ufs_store_read (lbas[j] - gStoreRegionFirst, blks[j], dsts[j])) return 0;
          }
        }
        n = 0;
      }
      rel += chunk;
      dst += chunk * 4096ULL;
      rem -= chunk;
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
              "--cflags", shlex.join(flags), "--no-expect-sha256", "--output-dir", output])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headers", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.headers.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()

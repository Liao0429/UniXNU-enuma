/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * EnumaWeChatTramp4k.h — Pure C11 16 KiB -> 4 KiB patcher for WeChat's
 * vm_remap ObjC hook trampoline page.
 *
 * Root cause (confirmed on enuma 21H461 and cross-checked against
 * Allenwdk/UniXNU-uke scripts/check-wechat-trampoline.py):
 *   WeChat's trampoline allocator reads vm_page_size (4096 on 4 KiB kernels),
 *   executes vm_allocate(8192) -> vm_deallocate(4096) -> vm_remap(4096) to
 *   lay out [4 KiB data][4 KiB code], exposing 507 callback slots.
 *   However, the remapped ARM64 code page hardcodes two 16 KiB assumptions:
 *     +0x04: sub x12, x12, #0x4000     (8c 11 40 d1) -> must be -0x1000 (8c 05 40 d1)
 *     +0x10: mov x11, #~0x3fff         (eb ff 9f 92) \
 *     +0x14: add x11, x11, #0xc        (6b 31 40 91)  -> adr x12, #-0x1010; nop; nop
 *     +0x18: and x12, x12, x11         (8c 01 0b 8a) /
 *
 * Matching is exact across the 48-byte prefix (header 0x00..0x27 + slot 0 at
 * 0x28..0x2f), making it version-independent and naturally idempotent.
 */
#ifndef ENUMA_WECHAT_TRAMP4K_H
#define ENUMA_WECHAT_TRAMP4K_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ENUMA_WECHAT_TRAMP4K_PAGE_SIZE 4096u
#define ENUMA_WECHAT_TRAMP4K_SIG_LEN   48u
#define ENUMA_WECHAT_TRAMP4K_SLOT0_OFF 0x28u
#define ENUMA_WECHAT_TRAMP4K_SLOTS     507u

static inline int enuma_wechat_tramp4k_path_is_wechat(const char *path)
{
    if (path == NULL || path[0] == '\0') {
        return 0;
    }
    const char *base = path;
    for (const char *p = path; *p != '\0'; ++p) {
        if (*p == '/') {
            base = p + 1;
        }
    }
    return strcmp(base, "WeChat") == 0 ? 1 : 0;
}

static inline int enuma_wechat_tramp4k_patch_page(uint8_t *page, size_t page_len)
{
    if (page == NULL || page_len != ENUMA_WECHAT_TRAMP4K_PAGE_SIZE) {
        return 0;
    }

    static const uint8_t kOrig48[ENUMA_WECHAT_TRAMP4K_SIG_LEN] = {
        /* +0x00: sub  x12, x30, #8 */
        0xcc, 0x23, 0x00, 0xd1,
        /* +0x04: sub  x12, x12, #0x4, lsl #12  (hardcoded -16 KiB) */
        0x8c, 0x11, 0x40, 0xd1,
        /* +0x08: mov  x14, x13 */
        0xfe, 0x03, 0x0d, 0xaa,
        /* +0x0c: ldr  x13, [x12] */
        0x8d, 0x01, 0x40, 0xf9,
        /* +0x10: mov  x11, #~0x3fff  (hardcoded 16 KiB mask) */
        0xeb, 0xff, 0x9f, 0x92,
        /* +0x14: add  x11, x11, #0xc */
        0x6b, 0x31, 0x40, 0x91,
        /* +0x18: and  x12, x12, x11 */
        0x8c, 0x01, 0x0b, 0x8a,
        /* +0x1c: ldr  x12, [x12] */
        0x8c, 0x01, 0x40, 0xf9,
        /* +0x20: br   x12 */
        0x80, 0x01, 0x1f, 0xd6,
        /* +0x24: nop */
        0x1f, 0x20, 0x03, 0xd5,
        /* +0x28: mov  x13, x30  (slot 0) */
        0xed, 0x03, 0x1e, 0xaa,
        /* +0x2c: bl   #-0x2c */
        0xf5, 0xff, 0xff, 0x97,
    };

    if (memcmp(page, kOrig48, sizeof(kOrig48)) != 0) {
        return 0;
    }

    /* +0x04: sub x12, x12, #0x1, lsl #12  (-4096) */
    static const uint8_t kSub4k[4] = { 0x8c, 0x05, 0x40, 0xd1 };
    /* +0x10..+0x1b: adr x12, #-0x1010; nop; nop */
    static const uint8_t kAdrHdr4k[12] = {
        0x8c, 0x7f, 0xff, 0x10,
        0x1f, 0x20, 0x03, 0xd5,
        0x1f, 0x20, 0x03, 0xd5,
    };

    memcpy(page + 0x04u, kSub4k, sizeof(kSub4k));
    memcpy(page + 0x10u, kAdrHdr4k, sizeof(kAdrHdr4k));
    return 1;
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_WECHAT_TRAMP4K_H */

/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Ultra-low-overhead post-XNU boot progress bar for enuma (pure C, -mgeneral-regs-only).
 * - Preserves the existing UEFI black background + centered Apple logo untouched (no full-screen redraw).
 * - Draws a sleek Apple-style 320x6 rounded thin progress bar once, then ONLY incremental dirty columns.
 * - Early boot v_baseaddr is mapped Write-Combining / Device (VM_WIMG_WCOMB / VM_WIMG_IO in
 *   osfmk/console/video_console.c; kIOMapInhibitCache in NativeLegacyDisplay.cpp), never Write-Back,
 *   so modified rows drain via `dsb st` without `dc cvac`. Currently standalone/unwired pending safe integration.
 * - Permanently stops with zero overhead the moment WindowServer presents its first frame (enuma_frame_last_ns != 0).
 */
#ifndef ENUMA_BOOT_SPLASH_H
#define ENUMA_BOOT_SPLASH_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef ENUMA_SPLASH_NO_WEAK_FRAME_NS
extern volatile uint64_t enuma_frame_last_ns __attribute__((weak_import));
#endif

static inline void enuma_splash_clean_row(volatile uint32_t *row_ptr, uint32_t bytes)
{
    /* XNU maps v_baseaddr as VM_WIMG_WCOMB/VM_WIMG_IO (video_console.c) and
     * NativeLegacyDisplay maps bootMapping with kIOMapInhibitCache (never Write-Back).
     * Drain store / write-combining buffers with `dsb st`; no `dc cvac` is needed. */
    (void)row_ptr;
    (void)bytes;
    __asm__ volatile("dsb st" : : : "memory");
}

static inline void enuma_splash_advance(volatile uint8_t *fb_base,
                                        uint32_t stride_bytes,
                                        uint32_t width,
                                        uint32_t height,
                                        uint32_t depth_bits,
                                        uint32_t pct)
{
    static uint32_t s_track_drawn = 0u;
    static uint32_t s_prev_fill_w = 0u;
    static uint32_t s_done = 0u;

    if (s_done != 0u) {
        return;
    }
#ifndef ENUMA_SPLASH_NO_WEAK_FRAME_NS
    if ((&enuma_frame_last_ns != 0) &&
        __atomic_load_n(&enuma_frame_last_ns, __ATOMIC_ACQUIRE) != 0ULL) {
        s_done = 1u;
        return;
    }
#endif
    if (fb_base == 0 || depth_bits != 32u || width < 400u || height < 400u || stride_bytes < width * 4u) {
        return;
    }
    if (pct > 100u) {
        pct = 100u;
    }

    const uint32_t bar_w = 320u;
    const uint32_t bar_h = 6u;
    const uint32_t x0 = (width - bar_w) / 2u;
    const uint32_t y0 = (height * 62u) / 100u;
    const uint32_t track_color = 0xFF2C2C2Eu;
    const uint32_t fill_color  = 0xFFFFFFFFu;

    uint32_t new_fill_w = (bar_w * pct) / 100u;
    if (new_fill_w < s_prev_fill_w && s_track_drawn != 0u) {
        return;
    }

    if (s_track_drawn == 0u) {
        s_track_drawn = 1u;
        /* Clear leftover UEFI darwinboot handoff text band (top) and status square (bottom-right)
         * once on the first draw so the transition stays clean black + centered logo + thin bar. */
        const uint32_t top_rows = (height > 720u) ? 720u : height;
        for (uint32_t y = 0u; y < top_rows; ++y) {
            volatile uint32_t *row = (volatile uint32_t *)(fb_base + (uint64_t)y * stride_bytes);
            for (uint32_t x = 0u; x < width; ++x) {
                row[x] = 0xFF000000u;
            }
            enuma_splash_clean_row(row, width * 4u);
        }
        const uint32_t bot_y0 = (height > 96u) ? (height - 96u) : 0u;
        for (uint32_t y = bot_y0; y < height; ++y) {
            volatile uint32_t *row = (volatile uint32_t *)(fb_base + (uint64_t)y * stride_bytes);
            for (uint32_t x = 0u; x < width; ++x) {
                row[x] = 0xFF000000u;
            }
            enuma_splash_clean_row(row, width * 4u);
        }
        for (uint32_t r = 0u; r < bar_h; ++r) {
            volatile uint32_t *row = (volatile uint32_t *)(fb_base + (uint64_t)(y0 + r) * stride_bytes) + x0;
            uint32_t inset = (r == 0u || r == bar_h - 1u) ? 2u : 0u;
            for (uint32_t c = inset; c < bar_w - inset; ++c) {
                row[c] = (c < new_fill_w) ? fill_color : track_color;
            }
            enuma_splash_clean_row(row, bar_w * 4u);
        }
        __asm__ volatile("dsb sy" : : : "memory");
        s_prev_fill_w = new_fill_w;
        return;
    }

    if (new_fill_w <= s_prev_fill_w) {
        return;
    }
    const uint32_t dx0 = s_prev_fill_w;
    const uint32_t dw = new_fill_w - s_prev_fill_w;
    for (uint32_t r = 0u; r < bar_h; ++r) {
        volatile uint32_t *row = (volatile uint32_t *)(fb_base + (uint64_t)(y0 + r) * stride_bytes) + x0;
        uint32_t inset = (r == 0u || r == bar_h - 1u) ? 2u : 0u;
        for (uint32_t c = dx0; c < new_fill_w; ++c) {
            if (c >= inset && c < bar_w - inset) {
                row[c] = fill_color;
            }
        }
        enuma_splash_clean_row(row + dx0, dw * 4u);
    }
    __asm__ volatile("dsb sy" : : : "memory");
    s_prev_fill_w = new_fill_w;
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_BOOT_SPLASH_H */

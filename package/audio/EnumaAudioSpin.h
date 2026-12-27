/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * EnumaAudioSpin.h — Pure C11 8-speaker 4-way stereo channel rotation (audio_spin)
 * with click-free 480-frame (10 ms @ 48 kHz) integer linear crossfade for enuma.
 *
 * Adapted from nx789j-hakios-ios26 hakios_dada_audio.c Wave-63 audio_spin concept.
 *
 * TDM slot layout (Cs35l41Amp.c enuma_cs35l41_board_table[8]):
 *   slot 0: BRH (Bottom-Right Tweeter)  slot 4: TRH (Top-Right Tweeter)
 *   slot 1: BLH (Bottom-Left Tweeter)   slot 5: TLH (Top-Left Tweeter)
 *   slot 2: BRL (Bottom-Right Woofer)   slot 6: TLL (Top-Left Woofer)
 *   slot 3: BLL (Bottom-Left Woofer)    slot 7: TRL (Top-Right Woofer)
 *
 * right_mask bit s: 0 = Left (L), 1 = Right (R)
 *   orient 1 (Portrait, top up):          0x95 (L: BLH,BLL,TLH,TLL / R: BRH,BRL,TRH,TRL)
 *   orient 2 (Portrait upside-down):      0x6A (L: BRH,BRL,TRH,TRL / R: BLH,BLL,TLH,TLL)
 *   orient 3 (Landscape left, top left):  0x0F (L: TRH,TLH,TLL,TRL / R: BRH,BLH,BRL,BLL)
 *   orient 4 (Landscape right, USB left): 0xF0 (L: BRH,BLH,BRL,BLL / R: TRH,TLH,TLL,TRL)
 */
#ifndef ENUMA_AUDIO_SPIN_H
#define ENUMA_AUDIO_SPIN_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ENUMA_AUDIO_SPIN_XFADE_FRAMES 480u
#define ENUMA_AUDIO_SPIN_TWEETER_MASK 0x33u /* slots 0,1,4,5 */
#define ENUMA_AUDIO_SPIN_WOOFER_MASK  0xCCu /* slots 2,3,6,7 */

struct enuma_audio_spin_state {
    uint32_t spin_mode;    /* 0=legacy 0xF0, 1=auto 4-way, 2=auto + swap 1<->2 */
    uint32_t eff_orient;   /* latched cardinal orient 1..4 */
    uint32_t right_mask;   /* active target right_mask */
    uint32_t prev_mask;    /* previous mask during crossfade */
    uint32_t xfade_rem;    /* remaining crossfade frames (0..480) */
    uint32_t switches;     /* number of mask transitions */
    uint32_t xfade_count;  /* number of crossfade starts */
};

static inline uint32_t enuma_audio_spin_right_mask(uint32_t orient, uint32_t spin_mode)
{
    if (spin_mode == 0u) {
        return 0xF0u;
    }
    if (spin_mode == 2u) {
        if (orient == 1u) return 0x6Au;
        if (orient == 2u) return 0x95u;
    }
    switch (orient) {
    case 1u:  return 0x95u;
    case 2u:  return 0x6Au;
    case 3u:  return 0x0Fu;
    case 4u:  return 0xF0u;
    default:  return 0x95u;
    }
}

static inline void enuma_audio_spin_init(struct enuma_audio_spin_state *st, uint32_t spin_mode)
{
    if (!st) return;
    st->spin_mode = (spin_mode <= 2u) ? spin_mode : 1u;
    st->eff_orient = (st->spin_mode == 0u) ? 4u : 1u;
    st->right_mask = enuma_audio_spin_right_mask(st->eff_orient, st->spin_mode);
    st->prev_mask = st->right_mask;
    st->xfade_rem = 0u;
    st->switches = 0u;
    st->xfade_count = 0u;
}

static inline void enuma_audio_spin_update_orient(struct enuma_audio_spin_state *st, uint32_t raw_orient)
{
    if (!st) return;
    uint32_t card = raw_orient & 0xFu;
    if (st->spin_mode == 0u || card < 1u || card > 4u) {
        return; /* Latch previous valid cardinal orientation on 0/5/6/invalid. */
    }
    uint32_t next_mask = enuma_audio_spin_right_mask(card, st->spin_mode);
    st->eff_orient = card;
    if (next_mask != st->right_mask) {
        st->prev_mask = st->right_mask;
        st->right_mask = next_mask;
        st->xfade_rem = ENUMA_AUDIO_SPIN_XFADE_FRAMES;
        st->switches++;
        st->xfade_count++;
    }
}

static inline void enuma_audio_spin_pack_tdm8(struct enuma_audio_spin_state *st,
                                              int16_t wl, int16_t wr,
                                              int16_t yl, int16_t yr,
                                              int16_t out8[8])
{
    uint32_t new_m = st->right_mask;
    if (st->xfade_rem == 0u) {
        for (uint32_t s = 0u; s < 8u; ++s) {
            int is_tw = ((ENUMA_AUDIO_SPIN_TWEETER_MASK >> s) & 1u) != 0u;
            int is_r  = ((new_m >> s) & 1u) != 0u;
            out8[s] = is_tw ? (is_r ? yr : yl) : (is_r ? wr : wl);
        }
        return;
    }

    uint32_t old_m = st->prev_mask;
    int32_t rem = (int32_t)st->xfade_rem;
    int32_t cur = (int32_t)ENUMA_AUDIO_SPIN_XFADE_FRAMES - rem;
    for (uint32_t s = 0u; s < 8u; ++s) {
        int is_tw = ((ENUMA_AUDIO_SPIN_TWEETER_MASK >> s) & 1u) != 0u;
        int new_r = ((new_m >> s) & 1u) != 0u;
        int old_r = ((old_m >> s) & 1u) != 0u;
        int32_t nval = is_tw ? (new_r ? yr : yl) : (new_r ? wr : wl);
        if (new_r == old_r) {
            out8[s] = (int16_t)nval;
        } else {
            int32_t oval = is_tw ? (old_r ? yr : yl) : (old_r ? wr : wl);
            int32_t mixed = (oval * rem + nval * cur) / (int32_t)ENUMA_AUDIO_SPIN_XFADE_FRAMES;
            if (mixed > 32767) mixed = 32767;
            else if (mixed < -32768) mixed = -32768;
            out8[s] = (int16_t)mixed;
        }
    }
    st->xfade_rem--;
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_AUDIO_SPIN_H */

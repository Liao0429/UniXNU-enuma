/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "EnumaWeChatTramp4k.h"

static void fill_template(uint8_t page[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE])
{
    memset(page, 0xA5, ENUMA_WECHAT_TRAMP4K_PAGE_SIZE);
    static const uint8_t kOrig48[ENUMA_WECHAT_TRAMP4K_SIG_LEN] = {
        0xcc, 0x23, 0x00, 0xd1,
        0x8c, 0x11, 0x40, 0xd1,
        0xfe, 0x03, 0x0d, 0xaa,
        0x8d, 0x01, 0x40, 0xf9,
        0xeb, 0xff, 0x9f, 0x92,
        0x6b, 0x31, 0x40, 0x91,
        0x8c, 0x01, 0x0b, 0x8a,
        0x8c, 0x01, 0x40, 0xf9,
        0x80, 0x01, 0x1f, 0xd6,
        0x1f, 0x20, 0x03, 0xd5,
        0xed, 0x03, 0x1e, 0xaa,
        0xf5, 0xff, 0xff, 0x97,
    };
    memcpy(page, kOrig48, sizeof(kOrig48));
}

static uint32_t read_u32_le(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void test_patch_and_idempotent(void)
{
    uint8_t orig[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    uint8_t buf[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    fill_template(orig);
    memcpy(buf, orig, sizeof(buf));

    assert(enuma_wechat_tramp4k_patch_page(buf, sizeof(buf)) == 1);

    static const uint8_t kSub4k[4] = { 0x8c, 0x05, 0x40, 0xd1 };
    static const uint8_t kAdrHdr4k[12] = {
        0x8c, 0x7f, 0xff, 0x10,
        0x1f, 0x20, 0x03, 0xd5,
        0x1f, 0x20, 0x03, 0xd5,
    };
    assert(memcmp(buf + 0x04u, kSub4k, sizeof(kSub4k)) == 0);
    assert(memcmp(buf + 0x10u, kAdrHdr4k, sizeof(kAdrHdr4k)) == 0);

    /* Ensure all unrelated bytes are untouched */
    assert(memcmp(buf, orig, 0x04u) == 0);
    assert(memcmp(buf + 0x08u, orig + 0x08u, 0x08u) == 0);
    assert(memcmp(buf + 0x1cu, orig + 0x1cu, sizeof(buf) - 0x1cu) == 0);

    /* Idempotent: already-patched page returns 0 */
    uint8_t patched_copy[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    memcpy(patched_copy, buf, sizeof(buf));
    assert(enuma_wechat_tramp4k_patch_page(buf, sizeof(buf)) == 0);
    assert(memcmp(buf, patched_copy, sizeof(buf)) == 0);

    printf("PASS: test_patch_and_idempotent\n");
}

static void test_negative_cases(void)
{
    uint8_t orig[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    uint8_t buf[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    fill_template(orig);

    assert(enuma_wechat_tramp4k_patch_page(NULL, ENUMA_WECHAT_TRAMP4K_PAGE_SIZE) == 0);
    assert(enuma_wechat_tramp4k_patch_page(orig, 0u) == 0);
    assert(enuma_wechat_tramp4k_patch_page(orig, 4095u) == 0);
    assert(enuma_wechat_tramp4k_patch_page(orig, 16384u) == 0);

    /* Single-bit flip at every byte in the 48-byte signature must fail closed */
    for (size_t i = 0u; i < ENUMA_WECHAT_TRAMP4K_SIG_LEN; ++i) {
        memcpy(buf, orig, sizeof(buf));
        buf[i] ^= 0x01u;
        uint8_t expected[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
        memcpy(expected, buf, sizeof(buf));
        assert(enuma_wechat_tramp4k_patch_page(buf, sizeof(buf)) == 0);
        assert(memcmp(buf, expected, sizeof(buf)) == 0);
    }

    printf("PASS: test_negative_cases\n");
}

static void test_arm64_decode_all_phases_and_slots(void)
{
    uint8_t buf[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    fill_template(buf);
    assert(enuma_wechat_tramp4k_patch_page(buf, sizeof(buf)) == 1);

    /* Decode +0x04: SUB (immediate) 64-bit, sh=1 (lsl #12) */
    uint32_t insn_sub = read_u32_le(buf + 0x04u);
    assert((insn_sub & 0xFFE00000u) == 0xD1400000u);
    uint32_t rd_sub = insn_sub & 0x1Fu;
    uint32_t rn_sub = (insn_sub >> 5) & 0x1Fu;
    uint32_t imm12 = (insn_sub >> 10) & 0xFFFu;
    assert(rd_sub == 12u && rn_sub == 12u && (imm12 << 12) == 0x1000u);
    int64_t sub_delta = -(int64_t)(imm12 << 12);

    /* Decode +0x10: ADR X12, imm */
    uint32_t insn_adr = read_u32_le(buf + 0x10u);
    assert((insn_adr & 0x9F00001Fu) == 0x1000000Cu);
    uint32_t immlo = (insn_adr >> 29) & 0x3u;
    uint32_t immhi = (insn_adr >> 5) & 0x7FFFFu;
    uint32_t raw21 = (immhi << 2) | immlo;
    int64_t adr_imm = (raw21 & (1u << 20)) ? ((int64_t)raw21 - (1LL << 21)) : (int64_t)raw21;
    assert(adr_imm == -0x1010LL);

    /* Verify NOPs at +0x14 and +0x18 */
    assert(read_u32_le(buf + 0x14u) == 0xD503201Fu);
    assert(read_u32_le(buf + 0x18u) == 0xD503201Fu);

    /* Verify all 4 alignment phases relative to 16 KiB and all 507 callback slots */
    static const uint64_t kPhases[4] = { 0x0000ULL, 0x1000ULL, 0x2000ULL, 0x3000ULL };
    for (size_t p = 0u; p < 4u; ++p) {
        uint64_t data_page = 0x100000000ULL + kPhases[p];
        uint64_t text_page = data_page + 0x1000ULL;

        /* Header address computation at +0x10 */
        uint64_t hdr_addr = (uint64_t)((int64_t)(text_page + 0x10ULL) + adr_imm);
        assert(hdr_addr == data_page);

        for (uint32_t s = 0u; s < ENUMA_WECHAT_TRAMP4K_SLOTS; ++s) {
            uint64_t slot_off = ENUMA_WECHAT_TRAMP4K_SLOT0_OFF + (uint64_t)s * 8ULL;
            assert(slot_off + 8ULL <= ENUMA_WECHAT_TRAMP4K_PAGE_SIZE);
            uint64_t lr = text_page + slot_off + 8ULL;
            uint64_t slot_data_addr = (uint64_t)((int64_t)(lr - 8ULL) + sub_delta);
            assert(slot_data_addr == data_page + slot_off);
        }
    }

    printf("PASS: test_arm64_decode_all_phases_and_slots\n");
}

static void test_path_matching(void)
{
    assert(enuma_wechat_tramp4k_path_is_wechat("WeChat") == 1);
    assert(enuma_wechat_tramp4k_path_is_wechat(
        "/private/var/containers/Bundle/Application/1234/WeChat.app/WeChat") == 1);
    assert(enuma_wechat_tramp4k_path_is_wechat(
        "/private/var/containers/Bundle/Application/1234/WeChat.app/Frameworks/Foo.framework/Foo") == 0);
    assert(enuma_wechat_tramp4k_path_is_wechat(
        "/private/var/containers/Bundle/Application/1234/WeChat.app/PlugIns/WeChatNotificationServiceExtension") == 0);
    assert(enuma_wechat_tramp4k_path_is_wechat(NULL) == 0);
    assert(enuma_wechat_tramp4k_path_is_wechat("") == 0);
    assert(enuma_wechat_tramp4k_path_is_wechat("/") == 0);
    assert(enuma_wechat_tramp4k_path_is_wechat("/WeChat/") == 0);

    printf("PASS: test_path_matching\n");
}

static void test_ciphertext_vs_plaintext(void)
{
    uint8_t cipher[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    uint8_t plain[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    for (size_t i = 0u; i < sizeof(cipher); ++i) {
        cipher[i] = (uint8_t)((i * 37u + 13u) & 0xFFu);
    }
    uint8_t cipher_copy[ENUMA_WECHAT_TRAMP4K_PAGE_SIZE];
    memcpy(cipher_copy, cipher, sizeof(cipher));

    /* Ciphertext seen in cs_text_fixup_page must fail closed and stay untouched */
    assert(enuma_wechat_tramp4k_patch_page(cipher, sizeof(cipher)) == 0);
    assert(memcmp(cipher, cipher_copy, sizeof(cipher)) == 0);

    /* Decrypted plaintext dst_vaddr in hakios_fp_page_decrypt must be patched */
    fill_template(plain);
    assert(enuma_wechat_tramp4k_patch_page(plain, sizeof(plain)) == 1);
    assert(plain[0x05u] == 0x05u);
    assert(plain[0x10u] == 0x8cu && plain[0x13u] == 0x10u);

    printf("PASS: test_ciphertext_vs_plaintext\n");
}

int main(void)
{
    test_patch_and_idempotent();
    test_negative_cases();
    test_arm64_decode_all_phases_and_slots();
    test_path_matching();
    test_ciphertext_vs_plaintext();
    printf("ALL WECHAT TRAMP4K TESTS PASS\n");
    return 0;
}

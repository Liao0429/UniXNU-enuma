// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host ASan+UBSan unit test for SM8250-AC Venus core HFI Gen1 helpers & queue rings.
#include "EnumaVenusCore.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(void)
{
    struct enuma_venus_ctx ctx;
    enuma_venus_init_ctx(&ctx);
    assert(ctx.state == ENUMA_VENUS_OFF);
    assert(ctx.pas_id == 0x09u);
    assert(ctx.core_hz == 200000000u);
    assert(ctx.ahb_hz == 200000000u);

    uint8_t buf[32];
    size_t len = 0u;
    assert(enuma_venus_encode_sys_init(buf, 8u, ENUMA_HFI_ARCH_TYPE_V5, &len) == -1);
    assert(enuma_venus_encode_sys_init(buf, sizeof(buf), ENUMA_HFI_ARCH_TYPE_V5, &len) == 0);
    assert(len == ENUMA_HFI_SYS_INIT_PKT_BYTES);

    assert(enuma_venus_encode_sys_get_property(buf, 8u, ENUMA_HFI_PROP_SYS_IMAGE_VERSION, &len) == -1);
    assert(enuma_venus_encode_sys_get_property(buf, sizeof(buf), ENUMA_HFI_PROP_SYS_IMAGE_VERSION, &len) == 0);
    assert(len == ENUMA_HFI_SYS_GET_PROP_PKT_BYTES);

    /* Craft valid SYS_INIT_DONE response */
    uint8_t resp[16];
    memset(resp, 0, sizeof(resp));
    resp[0] = 16u; /* size */
    resp[4] = 0x01u; resp[5] = 0x00u; resp[6] = 0x02u; resp[7] = 0x00u; /* ENUMA_HFI_MSG_SYS_INIT_DONE */
    uint32_t err_type = 0xFFFFFFFFu;
    assert(enuma_venus_parse_sys_init_done(resp, sizeof(resp), &err_type) == 0);
    assert(err_type == 0u);

    /* Bad error code */
    resp[8] = 5u;
    assert(enuma_venus_parse_sys_init_done(resp, sizeof(resp), &err_type) == -4);
    assert(err_type == 5u);

    /* Truncated / wrong type */
    assert(enuma_venus_parse_sys_init_done(resp, 8u, &err_type) == -1);
    resp[0] = 32u;
    assert(enuma_venus_parse_sys_init_done(resp, sizeof(resp), &err_type) == -2);

    /* Parse SYS_PROPERTY_INFO image version (0x0002000A) */
    uint8_t vpkt[40];
    memset(vpkt, 0, sizeof(vpkt));
    vpkt[0] = sizeof(vpkt);
    vpkt[4] = 0x0Au; vpkt[5] = 0x00u; vpkt[6] = 0x02u; vpkt[7] = 0x00u; /* PROPERTY_INFO */
    vpkt[8] = 1u;
    vpkt[12] = ENUMA_HFI_PROP_SYS_IMAGE_VERSION;
    memcpy(vpkt + 16, "VIDEO.VE.5.4-00012", 18);
    char ver[64];
    assert(enuma_venus_parse_sys_image_version(vpkt, sizeof(vpkt), ver, sizeof(ver)) == 0);
    assert(strcmp(ver, "VIDEO.VE.5.4-00012") == 0);

    /* Session lifecycle encoders + CRC32 */
    uint8_t spkt[64];
    size_t slen = 0u;
    assert(enuma_venus_encode_session_init(spkt, 8u, 1u, ENUMA_HFI_SESSION_TYPE_DEC,
                                           ENUMA_HFI_VIDEO_CODEC_H264, &slen) == -1);
    assert(enuma_venus_encode_session_init(spkt, sizeof(spkt), 1u, ENUMA_HFI_SESSION_TYPE_DEC,
                                           ENUMA_HFI_VIDEO_CODEC_H264, &slen) == 0);
    assert(slen == ENUMA_HFI_SESSION_INIT_PKT_BYTES);
    assert(enuma_venus_encode_session_cmd(spkt, sizeof(spkt), ENUMA_HFI_CMD_SESSION_START, 1u, &slen) == 0);
    assert(slen == ENUMA_HFI_SESSION_CMD_PKT_BYTES);
    assert(enuma_venus_encode_etb(spkt, sizeof(spkt), 1u, 0x80000000u, 65536u, 1695u, 7u, 1u, &slen) == 0);
    assert(slen == ENUMA_HFI_SESSION_ETB_PKT_BYTES);
    assert(enuma_venus_encode_ftb(spkt, sizeof(spkt), 1u, 0x80100000u, 131072u, 9u, &slen) == 0);
    assert(slen == ENUMA_HFI_SESSION_FTB_PKT_BYTES);
    assert(enuma_venus_crc32((const uint8_t *)"123456789", 9u) == 0xCBF43926u);

    /* Firmware bounds checks */
    assert(enuma_venus_validate_fw_bounds(0u, 1024u) == -1);
    assert(enuma_venus_validate_fw_bounds(32u, 1024u) == -2);
    assert(enuma_venus_validate_fw_bounds(2048u, 1024u) == -1);
    assert(enuma_venus_validate_fw_bounds(942752u, ENUMA_VENUS_PIL_SIZE) == 0);

    /* HFI Gen1 shared-memory queue table & wrap-around ring test */
    uint8_t *qmem = (uint8_t *)malloc(ENUMA_HFI_TOTAL_MEM_BYTES);
    assert(qmem != NULL);
    assert(enuma_hfi_init_queue_table(qmem, 1024u, 0x25800000u) == -1);
    assert(enuma_hfi_init_queue_table(qmem, ENUMA_HFI_TOTAL_MEM_BYTES, 0x25800000u) == 0);

    struct enuma_hfi_queue_header *qh = enuma_hfi_get_qhdr(qmem, ENUMA_HFI_IFACEQ_CMD_IDX);
    assert(qh != NULL && qh->q_size == ENUMA_HFI_IFACEQ_QUEUE_SIZE / 4u);
    assert(qh->start_addr == 0x25800000u + ENUMA_HFI_QUEUE_TABLE_BYTES);

    /* Force wrap-around near end of queue */
    uint32_t q_words = qh->q_size;
    qh->read_idx = q_words - 2u;
    qh->write_idx = q_words - 2u;

    uint8_t tx_pkt[16];
    size_t tx_len = 0u;
    assert(enuma_venus_encode_sys_get_property(tx_pkt, sizeof(tx_pkt),
                                               ENUMA_HFI_PROP_SYS_IMAGE_VERSION, &tx_len) == 0);
    assert(enuma_hfi_queue_write(qmem, ENUMA_HFI_IFACEQ_CMD_IDX, tx_pkt, tx_len) == 0);
    assert(qh->write_idx == 2u); /* wrapped past end */

    uint8_t rx_pkt[32];
    size_t rx_len = 0u;
    assert(enuma_hfi_queue_read(qmem, ENUMA_HFI_IFACEQ_CMD_IDX, rx_pkt, sizeof(rx_pkt), &rx_len) == 0);
    assert(rx_len == tx_len);
    assert(memcmp(rx_pkt, tx_pkt, tx_len) == 0);
    assert(enuma_hfi_queue_read(qmem, ENUMA_HFI_IFACEQ_CMD_IDX, rx_pkt, sizeof(rx_pkt), &rx_len) == 1);

    /* Invalid alignment rejected */
    assert(enuma_hfi_queue_write(qmem, ENUMA_HFI_IFACEQ_CMD_IDX, tx_pkt, 13u) == -1);

    free(qmem);
    printf("ALL VENUS CORE UNIT TESTS PASSED\n");
    return 0;
}

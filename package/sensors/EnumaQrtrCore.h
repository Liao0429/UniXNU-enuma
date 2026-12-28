/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Copyright (c) 2026, UniXNU contributors. All rights reserved.
 *
 * Pure-C, allocation-free QRTR v1 + QMI + Qualcomm SEE (SNS Client API)
 * Protobuf encoder/decoder + orientation filter for Xiaomi Pad 5 Pro 5G
 * (enuma, SM8250-AC) SLPI sensor bring-up.
 *
 * Adapted from Denis0x00-UniXNU-j716f/package/sensors/J716fQrtrCore.{h,c} @ bb3e147
 * and cross-checked against shinyquagsire23-UniXNU-pdx203/package/Pdx203Sensors.cpp @ 3983e71.
 * Host-testable under ASan/UBSan with zero IOKit or OS dependencies.
 */
#ifndef ENUMA_QRTR_CORE_H
#define ENUMA_QRTR_CORE_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ---- QRTR v1 wire constants (Linux net/qrtr/qrtr.c) ---- */
#define ENUMA_QRTR_VERSION_1            1u
#define ENUMA_QRTR_HDR_BYTES            32u
#define ENUMA_QRTR_CTRL_BYTES           20u
#define ENUMA_QRTR_NODE_LOCAL           1u
#define ENUMA_QRTR_NODE_BCAST           0xFFFFFFFFu
#define ENUMA_QRTR_PORT_CTRL            0xFFFFFFFEu
#define ENUMA_QRTR_PORT_CLIENT_BASE     0x4001u

enum {
    ENUMA_QRTR_TYPE_DATA        = 1u,
    ENUMA_QRTR_TYPE_HELLO       = 2u,
    ENUMA_QRTR_TYPE_BYE         = 3u,
    ENUMA_QRTR_TYPE_NEW_SERVER  = 4u,
    ENUMA_QRTR_TYPE_DEL_SERVER  = 5u,
    ENUMA_QRTR_TYPE_DEL_CLIENT  = 6u,
    ENUMA_QRTR_TYPE_RESUME_TX   = 7u,
    ENUMA_QRTR_TYPE_EXIT        = 8u,
    ENUMA_QRTR_TYPE_PING        = 9u,
    ENUMA_QRTR_TYPE_NEW_LOOKUP  = 10u,
    ENUMA_QRTR_TYPE_DEL_LOOKUP  = 11u,
};

typedef struct {
    uint32_t version;
    uint32_t type;
    uint32_t src_node;
    uint32_t src_port;
    uint32_t confirm_rx;
    uint32_t size;
    uint32_t dst_node;
    uint32_t dst_port;
} EnumaQrtrHdr;

typedef struct {
    uint32_t service;
    uint32_t instance;
    uint32_t node;
    uint32_t port;
    uint8_t valid;
} EnumaQrtrService;

#define ENUMA_QRTR_MAX_SERVERS          32u
#define ENUMA_QRTR_MAX_LOOKUPS          16u

typedef struct {
    uint32_t local_node;
    uint32_t remote_node;
    uint8_t hello_rx;
    uint8_t hello_tx;
    uint32_t rx_packets;
    uint32_t tx_packets;
    uint32_t rx_ctrl;
    uint32_t rx_data;
    uint32_t rx_bad;
    uint32_t resume_tx_sent;
    uint32_t server_count;
    uint32_t lookup_count;
    EnumaQrtrService servers[ENUMA_QRTR_MAX_SERVERS];
    EnumaQrtrService lookups[ENUMA_QRTR_MAX_LOOKUPS];
} EnumaQrtrState;

typedef struct {
    EnumaQrtrHdr hdr;
    const uint8_t *payload;
    uint32_t payload_len;
    uint8_t need_resume_tx;
    uint8_t need_hello_reply;
} EnumaQrtrRx;

static inline uint16_t enuma_qr_rd16(const uint8_t *p) {
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static inline uint32_t enuma_qr_rd32(const uint8_t *p) {
    return (uint32_t)p[0]
         | ((uint32_t)p[1] << 8)
         | ((uint32_t)p[2] << 16)
         | ((uint32_t)p[3] << 24);
}

static inline uint64_t enuma_qr_rd64(const uint8_t *p) {
    return (uint64_t)enuma_qr_rd32(p) | ((uint64_t)enuma_qr_rd32(p + 4) << 32);
}

static inline void enuma_qr_wr16(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
}

static inline void enuma_qr_wr32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static inline void enuma_qr_wr64(uint8_t *p, uint64_t v) {
    enuma_qr_wr32(p, (uint32_t)(v & 0xFFFFFFFFu));
    enuma_qr_wr32(p + 4, (uint32_t)(v >> 32));
}

static inline void enuma_qrtr_init(EnumaQrtrState *st, uint32_t local_node) {
    if (!st) return;
    memset(st, 0, sizeof(*st));
    st->local_node = local_node ? local_node : ENUMA_QRTR_NODE_LOCAL;
    st->remote_node = ENUMA_QRTR_NODE_BCAST;
}

static inline uint32_t enuma_qrtr_write_hdr(uint8_t *out, size_t cap, const EnumaQrtrHdr *h) {
    if (!out || !h || cap < ENUMA_QRTR_HDR_BYTES) return 0u;
    enuma_qr_wr32(out + 0,  h->version);
    enuma_qr_wr32(out + 4,  h->type);
    enuma_qr_wr32(out + 8,  h->src_node);
    enuma_qr_wr32(out + 12, h->src_port);
    enuma_qr_wr32(out + 16, h->confirm_rx);
    enuma_qr_wr32(out + 20, h->size);
    enuma_qr_wr32(out + 24, h->dst_node);
    enuma_qr_wr32(out + 28, h->dst_port);
    return ENUMA_QRTR_HDR_BYTES;
}

static inline uint32_t enuma_qrtr_build_ctrl(uint8_t *out, size_t cap, uint32_t type,
                                             uint32_t src_node, uint32_t dst_node,
                                             uint32_t w0, uint32_t w1, uint32_t w2, uint32_t w3) {
    const uint32_t total = ENUMA_QRTR_HDR_BYTES + ENUMA_QRTR_CTRL_BYTES;
    if (!out || cap < total) return 0u;
    EnumaQrtrHdr h = {
        ENUMA_QRTR_VERSION_1,
        type,
        src_node,
        ENUMA_QRTR_PORT_CTRL,
        0u,
        ENUMA_QRTR_CTRL_BYTES,
        dst_node,
        ENUMA_QRTR_PORT_CTRL,
    };
    if (!enuma_qrtr_write_hdr(out, cap, &h)) return 0u;
    enuma_qr_wr32(out + 32, type);
    enuma_qr_wr32(out + 36, w0);
    enuma_qr_wr32(out + 40, w1);
    enuma_qr_wr32(out + 44, w2);
    enuma_qr_wr32(out + 48, w3);
    return total;
}

static inline uint32_t enuma_qrtr_build_hello(uint8_t *out, size_t cap, uint32_t src_node) {
    return enuma_qrtr_build_ctrl(out, cap, ENUMA_QRTR_TYPE_HELLO,
                                 src_node, ENUMA_QRTR_NODE_BCAST,
                                 0u, 0u, 0u, 0u);
}

static inline uint32_t enuma_qrtr_build_resume_tx_ports(uint8_t *out, size_t cap, uint32_t src_node,
                                                        uint32_t src_port, uint32_t dst_node, uint32_t dst_port,
                                                        uint32_t client_node, uint32_t client_port) {
    const uint32_t total = ENUMA_QRTR_HDR_BYTES + ENUMA_QRTR_CTRL_BYTES;
    if (!out || cap < total) return 0u;
    EnumaQrtrHdr h = {
        ENUMA_QRTR_VERSION_1,
        ENUMA_QRTR_TYPE_RESUME_TX,
        src_node,
        src_port,
        0u,
        ENUMA_QRTR_CTRL_BYTES,
        dst_node,
        dst_port,
    };
    if (!enuma_qrtr_write_hdr(out, cap, &h)) return 0u;
    enuma_qr_wr32(out + 32, ENUMA_QRTR_TYPE_RESUME_TX);
    enuma_qr_wr32(out + 36, client_node);
    enuma_qr_wr32(out + 40, client_port);
    enuma_qr_wr32(out + 44, 0u);
    enuma_qr_wr32(out + 48, 0u);
    return total;
}

static inline uint32_t enuma_qrtr_build_resume_tx(uint8_t *out, size_t cap, uint32_t src_node,
                                                  uint32_t dst_node, uint32_t client_node, uint32_t client_port) {
    return enuma_qrtr_build_resume_tx_ports(out, cap, src_node, client_port,
                                            dst_node, ENUMA_QRTR_PORT_CTRL,
                                            client_node, client_port);
}

static inline uint32_t enuma_qrtr_build_new_server(uint8_t *out, size_t cap, uint32_t src_node, uint32_t dst_node,
                                                   uint32_t service, uint32_t instance, uint32_t node, uint32_t port) {
    return enuma_qrtr_build_ctrl(out, cap, ENUMA_QRTR_TYPE_NEW_SERVER,
                                 src_node, dst_node,
                                 service, instance, node, port);
}

static inline uint32_t enuma_qrtr_build_data(uint8_t *out, size_t cap,
                                             uint32_t src_node, uint32_t src_port,
                                             uint32_t dst_node, uint32_t dst_port,
                                             uint32_t confirm_rx,
                                             const void *payload, uint32_t payload_len) {
    if (!out || (!payload && payload_len > 0u)) return 0u;
    if (payload_len > UINT32_MAX - 3u) return 0u;
    const uint32_t padded = (payload_len + 3u) & ~3u;
    if (padded > UINT32_MAX - ENUMA_QRTR_HDR_BYTES) return 0u;
    const uint32_t total = ENUMA_QRTR_HDR_BYTES + padded;
    if (cap < total) return 0u;

    EnumaQrtrHdr h = {
        ENUMA_QRTR_VERSION_1,
        ENUMA_QRTR_TYPE_DATA,
        src_node,
        src_port,
        confirm_rx ? 1u : 0u,
        payload_len,
        dst_node,
        dst_port,
    };
    if (!enuma_qrtr_write_hdr(out, cap, &h)) return 0u;
    if (payload_len > 0u) memcpy(out + ENUMA_QRTR_HDR_BYTES, payload, payload_len);
    if (padded > payload_len) {
        memset(out + ENUMA_QRTR_HDR_BYTES + payload_len, 0, padded - payload_len);
    }
    return total;
}

static inline void enuma_qrtr_record_service(EnumaQrtrService *arr, uint32_t max_n, uint32_t *count,
                                             uint32_t svc, uint32_t inst, uint32_t node, uint32_t port) {
    for (uint32_t i = 0; i < max_n; ++i) {
        if (arr[i].valid && arr[i].service == svc && arr[i].node == node && arr[i].port == port) {
            arr[i].instance = inst;
            return;
        }
    }
    for (uint32_t i = 0; i < max_n; ++i) {
        if (!arr[i].valid) {
            arr[i].service = svc;
            arr[i].instance = inst;
            arr[i].node = node;
            arr[i].port = port;
            arr[i].valid = 1u;
            ++(*count);
            return;
        }
    }
}

static inline void enuma_qrtr_remove_service(EnumaQrtrService *arr, uint32_t max_n, uint32_t *count,
                                             uint32_t svc, uint32_t node, uint32_t port) {
    for (uint32_t i = 0; i < max_n; ++i) {
        if (arr[i].valid && arr[i].service == svc && arr[i].node == node && arr[i].port == port) {
            arr[i].valid = 0u;
            if (*count > 0u) --(*count);
            return;
        }
    }
}

static inline int enuma_qrtr_ingest(EnumaQrtrState *st, const uint8_t *buf, uint32_t len, EnumaQrtrRx *out) {
    if (!st || !buf || !out) return -22;
    memset(out, 0, sizeof(*out));
    if (len < ENUMA_QRTR_HDR_BYTES) {
        ++st->rx_bad;
        return -71;
    }

    EnumaQrtrHdr *h = &out->hdr;
    h->version    = enuma_qr_rd32(buf + 0);
    h->type       = enuma_qr_rd32(buf + 4);
    h->src_node   = enuma_qr_rd32(buf + 8);
    h->src_port   = enuma_qr_rd32(buf + 12);
    h->confirm_rx = enuma_qr_rd32(buf + 16);
    h->size       = enuma_qr_rd32(buf + 20);
    h->dst_node   = enuma_qr_rd32(buf + 24);
    h->dst_port   = enuma_qr_rd32(buf + 28);

    if (h->version != ENUMA_QRTR_VERSION_1 || h->size > (len - ENUMA_QRTR_HDR_BYTES)) {
        ++st->rx_bad;
        return -71;
    }

    ++st->rx_packets;
    out->payload = buf + ENUMA_QRTR_HDR_BYTES;
    out->payload_len = h->size;
    if (h->src_node != 0u && h->src_node != ENUMA_QRTR_NODE_BCAST && h->src_node != st->local_node) {
        st->remote_node = h->src_node;
    }
    if (h->confirm_rx && h->type == ENUMA_QRTR_TYPE_DATA) {
        out->need_resume_tx = 1u;
    }

    if (h->type == ENUMA_QRTR_TYPE_DATA) {
        ++st->rx_data;
        return 0;
    }

    ++st->rx_ctrl;
    switch (h->type) {
    case ENUMA_QRTR_TYPE_HELLO:
        st->hello_rx = 1u;
        out->need_hello_reply = 1u;
        break;
    case ENUMA_QRTR_TYPE_PING:
        out->need_hello_reply = 1u;
        break;
    case ENUMA_QRTR_TYPE_NEW_SERVER:
        if (h->size >= ENUMA_QRTR_CTRL_BYTES) {
            const uint32_t svc  = enuma_qr_rd32(out->payload + 4);
            const uint32_t inst = enuma_qr_rd32(out->payload + 8);
            const uint32_t node = enuma_qr_rd32(out->payload + 12);
            const uint32_t port = enuma_qr_rd32(out->payload + 16);
            enuma_qrtr_record_service(st->servers, ENUMA_QRTR_MAX_SERVERS, &st->server_count,
                                      svc, inst, node, port);
        }
        break;
    case ENUMA_QRTR_TYPE_DEL_SERVER:
        if (h->size >= ENUMA_QRTR_CTRL_BYTES) {
            const uint32_t svc  = enuma_qr_rd32(out->payload + 4);
            const uint32_t node = enuma_qr_rd32(out->payload + 12);
            const uint32_t port = enuma_qr_rd32(out->payload + 16);
            enuma_qrtr_remove_service(st->servers, ENUMA_QRTR_MAX_SERVERS, &st->server_count,
                                      svc, node, port);
        }
        break;
    case ENUMA_QRTR_TYPE_NEW_LOOKUP:
        if (h->size >= ENUMA_QRTR_CTRL_BYTES) {
            const uint32_t svc  = enuma_qr_rd32(out->payload + 4);
            const uint32_t inst = enuma_qr_rd32(out->payload + 8);
            const uint32_t node = enuma_qr_rd32(out->payload + 12);
            const uint32_t port = enuma_qr_rd32(out->payload + 16);
            enuma_qrtr_record_service(st->lookups, ENUMA_QRTR_MAX_LOOKUPS, &st->lookup_count,
                                      svc, inst, node, port);
        }
        break;
    case ENUMA_QRTR_TYPE_DEL_LOOKUP:
        if (h->size >= ENUMA_QRTR_CTRL_BYTES) {
            const uint32_t svc  = enuma_qr_rd32(out->payload + 4);
            const uint32_t node = enuma_qr_rd32(out->payload + 12);
            const uint32_t port = enuma_qr_rd32(out->payload + 16);
            enuma_qrtr_remove_service(st->lookups, ENUMA_QRTR_MAX_LOOKUPS, &st->lookup_count,
                                      svc, node, port);
        }
        break;
    default:
        break;
    }
    return 0;
}

static inline const EnumaQrtrService *enuma_qrtr_find_server(const EnumaQrtrState *st, uint32_t service) {
    if (!st) return NULL;
    for (uint32_t i = 0; i < ENUMA_QRTR_MAX_SERVERS; ++i) {
        if (st->servers[i].valid && st->servers[i].service == service) {
            return &st->servers[i];
        }
    }
    return NULL;
}

/* ---- QMI wire constants (SNS Client API v01, service 400) ---- */
#define ENUMA_QMI_HDR_BYTES                   7u
#define ENUMA_QMI_FLAG_REQ                    0x00u
#define ENUMA_QMI_FLAG_RESP                   0x02u
#define ENUMA_QMI_FLAG_IND                    0x04u

#define ENUMA_QMI_SNS_CLIENT_REQ_V01          0x0020u
#define ENUMA_QMI_SNS_CLIENT_RESP_V01         0x0020u
#define ENUMA_QMI_SNS_CLIENT_REPORT_IND_V01   0x0021u
#define ENUMA_QMI_SNS_CLIENT_JUMBO_IND_V01    0x0022u

typedef struct {
    uint8_t flags;
    uint16_t txn_id;
    uint16_t msg_id;
    uint16_t payload_len;
    const uint8_t *tlvs;
} EnumaQmiMsg;

static inline int enuma_qmi_parse(const uint8_t *buf, uint32_t len, EnumaQmiMsg *out) {
    if (!buf || !out || len < ENUMA_QMI_HDR_BYTES) return -71;
    out->flags       = buf[0];
    out->txn_id      = enuma_qr_rd16(buf + 1);
    out->msg_id      = enuma_qr_rd16(buf + 3);
    out->payload_len = enuma_qr_rd16(buf + 5);
    if ((uint32_t)out->payload_len > len - ENUMA_QMI_HDR_BYTES) return -71;
    out->tlvs = buf + ENUMA_QMI_HDR_BYTES;
    return 0;
}

static inline const uint8_t *enuma_qmi_find_tlv(const EnumaQmiMsg *msg, uint8_t type, uint16_t *out_len) {
    if (!msg || !msg->tlvs) return NULL;
    uint32_t pos = 0u;
    while (pos + 3u <= msg->payload_len) {
        const uint8_t t = msg->tlvs[pos];
        const uint16_t l = enuma_qr_rd16(msg->tlvs + pos + 1u);
        pos += 3u;
        if (l > msg->payload_len - pos) return NULL;
        if (t == type) {
            if (out_len) *out_len = l;
            return msg->tlvs + pos;
        }
        pos += l;
    }
    return NULL;
}

static inline uint32_t enuma_qmi_sns_build_req(uint8_t *out, size_t cap, uint16_t txn_id,
                                               const uint8_t *pb_req, uint16_t pb_len) {
    if (!out || (!pb_req && pb_len > 0u) || pb_len > 65000u) return 0u;
    const uint16_t tlv_val_len = (uint16_t)(2u + pb_len);
    const uint16_t qmi_len = (uint16_t)(3u + tlv_val_len);
    const uint32_t total = ENUMA_QMI_HDR_BYTES + qmi_len;
    if (cap < total) return 0u;

    out[0] = ENUMA_QMI_FLAG_REQ;
    enuma_qr_wr16(out + 1, txn_id);
    enuma_qr_wr16(out + 3, ENUMA_QMI_SNS_CLIENT_REQ_V01);
    enuma_qr_wr16(out + 5, qmi_len);

    out[7] = 0x01u;
    enuma_qr_wr16(out + 8, tlv_val_len);
    enuma_qr_wr16(out + 10, pb_len);
    if (pb_len > 0u) memcpy(out + 12, pb_req, pb_len);
    return total;
}

static inline int enuma_qmi_sns_parse_resp(const EnumaQmiMsg *msg, uint16_t *out_result,
                                           uint16_t *out_error, uint64_t *out_client_id) {
    if (!msg || msg->msg_id != ENUMA_QMI_SNS_CLIENT_RESP_V01) return -22;
    uint16_t tlen = 0u;
    const uint8_t *resp = enuma_qmi_find_tlv(msg, 0x02u, &tlen);
    if (!resp || tlen < 4u) return -71;
    if (out_result) *out_result = enuma_qr_rd16(resp);
    if (out_error)  *out_error  = enuma_qr_rd16(resp + 2u);
    if (out_client_id) {
        *out_client_id = 0u;
        const uint8_t *cid = enuma_qmi_find_tlv(msg, 0x10u, &tlen);
        if (cid && tlen >= 8u) *out_client_id = enuma_qr_rd64(cid);
    }
    return 0;
}

static inline int enuma_qmi_sns_parse_ind(const EnumaQmiMsg *msg, uint64_t *out_client_id,
                                          const uint8_t **out_pb, uint32_t *out_pb_len) {
    if (!msg || !out_pb || !out_pb_len) return -22;
    if (msg->msg_id != ENUMA_QMI_SNS_CLIENT_REPORT_IND_V01 &&
        msg->msg_id != ENUMA_QMI_SNS_CLIENT_JUMBO_IND_V01) {
        return -22;
    }
    uint16_t tlen = 0u;
    if (out_client_id) {
        *out_client_id = 0u;
        const uint8_t *cid = enuma_qmi_find_tlv(msg, 0x01u, &tlen);
        if (cid && tlen >= 8u) *out_client_id = enuma_qr_rd64(cid);
    }
    const uint8_t *pl = enuma_qmi_find_tlv(msg, 0x02u, &tlen);
    if (!pl || tlen < 2u) return -71;
    const uint16_t cnt = enuma_qr_rd16(pl);
    if ((uint32_t)cnt > (uint32_t)(tlen - 2u)) return -71;
    *out_pb = pl + 2u;
    *out_pb_len = cnt;
    return 0;
}

/* ---- Qualcomm SEE Protobuf (sns_client / sns_suid / sns_std_sensor / sns_device_orient) ---- */
#define ENUMA_SNS_SUID_LOOKUP_LOW       0xABABABABABABABABULL
#define ENUMA_SNS_SUID_LOOKUP_HIGH      0xABABABABABABABABULL

#define ENUMA_SNS_MSGID_SUID_REQ        512u
#define ENUMA_SNS_MSGID_SUID_EVENT      768u
#define ENUMA_SNS_MSGID_STD_SENSOR_CFG  513u
#define ENUMA_SNS_MSGID_ON_CHANGE_CFG   514u
#define ENUMA_SNS_MSGID_STD_ATTR_REQ    1u
#define ENUMA_SNS_MSGID_STD_SENSOR_EV   1025u
#define ENUMA_SNS_MSGID_STD_ERROR_EV    128u

#define ENUMA_SNS_DATA_TYPE_ACCEL       "accel"
#define ENUMA_SNS_DATA_TYPE_GYRO        "gyro"
#define ENUMA_SNS_DATA_TYPE_ALS         "ambient_light"
#define ENUMA_SNS_DATA_TYPE_ORIENT      "device_orient"

typedef struct {
    uint64_t low;
    uint64_t high;
} EnumaSnsSuid;

#define ENUMA_SNS_MAX_SUIDS             8u
typedef struct {
    char data_type[32];
    uint32_t count;
    EnumaSnsSuid suids[ENUMA_SNS_MAX_SUIDS];
} EnumaSnsSuidEvent;

#define ENUMA_SNS_MAX_DATA_FLOATS       8u
typedef struct {
    uint32_t count;
    uint32_t raw_f32[ENUMA_SNS_MAX_DATA_FLOATS]; /* IEEE-754 binary32 bits (kernel-safe, no FP regs) */
    int32_t milli[ENUMA_SNS_MAX_DATA_FLOATS];    /* value * 1000 (clamped) */
    uint32_t status;
} EnumaSnsSensorSample;

typedef struct {
    uint8_t *buf;
    size_t cap;
    size_t pos;
    int err;
} EnumaPbWr;

static inline void enuma_pb_put_byte(EnumaPbWr *w, uint8_t b) {
    if (w->err || w->pos >= w->cap) { w->err = 1; return; }
    w->buf[w->pos++] = b;
}

static inline void enuma_pb_put_varint(EnumaPbWr *w, uint64_t v) {
    do {
        uint8_t b = (uint8_t)(v & 0x7Fu);
        v >>= 7;
        if (v) b |= 0x80u;
        enuma_pb_put_byte(w, b);
    } while (v && !w->err);
}

static inline void enuma_pb_put_tag(EnumaPbWr *w, uint32_t field, uint32_t wire_type) {
    enuma_pb_put_varint(w, ((uint64_t)field << 3) | (wire_type & 7u));
}

static inline void enuma_pb_put_fixed32(EnumaPbWr *w, uint32_t v) {
    if (w->err || w->pos + 4u > w->cap) { w->err = 1; return; }
    enuma_qr_wr32(w->buf + w->pos, v);
    w->pos += 4u;
}

static inline void enuma_pb_put_fixed64(EnumaPbWr *w, uint64_t v) {
    if (w->err || w->pos + 8u > w->cap) { w->err = 1; return; }
    enuma_qr_wr64(w->buf + w->pos, v);
    w->pos += 8u;
}

static inline void enuma_pb_put_bytes(EnumaPbWr *w, uint32_t field, const void *data, uint32_t len) {
    enuma_pb_put_tag(w, field, 2u);
    enuma_pb_put_varint(w, len);
    if (w->err || len > w->cap - w->pos) { w->err = 1; return; }
    if (len > 0u) memcpy(w->buf + w->pos, data, len);
    w->pos += len;
}

typedef struct {
    const uint8_t *buf;
    uint32_t len;
    uint32_t pos;
} EnumaPbRd;

static inline int enuma_pb_read_varint(EnumaPbRd *r, uint64_t *out) {
    uint64_t v = 0u;
    unsigned shift = 0u;
    while (r->pos < r->len && shift < 64u) {
        const uint8_t b = r->buf[r->pos++];
        v |= (uint64_t)(b & 0x7Fu) << shift;
        if (!(b & 0x80u)) {
            *out = v;
            return 0;
        }
        shift += 7u;
    }
    return -71;
}

static inline int enuma_pb_skip(EnumaPbRd *r, uint32_t wire_type) {
    uint64_t tmp = 0u;
    switch (wire_type) {
    case 0u:
        return enuma_pb_read_varint(r, &tmp);
    case 1u:
        if (8u > r->len - r->pos) return -71;
        r->pos += 8u;
        return 0;
    case 2u:
        if (enuma_pb_read_varint(r, &tmp) != 0 || tmp > r->len - r->pos) return -71;
        r->pos += (uint32_t)tmp;
        return 0;
    case 5u:
        if (4u > r->len - r->pos) return -71;
        r->pos += 4u;
        return 0;
    default:
        return -71;
    }
}

static inline int enuma_pb_decode_suid(const uint8_t *buf, uint32_t len, EnumaSnsSuid *out) {
    EnumaPbRd r = {buf, len, 0u};
    memset(out, 0, sizeof(*out));
    while (r.pos < r.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&r, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 1u && wt == 1u) {
            if (8u > r.len - r.pos) return -71;
            out->low = enuma_qr_rd64(r.buf + r.pos);
            r.pos += 8u;
        } else if (field == 2u && wt == 1u) {
            if (8u > r.len - r.pos) return -71;
            out->high = enuma_qr_rd64(r.buf + r.pos);
            r.pos += 8u;
        } else {
            if (enuma_pb_skip(&r, wt) != 0) return -71;
        }
    }
    return 0;
}

/* Pure-integer IEEE-754 binary32 helpers (zero FP/NEON instructions for XNU -mgeneral-regs-only). */
static inline int32_t enuma_f32_to_milli(uint32_t bits) {
    const uint32_t sign = bits >> 31;
    const int32_t exp = (int32_t)((bits >> 23) & 0xFFu) - 127;
    const uint32_t frac = bits & 0x7FFFFFu;
    if (((bits >> 23) & 0xFFu) == 0xFFu) return 0; /* Inf / NaN */
    if (((bits >> 23) & 0xFFu) == 0u) return 0;    /* 0 / subnormal */

    const uint64_t m = ((uint64_t)(0x800000u | frac)) * 1000ULL;
    const int32_t shift = exp - 23;
    uint64_t mag = 0u;
    if (shift >= 0) {
        mag = (shift >= 30) ? 2000000000ULL : (m << shift);
    } else {
        const uint32_t rshift = (uint32_t)(-shift);
        mag = (rshift >= 63u) ? 0u : ((m + (1ULL << (rshift - 1u))) >> rshift);
    }
    if (mag > 2000000000ULL) mag = 2000000000ULL;
    return sign ? -(int32_t)mag : (int32_t)mag;
}

static inline uint32_t enuma_hz_to_f32(uint32_t hz) {
    if (hz == 0u) return 0u;
    uint32_t msb = 31u;
    while (msb > 0u && ((hz >> msb) & 1u) == 0u) --msb;
    const uint32_t exp = 127u + msb;
    const uint32_t frac = (msb <= 23u)
                              ? ((hz << (23u - msb)) & 0x7FFFFFu)
                              : ((hz >> (msb - 23u)) & 0x7FFFFFu);
    return (exp << 23) | frac;
}

static inline uint32_t enuma_sns_encode_client_req(uint8_t *out, size_t cap,
                                                   EnumaSnsSuid suid, uint32_t msg_id,
                                                   const uint8_t *inner_payload, uint32_t inner_len) {
    if (!out || (!inner_payload && inner_len > 0u)) return 0u;

    uint8_t suid_buf[24];
    EnumaPbWr sw = {suid_buf, sizeof(suid_buf), 0u, 0};
    enuma_pb_put_tag(&sw, 1u, 1u); enuma_pb_put_fixed64(&sw, suid.low);
    enuma_pb_put_tag(&sw, 2u, 1u); enuma_pb_put_fixed64(&sw, suid.high);
    if (sw.err) return 0u;

    uint8_t susp_buf[8];
    EnumaPbWr cw = {susp_buf, sizeof(susp_buf), 0u, 0};
    enuma_pb_put_tag(&cw, 1u, 0u); enuma_pb_put_varint(&cw, 0u); /* SNS_STD_CLIENT_PROCESSOR_APSS = 0 */
    enuma_pb_put_tag(&cw, 2u, 0u); enuma_pb_put_varint(&cw, 0u); /* SNS_CLIENT_DELIVERY_WAKEUP = 0 */
    if (cw.err) return 0u;

    uint8_t req_buf[256];
    EnumaPbWr rw = {req_buf, sizeof(req_buf), 0u, 0};
    if (inner_len > 0u) {
        enuma_pb_put_bytes(&rw, 2u, inner_payload, inner_len);
        if (rw.err) return 0u;
    }

    EnumaPbWr w = {out, cap, 0u, 0};
    enuma_pb_put_bytes(&w, 1u, suid_buf, (uint32_t)sw.pos);
    enuma_pb_put_tag(&w, 2u, 5u);
    enuma_pb_put_fixed32(&w, msg_id);
    enuma_pb_put_bytes(&w, 3u, susp_buf, (uint32_t)cw.pos);
    enuma_pb_put_bytes(&w, 4u, req_buf, (uint32_t)rw.pos);
    return w.err ? 0u : (uint32_t)w.pos;
}

static inline uint32_t enuma_sns_build_disable_req_pb(uint8_t *out, size_t cap, EnumaSnsSuid suid) {
    /* SNS_CLIENT_MSGID_SNS_CLIENT_DISABLE_REQ = 10 (empty inner payload). */
    return enuma_sns_encode_client_req(out, cap, suid, 10u, NULL, 0u);
}

static inline uint32_t enuma_sns_build_suid_lookup_pb(uint8_t *out, size_t cap, const char *data_type) {
    if (!out || !data_type || !data_type[0]) return 0u;
    const size_t slen = strlen(data_type);
    if (slen > 64u) return 0u;

    uint8_t inner[96];
    EnumaPbWr iw = {inner, sizeof(inner), 0u, 0};
    enuma_pb_put_bytes(&iw, 1u, data_type, (uint32_t)slen);
    enuma_pb_put_tag(&iw, 2u, 0u);
    enuma_pb_put_varint(&iw, 0u); /* register_updates = false */
    if (iw.err) return 0u;

    const EnumaSnsSuid lookup_suid = {ENUMA_SNS_SUID_LOOKUP_LOW, ENUMA_SNS_SUID_LOOKUP_HIGH};
    return enuma_sns_encode_client_req(out, cap, lookup_suid, ENUMA_SNS_MSGID_SUID_REQ,
                                       inner, (uint32_t)iw.pos);
}

static inline uint32_t enuma_sns_build_stream_cfg_pb(uint8_t *out, size_t cap,
                                                     EnumaSnsSuid suid, uint32_t sample_rate_hz) {
    uint8_t inner[16];
    const uint32_t fbits = enuma_hz_to_f32(sample_rate_hz);
    EnumaPbWr iw = {inner, sizeof(inner), 0u, 0};
    enuma_pb_put_tag(&iw, 1u, 5u);
    enuma_pb_put_fixed32(&iw, fbits);
    if (iw.err) return 0u;
    return enuma_sns_encode_client_req(out, cap, suid, ENUMA_SNS_MSGID_STD_SENSOR_CFG,
                                       inner, (uint32_t)iw.pos);
}

static inline uint32_t enuma_sns_build_onchange_cfg_pb(uint8_t *out, size_t cap, EnumaSnsSuid suid) {
    return enuma_sns_encode_client_req(out, cap, suid, ENUMA_SNS_MSGID_ON_CHANGE_CFG, NULL, 0u);
}

typedef void (*EnumaSnsEventCb)(void *ctx, EnumaSnsSuid suid, uint32_t msg_id,
                                uint64_t timestamp, const uint8_t *payload, uint32_t payload_len);

static inline int enuma_pb_decode_single_event(const uint8_t *buf, uint32_t len, EnumaSnsSuid suid,
                                               EnumaSnsEventCb cb, void *ctx) {
    EnumaPbRd r = {buf, len, 0u};
    uint32_t msg_id = 0u;
    uint64_t ts = 0u;
    const uint8_t *payload = NULL;
    uint32_t payload_len = 0u;

    while (r.pos < r.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&r, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 1u && wt == 5u) {
            if (4u > r.len - r.pos) return -71;
            msg_id = enuma_qr_rd32(r.buf + r.pos);
            r.pos += 4u;
        } else if (field == 2u && wt == 1u) {
            if (8u > r.len - r.pos) return -71;
            ts = enuma_qr_rd64(r.buf + r.pos);
            r.pos += 8u;
        } else if (field == 3u && wt == 2u) {
            uint64_t blen = 0u;
            if (enuma_pb_read_varint(&r, &blen) != 0 || blen > r.len - r.pos) return -71;
            payload = r.buf + r.pos;
            payload_len = (uint32_t)blen;
            r.pos += payload_len;
        } else {
            if (enuma_pb_skip(&r, wt) != 0) return -71;
        }
    }
    if (cb) cb(ctx, suid, msg_id, ts, payload, payload_len);
    return 0;
}

static inline int enuma_sns_decode_client_event_msg(const uint8_t *pb, uint32_t len,
                                                    EnumaSnsEventCb cb, void *ctx) {
    if (!pb || len == 0u) return -71;
    EnumaPbRd r = {pb, len, 0u};
    EnumaSnsSuid suid = {0u, 0u};

    EnumaPbRd scan = r;
    while (scan.pos < scan.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&scan, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 1u && wt == 2u) {
            uint64_t blen = 0u;
            if (enuma_pb_read_varint(&scan, &blen) != 0 || blen > scan.len - scan.pos) return -71;
            if (enuma_pb_decode_suid(scan.buf + scan.pos, (uint32_t)blen, &suid) != 0) return -71;
            scan.pos += (uint32_t)blen;
        } else {
            if (enuma_pb_skip(&scan, wt) != 0) return -71;
        }
    }

    while (r.pos < r.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&r, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 2u && wt == 2u) {
            uint64_t blen = 0u;
            if (enuma_pb_read_varint(&r, &blen) != 0 || blen > r.len - r.pos) return -71;
            if (enuma_pb_decode_single_event(r.buf + r.pos, (uint32_t)blen, suid, cb, ctx) != 0) return -71;
            r.pos += (uint32_t)blen;
        } else {
            if (enuma_pb_skip(&r, wt) != 0) return -71;
        }
    }
    return 0;
}

static inline int enuma_sns_decode_suid_event(const uint8_t *pb, uint32_t len, EnumaSnsSuidEvent *out) {
    if (!pb || !out) return -22;
    memset(out, 0, sizeof(*out));
    EnumaPbRd r = {pb, len, 0u};
    while (r.pos < r.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&r, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 1u && wt == 2u) {
            uint64_t slen = 0u;
            if (enuma_pb_read_varint(&r, &slen) != 0 || slen > r.len - r.pos) return -71;
            const size_t copy = (slen < sizeof(out->data_type) - 1u)
                                    ? (size_t)slen
                                    : (sizeof(out->data_type) - 1u);
            memcpy(out->data_type, r.buf + r.pos, copy);
            out->data_type[copy] = '\0';
            r.pos += (uint32_t)slen;
        } else if (field == 2u && wt == 2u) {
            uint64_t blen = 0u;
            if (enuma_pb_read_varint(&r, &blen) != 0 || blen > r.len - r.pos) return -71;
            if (out->count < ENUMA_SNS_MAX_SUIDS) {
                if (enuma_pb_decode_suid(r.buf + r.pos, (uint32_t)blen, &out->suids[out->count]) != 0) {
                    return -71;
                }
                ++out->count;
            }
            r.pos += (uint32_t)blen;
        } else {
            if (enuma_pb_skip(&r, wt) != 0) return -71;
        }
    }
    return 0;
}

static inline int enuma_sns_decode_sensor_event(const uint8_t *pb, uint32_t len, EnumaSnsSensorSample *out) {
    if (!pb || !out) return -22;
    memset(out, 0, sizeof(*out));
    EnumaPbRd r = {pb, len, 0u};
    while (r.pos < r.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&r, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 1u && wt == 5u) {
            if (4u > r.len - r.pos) return -71;
            const uint32_t bits = enuma_qr_rd32(r.buf + r.pos);
            r.pos += 4u;
            if (out->count < ENUMA_SNS_MAX_DATA_FLOATS) {
                out->raw_f32[out->count] = bits;
                out->milli[out->count] = enuma_f32_to_milli(bits);
                ++out->count;
            }
        } else if (field == 1u && wt == 2u) {
            uint64_t blen = 0u;
            if (enuma_pb_read_varint(&r, &blen) != 0 || blen > r.len - r.pos || (blen & 3u) != 0u) {
                return -71;
            }
            const uint32_t end = r.pos + (uint32_t)blen;
            while (r.pos + 4u <= end) {
                const uint32_t bits = enuma_qr_rd32(r.buf + r.pos);
                r.pos += 4u;
                if (out->count < ENUMA_SNS_MAX_DATA_FLOATS) {
                    out->raw_f32[out->count] = bits;
                    out->milli[out->count] = enuma_f32_to_milli(bits);
                    ++out->count;
                }
            }
        } else if (field == 2u && wt == 0u) {
            uint64_t stv = 0u;
            if (enuma_pb_read_varint(&r, &stv) != 0) return -71;
            out->status = (uint32_t)stv;
        } else {
            if (enuma_pb_skip(&r, wt) != 0) return -71;
        }
    }
    return 0;
}

/* Decode sns_device_orient_event (field 1 = varint state) */
static inline int enuma_sns_decode_device_orient_event(const uint8_t *pb, uint32_t len, uint32_t *out_state) {
    if (!pb || !out_state) return -22;
    *out_state = 0u;
    int found = 0;
    EnumaPbRd r = {pb, len, 0u};
    while (r.pos < r.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&r, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 1u && wt == 0u) {
            uint64_t stv = 0u;
            if (enuma_pb_read_varint(&r, &stv) != 0) return -71;
            *out_state = (uint32_t)stv;
            found = 1;
        } else {
            if (enuma_pb_skip(&r, wt) != 0) return -71;
        }
    }
    return found ? 0 : -71;
}

/* ---- Apple kHIDPage_AppleVendorMotion (0xFF0C) DeviceOrientation indices ---- */
enum {
    ENUMA_ORIENT_AMBIGUOUS           = 0u, /* 0x64 */
    ENUMA_ORIENT_PORTRAIT            = 1u, /* 0x65 */
    ENUMA_ORIENT_PORTRAIT_UPSIDEDOWN = 2u, /* 0x66 */
    ENUMA_ORIENT_LANDSCAPE_LEFT      = 3u, /* 0x67 */
    ENUMA_ORIENT_LANDSCAPE_RIGHT     = 4u, /* 0x68 */
    ENUMA_ORIENT_FACE_UP             = 5u, /* 0x69 */
    ENUMA_ORIENT_FACE_DOWN           = 6u, /* 0x6A */
};

/* Map Qualcomm SEE sns_device_orient_state (0..3) to Apple ENUMA_ORIENT_* */
static inline uint32_t enuma_see_orient_to_apple(uint32_t see_state) {
    switch (see_state) {
    case 0u: return ENUMA_ORIENT_PORTRAIT;
    case 1u: return ENUMA_ORIENT_LANDSCAPE_LEFT;
    case 2u: return ENUMA_ORIENT_PORTRAIT_UPSIDEDOWN;
    case 3u: return ENUMA_ORIENT_LANDSCAPE_RIGHT;
    default: return ENUMA_ORIENT_AMBIGUOUS;
    }
}

typedef struct {
    uint32_t current;        /* committed ENUMA_ORIENT_* (0 = none yet) */
    uint32_t candidate;      /* pending orientation during debounce */
    uint32_t streak;         /* consecutive samples matching candidate */
    uint32_t min_streak;     /* required consecutive samples (default 4) */
    uint32_t allow_portrait; /* 1 = full 4-way; 0 = portrait 0/180 + flat only */
} EnumaOrientFilter;

/* Convert SLPI milli-m/s^2 (9807 = 1g) to signed milli-g clamped to [-16000, +16000]. */
static inline int32_t enuma_accel_mps2_to_mg(int32_t milli_mps2) {
    int64_t mg = ((int64_t)milli_mps2 * 1000LL) / 9807LL;
    if (mg > 16000LL) mg = 16000LL;
    if (mg < -16000LL) mg = -16000LL;
    return (int32_t)mg;
}

static inline void enuma_orient_filter_init(EnumaOrientFilter *f, uint32_t min_streak) {
    if (!f) return;
    memset(f, 0, sizeof(*f));
    f->min_streak = (min_streak > 0u) ? min_streak : 4u;
    f->allow_portrait = 1u;
}

static inline void enuma_orient_filter_set_portrait(EnumaOrientFilter *f, uint32_t allow) {
    if (!f) return;
    f->allow_portrait = allow ? 1u : 0u;
}

static inline int32_t enuma_i32_abs(int32_t v) {
    return (v < 0) ? (v == INT32_MIN ? INT32_MAX : -v) : v;
}

/*
 * Classify gravity vector (ax, ay, az in SLPI milli-m/s^2) with hysteresis & debounce.
 *
 * enuma uses a portrait-native 1600x2560 display (Nvt36523.h / EnumaDpuSmmu.cpp) and
 * sm8250_lsm6dso_0.json applies mount matrix (.orient: x=-y, y=-x, z=-z) in SLPI,
 * outputting Android's standard device frame:
 *   +Z_slpi = out of screen (face-up -> az ~ +9807 mm/s^2)
 *   +Y_slpi = top edge (upright portrait -> ay ~ +9807 mm/s^2 -> ENUMA_ORIENT_PORTRAIT)
 *   -Y_slpi = bottom edge (upside-down -> ay ~ -9807 mm/s^2 -> ENUMA_ORIENT_PORTRAIT_UPSIDEDOWN)
 *   +X_slpi = right edge (landscape-left, right edge up -> ax ~ +9807 mm/s^2 -> ENUMA_ORIENT_LANDSCAPE_LEFT)
 *   -X_slpi = left edge (landscape-right, left edge up -> ax ~ -9807 mm/s^2 -> ENUMA_ORIENT_LANDSCAPE_RIGHT)
 *
 * Returns 1 if committed orientation changed (check f->current), 0 otherwise.
 */
static inline int enuma_orient_filter_update(EnumaOrientFilter *f,
                                             int32_t ax_mm, int32_t ay_mm, int32_t az_mm) {
    if (!f) return 0;
    const int32_t ax = enuma_i32_abs(ax_mm);
    const int32_t ay = enuma_i32_abs(ay_mm);
    const int32_t az = enuma_i32_abs(az_mm);

    const int64_t l1 = (int64_t)ax + (int64_t)ay + (int64_t)az;
    if (l1 < 5500LL || l1 > 24000LL) return 0;

    uint32_t next = ENUMA_ORIENT_AMBIGUOUS;
    if (az >= 9100 && ax < 2800 && ay < 2800) {
        next = (az_mm >= 0) ? ENUMA_ORIENT_FACE_UP : ENUMA_ORIENT_FACE_DOWN;
    } else if (ay >= 4200 && ay >= ax + 1200) {
        if (!f->allow_portrait) return 0;
        next = (ay_mm >= 0) ? ENUMA_ORIENT_PORTRAIT : ENUMA_ORIENT_PORTRAIT_UPSIDEDOWN;
    } else if (ax >= 4200 && ax >= ay + 1200) {
        next = (ax_mm >= 0) ? ENUMA_ORIENT_LANDSCAPE_LEFT : ENUMA_ORIENT_LANDSCAPE_RIGHT;
    } else {
        return 0; /* Deadband hysteresis zone */
    }

    if (next == f->current) {
        f->candidate = next;
        f->streak = f->min_streak;
        return 0;
    }
    if (next == f->candidate) {
        if (f->streak < f->min_streak) ++f->streak;
    } else {
        f->candidate = next;
        f->streak = 1u;
    }
    if (f->streak >= f->min_streak) {
        f->current = next;
        return 1;
    }
    return 0;
}

/* Wave 4 (#32): AMS TCS3701 proximity event (msg_id 769 on-change / 1031 recurrent) */
#define ENUMA_SNS_MSGID_PROXIMITY_EV            769u
#define ENUMA_SNS_MSGID_PROXIMITY_RECURRENT_EV  1031u
#define ENUMA_SNS_DATA_TYPE_PROX                "proximity"
#define ENUMA_SNS_PROX_FAR                      0u
#define ENUMA_SNS_PROX_NEAR                     1u

typedef struct {
    uint32_t near;    /* 0 = FAR, 1 = NEAR */
    uint32_t raw_adc; /* optional field 2 */
    uint32_t status;  /* optional field 3 */
} EnumaSnsProxEvent;

/* Decode sns_proximity_event: field 1 = type (varint), field 2 = raw_adc, field 3 = status. */
static inline int enuma_sns_decode_proximity_event(const uint8_t *pb, uint32_t len, EnumaSnsProxEvent *out) {
    if (!pb || !out) return -22;
    memset(out, 0, sizeof(*out));
    int found_type = 0;
    EnumaPbRd r = {pb, len, 0u};
    while (r.pos < r.len) {
        uint64_t tag = 0u;
        if (enuma_pb_read_varint(&r, &tag) != 0) return -71;
        const uint32_t field = (uint32_t)(tag >> 3);
        const uint32_t wt = (uint32_t)(tag & 7u);
        if (field == 1u && wt == 0u) {
            uint64_t v = 0u;
            if (enuma_pb_read_varint(&r, &v) != 0) return -71;
            out->near = (v == ENUMA_SNS_PROX_NEAR) ? 1u : 0u;
            found_type = 1;
        } else if (field == 2u && wt == 0u) {
            uint64_t v = 0u;
            if (enuma_pb_read_varint(&r, &v) != 0) return -71;
            out->raw_adc = (uint32_t)v;
        } else if (field == 3u && wt == 0u) {
            uint64_t v = 0u;
            if (enuma_pb_read_varint(&r, &v) != 0) return -71;
            out->status = (uint32_t)v;
        } else {
            if (enuma_pb_skip(&r, wt) != 0) return -71;
        }
    }
    return found_type ? 0 : -71;
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_QRTR_CORE_H */

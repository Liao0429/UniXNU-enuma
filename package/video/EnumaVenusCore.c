// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8250-AC (kona) Venus 5.x HFI Gen1 packet & shared-memory queue implementation.
#include "EnumaVenusCore.h"
#include <string.h>

#if defined(__aarch64__)
#define ENUMA_HFI_MB() __asm__ volatile("dsb sy" ::: "memory")
#else
#define ENUMA_HFI_MB() __atomic_thread_fence(__ATOMIC_SEQ_CST)
#endif

static void put_le32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static uint32_t get_le32(const uint8_t *p)
{
    return (uint32_t)p[0] |
           ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

void enuma_venus_init_ctx(struct enuma_venus_ctx *ctx)
{
    if (!ctx) {
        return;
    }
    memset(ctx, 0, sizeof(*ctx));
    ctx->state = ENUMA_VENUS_OFF;
    ctx->pas_id = ENUMA_VENUS_PAS_ID;
    ctx->core_hz = ENUMA_VENUS_CORE_FREQ_HZ;
    ctx->ahb_hz = ENUMA_VENUS_AHB_FREQ_HZ;
}

int enuma_venus_encode_sys_init(uint8_t *out, size_t cap, uint32_t arch_type, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SYS_INIT_PKT_BYTES) {
        return -1;
    }
    put_le32(out + 0, ENUMA_HFI_SYS_INIT_PKT_BYTES);
    put_le32(out + 4, ENUMA_HFI_CMD_SYS_INIT);
    put_le32(out + 8, arch_type);
    if (out_len) {
        *out_len = ENUMA_HFI_SYS_INIT_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_sys_get_property(uint8_t *out, size_t cap, uint32_t prop_id, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SYS_GET_PROP_PKT_BYTES) {
        return -1;
    }
    put_le32(out + 0, ENUMA_HFI_SYS_GET_PROP_PKT_BYTES);
    put_le32(out + 4, ENUMA_HFI_CMD_SYS_GET_PROPERTY);
    put_le32(out + 8, 1u);       /* num_properties */
    put_le32(out + 12, prop_id); /* data[0] = property_id */
    if (out_len) {
        *out_len = ENUMA_HFI_SYS_GET_PROP_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_sys_power_control(uint8_t *out, size_t cap, uint32_t enable, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SYS_SET_PWR_PKT_BYTES) {
        return -1;
    }
    put_le32(out + 0,  ENUMA_HFI_SYS_SET_PWR_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SYS_SET_PROPERTY);
    put_le32(out + 8,  1u);                                        /* num_properties */
    put_le32(out + 12, ENUMA_HFI_PROP_SYS_CODEC_POWER_PLANE_CTRL); /* data[0] */
    put_le32(out + 16, enable);                                    /* data[1] = hfi_enable.enable */
    if (out_len) {
        *out_len = ENUMA_HFI_SYS_SET_PWR_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_parse_sys_init_done(const uint8_t *buf, size_t len, uint32_t *out_err_type)
{
    if (!buf || len < 12u) {
        return -1;
    }
    const uint32_t pkt_sz = get_le32(buf + 0);
    const uint32_t pkt_type = get_le32(buf + 4);
    const uint32_t err_type = get_le32(buf + 8);
    if (pkt_sz < 12u || pkt_sz > len) {
        return -2;
    }
    if (pkt_type != ENUMA_HFI_MSG_SYS_INIT_DONE) {
        return -3;
    }
    if (out_err_type) {
        *out_err_type = err_type;
    }
    return (err_type == 0u) ? 0 : -4;
}

int enuma_venus_parse_sys_image_version(const uint8_t *buf, size_t len, char *out_ver, size_t cap)
{
    /* Layout per Linux hfi_msgs.c sys_get_prop_image_version():
     * size(4), type(4), num_properties(4), prop_id(4), data[] ("14:VIDEO.VPU...") */
    if (!buf || !out_ver || cap == 0u || len < 20u) {
        return -1;
    }
    const uint32_t pkt_sz = get_le32(buf + 0);
    const uint32_t pkt_type = get_le32(buf + 4);
    const uint32_t num_props = get_le32(buf + 8);
    const uint32_t prop_id = get_le32(buf + 12);
    if (pkt_sz < 20u || pkt_sz > len) {
        return -2;
    }
    if (pkt_type != ENUMA_HFI_MSG_SYS_PROPERTY_INFO || num_props == 0u ||
        prop_id != ENUMA_HFI_PROP_SYS_IMAGE_VERSION) {
        return -3;
    }
    size_t str_off = 16u;
    size_t avail = pkt_sz - str_off;
    size_t copy_len = 0u;
    while (copy_len < avail && copy_len + 1u < cap && buf[str_off + copy_len] != 0u) {
        uint8_t c = buf[str_off + copy_len];
        if (c < 0x20u || c > 0x7Eu) {
            out_ver[copy_len] = '.';
        } else {
            out_ver[copy_len] = (char)c;
        }
        copy_len++;
    }
    out_ver[copy_len] = '\0';
    return (copy_len > 0u) ? 0 : -4;
}

int enuma_venus_validate_fw_bounds(size_t fw_size, size_t region_size)
{
    if (fw_size == 0u || region_size == 0u || fw_size > region_size) {
        return -1;
    }
    /* Reject absurdly small headers (< 64B ELF) */
    if (fw_size < 64u) {
        return -2;
    }
    return 0;
}

int enuma_venus_encode_session_init(uint8_t *out, size_t cap, uint32_t session_id,
                                    uint32_t domain, uint32_t codec, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_INIT_PKT_BYTES) {
        return -1;
    }
    put_le32(out + 0,  ENUMA_HFI_SESSION_INIT_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SYS_SESSION_INIT);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, domain);
    put_le32(out + 16, codec);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_INIT_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_session_cmd(uint8_t *out, size_t cap, uint32_t cmd_type,
                                   uint32_t session_id, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_CMD_PKT_BYTES) {
        return -1;
    }
    put_le32(out + 0, ENUMA_HFI_SESSION_CMD_PKT_BYTES);
    put_le32(out + 4, cmd_type);
    put_le32(out + 8, session_id);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_CMD_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_u32_prop(uint8_t *out, size_t cap, uint32_t session_id,
                                    uint32_t prop_id, uint32_t val, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_U32_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_U32_PKT_BYTES);
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_U32_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, prop_id);
    put_le32(out + 20, val);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_U32_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_frame_size(uint8_t *out, size_t cap, uint32_t session_id,
                                      uint32_t buffer_type, uint32_t width, uint32_t height,
                                      size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_FS_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_FS_PKT_BYTES);
    /* hfi_session_set_property_pkt: size, type, session_id, num_props, prop_id, buffer_type, width, height */
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_FS_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, ENUMA_HFI_PROP_PARAM_FRAME_SIZE);
    put_le32(out + 20, buffer_type);
    put_le32(out + 24, width);
    put_le32(out + 28, height);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_FS_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_uncompressed_fmt(uint8_t *out, size_t cap, uint32_t session_id,
                                            uint32_t buffer_type, uint32_t color_fmt,
                                            size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_FMT_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_FMT_PKT_BYTES);
    /* hfi_session_set_property_pkt: size, type, session_id, num_props, prop_id, buffer_type, color_format */
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_FMT_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, ENUMA_HFI_PROP_UNCOMPRESSED_FMT_SELECT);
    put_le32(out + 20, buffer_type);
    put_le32(out + 24, color_fmt);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_FMT_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_multistream(uint8_t *out, size_t cap, uint32_t session_id,
                                       uint32_t buffer_type, uint32_t enable,
                                       size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_MS_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_MS_PKT_BYTES);
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_MS_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, ENUMA_HFI_PROP_PARAM_VDEC_MULTI_STREAM);
    put_le32(out + 20, buffer_type);
    put_le32(out + 24, enable);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_MS_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_buf_count(uint8_t *out, size_t cap, uint32_t session_id,
                                     uint32_t buffer_type, uint32_t count_actual,
                                     size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_BCNT_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_BCNT_PKT_BYTES);
    /* 4XX/6XX hfi_buffer_count_actual_4xx: type, count_actual, count_min_host */
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_BCNT_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, ENUMA_HFI_PROP_PARAM_BUFFER_COUNT_ACTUAL);
    put_le32(out + 20, buffer_type);
    put_le32(out + 24, count_actual);
    put_le32(out + 28, count_actual);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_BCNT_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_buf_size(uint8_t *out, size_t cap, uint32_t session_id,
                                    uint32_t buffer_type, uint32_t buf_size,
                                    size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_BSZ_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_BSZ_PKT_BYTES);
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_BSZ_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, ENUMA_HFI_PROP_PARAM_BUFFER_SIZE_ACTUAL);
    put_le32(out + 20, buffer_type);
    put_le32(out + 24, buf_size);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_BSZ_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_session_get_prop(uint8_t *out, size_t cap, uint32_t session_id,
                                        uint32_t prop_id, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_GET_PROP_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_GET_PROP_PKT_BYTES);
    put_le32(out + 0,  ENUMA_HFI_SESSION_GET_PROP_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_GET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, prop_id);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_GET_PROP_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_reconf_should_release(uint32_t buf_type)
{
    /* Per Linux venus_helper_intbufs_realloc(): keep PERSIST/PERSIST_1 (0x4..0x5),
     * release & reallocate SCRATCH/SCRATCH_1/SCRATCH_2 (0x6..0x8). */
    return (buf_type >= ENUMA_HFI_BUFFER_INTERNAL_SCRATCH &&
            buf_type <= ENUMA_HFI_BUFFER_INTERNAL_SCRATCH_2) ? 1 : 0;
}

int enuma_venus_encode_release_buffer(uint8_t *out, size_t cap, uint32_t session_id,
                                      uint32_t buffer_type, uint32_t buf_size,
                                      uint32_t buf_iova, uint32_t response_req,
                                      size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_REL_BUF_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_REL_BUF_PKT_BYTES);
    /* struct hfi_session_release_buffer_pkt with num_buffers = 1 */
    put_le32(out + 0,  ENUMA_HFI_SESSION_REL_BUF_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_RELEASE_BUFFERS);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, buffer_type);
    put_le32(out + 16, buf_size);
    put_le32(out + 20, 0u);           /* extradata_size */
    put_le32(out + 24, response_req); /* response_req */
    put_le32(out + 28, 1u);           /* num_buffers */
    put_le32(out + 32, buf_iova);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_REL_BUF_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_buffer(uint8_t *out, size_t cap, uint32_t session_id,
                                  uint32_t buffer_type, uint32_t buf_size,
                                  uint32_t buf_iova, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_BUF_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_BUF_PKT_BYTES);
    /* struct hfi_session_set_buffers_pkt with num_buffers = 1 */
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_BUF_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_BUFFERS);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, buffer_type);
    put_le32(out + 16, buf_size);
    put_le32(out + 20, 0u);       /* extradata_size */
    put_le32(out + 24, buf_size); /* min_buffer_size */
    put_le32(out + 28, 1u);       /* num_buffers */
    put_le32(out + 32, buf_iova);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_BUF_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_set_plane_constraints(uint8_t *out, size_t cap, uint32_t session_id,
                                             uint32_t buffer_type, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_SET_PC_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_SET_PC_PKT_BYTES);
    /* struct hfi_uncompressed_plane_actual_constraints_info (V6 NV12 linear OPB) */
    put_le32(out + 0,  ENUMA_HFI_SESSION_SET_PC_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_SET_PROPERTY);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, 1u);
    put_le32(out + 16, ENUMA_HFI_PROP_PARAM_PLANE_CONSTRAINTS);
    put_le32(out + 20, buffer_type);
    put_le32(out + 24, 2u);    /* num_planes */
    /* plane[0]: Y */
    put_le32(out + 28, 128u);  /* stride_multiples */
    put_le32(out + 32, 8192u); /* max_stride */
    put_le32(out + 36, 32u);   /* min_plane_buffer_height_multiple */
    put_le32(out + 40, 256u);  /* buffer_alignment */
    /* plane[1]: UV */
    put_le32(out + 44, 128u);
    put_le32(out + 48, 8192u);
    put_le32(out + 52, 16u);
    put_le32(out + 56, 256u);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_SET_PC_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_etb_ts(uint8_t *out, size_t cap, uint32_t session_id,
                              uint32_t buf_iova, uint32_t alloc_len, uint32_t filled_len,
                              uint32_t input_tag, uint32_t flags, uint64_t timestamp,
                              size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_ETB_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_ETB_PKT_BYTES);
    /* struct hfi_session_empty_buffer_compressed_pkt */
    put_le32(out + 0,  ENUMA_HFI_SESSION_ETB_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_EMPTY_BUFFER);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, (uint32_t)(timestamp >> 32));
    put_le32(out + 16, (uint32_t)(timestamp & 0xFFFFFFFFu));
    put_le32(out + 20, flags);
    put_le32(out + 32, 0u);          /* offset */
    put_le32(out + 36, alloc_len);
    put_le32(out + 40, filled_len);
    put_le32(out + 44, input_tag);
    put_le32(out + 48, buf_iova);
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_ETB_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_etb(uint8_t *out, size_t cap, uint32_t session_id,
                           uint32_t buf_iova, uint32_t alloc_len, uint32_t filled_len,
                           uint32_t input_tag, uint32_t flags, size_t *out_len)
{
    return enuma_venus_encode_etb_ts(out, cap, session_id, buf_iova, alloc_len,
                                     filled_len, input_tag, flags, 0ULL, out_len);
}

int enuma_venus_parse_fbd(const uint8_t *buf, size_t len, struct enuma_hfi_fbd_info *out)
{
    if (!buf || !out || len < 84u) {
        return -1;
    }
    if (get_le32(buf + 4) != ENUMA_HFI_MSG_SESSION_FBD) {
        return -2;
    }
    out->stream_id = get_le32(buf + 12);
    out->error_type = get_le32(buf + 20);
    out->timestamp = ((uint64_t)get_le32(buf + 24) << 32) | (uint64_t)get_le32(buf + 28);
    out->flags = get_le32(buf + 32);
    out->filled_len = get_le32(buf + 52);
    out->offset = get_le32(buf + 56);
    out->output_tag = get_le32(buf + 80);
    return 0;
}

int enuma_venus_encode_ftb_stream(uint8_t *out, size_t cap, uint32_t session_id,
                                  uint32_t stream_id, uint32_t buf_iova, uint32_t alloc_len,
                                  uint32_t output_tag, size_t *out_len)
{
    if (!out || cap < ENUMA_HFI_SESSION_FTB_PKT_BYTES) {
        return -1;
    }
    memset(out, 0, ENUMA_HFI_SESSION_FTB_PKT_BYTES);
    /* struct hfi_session_fill_buffer_pkt */
    put_le32(out + 0,  ENUMA_HFI_SESSION_FTB_PKT_BYTES);
    put_le32(out + 4,  ENUMA_HFI_CMD_SESSION_FILL_BUFFER);
    put_le32(out + 8,  session_id);
    put_le32(out + 12, stream_id); /* 0 = OUTPUT (DPB), 1 = OUTPUT2 (OPB) */
    put_le32(out + 16, 0u);        /* offset */
    put_le32(out + 20, alloc_len);
    put_le32(out + 24, 0u);        /* filled_len */
    put_le32(out + 28, output_tag);
    put_le32(out + 32, buf_iova);  /* packet_buffer */
    if (out_len) {
        *out_len = ENUMA_HFI_SESSION_FTB_PKT_BYTES;
    }
    return 0;
}

int enuma_venus_encode_ftb(uint8_t *out, size_t cap, uint32_t session_id,
                           uint32_t buf_iova, uint32_t alloc_len, uint32_t output_tag,
                           size_t *out_len)
{
    return enuma_venus_encode_ftb_stream(out, cap, session_id, 0u, buf_iova, alloc_len,
                                         output_tag, out_len);
}

uint32_t enuma_venus_crc32(const uint8_t *data, size_t len)
{
    if (!data || len == 0u) {
        return 0u;
    }
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0u; i < len; ++i) {
        crc ^= (uint32_t)data[i];
        for (int b = 0; b < 8; ++b) {
            uint32_t mask = -(crc & 1u);
            crc = (crc >> 1) ^ (0xEDB88320u & mask);
        }
    }
    return ~crc;
}

int enuma_hfi_init_queue_table(uint8_t *base, size_t total_bytes, uint32_t base_iova)
{
    if (!base || total_bytes < ENUMA_HFI_TOTAL_MEM_BYTES) {
        return -1;
    }
    /* Zero with 32-bit volatile stores so arm64 never issues dc zva on WC/NC memory. */
    volatile uint32_t *z = (volatile uint32_t *)(void *)base;
    size_t nwords = ENUMA_HFI_TOTAL_MEM_BYTES / 4u;
    for (size_t i = 0u; i < nwords; ++i) {
        z[i] = 0u;
    }

    volatile struct enuma_hfi_queue_table_header *tbl =
        (volatile struct enuma_hfi_queue_table_header *)(void *)base;
    tbl->version = 0u;
    tbl->size = (uint32_t)(sizeof(struct enuma_hfi_queue_table_header) +
                           ENUMA_HFI_IFACEQ_NUM * sizeof(struct enuma_hfi_queue_header));
    tbl->qhdr0_offset = (uint32_t)sizeof(struct enuma_hfi_queue_table_header);
    tbl->qhdr_size = (uint32_t)sizeof(struct enuma_hfi_queue_header);
    tbl->num_q = ENUMA_HFI_IFACEQ_NUM;
    tbl->num_active_q = ENUMA_HFI_IFACEQ_NUM;

    for (uint32_t i = 0u; i < ENUMA_HFI_IFACEQ_NUM; ++i) {
        volatile struct enuma_hfi_queue_header *qh =
            (volatile struct enuma_hfi_queue_header *)enuma_hfi_get_qhdr(base, i);
        qh->status = 1u;
        qh->start_addr = base_iova + ENUMA_HFI_QUEUE_TABLE_BYTES + i * ENUMA_HFI_IFACEQ_QUEUE_SIZE;
        qh->type = ENUMA_HFI_IFACEQ_DFLT_QHDR | i; /* 0=CMD, 1=MSG, 2=DBG per Linux hfi_venus.c */
        qh->q_size = ENUMA_HFI_IFACEQ_QUEUE_SIZE / 4u; /* DWORDs per Linux hfi_venus.c */
        qh->pkt_size = 0u; /* variable-length packets */
        qh->rx_wm = 1u;
        qh->tx_wm = 1u;
        qh->rx_req = 1u;
        qh->tx_req = 0u;
        qh->read_idx = 0u;
        qh->write_idx = 0u;
    }
    /* Initialize SFR buffer size at start of SFR region */
    *(volatile uint32_t *)(void *)(base + ENUMA_HFI_SFR_OFFSET) = ENUMA_HFI_SFR_SIZE;
    ENUMA_HFI_MB();
    return 0;
}

struct enuma_hfi_queue_header *enuma_hfi_get_qhdr(uint8_t *base, uint32_t q_idx)
{
    if (!base || q_idx >= ENUMA_HFI_IFACEQ_NUM) {
        return NULL;
    }
    size_t off = sizeof(struct enuma_hfi_queue_table_header) +
                 (size_t)q_idx * sizeof(struct enuma_hfi_queue_header);
    return (struct enuma_hfi_queue_header *)(void *)(base + off);
}

static uint8_t *queue_data_ptr(uint8_t *base, uint32_t q_idx)
{
    return base + ENUMA_HFI_QUEUE_TABLE_BYTES + (size_t)q_idx * ENUMA_HFI_IFACEQ_QUEUE_SIZE;
}

int enuma_hfi_queue_write(uint8_t *base, uint32_t q_idx, const uint8_t *pkt, size_t pkt_bytes)
{
    if (!base || !pkt || q_idx >= ENUMA_HFI_IFACEQ_NUM || pkt_bytes == 0u || (pkt_bytes & 3u) != 0u) {
        return -1;
    }
    volatile struct enuma_hfi_queue_header *qh =
        (volatile struct enuma_hfi_queue_header *)enuma_hfi_get_qhdr(base, q_idx);
    uint32_t q_words = qh->q_size; /* DWORDs */
    uint32_t pkt_words = (uint32_t)(pkt_bytes / 4u);
    if (q_words == 0u || pkt_words >= q_words) {
        return -2;
    }

    uint32_t r = qh->read_idx;
    uint32_t w = qh->write_idx;
    ENUMA_HFI_MB();
    if (r >= q_words || w >= q_words) {
        return -3;
    }
    uint32_t free_words = (r > w) ? (r - w - 1u) : (q_words - (w - r) - 1u);
    if (pkt_words > free_words) {
        return -4; /* queue full */
    }

    volatile uint32_t *qwords = (volatile uint32_t *)(void *)queue_data_ptr(base, q_idx);
    uint32_t cur = w;
    for (uint32_t i = 0u; i < pkt_words; ++i) {
        qwords[cur] = get_le32(pkt + (size_t)i * 4u);
        cur++;
        if (cur >= q_words) {
            cur = 0u;
        }
    }
    ENUMA_HFI_MB();
    qh->write_idx = cur;
    ENUMA_HFI_MB();
    return 0;
}

int enuma_hfi_queue_read(uint8_t *base, uint32_t q_idx, uint8_t *out_pkt, size_t out_cap, size_t *out_len)
{
    if (!base || !out_pkt || q_idx >= ENUMA_HFI_IFACEQ_NUM || out_cap < 4u) {
        return -1;
    }
    volatile struct enuma_hfi_queue_header *qh =
        (volatile struct enuma_hfi_queue_header *)enuma_hfi_get_qhdr(base, q_idx);
    uint32_t q_words = qh->q_size; /* DWORDs */
    uint32_t r = qh->read_idx;
    uint32_t w = qh->write_idx;
    ENUMA_HFI_MB();
    if (q_words == 0u || r >= q_words || w >= q_words) {
        return -2;
    }
    if (r == w) {
        return 1; /* queue empty */
    }

    const volatile uint32_t *qwords = (const volatile uint32_t *)(const void *)queue_data_ptr(base, q_idx);
    uint32_t pkt_bytes = qwords[r];
    if (pkt_bytes < 4u || (pkt_bytes & 3u) != 0u) {
        return -3;
    }
    uint32_t pkt_words = pkt_bytes / 4u;
    uint32_t avail_words = (w >= r) ? (w - r) : (q_words - r + w);
    if (pkt_words > avail_words || pkt_bytes > out_cap) {
        return -4;
    }

    uint32_t cur = r;
    for (uint32_t i = 0u; i < pkt_words; ++i) {
        put_le32(out_pkt + (size_t)i * 4u, qwords[cur]);
        cur++;
        if (cur >= q_words) {
            cur = 0u;
        }
    }
    ENUMA_HFI_MB();
    qh->read_idx = cur;
    ENUMA_HFI_MB();
    if (out_len) {
        *out_len = pkt_bytes;
    }
    return 0;
}

int enuma_venus_sample_is_all_zero(const uint8_t *y_head, const uint8_t *y_mid,
                                   const uint8_t *uv_head, uint32_t sample_len)
{
    if (!y_head || !y_mid || !uv_head || sample_len == 0u) {
        return 0;
    }
    for (uint32_t i = 0u; i < sample_len; ++i) {
        if ((y_head[i] | y_mid[i] | uv_head[i]) != 0u) {
            return 0;
        }
    }
    return 1;
}

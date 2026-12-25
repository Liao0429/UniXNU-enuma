// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8250-AC (kona) Venus 5.x backend implementing the 8-function IrisMedia.h
// stateful V4L2 decoder abstraction for VtHost.cpp.
// Strictly gated behind boot-arg enuma-venus=1 (default 0 / disabled).

#include "IrisMedia.h"
#include "EnumaVenus.h"
#include "EnumaVenusCore.h"

#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <libkern/OSAtomic.h>
#include <string.h>

namespace {

enum : uint32_t {
    IocGFmt = 4,
    IocSFmt = 5,
    IocReqbufs = 8,
    IocQuerybuf = 9,
    IocQbuf = 15,
    IocStreamon = 18,
    IocStreamoff = 19,
    IocGCtrl = 27,
    IocSCtrl = 28,
    IocEnumFramesizes = 74,
    IocSubscribeEvent = 90,
    IocDecoderCmd = 96,
    TypeCaptureMplane = 9,
    TypeOutputMplane = 10,
    CidMinBuffersForCapture = 0x00980927u,
    CidDecDisplayDelay = 0x00990b8du,
    CidDecDisplayDelayEnable = 0x00990b8eu,
    DecCmdStart = 0,
    DecCmdStop = 1,
    MediaEvtError = 0,
    MediaEvtDqbuf = 1,
    MediaEvtEvent = 2,
};

constexpr uint32_t PixH264 = 0x34363248u; /* 'H264' */
constexpr uint32_t PixHevc = 0x43564548u; /* 'HEVC' */
constexpr uint32_t PixNv12 = 0x3231564Eu; /* 'NV12' */

struct V4l2Buffer {
    uint32_t index, type, bytesused, flags, field, pad0;
    int64_t sec, usec;
    uint8_t timecode[16];
    uint32_t sequence, memory;
    uint64_t m;
    uint32_t length, reserved2, request_fd, pad1;
    struct { uint32_t bytesused, length; uint64_t m; uint32_t data_offset, reserved[11]; } plane;
};

struct V4l2Format {
    uint32_t type, pad;
    uint32_t width, height, pixelformat, field, colorspace;
    struct { uint32_t sizeimage, bytesperline; uint16_t reserved[6]; } planes[8];
    uint8_t num_planes, flags, ycbcr, quantization, xfer, reserved[7];
    uint8_t rest[8];
};

struct V4l2Reqbufs {
    uint32_t count, type, memory, capabilities;
    uint8_t flags;
    uint8_t reserved[3];
};

struct V4l2FrmSizeEnum {
    uint32_t index, pixel_format, type;
    union {
        struct { uint32_t width, height; } discrete;
        struct { uint32_t min_w, max_w, step_w, min_h, max_h, step_h; } stepwise;
    };
    uint32_t reserved[2];
};

struct V4l2Control {
    uint32_t id;
    int32_t value;
};

struct V4l2DecoderCmd {
    uint32_t cmd;
    uint32_t flags;
    uint32_t raw[16];
};

constexpr unsigned kMaxSessions = 4;

struct MediaSession {
    bool used;
    uint32_t id;
    uint32_t codec;      /* ENUMA_HFI_VIDEO_CODEC_* */
    uint32_t out_pixfmt; /* PixH264 / PixHevc */
    uint32_t width;
    uint32_t height;
    bool out_streaming;
    bool cap_streaming;
    bool hfi_open;
    uint32_t in_count;
    uint32_t cap_count;
};

static IOLock *g_media_lock = nullptr;
static void (*g_sink)(void *, const uint8_t *, uint32_t) = nullptr;
static void *g_sink_ctx = nullptr;
static MediaSession g_sessions[kMaxSessions] = {};
static uint32_t g_next_sid = 0x300u;

static inline void ensure_lock(void)
{
    if (!g_media_lock) g_media_lock = IOLockAlloc();
}

static MediaSession *find_session(uint32_t sid)
{
    for (unsigned i = 0; i < kMaxSessions; ++i) {
        if (g_sessions[i].used && g_sessions[i].id == sid) return &g_sessions[i];
    }
    return nullptr;
}

static void emit_error(uint32_t sid)
{
    if (!g_sink) return;
    uint32_t pkt[2] = { MediaEvtError, sid };
    g_sink(g_sink_ctx, reinterpret_cast<const uint8_t *>(pkt), sizeof(pkt));
}

static void hfi_wait_discard(uint32_t want_type, uint32_t timeout_ms)
{
    static uint8_t rx[4096];
    for (uint32_t t = 0u; t < timeout_ms; t += 5u) {
        uint32_t rlen = 0u;
        while (enuma_venus_read_msg(rx, sizeof(rx), &rlen) == 0) {
            if (rlen >= 8u) {
                uint32_t mt = uint32_t(rx[4]) | (uint32_t(rx[5]) << 8) |
                              (uint32_t(rx[6]) << 16) | (uint32_t(rx[7]) << 24);
                if (mt == want_type) return;
            }
        }
        IOSleep(5u);
    }
}

} // namespace

unsigned iris_media_devices(void)
{
    return IrisMediaDevices;
}

bool iris_media_is_up(unsigned device)
{
    return device == IrisMediaDecoder && enuma_venus_is_ready() != 0;
}

const char *iris_media_card(unsigned device)
{
    return (device == IrisMediaDecoder) ? "qcom-venus-sm8250" : "";
}

void iris_media_set_sink(unsigned device,
                         void (*sink)(void *context, const uint8_t *event, uint32_t size),
                         void *context)
{
    if (device != IrisMediaDecoder) return;
    ensure_lock();
    IOLockLock(g_media_lock);
    g_sink = sink;
    g_sink_ctx = context;
    IOLockUnlock(g_media_lock);
}

int iris_media_open(unsigned device, uint32_t *session)
{
    if (device != IrisMediaDecoder || !session) return 22; /* EINVAL */
    if (!enuma_venus_is_ready()) return 19; /* ENODEV */
    ensure_lock();
    IOLockLock(g_media_lock);
    MediaSession *slot = nullptr;
    for (unsigned i = 0; i < kMaxSessions; ++i) {
        if (!g_sessions[i].used) { slot = &g_sessions[i]; break; }
    }
    if (!slot) {
        IOLockUnlock(g_media_lock);
        return 12; /* ENOMEM */
    }
    memset(slot, 0, sizeof(*slot));
    slot->used = true;
    slot->id = g_next_sid++;
    slot->codec = ENUMA_HFI_VIDEO_CODEC_H264;
    slot->out_pixfmt = PixH264;
    slot->width = 320u;
    slot->height = 240u;
    slot->in_count = 4u;
    slot->cap_count = 8u;
    *session = slot->id;
    IOLockUnlock(g_media_lock);
    return 0;
}

int iris_media_close(unsigned device, uint32_t session)
{
    if (device != IrisMediaDecoder) return 22;
    ensure_lock();
    IOLockLock(g_media_lock);
    MediaSession *s = find_session(session);
    if (!s) {
        IOLockUnlock(g_media_lock);
        return 2; /* ENOENT */
    }
    if (s->hfi_open) {
        uint8_t pkt[32];
        size_t plen = 0u;
        if (enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SESSION_STOP, s->id, &plen) == 0) {
            (void)enuma_venus_send_cmd(pkt, static_cast<uint32_t>(plen));
            hfi_wait_discard(ENUMA_HFI_MSG_SESSION_STOP_DONE, 200u);
        }
        if (enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SESSION_RELEASE_RES, s->id, &plen) == 0) {
            (void)enuma_venus_send_cmd(pkt, static_cast<uint32_t>(plen));
            hfi_wait_discard(ENUMA_HFI_MSG_SESSION_REL_RES_DONE, 200u);
        }
        if (enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SYS_SESSION_END, s->id, &plen) == 0) {
            (void)enuma_venus_send_cmd(pkt, static_cast<uint32_t>(plen));
            hfi_wait_discard(ENUMA_HFI_MSG_SYS_SESSION_END_DONE, 200u);
        }
    }
    memset(s, 0, sizeof(*s));
    IOLockUnlock(g_media_lock);
    return 0;
}

int iris_media_ioctl(unsigned device, uint32_t session, uint32_t code,
                                void *payload, uint32_t out, uint32_t in)
{
    (void)out; (void)in;
    if (device != IrisMediaDecoder) return 22;
    ensure_lock();
    IOLockLock(g_media_lock);
    MediaSession *s = find_session(session);
    if (!s) {
        IOLockUnlock(g_media_lock);
        return 2;
    }

    int rc = 0;
    switch (code) {
    case IocEnumFramesizes: {
        auto *fs = static_cast<V4l2FrmSizeEnum *>(payload);
        if (!fs || fs->index > 0 || (fs->pixel_format != PixH264 && fs->pixel_format != PixHevc)) {
            rc = 22;
            break;
        }
        fs->type = 2; /* V4L2_FRMSIZE_TYPE_STEPWISE */
        fs->stepwise.min_w = 128u;
        fs->stepwise.max_w = 3840u;
        fs->stepwise.step_w = 16u;
        fs->stepwise.min_h = 128u;
        fs->stepwise.max_h = 2160u;
        fs->stepwise.step_h = 16u;
        break;
    }
    case IocSFmt: {
        auto *fmt = static_cast<V4l2Format *>(payload);
        if (!fmt) { rc = 22; break; }
        if (fmt->type == TypeOutputMplane) {
            if (fmt->pixelformat != PixH264 && fmt->pixelformat != PixHevc) { rc = 22; break; }
            s->out_pixfmt = fmt->pixelformat;
            s->codec = (fmt->pixelformat == PixHevc) ? ENUMA_HFI_VIDEO_CODEC_HEVC : ENUMA_HFI_VIDEO_CODEC_H264;
            s->width = fmt->width ? fmt->width : 320u;
            s->height = fmt->height ? fmt->height : 240u;
            fmt->num_planes = 1;
            if (!fmt->planes[0].sizeimage) fmt->planes[0].sizeimage = 2u << 20;
        } else if (fmt->type == TypeCaptureMplane) {
            fmt->pixelformat = PixNv12;
            fmt->num_planes = 1;
            uint32_t stride = (s->width + 127u) & ~127u;
            uint32_t h_align = (s->height + 31u) & ~31u;
            fmt->width = s->width;
            fmt->height = s->height;
            fmt->planes[0].bytesperline = stride;
            fmt->planes[0].sizeimage = stride * h_align + stride * ((s->height / 2u + 15u) & ~15u);
        } else {
            rc = 22;
        }
        break;
    }
    case IocGFmt: {
        auto *fmt = static_cast<V4l2Format *>(payload);
        if (!fmt) { rc = 22; break; }
        if (fmt->type == TypeCaptureMplane) {
            fmt->pixelformat = PixNv12;
            fmt->width = s->width;
            fmt->height = s->height;
            fmt->num_planes = 1;
            uint32_t stride = (s->width + 127u) & ~127u;
            uint32_t h_align = (s->height + 31u) & ~31u;
            fmt->planes[0].bytesperline = stride;
            fmt->planes[0].sizeimage = stride * h_align + stride * ((s->height / 2u + 15u) & ~15u);
        } else if (fmt->type == TypeOutputMplane) {
            fmt->pixelformat = s->out_pixfmt;
            fmt->width = s->width;
            fmt->height = s->height;
            fmt->num_planes = 1;
            fmt->planes[0].sizeimage = 2u << 20;
        } else {
            rc = 22;
        }
        break;
    }
    case IocReqbufs: {
        auto *rb = static_cast<V4l2Reqbufs *>(payload);
        if (!rb) { rc = 22; break; }
        if (rb->type == TypeOutputMplane) {
            s->in_count = rb->count ? rb->count : 4u;
            rb->count = s->in_count;
        } else if (rb->type == TypeCaptureMplane) {
            s->cap_count = rb->count ? rb->count : 8u;
            rb->count = s->cap_count;
        }
        break;
    }
    case IocQuerybuf:
    case IocSubscribeEvent:
    case IocSCtrl:
        break;
    case IocGCtrl: {
        auto *ctrl = static_cast<V4l2Control *>(payload);
        if (!ctrl) { rc = 22; break; }
        if (ctrl->id == CidMinBuffersForCapture) ctrl->value = 6;
        else if (ctrl->id == CidDecDisplayDelay) ctrl->value = 0;
        else if (ctrl->id == CidDecDisplayDelayEnable) ctrl->value = 1;
        else rc = 22;
        break;
    }
    case IocStreamon: {
        uint32_t qtype = payload ? *static_cast<uint32_t *>(payload) : 0u;
        if (qtype == TypeOutputMplane) {
            if (!s->hfi_open && enuma_venus_is_ready()) {
                uint8_t pkt[64];
                size_t plen = 0u;
                if (enuma_venus_encode_session_init(pkt, sizeof(pkt), s->id,
                                                    ENUMA_HFI_SESSION_TYPE_DEC, s->codec, &plen) == 0 &&
                    enuma_venus_send_cmd(pkt, static_cast<uint32_t>(plen)) == 0) {
                    hfi_wait_discard(ENUMA_HFI_MSG_SYS_SESSION_INIT_DONE, 500u);
                    s->hfi_open = true;
                }
            }
            s->out_streaming = true;
        } else if (qtype == TypeCaptureMplane) {
            s->cap_streaming = true;
        }
        break;
    }
    case IocStreamoff: {
        uint32_t qtype = payload ? *static_cast<uint32_t *>(payload) : 0u;
        if (qtype == TypeOutputMplane) s->out_streaming = false;
        else if (qtype == TypeCaptureMplane) s->cap_streaming = false;
        break;
    }
    case IocDecoderCmd: {
        auto *cmd = static_cast<V4l2DecoderCmd *>(payload);
        if (!cmd) { rc = 22; break; }
        if (cmd->cmd == DecCmdStop) {
            /* Signal EOS / drain cleanly without blocking guest thread */
            if (s->hfi_open) {
                uint8_t pkt[64];
                size_t plen = 0u;
                if (enuma_venus_encode_session_cmd(pkt, sizeof(pkt), ENUMA_HFI_CMD_SESSION_STOP, s->id, &plen) == 0) {
                    (void)enuma_venus_send_cmd(pkt, static_cast<uint32_t>(plen));
                }
            }
        }
        (void)DecCmdStart;
        break;
    }
    default:
        rc = 25; /* ENOTTY */
        break;
    }
    IOLockUnlock(g_media_lock);
    return rc;
}

int iris_media_qbuf(unsigned device, uint32_t session, void *v4l2_buffer,
                               IOMemoryDescriptor *memory)
{
    if (device != IrisMediaDecoder || !v4l2_buffer) return 22;
    auto *vb = static_cast<V4l2Buffer *>(v4l2_buffer);
    ensure_lock();
    IOLockLock(g_media_lock);
    MediaSession *s = find_session(session);
    if (!s) {
        IOLockUnlock(g_media_lock);
        return 2;
    }
    if (!memory) {
        IOLockUnlock(g_media_lock);
        return 22;
    }
    IOByteCount seg = 0;
    uint64_t pa = memory->getPhysicalSegment(0, &seg, kIOMemoryMapperNone);
    if (!pa || pa >= 0x100000000ULL) {
        emit_error(session);
        IOLockUnlock(g_media_lock);
        return 14; /* EFAULT */
    }
    if (s->hfi_open) {
        uint8_t pkt[64];
        size_t plen = 0u;
        if (vb->type == TypeOutputMplane) {
            if (enuma_venus_encode_etb(pkt, sizeof(pkt), s->id, static_cast<uint32_t>(pa),
                                       vb->plane.length, vb->plane.bytesused,
                                       vb->index, 0x10u, &plen) == 0) {
                (void)enuma_venus_send_cmd(pkt, static_cast<uint32_t>(plen));
            }
        } else if (vb->type == TypeCaptureMplane) {
            if (enuma_venus_encode_ftb_stream(pkt, sizeof(pkt), s->id, 1u,
                                              static_cast<uint32_t>(pa),
                                              vb->plane.length, vb->index, &plen) == 0) {
                (void)enuma_venus_send_cmd(pkt, static_cast<uint32_t>(plen));
            }
        }
    }
    (void)MediaEvtDqbuf; (void)MediaEvtEvent;
    IOLockUnlock(g_media_lock);
    return 0;
}

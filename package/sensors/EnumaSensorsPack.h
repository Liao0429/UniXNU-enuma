/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Copyright (c) 2026, UniXNU contributors. All rights reserved.
 *
 * Pure-C, zero-allocation read-only reader for the SNSPACK1 sensor config/registry
 * pack format (matching shinyquagsire23-UniXNU-pdx203/scripts/pack-pdx203-sensors.py
 * byte-for-byte).
 *
 * Wire format:
 *   Header (12 bytes): "SNSPACK1" (8 B), uint32_t count (LE)
 *   Entries (count records, sorted by path):
 *     uint16_t path_len (LE)
 *     uint32_t data_len (LE)
 *     uint8_t  path[path_len]   (canonical absolute path starting with '/', NOT NUL-terminated)
 *     uint8_t  data[data_len]
 */
#ifndef ENUMA_SENSORS_PACK_H
#define ENUMA_SENSORS_PACK_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ENUMA_SNSPACK_MAGIC        "SNSPACK1"
#define ENUMA_SNSPACK_MAGIC_LEN    8u
#define ENUMA_SNSPACK_HDR_LEN      12u
#define ENUMA_SNSPACK_MAX_ENTRIES  4096u

typedef struct {
    const uint8_t *blob;
    size_t blob_len;
    uint32_t count;
} EnumaSnsPack;

typedef struct {
    const char *path;     /* NOT NUL-terminated; length is path_len */
    uint16_t path_len;
    const uint8_t *data;
    uint32_t size;
} EnumaSnsPackEntry;

static inline uint16_t enuma_sp_rd16(const uint8_t *p) {
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static inline uint32_t enuma_sp_rd32(const uint8_t *p) {
    return (uint32_t)p[0]
         | ((uint32_t)p[1] << 8)
         | ((uint32_t)p[2] << 16)
         | ((uint32_t)p[3] << 24);
}

/* Validate an in-memory SNSPACK1 blob upfront (magic, count, and every record's bounds).
 * Returns 0 on success, negative errno (-22 EINVAL, -71 EPROTO) on corruption. */
static inline int enuma_snspack_init(EnumaSnsPack *pack, const void *blob, size_t blob_len) {
    if (!pack) return -22;
    memset(pack, 0, sizeof(*pack));
    if (!blob || blob_len < ENUMA_SNSPACK_HDR_LEN) return -71;

    const uint8_t *b = (const uint8_t *)blob;
    if (memcmp(b, ENUMA_SNSPACK_MAGIC, ENUMA_SNSPACK_MAGIC_LEN) != 0) return -71;

    const uint32_t count = enuma_sp_rd32(b + 8u);
    if (count == 0u || count > ENUMA_SNSPACK_MAX_ENTRIES) return -71;

    size_t at = ENUMA_SNSPACK_HDR_LEN;
    for (uint32_t i = 0; i < count; ++i) {
        if (6u > blob_len - at) return -71;
        const uint16_t plen = enuma_sp_rd16(b + at);
        const uint32_t sz   = enuma_sp_rd32(b + at + 2u);
        at += 6u;
        if (plen == 0u || (size_t)plen > blob_len - at) return -71;
        if (b[at] != '/') return -71;
        for (uint16_t k = 0; k < plen; ++k) {
            if (b[at + k] == '\0') return -71;
        }
        at += (size_t)plen;
        if ((size_t)sz > blob_len - at) return -71;
        at += (size_t)sz;
    }

    if (at != blob_len) return -71;
    pack->blob = b;
    pack->blob_len = blob_len;
    pack->count = count;
    return 0;
}

/* Read entry at index in [0, pack->count). Returns 0 on success, -22/-71 on error. */
static inline int enuma_snspack_entry_at(const EnumaSnsPack *pack, uint32_t index,
                                         EnumaSnsPackEntry *out_entry) {
    if (!pack || !pack->blob || !out_entry || index >= pack->count) return -22;
    const uint8_t *b = pack->blob;
    size_t at = ENUMA_SNSPACK_HDR_LEN;
    for (uint32_t i = 0; i <= index; ++i) {
        if (6u > pack->blob_len - at) return -71;
        const uint16_t plen = enuma_sp_rd16(b + at);
        const uint32_t sz   = enuma_sp_rd32(b + at + 2u);
        at += 6u;
        if ((size_t)plen > pack->blob_len - at) return -71;
        const char *p = (const char *)(b + at);
        at += (size_t)plen;
        if ((size_t)sz > pack->blob_len - at) return -71;
        if (i == index) {
            out_entry->path = p;
            out_entry->path_len = plen;
            out_entry->data = b + at;
            out_entry->size = sz;
            return 0;
        }
        at += (size_t)sz;
    }
    return -71;
}

/* Exact path lookup inside validated SNSPACK1 pack.
 * Returns 0 on hit (sets *out_data / *out_size), -2 (ENOENT) if absent, -22 on bad args. */
static inline int enuma_snspack_find(const EnumaSnsPack *pack, const char *path,
                                     const uint8_t **out_data, uint32_t *out_size) {
    if (!pack || !pack->blob || !path || path[0] != '/') return -22;
    const size_t want_len = strlen(path);
    if (want_len == 0u || want_len > 0xFFFFu) return -22;

    const uint8_t *b = pack->blob;
    size_t at = ENUMA_SNSPACK_HDR_LEN;
    for (uint32_t i = 0; i < pack->count; ++i) {
        const uint16_t plen = enuma_sp_rd16(b + at);
        const uint32_t sz   = enuma_sp_rd32(b + at + 2u);
        at += 6u;
        if (plen == want_len && memcmp(b + at, path, want_len) == 0) {
            if (out_data) *out_data = b + at + plen;
            if (out_size) *out_size = sz;
            return 0;
        }
        at += (size_t)plen + (size_t)sz;
    }
    return -2;
}

/* Return 1 if dir_path is "/" or is a parent prefix of at least one entry in pack. */
static inline int enuma_snspack_is_dir(const EnumaSnsPack *pack, const char *dir_path) {
    if (!pack || !pack->blob || !dir_path || dir_path[0] != '/') return 0;
    const size_t dlen = strlen(dir_path);
    if (dlen == 1u) return 1; /* "/" */

    const uint8_t *b = pack->blob;
    size_t at = ENUMA_SNSPACK_HDR_LEN;
    for (uint32_t i = 0; i < pack->count; ++i) {
        const uint16_t plen = enuma_sp_rd16(b + at);
        const uint32_t sz   = enuma_sp_rd32(b + at + 2u);
        at += 6u;
        if (plen > dlen && memcmp(b + at, dir_path, dlen) == 0 && b[at + dlen] == '/') {
            return 1;
        }
        at += (size_t)plen + (size_t)sz;
    }
    return 0;
}

/* Canonicalize a DSP path into pack's canonical form:
 * resolves '.' and '..', folds repeated slashes, and aliases:
 *   /system/vendor/...      -> /vendor/...
 *   /mnt/vendor/persist/... -> /persist/...
 * Relative paths start at base (e.g. "/vendor/etc/sensors").
 * Returns output length (excluding NUL), or 0 on overflow/bad input. */
static inline size_t enuma_snspack_canonicalize(const char *base, const char *path,
                                                char *out, size_t cap) {
    if (!path || !out || cap < 2u) return 0u;
    char joined[512];
    if (path[0] == '/') {
        const size_t plen = strlen(path);
        if (plen >= sizeof(joined)) return 0u;
        memcpy(joined, path, plen + 1u);
    } else {
        if (!base || base[0] != '/') return 0u;
        const size_t blen = strlen(base);
        const size_t plen = strlen(path);
        if (blen + 1u + plen >= sizeof(joined)) return 0u;
        memcpy(joined, base, blen);
        joined[blen] = '/';
        memcpy(joined + blen + 1u, path, plen + 1u);
    }

    size_t n = 0u;
    out[0] = '\0';
    for (const char *p = joined; *p;) {
        while (*p == '/') ++p;
        if (!*p) break;
        const char *end = p;
        while (*end && *end != '/') ++end;
        const size_t len = (size_t)(end - p);
        if (len == 1u && p[0] == '.') {
            p = end;
            continue;
        }
        if (len == 2u && p[0] == '.' && p[1] == '.') {
            while (n > 0u && out[n - 1u] != '/') --n;
            if (n > 0u) --n;
            out[n] = '\0';
            p = end;
            continue;
        }
        if (n + 1u + len + 1u > cap) return 0u;
        out[n++] = '/';
        memcpy(out + n, p, len);
        n += len;
        out[n] = '\0';
        p = end;
    }
    if (n == 0u) {
        out[0] = '/';
        out[1] = '\0';
        n = 1u;
    }

    static const struct {
        const char *prefix;
        size_t plen;
        const char *repl;
        size_t rlen;
    } kAliases[2] = {
        {"/system/vendor", 14u, "/vendor", 7u},
        {"/mnt/vendor/persist", 19u, "/persist", 8u},
    };
    for (unsigned i = 0; i < 2u; ++i) {
        const size_t pl = kAliases[i].plen;
        const size_t rl = kAliases[i].rlen;
        if (n >= pl && memcmp(out, kAliases[i].prefix, pl) == 0 &&
            (out[pl] == '\0' || out[pl] == '/')) {
            memmove(out + rl, out + pl, n - pl + 1u);
            memcpy(out, kAliases[i].repl, rl);
            n = n - pl + rl;
            break;
        }
    }
    return n;
}

#ifdef __cplusplus
}
#endif

#endif /* ENUMA_SENSORS_PACK_H */

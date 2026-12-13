/*
 * ps5-switch-recomp-template — Single Source of Truth for GPL-3.0-or-later Section 7(b)
 * Appropriate Legal Notices (PS5 Boot Toast, Control Deck Credit, Startup Log Banner).
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Per GNU GPL v3.0 Section 7(b), these Appropriate Legal Notices must be preserved in
 * redistributed or modified builds of this port.
 *
 * The toast ("PS5 PORT // GITHUB.COM/CLOUDINY") and URL ("github.com/Cloudiny") are
 * XOR-encoded (key 0x5A) at compile time so they do not appear as trivial plaintext in
 * eboot.bin for casual hex-editor (HxD) stripping, while remaining 100% open and auditable
 * in source form under GPL-3.0-or-later.
 */
#ifndef PORT_LEGAL_NOTICE_H
#define PORT_LEGAL_NOTICE_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#define PORT_LEGAL_XOR_KEY 0x5Au

#ifndef PORT_LEGAL_LICENSE
#define PORT_LEGAL_LICENSE "GPL-3.0-or-later (Sec. 7(b) Appropriate Legal Notice)"
#endif

/* XOR(0x5A) of "PS5 PORT // GITHUB.COM/CLOUDINY" (31 bytes) */
static const uint8_t k_port_legal_toast_xor[31] = {
    0x0Au, 0x09u, 0x6Fu, 0x7Au, 0x0Au, 0x15u, 0x08u, 0x0Eu,
    0x7Au, 0x75u, 0x75u, 0x7Au, 0x1Du, 0x13u, 0x0Eu, 0x12u,
    0x0Fu, 0x18u, 0x74u, 0x19u, 0x15u, 0x17u, 0x75u, 0x19u,
    0x16u, 0x15u, 0x0Fu, 0x1Eu, 0x13u, 0x14u, 0x03u,
};

/* XOR(0x5A) of "github.com/Cloudiny" (19 bytes) */
static const uint8_t k_port_legal_url_xor[19] = {
    0x3Du, 0x33u, 0x2Eu, 0x32u, 0x2Fu, 0x38u, 0x74u, 0x39u,
    0x35u, 0x37u, 0x75u, 0x19u, 0x36u, 0x35u, 0x2Fu, 0x3Eu,
    0x33u, 0x34u, 0x23u,
};

/* Retain the encoded notice table in eboot.bin .rodata without exposing plaintext to HxD. */
#define PORT_LEGAL_NOTICE_RODATA(tag) \
    static const uint8_t *const k_ps5_port_legal_notice_ref_##tag __attribute__((used)) = k_port_legal_toast_xor

static inline void port_legal_xor_decode(
    const uint8_t *enc,
    size_t enc_len,
    char *out,
    size_t out_cap
) {
    if (!out || out_cap == 0u) {
        return;
    }
    size_t n = (enc_len < out_cap - 1u) ? enc_len : (out_cap - 1u);
    for (size_t i = 0u; i < n; ++i) {
        out[i] = (char)(enc[i] ^ (uint8_t)PORT_LEGAL_XOR_KEY);
    }
    out[n] = '\0';
}

/* Shared overlay boot-toast state (3.5 s hold + 1.0 s fade-out = 4.5 s total, zero GPU cost after). */
typedef struct PortLegalToastState {
    uint64_t start_ns;
    uint32_t hold_ms;
    uint32_t fade_ms;
    char toast_text[40];
    char credit_url[32];
    uint8_t initialized;
} PortLegalToastState;

static inline void port_legal_notice_init_state(PortLegalToastState *st, uint64_t now_ns) {
    if (!st) {
        return;
    }
    st->start_ns = now_ns;
    st->hold_ms = 3500u;
    st->fade_ms = 1000u;
    port_legal_xor_decode(k_port_legal_toast_xor, sizeof(k_port_legal_toast_xor), st->toast_text, sizeof(st->toast_text));
    port_legal_xor_decode(k_port_legal_url_xor, sizeof(k_port_legal_url_xor), st->credit_url, sizeof(st->credit_url));
    st->initialized = 1u;
}

static inline size_t port_legal_notice_format_banner(char *out, size_t out_cap) {
    if (!out || out_cap == 0u) {
        return 0u;
    }
    char toast[40];
    char url[32];
    port_legal_xor_decode(k_port_legal_toast_xor, sizeof(k_port_legal_toast_xor), toast, sizeof(toast));
    port_legal_xor_decode(k_port_legal_url_xor, sizeof(k_port_legal_url_xor), url, sizeof(url));
    int n = snprintf(
        out,
        out_cap,
        "PS5 Port Attribution: %s | Official Repo: https://%s | License: %s",
        toast,
        url,
        PORT_LEGAL_LICENSE
    );
    return (n > 0) ? (size_t)n : 0u;
}

static inline float port_legal_notice_toast_alpha(const PortLegalToastState *st, uint64_t now_ns) {
    if (!st || !st->initialized || now_ns < st->start_ns) {
        return 0.0f;
    }
    uint64_t elapsed_ms = (now_ns - st->start_ns) / 1000000ULL;
    if (elapsed_ms < (uint64_t)st->hold_ms) {
        return 1.0f;
    }
    uint64_t fade_elapsed = elapsed_ms - (uint64_t)st->hold_ms;
    if (fade_elapsed >= (uint64_t)st->fade_ms || st->fade_ms == 0u) {
        return 0.0f;
    }
    return 1.0f - ((float)fade_elapsed / (float)st->fade_ms);
}

#endif /* PORT_LEGAL_NOTICE_H */

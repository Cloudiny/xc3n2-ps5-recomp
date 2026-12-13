/*
 * xc3n2-ps5-recomp — Hardware-Verified PS5 FW 13.59 39-bit Identity Guest VA Layout
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Verified live on PS5 FW 13.590.001 (PPSA99207 Phase 0 Smoke Gate):
 *   - All 7 upstream nxrt identity VA regions reserve cleanly (each <= 12 GiB <= 16 GiB limit)
 *   - Dual-VA alias mapping over PS5_KERNEL_DIRECT_TYPE_CPU (12) passes bidirectional coherence
 *   - Zero relocation needed relative to upstream recomp/games/fefw/config.py!
 */
#ifndef XC3N2_PS5_VA_H
#define XC3N2_PS5_VA_H

#include <stdint.h>

#define XC3N2_PS5_ALIAS_BASE     UINT64_C(0x6000000000) /* 8 GiB alias views */
#define XC3N2_PS5_ALIAS_SIZE     UINT64_C(0x0200000000)

#define XC3N2_PS5_MAIN_BASE      UINT64_C(0x7100000000) /* 4 GiB main image */
#define XC3N2_PS5_MAIN_SIZE      UINT64_C(0x0100000000)

#define XC3N2_PS5_REMOTE_BASE    UINT64_C(0x7200000000) /* 4 GiB Switch 2 remote region */
#define XC3N2_PS5_REMOTE_SIZE    UINT64_C(0x0100000000)

#define XC3N2_PS5_HLE_BASE       UINT64_C(0x7400000000) /* 16 MiB HLE thunks (unmapped) */
#define XC3N2_PS5_HLE_SIZE       UINT64_C(0x0001000000)

#define XC3N2_PS5_SDK_BASE       UINT64_C(0x7500000000) /* 12 GiB sdk / subsdk0..2 / rtld */
#define XC3N2_PS5_SDK_SIZE       UINT64_C(0x0300000000)

#define XC3N2_PS5_HEAP_BASE      UINT64_C(0x7800000000) /* 12 GiB primary heap view */
#define XC3N2_PS5_HEAP_SIZE      UINT64_C(0x0300000000)

#define XC3N2_PS5_STACK_BASE     UINT64_C(0x7C00000000) /* 4 GiB guest thread stacks */
#define XC3N2_PS5_STACK_SIZE     UINT64_C(0x0100000000)

#define XC3N2_PS5_KERNEL_BASE    UINT64_C(0x7E00000000) /* 4 GiB TLS / kernel-owned */
#define XC3N2_PS5_KERNEL_SIZE    UINT64_C(0x0100000000)

#define XC3N2_PS5_GUEST_START    XC3N2_PS5_ALIAS_BASE
#define XC3N2_PS5_GUEST_END      (XC3N2_PS5_KERNEL_BASE + XC3N2_PS5_KERNEL_SIZE)

/* PS5 hardware page & demand-commit unit sizes. */
#define XC3N2_PS5_HW_PAGE_SIZE   UINT64_C(0x4000)       /* 16 KiB */
#define XC3N2_PS5_COMMIT_UNIT    UINT64_C(0x10000)      /* 64 KiB */

/* Mandatory CPU-cached Onion DMEM memory type (NEVER use 3 / WC_GARLIC). */
#define XC3N2_PS5_DMEM_CPU_TYPE  12

static inline int xc3n2_ps5_is_guest_va(uintptr_t addr) {
    return (uint64_t)addr >= XC3N2_PS5_GUEST_START && (uint64_t)addr < XC3N2_PS5_GUEST_END;
}

#endif /* XC3N2_PS5_VA_H */

# ps5-switch-recomp-template — GPLv3 Section 7(b) Appropriate Legal Notice integrity tests.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify single-source-of-truth attribution (NOTICE, XOR-encoded port_legal_notice.h, smoke log banner, CREDITS)."""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _extract_xor_bytes(header_text: str, symbol: str) -> bytes:
    m = re.search(rf"{re.escape(symbol)}\[\d+\]\s*=\s*\{{([^}}]+)\}}", header_text, re.DOTALL)
    assert m is not None, f"Missing XOR array {symbol} in ps5/port_legal_notice.h"
    vals = [int(tok, 16) for tok in re.findall(r"0x([0-9A-Fa-f]{2})u?", m.group(1))]
    assert vals, f"Empty XOR array {symbol}"
    return bytes(vals)


def test_notice_and_legal_header_preserve_gplv3_section_7b() -> None:
    notice = (PROJECT_ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Section 7(b)" in notice
    assert "github.com/Cloudiny" in notice
    assert "PS5 PORT // GITHUB.COM/CLOUDINY" in notice

    hdr = (PROJECT_ROOT / "ps5" / "port_legal_notice.h").read_text(encoding="utf-8")
    key_match = re.search(r"#define\s+PORT_LEGAL_XOR_KEY\s+0x([0-9A-Fa-f]{2})u?", hdr)
    assert key_match is not None
    key = int(key_match.group(1), 16)

    toast_raw = _extract_xor_bytes(hdr, "k_port_legal_toast_xor")
    url_raw = _extract_xor_bytes(hdr, "k_port_legal_url_xor")
    assert bytes(b ^ key for b in toast_raw).decode("ascii") == "PS5 PORT // GITHUB.COM/CLOUDINY"
    assert bytes(b ^ key for b in url_raw).decode("ascii") == "github.com/Cloudiny"

    assert "PORT_LEGAL_NOTICE_RODATA" in hdr
    assert "port_legal_notice_init_state" in hdr
    assert "port_legal_notice_format_banner" in hdr

    smoke = (PROJECT_ROOT / "smoke" / "ps5_smoke.c").read_text(encoding="utf-8")
    assert '#include "port_legal_notice.h"' in smoke
    assert "port_legal_notice_format_banner" in smoke
    assert "PORT_LEGAL_NOTICE_RODATA" in smoke

    credits = (PROJECT_ROOT / "CREDITS.md").read_text(encoding="utf-8")
    assert "GPL-3.0-or-later" in credits

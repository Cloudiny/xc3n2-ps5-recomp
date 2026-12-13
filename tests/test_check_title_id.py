"""Unit tests for scripts/check_title_id.py (offline format & collision logic)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from check_title_id import check_title_id, find_empty_1000_blocks  # noqa: E402


def test_rejects_non_ppsa_prefix_and_retail_range() -> None:
    res_custom = check_title_id("XECH00003", offline=True)
    assert not res_custom.ok
    assert any("PPSA" in r for r in res_custom.reasons)

    res_retail = check_title_id("PPSA02080", offline=True)
    assert not res_retail.ok
    assert any("retail" in r.lower() for r in res_retail.reasons)

    res_default = check_title_id("PPSA99999", offline=True)
    assert not res_default.ok


def test_detects_catalog_collisions_and_accepts_clean_high_block() -> None:
    darkxex = {"PPSA99207", "PPSA99203"}
    recomp = {"PPSA99207", "PPSA99204", "PPSA99209"}

    res_taken = check_title_id("PPSA99207", darkxex_ids=darkxex, recomp_ids=recomp)
    assert not res_taken.ok
    assert res_taken.in_darkxex and res_taken.in_recompstore

    res_free = check_title_id("PPSA89208", darkxex_ids=darkxex, recomp_ids=recomp)
    assert res_free.ok
    assert not res_free.in_darkxex and not res_free.in_recompstore

    empty = find_empty_1000_blocks(darkxex | recomp, start_k=88, end_k=99)
    assert "PPSA89000..PPSA89999" in empty
    assert "PPSA99000..PPSA99999" not in empty

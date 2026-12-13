# ps5-switch-recomp-template — Unit tests for scripts/preflight_audit.py.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify Switch 2 ZBIC, DLSS/CUDA subsdk filtering, and NintendoWare detection."""

from __future__ import annotations

import struct
from pathlib import Path

from scripts import preflight_audit


def _make_nso(mod_name: str, payload: bytes, *, text_size: int = 0x1000, flags: int = 0x3F) -> bytes:
    hdr = bytearray(0x100)
    hdr[0:4] = b"NSO0"
    struct.pack_into("<I", hdr, 0x0C, flags)
    mn_bytes = mod_name.encode("utf-8") + b"\x00"
    mn_off = 0x100
    t_off = mn_off + len(mn_bytes)
    struct.pack_into("<III", hdr, 0x10, t_off, 0, text_size)
    struct.pack_into("<I", hdr, 0x1C, mn_off)
    struct.pack_into("<I", hdr, 0x2C, len(mn_bytes))
    return bytes(hdr) + mn_bytes + payload


def test_preflight_filters_dlss_false_positive_and_detects_zbic_nintendoware(tmp_path: Path) -> None:
    exefs = tmp_path / "exefs"
    romfs = tmp_path / "romfs"
    (romfs / "Shaders").mkdir(parents=True)
    exefs.mkdir(parents=True)

    # main with ZBIC header
    (exefs / "main").write_bytes(_make_nso("app", b"ZBIC" + b"\x00" * 64, text_size=0x200000, flags=0xBF))
    # subsdk0 DLSS blob containing incidental "UE5" bytes in weights
    (exefs / "subsdk0").write_bytes(_make_nso("dlss", b"DLSS-22_2_0-Release\x00xxUE5xx", text_size=0x10000))
    # subsdk1 CUDA blob
    (exefs / "subsdk1").write_bytes(_make_nso("cuda", b"nvnCUDAInteropFunction\x00", text_size=0x20000))
    # NintendoWare shader file in RomFS
    (romfs / "Shaders" / "ui.bfsha.zst").write_bytes(b"stub")

    res = preflight_audit.scan_nso_markers(exefs, romfs_dir=romfs)
    markers = res["markers"]
    assert markers["zbic_compressed"] is True
    assert markers["dlss_subsdk"] is True
    assert markers["cuda_subsdk"] is True
    assert markers["nvn2_switch2"] is True
    assert markers["nintendoware"] is True
    assert markers["unreal"] is False
    assert res["romfs"]["nintendoware_assets"] == 1


def _make_npdm(program_id: int = 0x040074F013262001) -> bytes:
    buf = bytearray(0x100)
    buf[0:4] = b"META"
    buf[0x0C] = 0x37  # 64-bit
    buf[0x20:0x2B] = b"Application"
    aci0_off = 0x80
    struct.pack_into("<II", buf, 0x70, aci0_off, 0x40)
    buf[aci0_off : aci0_off + 4] = b"ACI0"
    struct.pack_into("<Q", buf, aci0_off + 0x10, program_id)
    return bytes(buf)


def test_preflight_detects_monolith_switch2_upgrade_pack_and_dlc_romfs(tmp_path: Path) -> None:
    prog1 = tmp_path / "program" / "1"
    exefs = prog1 / "exefs"
    romfs = prog1 / "romfs"
    dlc_main = tmp_path / "dlc" / "010074F013263009" / "romfs"
    exefs.mkdir(parents=True)
    romfs.mkdir(parents=True)
    (dlc_main / "movie").mkdir(parents=True)
    (dlc_main / "sound").mkdir(parents=True)

    (exefs / "main.npdm").write_bytes(_make_npdm())
    (exefs / "main").write_bytes(_make_nso("BF3", b"nvnBootstrapLoader\x00", text_size=0x1400000))
    (exefs / "sdk").write_bytes(_make_nso("nnSdk", b"nin_ounce\x00", text_size=0x800000))
    (exefs / "rtld").write_bytes(_make_nso("nnrtld", b"\x00" * 32, text_size=0x2000))
    (exefs / "subsdk1").write_bytes(_make_nso("dlss", b"DLSS-21_4_4-Release\x00", text_size=0x10000))
    (romfs / "dummy.bin").write_bytes(b"dummy")
    (dlc_main / "bf3.ard").write_bytes(b"ARD")
    (dlc_main / "bf3.arh").write_bytes(b"ARH")
    (dlc_main / "movie" / "opening.webm").write_bytes(b"VP9")
    (dlc_main / "sound" / "bgm.pck").write_bytes(b"AKPK")

    report = preflight_audit.audit_source(tmp_path, work_dir=tmp_path / "work")
    assert report["verdict"] == "HIGH_VIABILITY"
    assert report["engine_profile"] == "monolith_bf"
    assert report["recommended_init_scenario"] == "nxrt_switch2"
    assert "§20 Monolith Soft" in report["golden_rule_sections"]
    assert report["exefs"]["dlc_romfs"]["present"] is True
    assert report["exefs"]["dlc_romfs"]["monolith_ard_assets"] == 2
    assert report["exefs"]["dlc_romfs"]["webm_count"] == 1
    assert report["exefs"]["dlc_romfs"]["wwise_pck_count"] == 1
    assert report["exefs"]["total_asset_files"] == 5


def test_classify_engine_profile_platinum_and_ktgl() -> None:
    plat = preflight_audit.classify_engine_profile({"platinum_pkz": True, "nvn1_switch1": True})
    assert plat["engine_profile"] == "platinum_pkz"
    assert plat["recommended_init_scenario"] == "cpp20_static_lifter"

    ktgl = preflight_audit.classify_engine_profile({"ktgl": True, "nvn2_switch2": True})
    assert ktgl["engine_profile"] == "ktgl"
    assert ktgl["recommended_init_scenario"] == "monolithic_platform"

#!/usr/bin/env python3
# ps5-switch-recomp-template — Self-contained Switch 1 / Switch 2 viability & FMEM preflight auditor.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit any unpacked Switch 1/2 dump OR .nup/.nx/.xci/.nsp container BEFORE writing port code.

Reports 64-bit status, Title ID, NSO0 decompressed .text size vs PS5 FMEM budget (720 MiB vs 1 GiB),
graphics API (NVN1 Maxwell vs NVN2 Ampere vs Vulkan), engine hints, and recommended Scenario (A/B/C).
Zero external repo scripts required for .nup/.nx inspection.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from builder.game_source import resolve_game_source  # noqa: E402


def parse_npdm(npdm_path: Path) -> dict[str, object]:
    """Parse Nintendo Switch main.npdm META header (title name, 64-bit flag, ACI0 program ID)."""
    data = npdm_path.read_bytes()
    if len(data) < 0x80 or data[:4] != b"META":
        return {"valid": False, "error": "Invalid META magic"}
    flags = data[0x0C]
    is_64bit = bool(flags & 0x01)
    title_name = data[0x20:0x30].split(b"\x00", 1)[0].decode("utf-8", "replace")
    aci0_off, _ = struct.unpack_from("<II", data, 0x70)
    program_id = None
    if aci0_off + 0x18 <= len(data) and data[aci0_off : aci0_off + 4] == b"ACI0":
        program_id = f"{struct.unpack_from('<Q', data, aci0_off + 0x10)[0]:016x}"
    return {
        "valid": True,
        "is_64bit": is_64bit,
        "title_name": title_name,
        "program_id": program_id,
        "flags": f"0x{flags:02x}",
    }


def _locate_dlc_dir(dump_dir: Path) -> Path | None:
    """Locate a sibling or child `dlc/` directory (handles Switch 2 Upgrade Packs like `program/1/exefs`)."""
    candidates = [dump_dir / "dlc", dump_dir.parent / "dlc", dump_dir.parent.parent / "dlc"]
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def _scan_asset_tree(root: Path, counters: dict[str, int]) -> None:
    for _root, _dirs, files in os.walk(root):
        counters["file_count"] += len(files)
        for fname in files:
            name_low = fname.lower()
            if name_low.endswith((".bfsha", ".bfsha.zst", ".bfsar", ".bffnt", ".bffnt.zst")):
                counters["nintendoware_assets"] += 1
            elif name_low.endswith((".utoc", ".ucas", ".pak")):
                counters["iostore_or_pak_assets"] += 1
            elif name_low.endswith((".ard", ".arh")):
                counters["monolith_ard_assets"] += 1
            elif name_low.endswith(".pkz"):
                counters["platinum_pkz_assets"] += 1
            elif name_low.endswith(".rdb"):
                counters["ktgl_rdb_assets"] += 1
            elif name_low.endswith(".pck"):
                counters["wwise_pck_count"] += 1
            elif name_low.endswith(".webm"):
                counters["webm_count"] += 1
            elif name_low.endswith(".opus"):
                counters["opus_count"] += 1


def scan_nso_markers(
    exefs_dir: Path,
    romfs_dir: Path | None = None,
    *,
    dlc_dir: Path | None = None,
) -> dict[str, object]:
    """Inspect NSO0 headers, decompressed .text sizes, ZBIC, NVN1/NVN2, DLSS/CUDA, and studio/engine signatures."""
    modules: list[dict[str, object]] = []
    markers = {
        "nvn2_switch2": False,
        "nvn1_switch1": False,
        "zbic_compressed": False,
        "dlss_subsdk": False,
        "cuda_subsdk": False,
        "monolith_bf": False,
        "nintendoware": False,
        "platinum_pkz": False,
        "ktgl": False,
        "unity": False,
        "unreal": False,
        "nintendo_module_system": False,
        "ffmpeg_or_vpx_movie": False,
    }
    total_text_bytes = 0
    for p in sorted(exefs_dir.iterdir()):
        if not p.is_file() or p.name == "main.npdm":
            continue
        blob = p.read_bytes()
        is_nso = blob[:4] == b"NSO0" and len(blob) >= 0x64
        text_size = struct.unpack_from("<I", blob, 0x18)[0] if is_nso else 0
        flags = struct.unpack_from("<I", blob, 0x0C)[0] if is_nso else 0
        mod_name = ""
        is_zbic = False
        if is_nso:
            total_text_bytes += text_size
            mn_off = struct.unpack_from("<I", blob, 0x1C)[0]
            mn_sz = struct.unpack_from("<I", blob, 0x2C)[0]
            if mn_off + mn_sz <= len(blob) and mn_sz <= 128:
                mod_name = blob[mn_off : mn_off + mn_sz].decode("utf-8", "replace").strip("\x00")
            t_off = struct.unpack_from("<I", blob, 0x10)[0]
            if t_off + 4 <= len(blob) and blob[t_off : t_off + 4] == b"ZBIC":
                is_zbic = True
                markers["zbic_compressed"] = True
        modules.append(
            {
                "name": p.name,
                "module_name": mod_name,
                "size_bytes": len(blob),
                "text_bytes": text_size,
                "is_nso0": is_nso,
                "flags": f"0x{flags:x}" if is_nso else None,
                "zbic": is_zbic,
            }
        )
        low = blob.lower()
        is_dlss = mod_name.lower() == "dlss" or b"DLSS-" in blob
        is_cuda = mod_name.lower() == "cuda" or b"nvnCUDAInteropFunction" in blob
        if is_dlss:
            markers["dlss_subsdk"] = True
        if is_cuda:
            markers["cuda_subsdk"] = True
        if b"nvn2" in low or b"nin_ounce" in low or is_zbic or is_dlss:
            markers["nvn2_switch2"] = True
        if b"nvnBootstrapLoader" in blob or b"libnvn" in blob:
            markers["nvn1_switch1"] = True
        # Skip DLSS/CUDA weight blobs when scanning for engine markers (avoids false positives on 3-byte substrings).
        if not is_dlss and not is_cuda:
            if mod_name.upper() in ("BF2", "BF3", "IRA") or b"Monolithsoft" in blob or b"BlShaderArchive" in blob:
                markers["monolith_bf"] = True
            if b"UnityEngine" in blob or b"il2cpp" in blob:
                markers["unity"] = True
            if b"UnrealEngine" in blob or b"UE4Game" in blob or b"UE5Game" in blob or b"FEngineLoop" in blob:
                markers["unreal"] = True
            if b"NintendoWare" in blob or b"nn::g3d" in blob or b"nn::ui2d" in blob or b"nn::atk" in blob:
                markers["nintendoware"] = True
            if b"KTGL" in blob or b"KoeiTecmo" in blob:
                markers["ktgl"] = True
            if b"nn::os::" in blob or b"sead::" in blob or b"agl::" in blob:
                markers["nintendo_module_system"] = True
        if mod_name.lower() == "movie" or b"movie::Decoder" in blob or b"VP9" in blob or b"opus_decode" in blob:
            markers["ffmpeg_or_vpx_movie"] = True

    counters = {
        "file_count": 0,
        "nintendoware_assets": 0,
        "iostore_or_pak_assets": 0,
        "monolith_ard_assets": 0,
        "platinum_pkz_assets": 0,
        "ktgl_rdb_assets": 0,
        "wwise_pck_count": 0,
        "webm_count": 0,
        "opus_count": 0,
    }
    romfs_stats: dict[str, object] = {"present": False}
    if romfs_dir is not None and romfs_dir.is_dir():
        romfs_stats["present"] = True
        _scan_asset_tree(romfs_dir, counters)
        romfs_stats.update(counters)

    dlc_stats: dict[str, object] = {"present": False, "addon_ids": [], "file_count": 0}
    if dlc_dir is not None and dlc_dir.is_dir():
        dlc_counters = {k: 0 for k in counters}
        addon_ids: list[str] = []
        for addon in sorted(p for p in dlc_dir.iterdir() if p.is_dir()):
            addon_ids.append(addon.name)
            _scan_asset_tree(addon, dlc_counters)
        if addon_ids:
            dlc_stats["present"] = True
            dlc_stats["addon_ids"] = addon_ids
            dlc_stats.update(dlc_counters)
            for k, v in dlc_counters.items():
                counters[k] += v

    if counters["monolith_ard_assets"] > 0:
        markers["monolith_bf"] = True
    if counters["platinum_pkz_assets"] > 0:
        markers["platinum_pkz"] = True
    if counters["ktgl_rdb_assets"] > 0:
        markers["ktgl"] = True
    if counters["nintendoware_assets"] > 0:
        markers["nintendoware"] = True
    if counters["iostore_or_pak_assets"] > 0:
        markers["unreal"] = True
    if counters["webm_count"] > 0:
        markers["ffmpeg_or_vpx_movie"] = True

    return {
        "modules": modules,
        "total_text_bytes": total_text_bytes,
        "total_text_mib": round(total_text_bytes / (1024 * 1024), 2),
        "markers": markers,
        "romfs": romfs_stats,
        "dlc_romfs": dlc_stats,
        "total_asset_files": counters["file_count"],
    }


def classify_engine_profile(markers: dict[str, bool]) -> dict[str, object]:
    """Map detected studio/engine markers to a canonical template profile, init scenario, and Golden Rule sections."""
    is_sw2 = bool(markers.get("nvn2_switch2"))
    if markers.get("monolith_bf"):
        return {
            "engine_profile": "monolith_bf",
            "studio_hint": "Monolith Soft (BF2/BF3 .ard/.arh)",
            "recommended_init_scenario": "nxrt_switch2" if is_sw2 else "monolithic_platform",
            "recommended_scenario": (
                "Scenario E (Universal nxrt Switch 2 — Monolith Soft BF2/BF3 + dlc/ add-on mount + VP9)"
                if is_sw2
                else "Scenario A (Monolithic platform/platform.h — Monolith Soft Switch 1)"
            ),
            "golden_rule_sections": ["§0 Studio/Engine Matrix", "§19 nxrt Switch 2", "§20 Monolith Soft"],
        }
    if markers.get("unreal"):
        return {
            "engine_profile": "unreal",
            "studio_hint": "Unreal Engine 4/5 (IoStore .utoc/.ucas)",
            "recommended_init_scenario": "switchrecomp_ue5",
            "recommended_scenario": "Scenario B (SwitchRecomp UE4/UE5 static module + IoStore NXSPACK1)",
            "golden_rule_sections": ["§0 Studio/Engine Matrix", "§3 Large Engines / UE5", "§6 Advanced PS5 Optimizations"],
        }
    if markers.get("platinum_pkz"):
        return {
            "engine_profile": "platinum_pkz",
            "studio_hint": "PlatinumGames (.pkz / DAT)",
            "recommended_init_scenario": "cpp20_static_lifter",
            "recommended_scenario": "Scenario D (C++20 static lifter — PlatinumGames PKZ/DAT offline shader pipeline)",
            "golden_rule_sections": ["§0 Studio/Engine Matrix", "§17 C++20 Static Lifter"],
        }
    if markers.get("ktgl"):
        return {
            "engine_profile": "ktgl",
            "studio_hint": "Koei Tecmo (KTGL / RDB)",
            "recommended_init_scenario": "monolithic_platform",
            "recommended_scenario": "Scenario A (Monolithic platform/platform.h — KTGL RDB + PS prompts)",
            "golden_rule_sections": ["§0 Studio/Engine Matrix", "§16 Shader Variant Harvesting"],
        }
    if markers.get("nintendoware"):
        return {
            "engine_profile": "nintendoware",
            "studio_hint": "Nintendo EPD / NintendoWare (BFSHA/BNSH/sead)",
            "recommended_init_scenario": "nxrt_switch2" if is_sw2 else "cpp20_static_lifter",
            "recommended_scenario": (
                "Scenario E (Universal nxrt Switch 2 — NintendoWare + ZBIC/DLSS HLE)"
                if is_sw2
                else "Scenario D (C++20 static lifter / NintendoWare BFSHA/BNSH offline shader pipeline)"
            ),
            "golden_rule_sections": (
                ["§0 Studio/Engine Matrix", "§19 nxrt Switch 2", "§4.4 Offline Shaders"]
                if is_sw2
                else ["§0 Studio/Engine Matrix", "§17 C++20 Static Lifter", "§4.4 Offline Shaders"]
            ),
        }
    if markers.get("unity"):
        return {
            "engine_profile": "unity",
            "studio_hint": "Unity / IL2CPP",
            "recommended_init_scenario": "from_scratch",
            "recommended_scenario": "Scenario C (Unity/IL2CPP — verify shader & GC/thread hooks before full build)",
            "golden_rule_sections": ["§0 Studio/Engine Matrix", "§2 PS5 Hardware Rules"],
        }
    return {
        "engine_profile": "generic",
        "studio_hint": "Generic Switch 2 (NVN2)" if is_sw2 else "Generic Switch 1 (NVN1)",
        "recommended_init_scenario": "nxrt_switch2" if is_sw2 else "monolithic_platform",
        "recommended_scenario": "Scenario A (Monolithic platform/platform.h)",
        "golden_rule_sections": ["§0 Studio/Engine Matrix", "§2 PS5 Hardware Rules"],
    }


def audit_source(
    source: Path,
    *,
    work_dir: Path,
    upstream_root: Path | None = None,
    keys_path: Path | None = None,
) -> dict[str, object]:
    dump_dir = resolve_game_source(
        source,
        work_dir=work_dir,
        upstream_root=upstream_root,
        keys_path=keys_path,
        log_cb=print,
    )
    exefs = dump_dir / "exefs"
    romfs = dump_dir / "romfs"
    if not exefs.is_dir() and (dump_dir / "program" / "1" / "exefs").is_dir():
        exefs = dump_dir / "program" / "1" / "exefs"
        romfs = dump_dir / "program" / "1" / "romfs"
    if not exefs.is_dir():
        updates = dump_dir / "updates"
        if updates.is_dir():
            cands = sorted(
                (d for d in updates.iterdir() if d.is_dir() and (d / "exefs").is_dir()),
                key=lambda d: int(d.name) if d.name.isdigit() else -1,
            )
            if cands:
                exefs = cands[-1] / "exefs"
                romfs = cands[-1] / "romfs"
    dlc_dir = _locate_dlc_dir(dump_dir)
    npdm = parse_npdm(exefs / "main.npdm") if (exefs / "main.npdm").is_file() else {"valid": False}
    nso = scan_nso_markers(exefs, romfs_dir=romfs if romfs.is_dir() else None, dlc_dir=dlc_dir)
    profile_info = classify_engine_profile(nso["markers"])

    verdict = "HIGH_VIABILITY"
    scenario = str(profile_info["recommended_scenario"])
    notes: list[str] = []
    if not npdm.get("is_64bit"):
        verdict = "BLOCKED_32BIT"
        notes.append("Binary is 32-bit ARMv7; AArch64 static lifter requires 64-bit Switch binaries.")
    else:
        notes.append("64-bit AArch64 confirmed (compatible with AArch64->C/C++20 static lifter).")

    text_mib = float(nso.get("total_text_mib", 0.0))
    if text_mib > 80.0:
        notes.append(
            f"Large AArch64 .text ({text_mib} MiB): relocate CODE_BASE=0x40000000, set flexibleMemorySize=1 GiB, "
            "build lifted C with -Oz -fno-unwind-tables, and verify with a ~20 MiB smoke eboot first."
        )
    if nso["markers"]["unreal"]:
        verdict = "MEDIUM_COMPLEXITY_UNREAL"
        notes.append("Unreal Engine detected; plan for IoStore shaders and FW 13.40 3-window <=16 GiB VA map.")
    elif nso["markers"]["unity"]:
        verdict = "MEDIUM_COMPLEXITY_UNITY"
        notes.append("Unity/IL2CPP detected; audit GC/thread hooks carefully.")
    elif nso["markers"]["monolith_bf"]:
        notes.append(
            "Monolith Soft engine detected (.ard/.arh / BF2-BF3): use nxrt_switch2 profile (gob_switch1=1, "
            "front_face_mode=2, VK_EXT_transform_feedback, VP9 port_video_ps5.c, mount dlc/ add-ons)."
        )
    elif nso["markers"]["nintendoware"]:
        notes.append("NintendoWare assets detected (BFSHA/BNSH/BFSAR); precompile shaders offline into shader-cache.pack.")
    if nso["markers"]["zbic_compressed"]:
        notes.append("Switch 2 ZBIC NSO compression detected — decompress NSO before lifting.")
    if nso["markers"]["dlss_subsdk"] or nso["markers"]["cuda_subsdk"]:
        notes.append("Switch 2 DLSS/CUDA subsdks detected — intercept via HLE (native/FSR1/FSR3 on PS5 RDNA2; never run CUDA).")
    if nso["markers"]["nvn2_switch2"]:
        notes.append("Switch 2 NVN2 detected — enable Ampere lowering -> SPIR-V pipeline.")
    elif nso["markers"]["nvn1_switch1"]:
        notes.append("Switch 1 NVN1 (Maxwell) detected — shaders feed directly without Ampere lowering.")
    dlc_info = nso.get("dlc_romfs") or {}
    if dlc_info.get("present") and int((nso.get("romfs") or {}).get("file_count", 0)) <= 2:
        notes.append(
            f"Switch 2 Upgrade Pack layout detected: program romfs is dummy; main data lives in dlc/ "
            f"({len(dlc_info.get('addon_ids', []))} add-ons, {dlc_info.get('file_count', 0):,} files). "
            "Mount all dlc/ add-ons in runtime and .ffpkg."
        )
    total_assets = int(nso.get("total_asset_files", 0))
    if total_assets >= 100_000:
        notes.append(
            f"Large loose-file RomFS ({total_assets:,} files): use dynamic UFS2Tool BPI (compute_dynamic_bpi) or monolithic romfs.bin; avoid loose-file FTP."
        )

    return {
        "dump_dir": str(dump_dir),
        "dlc_dir": str(dlc_dir) if dlc_dir is not None else None,
        "npdm": npdm,
        "exefs": nso,
        "engine_profile": profile_info["engine_profile"],
        "studio_hint": profile_info["studio_hint"],
        "recommended_init_scenario": profile_info["recommended_init_scenario"],
        "recommended_scenario": scenario,
        "golden_rule_sections": profile_info["golden_rule_sections"],
        "verdict": verdict,
        "notes": notes,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Preflight viability audit for Switch 1/2 -> PS5 ports.")
    ap.add_argument("source", type=Path, help="Unpacked dump folder OR .nup/.nx/.xci/.nsp/.zip file")
    ap.add_argument("--work-dir", type=Path, default=Path("/tmp/ps5_preflight_work"))
    ap.add_argument("--upstream", type=Path, default=None, help="Optional upstream repo for .xci/.nsp extract.py")
    ap.add_argument("--keys", type=Path, default=None, help="Optional prod.keys for .xci/.nsp")
    args = ap.parse_args(argv)
    report = audit_source(args.source, work_dir=args.work_dir, upstream_root=args.upstream, keys_path=args.keys)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

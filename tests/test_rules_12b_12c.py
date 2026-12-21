# xc3n2-ps5-recomp — Unit tests for Golden Rules 12b (Loose-Files output + .work) & 12c (Low-RAM + LPT).
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify self-contained Loose-Files staging, .work scratch naming, MemAvailable job capping, and LPT ordering."""

from __future__ import annotations

import json
from pathlib import Path

from builder import cli
from scripts import build_xc3n2_lifted_ps5, build_xc3n2_ps5


def test_lifted_and_runtime_default_jobs_respect_mem_available() -> None:
    # 9.7 GiB WSL2 (9932 MiB) with 6 vCPU: (9932 - 1024) // 768 = 11 -> capped at cpu_target=4
    assert build_xc3n2_lifted_ps5.default_jobs(cpu_count=6, mem_available_mib=9932) == 4
    # Low RAM (3072 MiB) with 12 vCPU: (3072 - 1024) // 768 = 2
    assert build_xc3n2_lifted_ps5.default_jobs(cpu_count=12, mem_available_mib=3072) == 2
    # Very low RAM (1000 MiB): always >= 1
    assert build_xc3n2_lifted_ps5.default_jobs(cpu_count=12, mem_available_mib=1000) == 1
    # Runtime budget (512 MiB): (3072 - 1024) // 512 = 4
    assert build_xc3n2_ps5.default_jobs(cpu_count=12, mem_available_mib=3072) == 4


def test_lpt_sorting_orders_largest_shards_first(tmp_path: Path) -> None:
    small = tmp_path / "c_000.cpp"
    medium = tmp_path / "c_001.cpp"
    large = tmp_path / "c_002.cpp"
    small.write_bytes(b"x" * 100)
    medium.write_bytes(b"x" * 5000)
    large.write_bytes(b"x" * 25000)

    ordered = build_xc3n2_lifted_ps5.sort_sources_lpt([small, medium, large])
    assert [p.name for p in ordered] == ["c_002.cpp", "c_001.cpp", "c_000.cpp"]


def test_stage_loose_data_dir_stages_complete_switch2_payload(tmp_path: Path) -> None:
    title_dir = tmp_path / "PPSA89208-vulkan"
    title_dir.mkdir(parents=True)
    (title_dir / "xc3n2.ini").write_text("[system]\nlanguage = auto\n", encoding="utf-8")
    (title_dir / "skip_fs.txt").write_text("deadbeef\n", encoding="utf-8")
    (title_dir / "shader_cache.preload.pack").write_bytes(b"NXSPACK1")
    (title_dir / "shader_cache").mkdir()
    (title_dir / "shader_cache" / "results.tsv").write_text("h\tok\n", encoding="utf-8")

    game_dir = tmp_path / "dump"
    (game_dir / "program" / "1" / "exefs").mkdir(parents=True)
    (game_dir / "program" / "1" / "exefs" / "main").write_bytes(b"NSO0")
    (game_dir / "program" / "1" / "romfs").mkdir(parents=True)
    (game_dir / "program" / "1" / "romfs" / "dummy.bin").write_bytes(b"12345")
    (game_dir / "dlc" / "010074F013263009" / "romfs").mkdir(parents=True)
    (game_dir / "dlc" / "010074F013263009" / "romfs" / "bf3.arh").write_bytes(b"ARH0")

    data_dir = cli._stage_xc3n2_loose_data_dir(
        title_dir=title_dir,
        effective_game_dir=game_dir,
        include_shaders=True,
    )
    assert data_dir == tmp_path / "data_xc3n2_ps5"
    assert (data_dir / "xc3n2.ini").is_file()
    assert (data_dir / "skip_fs.txt").is_file()
    assert (data_dir / "shader_cache.preload.pack").read_bytes() == b"NXSPACK1"
    assert (data_dir / "shader_cache" / "results.tsv").is_file()
    assert (data_dir / "game" / "program" / "1" / "exefs" / "main").read_bytes() == b"NSO0"
    assert (data_dir / "game" / "program" / "1" / "romfs" / "dummy.bin").read_bytes() == b"12345"
    assert (data_dir / "game" / "dlc" / "010074F013263009" / "romfs" / "bf3.arh").read_bytes() == b"ARH0"


def test_stage_loose_data_dir_preserves_empty_program_romfs_issue6(tmp_path: Path) -> None:
    """Issue #6: .nup dumps have an empty program/1/romfs; staging must preserve it with dummy.bin."""
    title_dir = tmp_path / "PPSA89208-vulkan"
    title_dir.mkdir(parents=True)
    (title_dir / "xc3n2.ini").write_text("[system]\nlanguage = auto\n", encoding="utf-8")

    game_dir = tmp_path / "dump_nup"
    (game_dir / "program" / "1" / "exefs").mkdir(parents=True)
    (game_dir / "program" / "1" / "exefs" / "main").write_bytes(b"NSO0")
    (game_dir / "program" / "1" / "romfs").mkdir(parents=True)  # intentionally empty
    (game_dir / "dlc" / "010074F013263009" / "romfs").mkdir(parents=True)
    (game_dir / "dlc" / "010074F013263009" / "romfs" / "bf3.ard").write_bytes(b"ARD0")

    data_dir = cli._stage_xc3n2_loose_data_dir(
        title_dir=title_dir,
        effective_game_dir=game_dir,
        include_shaders=False,
    )
    romfs_dir = data_dir / "game" / "program" / "1" / "romfs"
    assert romfs_dir.is_dir()
    assert (romfs_dir / "dummy.bin").is_file()
    assert (romfs_dir / "dummy.bin").read_bytes() == b"dummy"


def test_port_config_declares_headless_hub_engine() -> None:
    cfg = json.loads((Path(__file__).resolve().parent.parent / "port_config.json").read_text(encoding="utf-8"))
    assert cfg["has_gui"] is False
    assert cfg["headless"] is True
    assert cfg["default_res"] == "2560x1440"
    assert cfg["default_fps_cap"] == 60
    assert cfg["default_framegen"] == "off"
    assert cfg["default_fps_hud"] is True
    assert cfg["default_hud_pos"] == "bottom_left"

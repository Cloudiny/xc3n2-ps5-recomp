# ps5-switch-recomp-template — Tests for RomFS index, shaders, PYTHONSAFEPATH fix, INI, and preflight.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for self-contained shader tools, romfs_index, INI generator, and preflight audit."""

from __future__ import annotations

import json
import os
import struct
from pathlib import Path

from builder import DATA_SLUG, INI_NAME, XLATE_BIN_NAME, romfs_index
from scripts import gen_ps5_ini, pack_shader_cache, preflight_audit, prepare_ps5_shaders, shader_census


def test_romfs_index_roundtrip_and_loose_image(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "hello.txt").write_bytes(b"world")
    manifest = {
        "status": "pass",
        "romfs_size": 5,
        "romfs_sha256": "0" * 64,
        "files": [{"path": "a/hello.txt", "offset": 0, "size": 5}],
    }
    blob = romfs_index.build_index(manifest)
    assert blob[:8] == romfs_index.MAGIC
    loose = romfs_index.LooseImage({"loose": str(tmp_path), "files": manifest["files"]})
    assert list(loose.at.values())[0]["path"] == "a/hello.txt"
    loose.seek(0)
    assert loose.read(5) == b"world"


def test_prepare_ps5_shaders_clears_pythonsafepath(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("PYTHONSAFEPATH", "1")  # type: ignore[attr-defined]
    monkeypatch.setenv("PYTHONPATH", "/existing/path")  # type: ignore[attr-defined]
    tool_dir = tmp_path / "tools"
    env = prepare_ps5_shaders._upstream_python_env(tool_dir)
    assert "PYTHONSAFEPATH" not in env
    assert env["PYTHONPATH"].startswith(str(tool_dir) + os.pathsep)


def _minimal_spirv() -> bytes:
    words = [
        0x07230203, 0x00010000, 0, 5, 0,
        0x00020011, 1,
        0x0003000E, 0, 1,
        0x0005000F, 5, 3, 0x6E69616D, 0,
        0x00060010, 3, 17, 1, 1, 1,
        0x00020013, 1,
        0x00030021, 2, 1,
        0x00050036, 1, 3, 0, 2,
        0x000200F8, 4,
        0x000100FD,
        0x00010038,
    ]
    return struct.pack(f"<{len(words)}I", *words)


def test_shader_census_and_pack_shader_cache_roundtrip(tmp_path: Path) -> None:
    # Build synthetic shader directory and test binary packing + truncated SPIR-V rejection
    cache_dir = tmp_path / "shader-cache"
    cache_dir.mkdir()
    spv_hash = "0123456789abcdef" * 4
    bad_hash = "fedcba9876543210" * 4
    (cache_dir / f"{spv_hash}.spv").write_bytes(_minimal_spirv())
    (cache_dir / f"{spv_hash}.res.json").write_text('{"bindings": []}', encoding="utf-8")
    (cache_dir / f"{bad_hash}.spv").write_bytes(_minimal_spirv()[:-4])

    pack_path = cache_dir / pack_shader_cache.PACK
    entries_total, packed_new, skipped_empty, _ = pack_shader_cache.pack(cache_dir)
    assert entries_total == 2 and packed_new == 2 and skipped_empty == 1
    raw = pack_path.read_bytes()
    assert raw[:8] == pack_shader_cache.MAGIC
    entries = struct.unpack_from("<I", raw, 8)[0]
    assert entries == 2

    # Confirm shader_census scan on empty indexed RomFS writes a valid empty seed-nvn2.bin
    empty_romfs = tmp_path / "empty_romfs"
    empty_romfs.mkdir()
    (empty_romfs / "index.json").write_text(
        json.dumps({"status": "pass", "loose": str(empty_romfs), "files": []}),
        encoding="utf-8",
    )
    seed_out = tmp_path / "seed_out"
    seed = shader_census.scan_romfs_to_seed(empty_romfs, seed_out)
    assert seed.is_file()
    assert seed.read_bytes()[:8] == b"DKBN2SD1"


def test_gen_ps5_ini_fsr3_and_storage(tmp_path: Path) -> None:
    caps = json.loads((Path(__file__).resolve().parent.parent / "docs" / "ps5_vk_caps.json").read_text())
    text = gen_ps5_ini.generate_ps5_ini(
        caps=caps,
        res="2560x1440",
        hz=120,
        frame_gen="fsr3",
        xlate_id="a" * 64,
        storage_root="/mnt/ext1",
    )
    assert "frame_gen = 2x" in text
    assert "frame_gen_by = fsr3" in text
    assert "fps_limit = 60" in text
    assert f"shader_cache = /mnt/ext1/{DATA_SLUG}/shader-cache" in text
    assert "memory = import" in text
    assert f"xlate_id = {'a' * 64}" in text
    assert XLATE_BIN_NAME and INI_NAME


def test_preflight_audit_detects_nvn2_and_scenario(tmp_path: Path) -> None:
    game = tmp_path / "sample_switch2"
    exefs = game / "exefs"
    romfs = game / "romfs"
    exefs.mkdir(parents=True)
    romfs.mkdir(parents=True)
    # Build minimal valid NSO0 header (text size 10 MiB, ro size 1 MiB, data size 1 MiB)
    nso = bytearray(0x40)
    nso[0:4] = b"NSO0"
    struct.pack_into("<I", nso, 0x18, 10 * 1024 * 1024)
    struct.pack_into("<I", nso, 0x28, 1024 * 1024)
    struct.pack_into("<I", nso, 0x38, 1024 * 1024)
    (exefs / "main").write_bytes(bytes(nso) + b"\x00" * 1024)
    (exefs / "sdk").write_bytes(b"NSO0" + b"\x00" * 60 + b"sdk_nnSdk\x00nin_ounce\x00nvn2\x00")
    (exefs / "rtld").write_bytes(b"NSO0" + b"\x00" * 60)
    npdm = bytearray(0x80)
    npdm[0:4] = b"META"
    npdm[0x0C] = 0x01  # 64-bit
    (exefs / "main.npdm").write_bytes(bytes(npdm))
    (romfs / "Data" / "Shader").mkdir(parents=True)
    (romfs / "Data" / "Shader" / "test.shader_archive").write_bytes(b"SARC")

    report = preflight_audit.audit_source(game, work_dir=tmp_path / "work")
    assert report["verdict"] == "HIGH_VIABILITY"
    assert report["exefs"]["markers"]["nvn2_switch2"] is True
    assert "Scenario A" in report["recommended_scenario"]


def test_radv_perftest_omits_gewave32() -> None:
    """PS5 RADV NAVI21 hangs on NGG Geometry Shaders in Wave32; gewave32 must stay disabled."""
    stubs = (Path(__file__).resolve().parent.parent / "ps5" / "xc3n2_stubs_ps5.cpp").read_text(encoding="utf-8")
    assert 'setenv("RADV_PERFTEST", "cswave32,pswave32", 0)' in stubs
    assert 'setenv("RADV_PERFTEST", "cswave32,pswave32,gewave32"' not in stubs


def test_boot_prefers_writable_skip_fs_and_oneshot_sync() -> None:
    root = Path(__file__).resolve().parent.parent
    boot_cpp = (root / "xc3" / "src" / "xc3_boot.cpp").read_text(encoding="utf-8")
    assert 'file_exists(data_root + "/skip_fs.txt")' in boot_cpp
    # Writable data_root/skip_fs.txt must be checked before read-only /app0/skip_fs.txt
    assert boot_cpp.index('file_exists(data_root + "/skip_fs.txt")') < boot_cpp.index('file_exists("/app0/skip_fs.txt")')
    # PS5 [xc3n2] render must wire into [am] resolution with 2560x1440 default & 4K DMEM trim
    assert 'nxrt::config_get_str("xc3n2", "render", "")' in boot_cpp
    assert 'nxrt::config_set("am", "resolution", ps5_res.c_str())' in boot_cpp
    assert 'setenv("NXRT_MEMORY_APP_MEMORY_MB"' not in boot_cpp
    assert "PS5 4K DMEM trim" in boot_cpp
    overlay_cpp = (root / "ps5" / "xc3n2_overlay_ps5.cpp").read_text(encoding="utf-8")
    assert 'config_write("am", "resolution", dim)' in overlay_cpp
    assert "1080P (RESTART)" not in overlay_cpp
    assert "4K NATIVE (EXPERIMENTAL" in overlay_cpp
    pipe_cpp = (root / "third_party" / "nxrt" / "src" / "gfx" / "nvn" / "nvn_pipeline.cpp").read_text(encoding="utf-8")
    assert "oneshot_sync" in pipe_cpp
    assert "ba3df9cb52953aa0" in pipe_cpp


def test_inject_radv_loop_guards_passthrough_without_loop() -> None:
    import pack_shader_preload
    # Minimal valid SPIR-V header (magic, ver, gen, bound=1, schema=0) with no OpLoopMerge
    spv = struct.pack("<5I", 0x07230203, 0x00010300, 0, 1, 0)
    patched, n_guarded, all_ok = pack_shader_preload.inject_radv_loop_guards(spv)
    assert patched == spv
    assert n_guarded == 0
    assert all_ok is True


def test_write_xc3n2_runtime_ini_respects_res_hz_hud_and_4k_trim(tmp_path: Path) -> None:
    from builder.cli import _write_xc3n2_runtime_ini

    ini_1440 = _write_xc3n2_runtime_ini(
        tmp_path / "ini1440.ini", res="2560x1440", hz=60, fps_hud=True, fps_hud_pos="bottom_left"
    ).read_text(encoding="utf-8")
    assert "resolution = 2560x1440" in ini_1440
    assert "render = 2560x1440" in ini_1440
    assert "app_memory_mb = 8192" in ini_1440
    assert "tex_prep_mb = 32" in ini_1440
    assert "fps_hud_pos = 4" in ini_1440
    assert "skip_fs_file" not in ini_1440

    ini_4k = _write_xc3n2_runtime_ini(
        tmp_path / "ini4k.ini", res="3840x2160", hz=60, fps_hud=True, fps_hud_pos="top_center"
    ).read_text(encoding="utf-8")
    assert "resolution = 3840x2160" in ini_4k
    assert "render = 3840x2160" in ini_4k
    assert "app_memory_mb = 7680" in ini_4k
    assert "tex_prep_mb = 16" in ini_4k
    assert "fps_hud_pos = 2" in ini_4k


def test_resolve_sdk_dir_falls_back_to_home_ps5_kit(tmp_path: Path, monkeypatch) -> None:
    import builder.cli as bcli

    fake_home = tmp_path / "home"
    kit = fake_home / "ps5-kit"
    for rel in ("kit/kit.json", "tools/bin/clang", "tools/bin/ld.lld", "tools/bin/ps5-native-tool"):
        p = kit / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("ok", encoding="utf-8")
    monkeypatch.setattr(bcli, "SDK_DIR", tmp_path / "missing_sdk")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    monkeypatch.delenv("PS5_SDK_SRC", raising=False)
    monkeypatch.delenv(f"{bcli.ENV_PREFIX}_PS5_SDK_SRC", raising=False)
    assert bcli.resolve_sdk_dir() == kit


def test_save_commit_uses_lexically_relative_not_stdfs_relative() -> None:
    """PS5 FreeBSD sandbox breaks stdfs::relative() (returns '.'), causing EINVAL on save commits."""
    root = Path(__file__).resolve().parent.parent
    def _code_only(path: Path) -> str:
        return "\n".join(line.split("//", 1)[0] for line in path.read_text(encoding="utf-8").splitlines())
    fs_vol = _code_only(root / "third_party" / "nxrt" / "src" / "services" / "fs_volume.cpp")
    save_bak = _code_only(root / "third_party" / "nxrt" / "src" / "services" / "save_backup.cpp")
    assert "stdfs::relative(" not in fs_vol
    assert "lexically_relative(s.work)" in fs_vol
    assert "stdfs::relative(" not in save_bak
    assert "lexically_relative(save_root)" in save_bak


def test_xc3_extract_shaders_scans_cmp_zlib_blshaderarchive(tmp_path: Path) -> None:
    """XC3 .wipac/.wiefxa VFX packs wrap BlShaderArchive NVN2 shaders in cmp\\x00zlib blocks."""
    import hashlib
    import zlib
    from scripts import xc3_extract_shaders

    (tmp_path / "code").mkdir()
    (tmp_path / "ctrl").mkdir()

    code = b"\x81\x04\x0c\x00" + b"\x11\x22\x33\x44" * 31
    ctrl = bytearray(0xE0)
    struct.pack_into("<II", ctrl, 0x00, xc3_extract_shaders.CTRL_MAGIC, 201)
    struct.pack_into("<I", ctrl, 0x30, 0xE0)
    struct.pack_into("<I", ctrl, 0x44, len(code))
    struct.pack_into("<H", ctrl, 0x56, 0)  # vertex

    inner = b"ARC\x00\x00\x01\x01\x00" + bytes(ctrl) + code
    comp = zlib.compress(inner)
    blob = b"ARC\x00" + b"\x00" * 12 + b"cmp\x00zlib" + struct.pack("<II", len(comp), len(inner)) + comp

    rows: list[tuple[str, str, int, int, str, str]] = []
    xc3_extract_shaders._scan_cmp_zlib(blob, str(tmp_path), rows, "bf3_dlc04.ard:effect/fld/ma40a.wipac")

    want_hash = hashlib.sha1(code).hexdigest()[:16]
    assert len(rows) == 1
    assert rows[0][0] == want_hash
    assert rows[0][1] == "vs"
    assert (tmp_path / "code" / f"{want_hash}.bin").read_bytes() == code


def test_xc3_extract_shaders_find_archives_handles_program_1_root(tmp_path: Path) -> None:
    from scripts import xc3_extract_shaders

    prog1 = tmp_path / "program" / "1"
    (prog1 / "romfs").mkdir(parents=True)
    dlc_romfs = tmp_path / "dlc" / "010074F013263009" / "romfs"
    dlc_romfs.mkdir(parents=True)
    (dlc_romfs / "bf3.arh").write_bytes(b"")
    (dlc_romfs / "bf3.ard").write_bytes(b"")

    found = xc3_extract_shaders.find_archives(prog1)
    assert found == [(str(dlc_romfs / "bf3.arh"), str(dlc_romfs / "bf3.ard"))]


def test_cli_shader_cache_markers_bumped_for_dlc_cmp_zlib() -> None:
    cli_py = (Path(__file__).resolve().parent.parent / "builder" / "cli.py").read_text(encoding="utf-8")
    assert '".pack_v7"' in cli_py
    assert '".corpus_v4"' in cli_py

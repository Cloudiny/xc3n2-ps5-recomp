# ps5-switch-recomp-template — Unit tests for self-contained game source resolver.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for builder/game_source.py and internal builder.nup_unpack."""

from __future__ import annotations

import hashlib
import json
import struct
import tarfile
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from builder.game_source import (
    EXEFS_REQUIRED,
    is_supported_game_file,
    locate_extracted_dump,
    resolve_game_source,
)
from builder import nup_unpack
from scripts import xc3_extract_shaders


def _create_fake_dump(root: Path) -> Path:
    exefs = root / "exefs"
    romfs = root / "romfs"
    exefs.mkdir(parents=True, exist_ok=True)
    romfs.mkdir(parents=True, exist_ok=True)
    for name in EXEFS_REQUIRED:
        (exefs / name).write_bytes(b"FAKE")
    return root


def test_supported_extensions() -> None:
    for ext in (".nup", ".nx", ".zip", ".7z", ".tar", ".tar.gz", ".tgz", ".tar.xz"):
        assert is_supported_game_file(Path(f"game{ext}"))
    for enc in (".xci", ".nsp"):
        assert not is_supported_game_file(Path(f"game{enc}"))
    assert not is_supported_game_file(Path("readme.txt"))
    assert not is_supported_game_file(Path("cover.png"))


def test_resolve_unpacked_folder_direct_and_nested(tmp_path: Path) -> None:
    direct = _create_fake_dump(tmp_path / "direct")
    assert resolve_game_source(direct, work_dir=tmp_path / "work") == direct

    outer = tmp_path / "outer"
    nested = _create_fake_dump(outer / "SampleGame")
    assert locate_extracted_dump(outer) == nested
    assert resolve_game_source(outer, work_dir=tmp_path / "work") == nested


def test_resolve_zip_archive_and_reuse_cache(tmp_path: Path) -> None:
    src = _create_fake_dump(tmp_path / "src_dump")
    zip_path = tmp_path / "game_dump.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for p in src.rglob("*"):
            if p.is_file():
                zf.write(p, arcname=str(Path("GAME") / p.relative_to(src)))

    logs: list[str] = []
    work = tmp_path / "work"
    resolved = resolve_game_source(zip_path, work_dir=work, log_cb=logs.append)
    assert (resolved / "exefs" / "main").is_file()

    logs2: list[str] = []
    resolved2 = resolve_game_source(zip_path, work_dir=work, log_cb=logs2.append)
    assert resolved2 == resolved
    assert any("Reusing already-extracted" in line for line in logs2)


def test_resolve_zip_rejects_path_traversal(tmp_path: Path) -> None:
    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", "nope")

    with pytest.raises(ValueError, match="Unsafe zip member path"):
        resolve_game_source(bad_zip, work_dir=tmp_path / "work")


def test_resolve_tar_gz_archive(tmp_path: Path) -> None:
    src = _create_fake_dump(tmp_path / "tar_src")
    tar_path = tmp_path / "game_dump.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(src, arcname="GAME")

    resolved = resolve_game_source(tar_path, work_dir=tmp_path / "work")
    assert (resolved / "exefs" / "main.npdm").is_file()


def test_resolve_nup_uses_internal_unpacker_without_external_scripts(tmp_path: Path) -> None:
    nup_file = tmp_path / "sample.nup"
    nup_file.write_bytes(b"NUP\x01")
    work = tmp_path / "work"

    def _fake_unpack(src: Path, out: Path, **_kwargs: object) -> dict[str, object]:
        assert src == nup_file
        _create_fake_dump(out)
        return {"status": "ok"}

    with mock.patch("builder.game_source.unpack_container", side_effect=_fake_unpack):
        resolved = resolve_game_source(nup_file, work_dir=work)
        assert (resolved / "exefs" / "main").is_file()


def test_resolve_encrypted_xci_and_nsp_rejected(tmp_path: Path) -> None:
    for name in ("game.xci", "game.nsp"):
        enc_file = tmp_path / name
        enc_file.write_bytes(b"ENC0")
        with pytest.raises(ValueError, match="Encrypted"):
            resolve_game_source(enc_file, work_dir=tmp_path / "work")


def test_locate_extracted_dump_preserves_switch2_program_and_dlc_root(tmp_path: Path) -> None:
    s2 = tmp_path / "xc3_s2_dump"
    exefs = s2 / "program" / "1" / "exefs"
    exefs.mkdir(parents=True)
    for name in EXEFS_REQUIRED:
        (exefs / name).write_bytes(b"FAKE")
    (s2 / "dlc" / "010074F013263009" / "romfs").mkdir(parents=True)
    assert locate_extracted_dump(s2) == s2
    assert locate_extracted_dump(tmp_path) == s2


def _build_synthetic_s2_nup(path: Path) -> Path:
    """Build a minimal valid NUP\\x01 container with a Switch 2 program (0400..., exefs only) + addon DLC (0100..., bf3.arh/.ard)."""
    pool = bytearray()

    def add_name(s: str) -> tuple[int, int]:
        b = s.encode("utf-8")
        off = len(pool)
        pool.extend(b)
        return off, len(b)

    # Dirs: 0=prog_root, 1=prog_exefs, 2=dlc_root, 3=dlc_romfs
    # Files: 0..3 = EXEFS_REQUIRED, 4 = bf3.arh, 5 = bf3.ard
    file_specs = [(n, b"EXEF" + n.encode()) for n in EXEFS_REQUIRED] + [
        ("bf3.arh", b"FAKEARH0"),
        ("bf3.ard", b"FAKEARD0"),
    ]
    dir_names = [add_name(""), add_name("exefs"), add_name(""), add_name("romfs")]
    file_names = [add_name(n) for n, _ in file_specs]

    # Children array: dir 0 -> [1], dir 1 -> [4,5,6,7], dir 2 -> [3], dir 3 -> [8,9]
    children = [1, 4, 5, 6, 7, 3, 8, 9]
    dirs = [
        (dir_names[0][0], dir_names[0][1], 0, 1, 0),
        (dir_names[1][0], dir_names[1][1], 1, 4, 0),
        (dir_names[2][0], dir_names[2][1], 5, 1, 0),
        (dir_names[3][0], dir_names[3][1], 6, 2, 0),
    ]
    pkgs = [
        # kind=1 (update), 040074F013262001, root=0, exefs=1, romfs=NO_DIR
        (0x040074F013262001, 0, 1, nup_unpack.NO_DIR, 786432, 1, 0, 0, 0, 0, 0),
        # kind=2 (addon), 010074F013263009, root=2, exefs=NO_DIR, romfs=3
        (0x010074F013263009, 2, nup_unpack.NO_DIR, 3, 0, 2, 0, 0, 0, 0, 0),
    ]

    toc_header_sz = nup_unpack.TOC_HEADER_SIZE
    needed = toc_header_sz + len(pkgs) * nup_unpack.PACKAGE_SIZE + len(dirs) * nup_unpack.DIR_SIZE + len(file_specs) * nup_unpack.FILE_SIZE
    pool_off = needed + len(children) * 4
    toc_size = pool_off + len(pool)
    toc_off = nup_unpack.SUPER_SIZE
    blob_off = (toc_off + toc_size + 15) & ~15

    blob = bytearray()
    file_records = []
    for (name_off, name_len), (_, data) in zip(file_names, file_specs):
        while len(blob) % 16:
            blob.append(0)
        ext_off = blob_off + len(blob)
        blob.extend(data)
        sha = hashlib.sha256(data).digest()
        file_records.append((name_off, name_len, len(data), ext_off, len(data), sha, nup_unpack.CODEC_RAW, 0, 0, b"\0" * 12))

    toc = bytearray()
    toc.extend(struct.pack("<IIQQQQQ", nup_unpack.TOC_MAGIC, len(pkgs), len(dirs), len(file_records), pool_off, len(pool), 0))
    for p in pkgs:
        rec = struct.pack("<QIIIIBBHIQI", *p)
        toc.extend(rec + b"\0" * (nup_unpack.PACKAGE_SIZE - len(rec)))
    for d in dirs:
        toc.extend(struct.pack("<IIIIQ", *d))
    for f in file_records:
        toc.extend(struct.pack("<IIQQQ32sBBH12s", *f))
    toc.extend(struct.pack(f"<{len(children)}I", *children))
    toc.extend(pool)
    assert len(toc) == toc_size

    file_size = blob_off + len(blob)
    toc_sha = hashlib.sha256(toc).digest()
    sb = bytearray(nup_unpack.SUPER_SIZE)
    sb[:4] = b"NUP\x01"
    struct.pack_into("<HHQQ32sQQII", sb, 4, nup_unpack.SUPER_SIZE, 1, toc_off, toc_size, toc_sha, blob_off, file_size, len(pkgs), 0)

    out = bytearray(sb)
    out.extend(toc)
    out.extend(b"\0" * (blob_off - len(out)))
    out.extend(blob)
    path.write_bytes(bytes(out))
    return path


def test_nup_unpack_extracts_switch2_dlc_addons_and_invalidates_old_stamp(tmp_path: Path) -> None:
    nup_path = _build_synthetic_s2_nup(tmp_path / "Xenoblade Chronicles 3 - Switch 2 Edition.nup")
    work = tmp_path / "work"

    # Simulate an old incomplete extraction stamp (pre-schema-2, missing dlc/) like Issue #3.
    old_root = work / "extracted-Xenoblade_Chronicles_3_-_Switch_2_Edition"
    _create_fake_dump(old_root)
    st = nup_path.stat()
    (old_root / ".extract_stamp.json").write_text(
        json.dumps({"source": str(nup_path.resolve()), "size": st.st_size, "mtime_ns": st.st_mtime_ns}),
        encoding="utf-8",
    )

    resolved = resolve_game_source(nup_path, work_dir=work)
    assert resolved == old_root
    assert (resolved / "program" / "1" / "exefs" / "main").is_file()
    assert (resolved / "program" / "1" / "romfs").is_dir()
    assert (resolved / "dlc" / "010074F013263009" / "romfs" / "bf3.arh").is_file()
    assert (resolved / "dlc" / "010074F013263009" / "romfs" / "bf3.ard").is_file()

    archives = xc3_extract_shaders.find_archives(resolved)
    assert len(archives) == 1
    assert archives[0][0].endswith("bf3.arh")

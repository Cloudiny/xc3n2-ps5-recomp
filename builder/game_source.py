# ps5-switch-recomp-template — Unified decrypted game dump resolver (folder, .nup, .nx, .zip, .tar*, .7z).
# SPDX-License-Identifier: GPL-3.0-or-later
"""Resolve a decrypted extracted dump folder or unencrypted container/archive with zero external scripts."""

from __future__ import annotations

import json
import shutil
import subprocess
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path

from builder.nup_unpack import unpack_container

NUP_SUFFIXES: tuple[str, ...] = (".nup", ".nx")
ENCRYPTED_SWITCH_SUFFIXES: tuple[str, ...] = (".xci", ".nsp")
ARCHIVE_SUFFIXES: tuple[str, ...] = (
    ".zip",
    ".7z",
    ".tar",
    ".tgz",
    ".tar.gz",
    ".tar.xz",
    ".txz",
    ".tar.bz2",
    ".tbz2",
)
SUPPORTED_FILE_SUFFIXES: tuple[str, ...] = NUP_SUFFIXES + ARCHIVE_SUFFIXES
EXTRACT_SCHEMA_VERSION = 2

EXEFS_REQUIRED: tuple[str, ...] = ("main", "sdk", "rtld", "main.npdm")


def _normalized_suffix(path: Path) -> str:
    name = path.name.lower()
    for multi in (".tar.gz", ".tar.xz", ".tar.bz2"):
        if name.endswith(multi):
            return multi
    return path.suffix.lower()


def is_supported_game_file(path: Path) -> bool:
    """Return True if *path* has a supported container or archive extension."""
    return _normalized_suffix(path) in SUPPORTED_FILE_SUFFIXES


def _is_exefs_dir(d: Path) -> bool:
    return d.is_dir() and all((d / name).is_file() for name in EXEFS_REQUIRED)


def _update_sort_key(path: Path) -> tuple[int, str]:
    try:
        return (int(path.name), path.name)
    except ValueError:
        return (-1, path.name)


def locate_extracted_dump(root: Path, max_depth: int = 3) -> Path | None:
    """Find a directory containing ``exefs/{main,sdk,rtld,main.npdm}`` or Switch 2 ``program/1/exefs/`` under *root*.

    Preserves the parent root for Switch 2 Upgrade layouts (``program/1/exefs/`` + ``dlc/``)
    so shader extraction, ``.ffpkg`` staging, and FTP deploy all see ``dlc/`` alongside ``program/1/``.
    Prefers the highest-version ``updates/<ver>/exefs`` over ``base/exefs``.
    """
    if not root.is_dir():
        return None
    if _is_exefs_dir(root / "program" / "1" / "exefs"):
        return root
    updates_dir = root / "updates"
    if updates_dir.is_dir():
        for upd in sorted((p for p in updates_dir.iterdir() if p.is_dir()), key=_update_sort_key, reverse=True):
            if _is_exefs_dir(upd / "exefs"):
                return upd
    if _is_exefs_dir(root / "exefs"):
        return root
    queue: list[tuple[Path, int]] = [(root, 0)]
    while queue:
        cur, depth = queue.pop(0)
        if depth >= max_depth:
            continue
        try:
            children = sorted(p for p in cur.iterdir() if p.is_dir())
        except OSError:
            continue
        children.sort(key=lambda p: (0 if p.name.lower() == "updates" else 1, p.name))
        for child in children:
            if _is_exefs_dir(child / "program" / "1" / "exefs"):
                return child
            if child.name.lower() == "updates":
                for upd in sorted((p for p in child.iterdir() if p.is_dir()), key=_update_sort_key, reverse=True):
                    if _is_exefs_dir(upd / "exefs"):
                        return upd
            if _is_exefs_dir(child / "exefs"):
                return child
            queue.append((child, depth + 1))
    return None


def _safe_extract_zip(archive: Path, dest: Path) -> None:
    dest_resolved = dest.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            member_path = (dest_resolved / info.filename).resolve()
            if dest_resolved != member_path and dest_resolved not in member_path.parents:
                raise ValueError(f"Unsafe zip member path outside target directory: {info.filename}")
        zf.extractall(dest_resolved)


def _safe_extract_tar(archive: Path, dest: Path) -> None:
    dest_resolved = dest.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:*") as tf:
        for member in tf.getmembers():
            member_path = (dest_resolved / member.name).resolve()
            if dest_resolved != member_path and dest_resolved not in member_path.parents:
                raise ValueError(f"Unsafe tar member path outside target directory: {member.name}")
        try:
            tf.extractall(dest_resolved, filter="data")
        except TypeError:
            tf.extractall(dest_resolved)


def _extract_7z(archive: Path, dest: Path) -> None:
    seven_zip = shutil.which("7z") or shutil.which("7zz")
    if not seven_zip:
        raise RuntimeError(
            "7z/7zz is required to unpack .7z game archives. Install p7zip/7zip or unpack the folder first."
        )
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run([seven_zip, "x", "-y", f"-o{dest}", str(archive)], check=True)


def _stamp_for(source: Path) -> dict[str, object]:
    st = source.stat()
    return {
        "schema": EXTRACT_SCHEMA_VERSION,
        "source": str(source.resolve()),
        "size": st.st_size,
        "mtime_ns": st.st_mtime_ns,
    }


def resolve_game_source(
    source: Path,
    *,
    work_dir: Path,
    upstream_root: Path | None = None,
    keys_path: Path | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> Path:
    """Resolve a user-supplied decrypted folder OR unencrypted archive into an extracted game directory.

    Supported inputs (decrypted-only — encrypted ``.xci``/``.nsp`` and ``prod.keys`` are rejected):
    - Directory containing ``program/1/exefs/`` + ``dlc/`` or ``exefs/`` + ``romfs/`` (directly or nested up to 3 levels),
      or a directory containing a single decrypted ``.nup``/``.nx`` container file.
    - Single unencrypted ``.nup`` / ``.nx`` Switch 2 container (extracted via pure-Python ``builder.nup_unpack``).
    - Compressed archive (``.zip``, ``.7z``, ``.tar``, ``.tar.gz``, ``.tgz``, ``.tar.xz``, ``.tar.bz2``).
    """
    del upstream_root, keys_path  # Decrypted-only: no encrypted container decryption.

    def _log(msg: str) -> None:
        if log_cb is not None:
            log_cb(msg)

    src = source.expanduser()
    if not src.exists():
        raise FileNotFoundError(f"Game source does not exist: {src}")

    if src.is_dir():
        found = locate_extracted_dump(src)
        if found is not None:
            return found
        # Fallback: folder containing a single decrypted .nup/.nx container file
        containers = sorted(
            p for p in src.iterdir() if p.is_file() and _normalized_suffix(p) in NUP_SUFFIXES
        )
        if len(containers) == 1:
            _log(f"Found decrypted container inside folder: {containers[0].name}")
            src = containers[0]
        else:
            # Allow directories that already contain a loose RomFS or partial layout when callers
            # only need romfs/ (e.g., prompt generation or dry-run tests).
            if (src / "romfs").is_dir() or (src / "romfs.bin").is_file():
                return src
            raise ValueError(
                f"No valid exefs/ (main, sdk, rtld, main.npdm) or supported decrypted container found in: {src}"
            )

    suffix = _normalized_suffix(src)
    if suffix in ENCRYPTED_SWITCH_SUFFIXES:
        raise ValueError(
            f"Encrypted '{src.name}' ({suffix}) files and prod.keys are not supported. "
            "Provide a decrypted extracted dump folder (program/1/exefs/ + dlc/) or an unencrypted .nup/.nx/archive."
        )

    if not is_supported_game_file(src):
        raise ValueError(
            f"Unsupported game file format '{src.name}'. Expected a folder or one of: "
            + ", ".join(SUPPORTED_FILE_SUFFIXES)
        )

    safe_stem = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in src.stem)[:64] or "dump"
    extract_root = work_dir / f"extracted-{safe_stem}"
    stamp_path = extract_root / ".extract_stamp.json"
    want_stamp = _stamp_for(src)

    if stamp_path.is_file():
        try:
            saved = json.loads(stamp_path.read_text(encoding="utf-8"))
            if saved == want_stamp:
                cached = locate_extracted_dump(extract_root)
                if cached is not None:
                    _log(f"Reusing already-extracted dump in {cached}")
                    return cached
        except (OSError, ValueError):
            pass

    if extract_root.exists():
        shutil.rmtree(extract_root)
    extract_root.mkdir(parents=True, exist_ok=True)

    if suffix in NUP_SUFFIXES:
        _log(f"Extracting decrypted Switch 2 container ({src.name}) -> {extract_root} ...")
        unpack_container(src, extract_root, select="latest", pack=False, dlc=True, verify=True, log_cb=_log)
    elif suffix == ".zip":
        _log(f"Unpacking ZIP archive ({src.name}) -> {extract_root} ...")
        _safe_extract_zip(src, extract_root)
    elif suffix == ".7z":
        _log(f"Unpacking 7z archive ({src.name}) -> {extract_root} ...")
        _extract_7z(src, extract_root)
    else:
        _log(f"Unpacking tar archive ({src.name}) -> {extract_root} ...")
        _safe_extract_tar(src, extract_root)

    extracted = locate_extracted_dump(extract_root)
    if extracted is None:
        # Check if archive wrapped a single decrypted .nup/.nx file
        nested = sorted(
            p
            for p in extract_root.rglob("*")
            if p.is_file() and _normalized_suffix(p) in NUP_SUFFIXES
        )
        if len(nested) == 1:
            return resolve_game_source(
                nested[0],
                work_dir=work_dir,
                log_cb=log_cb,
            )
        raise RuntimeError(
            f"Extracted '{src.name}' into {extract_root}, but no valid exefs/ (main, sdk, rtld, main.npdm) was found."
        )

    stamp_path.write_text(json.dumps(want_stamp, indent=2), encoding="utf-8")
    _log(f"Ready extracted dump: {extracted}")
    return extracted

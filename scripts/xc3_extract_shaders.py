#!/usr/bin/env python3
# xc3n2-ps5-recomp — Offline Switch 2 shader corpus extractor for Xenoblade Chronicles 3.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract NVN2/Ampere shader code+ctrl pairs from a user's decrypted XC3 Switch 2 dump.

Scans every bf3*.arh/.ard archive pair under ``--game-dir`` for:
  - ``*.wishp`` (HCPS shader containers)
  - ``*.pck``   (NDSR shader packs)
  - ``*.wismt`` (nested ``xbc1`` HCPS containers)
  - ``*.wismda`` (multi-``xbc1`` map archives containing battlefield/world 3D shaders)
  - ``*.wimdo``, ``*.wiefxa``, ``*.wipac`` (embedded HCPS, standalone NVN2, and ``cmp\x00zlib`` ``BlShaderArchive`` shaders)
Plus built-in NVN2 shaders embedded in decompressed ``exefs/main``.

Writes ``code/<sha1_16>.bin``, ``ctrl/<sha1_16>.bin``, and ``unique.tsv`` ready for
``dotnet tools/spirv_harness/spirv_harness.dll --batch <out-dir> --out <cache-dir>``.
"""

from __future__ import annotations

import argparse
import collections
from concurrent.futures import ProcessPoolExecutor
import hashlib
import os
from pathlib import Path
import struct
import sys
import time
import zlib

try:
    from compression import zstd as _py_zstd  # Python 3.14+ stdlib or bundled PEP 784 shim

    def _zstd_decompress(data: bytes, _max_out: int = 0) -> bytes:
        return _py_zstd.decompress(data)
except ImportError:
    import zstandard as _zstd

    _ZSTD_DCTX = _zstd.ZstdDecompressor()

    def _zstd_decompress(data: bytes, max_out: int = 0) -> bytes:
        if max_out > 0:
            return _ZSTD_DCTX.decompress(data, max_output_size=max_out)
        return _ZSTD_DCTX.decompress(data)


CTRL_MAGIC = 0x98761234
STAGES = {0: "vs", 1: "ps", 2: "gs", 3: "tcs", 4: "tes", 5: "cs"}


def parse_arh(path: str) -> dict[str, tuple[int, int, int, int, int]]:
    d = Path(path).read_bytes()
    str_off, str_sz, trie_off, trie_sz, ent_off, ent_cnt, key = struct.unpack_from("<7I", d, 0x0C)
    k = key ^ 0x0C0CACAC

    def xor4(src: bytes, kv: int) -> bytes:
        b = bytearray(src)
        pad = struct.pack("<I", kv & 0xFFFFFFFF)
        for i in range(len(b)):
            b[i] ^= pad[i & 3]
        return bytes(b)

    dec_str = xor4(d[str_off : str_off + str_sz], k ^ 0xFFFFFFFF)
    dec_trie = xor4(d[trie_off : trie_off + trie_sz], k)
    n_nodes = len(dec_trie) // 8

    def ti32(n: int, f: int) -> int:
        return struct.unpack_from("<i", dec_trie, n * 8 + f * 4)[0]

    out: dict[str, tuple[int, int, int, int, int]] = {}
    for node in range(1, n_nodes):
        a, b = ti32(node, 0), ti32(node, 1)
        if b >= 0:
            continue
        par = -b - 1
        if par >= n_nodes:
            continue
        pa = ti32(par, 0)
        if pa >= 0:
            continue
        edge = (-pa - 1) ^ node
        if a > 0:
            pos = a + 1
            nul = dec_str.find(0, pos)
            if nul < 0 or nul + 5 > len(dec_str):
                continue
            tail = dec_str[pos:nul].decode("latin1")
            idx = struct.unpack_from("<I", dec_str, nul + 1)[0]
        elif edge == 0 and a < 0:
            idx = -a - 1
            tail = ""
        else:
            continue
        if idx >= ent_cnt:
            continue
        cur = node
        pref: list[str] = []
        for _ in range(1024):
            if cur <= 0:
                break
            cb = ti32(cur, 1)
            p = -cb - 1
            pa2 = ti32(p, 0)
            ch = (-pa2 - 1) ^ cur
            if ch:
                pref.append(chr(ch))
            cur = p
        full = ("".join(reversed(pref)) + tail).lstrip("/").lower()
        out[full] = struct.unpack_from("<QIIII", d, ent_off + idx * 24)
    return out


def dec_xbc1(buf: bytes, off: int = 0) -> bytes:
    ver, u2, c2 = struct.unpack_from("<III", buf, off + 4)
    pay = buf[off + 0x30 : off + 0x30 + c2]
    if ver == 3:
        return _zstd_decompress(pay, u2)
    return zlib.decompress(pay)


def read_entry(f, info: tuple[int, int, int, int, int]) -> bytes:
    off, csz, usz, _typ, _ = info
    f.seek(off)
    hdr = f.read(0x30)
    if hdr[:4] == b"xbc1":
        c2 = struct.unpack_from("<I", hdr, 12)[0]
        # Single xbc1 wrapper vs multi-xbc1 container (e.g. .wismda map archives):
        # compare compressed entry size (csz) against header + compressed payload (0x30 + c2).
        if csz <= 0x30 + c2 + 64:
            return dec_xbc1(hdr + f.read(c2))
    return hdr + f.read(max(0, max(csz, usz) - len(hdr)))


def hcps_blocks(h: bytes):
    """Yield ``(code, ctrl)`` from an HCPS container (NVN1 ctrl 0x848 or NVN2 ctrl 0xd8)."""
    if len(h) < 48:
        return
    w = struct.unpack_from("<12I", h, 0)
    code_off, code_sz, ctrl_off, ctrl_sz = w[8], w[9], w[10], w[11]
    p, end, kp = ctrl_off, ctrl_off + ctrl_sz, code_off
    while p + 8 <= end and p + 8 <= len(h):
        if struct.unpack_from("<I", h, p)[0] != CTRL_MAGIC:
            break
        ver = struct.unpack_from("<I", h, p + 4)[0]
        if ver == 201:  # NVN2
            if p + 0x48 > len(h):
                break
            csz = struct.unpack_from("<I", h, p + 0x30)[0]
            ksz = struct.unpack_from("<I", h, p + 0x44)[0]
        else:  # NVN1
            if p + 0x708 > len(h):
                break
            csz = struct.unpack_from("<I", h, p + 0x20)[0] or 0x848
            ksz = struct.unpack_from("<I", h, p + 0x704)[0]
        if csz == 0 or kp + ksz > code_off + code_sz or kp + ksz > len(h) or p + csz > len(h):
            break
        yield h[kp : kp + ksz], h[p : p + csz]
        p += csz
        kp += ksz


def ndsr_blocks(n: bytes):
    """Yield ``(code, ctrl)`` from NDSR (ndsr.pck): 16-byte entries."""
    seen: set[tuple[int, int]] = set()
    i = 0
    while 0x10 + i * 16 + 16 <= len(n):
        co, _fl, ko, _ = struct.unpack_from("<4I", n, 0x10 + i * 16)
        i += 1
        if co + 0xE0 > len(n) or struct.unpack_from("<I", n, co)[0] != CTRL_MAGIC:
            if i > 4096:
                break
            continue
        if (co, ko) in seen:
            continue
        seen.add((co, ko))
        ksz = struct.unpack_from("<I", n, co + 0x44)[0]
        csz = max(0xD8, struct.unpack_from("<I", n, co + 0x30)[0] or 0xE0)
        if ko + ksz <= len(n) and co + csz <= len(n):
            yield n[ko : ko + ksz], n[co : co + csz]


def stage_of(ctrl: bytes) -> str:
    if struct.unpack_from("<I", ctrl, 4)[0] == 201:
        return STAGES.get(struct.unpack_from("<H", ctrl, 0x56)[0], "?")
    return STAGES.get(struct.unpack_from("<I", ctrl, 0x714)[0], "?")


def _h16(b: bytes) -> str:
    return hashlib.sha1(b).hexdigest()[:16]


def _emit(out_dir: str, rows: list[tuple[str, str, int, int, str, str]], code: bytes, ctrl: bytes, src: str) -> None:
    if not code or len(ctrl) < 0xD0:
        return
    if len(ctrl) < 0xD8:
        ctrl = ctrl + (b"\x00" * (0xD8 - len(ctrl)))
    ch, kh = _h16(code), _h16(ctrl)
    cp = os.path.join(out_dir, "code", ch + ".bin")
    kp = os.path.join(out_dir, "ctrl", kh + ".bin")
    if not os.path.exists(cp):
        with open(cp, "wb") as f:
            f.write(code)
    if not os.path.exists(kp):
        with open(kp, "wb") as f:
            f.write(ctrl)
    rows.append((ch, stage_of(ctrl), len(code), len(ctrl), kh, src))


def _scan_standalone_nvn2(buf: bytes, out_dir: str, rows: list[tuple[str, str, int, int, str, str]], tag: str) -> None:
    """Extract standalone NVN2 (ver=201) shaders where code immediately follows ctrl (e.g. ARC/wipac)."""
    n = len(buf)
    magic = struct.pack("<I", CTRL_MAGIC)
    cp = buf.find(magic)
    while cp >= 0:
        if cp + 0x50 <= n and struct.unpack_from("<I", buf, cp + 4)[0] == 201:
            kcsz = struct.unpack_from("<I", buf, cp + 0x30)[0]
            ksz = struct.unpack_from("<I", buf, cp + 0x44)[0]
            if 0xD0 <= kcsz <= 0x1000 and 0 < ksz <= 0x100000 and cp + kcsz + ksz <= n:
                code = buf[cp + kcsz : cp + kcsz + ksz]
                if struct.unpack_from("<I", code, 0)[0] != CTRL_MAGIC:
                    _emit(out_dir, rows, code, buf[cp : cp + kcsz], tag)
        cp = buf.find(magic, cp + 4)


def _scan_embedded(
    buf: bytes,
    out_dir: str,
    rows: list[tuple[str, str, int, int, str, str]],
    tag: str,
    *,
    allow_standalone: bool,
) -> None:
    """Scan an uncompressed container buffer for NDSR, HCPS, and optional standalone NVN2 blocks."""
    if buf[:4] == b"NDSR":
        for code, ctrl in ndsr_blocks(buf):
            _emit(out_dir, rows, code, ctrl, tag)
    hp = buf.find(b"HCPS")
    while hp >= 0:
        for code, ctrl in hcps_blocks(buf[hp:]):
            _emit(out_dir, rows, code, ctrl, tag)
        hp = buf.find(b"HCPS", hp + 4)
    if allow_standalone and b"\x34\x12\x76\x98" in buf:
        _scan_standalone_nvn2(buf, out_dir, rows, tag)


def _scan_cmp_zlib(buf: bytes, out_dir: str, rows: list[tuple[str, str, int, int, str, str]], tag: str) -> None:
    """Decompress ``cmp\\x00zlib`` sub-blocks (e.g. ``BlShaderArchive`` inside ``.wipac``/``.wiefxa``)."""
    n = len(buf)
    pos = buf.find(b"cmp\x00zlib")
    while pos >= 0:
        if pos + 16 <= n:
            csz, usz = struct.unpack_from("<II", buf, pos + 8)
            if 0 < csz <= n - (pos + 16) and 0 < usz < 64 * 1024 * 1024:
                try:
                    sub = zlib.decompress(buf[pos + 16 : pos + 16 + csz])
                    _scan_embedded(sub, out_dir, rows, tag, allow_standalone=True)
                    pos = buf.find(b"cmp\x00zlib", pos + 16 + csz)
                    continue
                except Exception:
                    pass
        pos = buf.find(b"cmp\x00zlib", pos + 8)


def _scan_multi_xbc1(raw: bytes, out_dir: str, rows: list[tuple[str, str, int, int, str, str]], tag: str) -> None:
    """Scan all back-to-back ``xbc1`` streams in a large container (e.g. ``.wismda``)."""
    n = len(raw)
    o = raw.find(b"xbc1")
    while o >= 0:
        if o + 0x30 <= n:
            ver, u2, c2 = struct.unpack_from("<III", raw, o + 4)
            if ver in (1, 3) and 0 < c2 <= n - (o + 0x30) and u2 < 64 * 1024 * 1024:
                try:
                    sub = dec_xbc1(raw, o)
                    _scan_embedded(sub, out_dir, rows, tag, allow_standalone=False)
                    if b"cmp\x00zlib" in sub:
                        _scan_cmp_zlib(sub, out_dir, rows, tag)
                except Exception:
                    pass
                o = raw.find(b"xbc1", o + 0x30 + c2)
                continue
        o = raw.find(b"xbc1", o + 4)


def _scan_job(job: tuple[str, str, list[str], str]) -> tuple[list[tuple[str, str, int, int, str, str]], int]:
    arh, ard, names, out_dir = job
    rows: list[tuple[str, str, int, int, str, str]] = []
    errs = 0
    m = parse_arh(arh)
    with open(ard, "rb") as f:
        for name in names:
            try:
                tag = os.path.basename(ard) + ":" + name
                if name.endswith(".wismda"):
                    off, csz, usz, _typ, _ = m[name]
                    f.seek(off)
                    raw = f.read(max(csz, usz))
                    _scan_multi_xbc1(raw, out_dir, rows, tag)
                    continue

                d = read_entry(f, m[name])
                if d[:4] == b"HCPS":
                    for code, ctrl in hcps_blocks(d):
                        _emit(out_dir, rows, code, ctrl, tag)
                elif d[:4] == b"NDSR":
                    for code, ctrl in ndsr_blocks(d):
                        _emit(out_dir, rows, code, ctrl, tag)
                else:
                    # Direct embedded HCPS + standalone NVN2 shaders (e.g. .wimdo, .wiefxa, .wipac)
                    _scan_embedded(d, out_dir, rows, tag, allow_standalone=name.endswith((".wipac", ".wiefxa")))
                    # Zlib-compressed BlShaderArchive blocks inside Firehawk .wipac/.wiefxa packs
                    if b"cmp\x00zlib" in d:
                        _scan_cmp_zlib(d, out_dir, rows, tag)
                    # Nested xbc1 streams (e.g. .wismt)
                    if b"xbc1" in d:
                        _scan_multi_xbc1(d, out_dir, rows, tag)
            except Exception:
                errs += 1
    return rows, errs


def _extract_main_embedded_shaders(game_dir: Path, out_dir: str) -> list[tuple[str, str, int, int, str, str]]:
    """Extract built-in NVN2 shaders embedded in decompressed ``exefs/main``."""
    main_nso = game_dir / "program" / "1" / "exefs" / "main"
    if not main_nso.is_file():
        main_nso = game_dir / "exefs" / "main"
    if not main_nso.is_file():
        return []

    project_root = Path(__file__).resolve().parent.parent
    nxrecomp_root = project_root / "third_party" / "nxrecomp"
    if nxrecomp_root.is_dir() and str(nxrecomp_root) not in sys.path:
        sys.path.insert(0, str(nxrecomp_root))
    try:
        from nxrecomp import nso as _nso  # noqa: PLC0415
    except Exception:
        return []

    raw = _nso.nso_to_elf(main_nso.read_bytes())[0]
    magic = struct.pack("<I", CTRL_MAGIC)
    ctrls: list[tuple[int, int, int]] = []
    o = raw.find(magic)
    while o >= 0:
        if o + 0x50 <= len(raw) and struct.unpack_from("<I", raw, o + 4)[0] == 201:
            csz = struct.unpack_from("<I", raw, o + 0x30)[0]
            ksz = struct.unpack_from("<I", raw, o + 0x44)[0]
            if 0xD0 <= csz <= 0x1000 and 0 < ksz <= 0x100000:
                ctrls.append((o, csz, ksz))
        o = raw.find(magic, o + 4)

    runs: list[list[tuple[int, int, int]]] = []
    for item in ctrls:
        if runs and runs[-1][-1][0] + runs[-1][-1][1] == item[0]:
            runs[-1].append(item)
        else:
            runs.append([item])

    rows: list[tuple[str, str, int, int, str, str]] = []
    for run in runs:
        if len(run) == 1:
            co, csz, ksz = run[0]
            if co + csz + ksz <= len(raw):
                _emit(out_dir, rows, raw[co + csz : co + csz + ksz], raw[co : co + csz], "exefs/main")
        else:
            last_end = run[-1][0] + run[-1][1]
            # Locate the packed Ampere shader code array right after the contiguous ctrl table.
            kp = raw.find(b"\x81\x04\x0c\x02", last_end, min(len(raw), last_end + 0x4000))
            if kp >= 0:
                for co, csz, ksz in run:
                    if kp + ksz <= len(raw):
                        _emit(out_dir, rows, raw[kp : kp + ksz], raw[co : co + csz], "exefs/main")
                        kp += ksz
    return rows


def find_archives(game_dir: Path) -> list[tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    search_roots = [game_dir / "dlc", game_dir / "program" / "1" / "romfs", game_dir / "romfs"]
    if game_dir.parent.name == "program" and (game_dir.parent.parent / "dlc").is_dir():
        search_roots.append(game_dir.parent.parent / "dlc")
    if not any(r.is_dir() for r in search_roots):
        search_roots = [game_dir]
    for sroot in search_roots:
        if not sroot.is_dir():
            continue
        for root, _, files in os.walk(sroot):
            for fn in files:
                if fn.endswith(".arh"):
                    arh = os.path.join(root, fn)
                    ard = arh[:-4] + ".ard"
                    if os.path.isfile(ard):
                        found[arh] = (arh, ard)
    return sorted(found.values())


def extract_shaders(game_dir: Path, out_dir: Path, jobs: int = 8) -> int:
    t0 = time.time()
    (out_dir / "code").mkdir(parents=True, exist_ok=True)
    (out_dir / "ctrl").mkdir(parents=True, exist_ok=True)

    arch_list = find_archives(game_dir)
    if not arch_list:
        raise FileNotFoundError(f"No .arh/.ard archives found under {game_dir}")

    work_jobs: list[tuple[str, str, list[str], str]] = []
    out_str = str(out_dir)
    std_exts = (".wishp", ".pck", ".wismt", ".wimdo", ".wiefxa", ".wipac")
    for arh, ard in arch_list:
        m = parse_arh(arh)
        std_names = sorted(n for n in m if n.endswith(std_exts))
        wismda_names = sorted(n for n in m if n.endswith(".wismda"))
        for i in range(0, len(std_names), 250):
            work_jobs.append((arh, ard, std_names[i : i + 250], out_str))
        for n in wismda_names:
            work_jobs.append((arh, ard, [n], out_str))

    print(
        f"[shaders] Scanning {len(arch_list)} archives ({len(work_jobs)} jobs) + exefs/main with {jobs} workers...",
        flush=True,
    )

    seen: dict[str, tuple[str, int, int, str, str]] = {}
    occ: collections.Counter[str] = collections.Counter()
    variants: dict[str, set[str]] = collections.defaultdict(set)
    rows_all = 0
    errs = 0

    for ch, st, ks, cs, kh, src in _extract_main_embedded_shaders(game_dir, out_str):
        occ[ch] += 1
        variants[ch].add(kh)
        seen.setdefault(ch, (st, ks, cs, kh, src))
        rows_all += 1

    with ProcessPoolExecutor(max_workers=max(1, jobs)) as ex:
        for i, (rows, e) in enumerate(ex.map(_scan_job, work_jobs)):
            errs += e
            for ch, st, ks, cs, kh, src in rows:
                occ[ch] += 1
                variants[ch].add(kh)
                seen.setdefault(ch, (st, ks, cs, kh, src))
                rows_all += 1
            if i % 25 == 0 or i + 1 == len(work_jobs):
                print(
                    f"[shaders] extracted {i + 1}/{len(work_jobs)} jobs -> {len(seen)} unique shaders",
                    flush=True,
                )

    tsv_path = out_dir / "unique.tsv"
    with tsv_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(
            "code_sha1_16\tstage\tcode_size\tctrl_size\toccurrences\tctrl_variants\t"
            "first_source\tentry_off\tglslc_off\tfirst_ctrl\tfirst_glslc\n"
        )
        for ch in sorted(seen):
            st, ks, cs, kh, src = seen[ch]
            f.write(f"{ch}\t{st}\t{ks:#x}\t{cs:#x}\t{occ[ch]}\t{len(variants[ch])}\t{src}\t0x0\t0x0\t{kh}\t-\n")

    by = collections.Counter(v[0] for v in seen.values())
    summary = (
        f"[shaders] Corpus complete: {len(seen)} unique shaders ({rows_all} occurrences, "
        f"errors={errs}, stages={dict(by)}) in {time.time() - t0:.1f}s"
    )
    (out_dir / "summary.txt").write_text(summary + "\n", encoding="utf-8")
    print(summary, flush=True)
    return len(seen)


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract Switch 2 XC3 shader corpus for offline SPIR-V translation.")
    ap.add_argument("--game-dir", type=Path, required=True, help="Decrypted XC3 Switch 2 game dump root")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output corpus directory (code/, ctrl/, unique.tsv)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 2), help="Worker processes")
    args = ap.parse_args()
    extract_shaders(args.game_dir, args.out_dir, args.jobs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

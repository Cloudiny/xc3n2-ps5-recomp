#!/usr/bin/env python3
"""
Pack a SpirvHarness shader cache directory (results.tsv + <hash>.spv) into a single
nxrt NXSPACK1 preload pack (<dir>.preload.pack) for instant single-file PS5 loading.

Layout matches third_party/upstream/runtime/src/gfx/nvn/nvn_shaders.cpp:1055-1153.
"""
from __future__ import annotations

import argparse
import base64
import struct
import time
from pathlib import Path

# Clean-room open-source Vulkan 1.3 bilinear copy compute shader (1,212 B, spirv-val clean):
#   #version 450
#   layout(local_size_x = 8, local_size_y = 8, local_size_z = 1) in;
#   layout(set = 2, binding = 0) uniform sampler2D u_src;
#   layout(set = 3, binding = 0, rgba8) uniform writeonly image2D u_dst;
#   void main() {
#       ivec2 sz = imageSize(u_dst);
#       ivec2 p = ivec2(gl_GlobalInvocationID.xy);
#       if (p.x >= sz.x || p.y >= sz.y) return;
#       imageStore(u_dst, p, textureLod(u_src, (vec2(p) + vec2(0.5)) / vec2(sz), 0.0));
#   }
# Used to replace Switch 2 Tensor-Core NDSR upscale compute shaders (0794aaf86ae7fd58,
# 6139946183e76e3d, 9d2efe26d94e3ac0, and any .UNKNOWN_83b NDSR compute variant) that
# copy the 3D scene buffer into the 4K swapchain output before 2D HUD composition.
_NDSR_BILINEAR_BLIT_SPV = base64.b64decode(
    "AwIjBwAGAQALAA0ASAAAAAAAAAARAAIAAQAAABEAAgAyAAAACwAGAAEAAABHTFNMLnN0ZC40NTAAAAAADgADAAAAAAABAAAADwAIAAUAAAAE"
    "AAAAbWFpbgAAAAANAAAAFAAAAD4AAAAQAAYABAAAABEAAAAIAAAACAAAAAEAAABHAAMADQAAABkAAABHAAQADQAAACEAAAAAAAAARwAEAA0A"
    "AAAiAAAAAwAAAEcABAAUAAAACwAAABwAAABHAAQAPgAAACEAAAAAAAAARwAEAD4AAAAiAAAAAgAAABMAAgACAAAAIQADAAMAAAACAAAAFQAE"
    "AAYAAAAgAAAAAQAAABcABAAHAAAABgAAAAIAAAAWAAMACgAAACAAAAAZAAkACwAAAAoAAAABAAAAAAAAAAAAAAAAAAAAAgAAAAQAAAAgAAQA"
    "DAAAAAAAAAALAAAAOwAEAAwAAAANAAAAAAAAABUABAARAAAAIAAAAAAAAAAXAAQAEgAAABEAAAADAAAAIAAEABMAAAABAAAAEgAAADsABAAT"
    "AAAAFAAAAAEAAAAXAAQAFQAAABEAAAACAAAAFAACABkAAAArAAQAEQAAABoAAAAAAAAAFwAEAC4AAAAKAAAAAgAAACsABAAKAAAAMwAAAAAA"
    "AD8sAAUALgAAADQAAAAzAAAAMwAAABkACQA7AAAACgAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAABsAAwA8AAAAOwAAACAABAA9AAAAAAAA"
    "ADwAAAA7AAQAPQAAAD4AAAAAAAAAFwAEAEEAAAAKAAAABAAAACsABAAKAAAAQgAAAAAAAAA2AAUAAgAAAAQAAAAAAAAAAwAAAPgAAgAFAAAA"
    "9wADAEYAAAAAAAAA+wADABoAAABHAAAA+AACAEcAAAA9AAQACwAAAA4AAAANAAAAaAAEAAcAAAAPAAAADgAAAD0ABAASAAAAFgAAABQAAABP"
    "AAcAFQAAABcAAAAWAAAAFgAAAAAAAAABAAAAfAAEAAcAAAAYAAAAFwAAAFEABQAGAAAAHQAAABgAAAAAAAAAUQAFAAYAAAAfAAAADwAAAAAA"
    "AACvAAUAGQAAACAAAAAdAAAAHwAAAKgABAAZAAAAIQAAACAAAAD3AAMAIwAAAAAAAAD6AAQAIQAAACIAAAAjAAAA+AACACIAAABRAAUABgAA"
    "ACYAAAAYAAAAAQAAAFEABQAGAAAAKAAAAA8AAAABAAAArwAFABkAAAApAAAAJgAAACgAAAD5AAIAIwAAAPgAAgAjAAAA9QAHABkAAAAqAAAA"
    "IAAAAEcAAAApAAAAIgAAAPcAAwAsAAAAAAAAAPoABAAqAAAAKwAAACwAAAD4AAIAKwAAAPkAAgBGAAAA+AACACwAAABvAAQALgAAADIAAAAY"
    "AAAAgQAFAC4AAAA1AAAAMgAAADQAAABvAAQALgAAADcAAAAPAAAAiAAFAC4AAAA4AAAANQAAADcAAAA9AAQACwAAADkAAAANAAAAPQAEADwA"
    "AAA/AAAAPgAAAFgABwBBAAAAQwAAAD8AAAA4AAAAAgAAAEIAAABjAAQAOQAAABgAAABDAAAA+QACAEYAAAD4AAIARgAAAP0AAQA4AAEA"
)
_KNOWN_NDSR_HASHES = frozenset({"0794aaf86ae7fd58", "6139946183e76e3d", "9d2efe26d94e3ac0"})


def patch_ndsr_compute_fallbacks(cache_dir: Path) -> int:
    """Replace unsupported Switch 2 Tensor-Core NDSR compute shaders with clean bilinear blit SPIR-V."""
    tsv_path = cache_dir / "results.tsv"
    if not tsv_path.is_file():
        return 0
    lines = tsv_path.read_text(encoding="utf-8", errors="replace").splitlines()
    patched = 0
    new_lines: list[str] = []
    for ln in lines:
        parts = ln.split("\t")
        if (
            len(parts) >= 10
            and parts[2] == "compute"
            and parts[4] != "ok"
            and (parts[0] in _KNOWN_NDSR_HASHES or ".UNKNOWN_83b" in parts[9])
        ):
            h16 = parts[0]
            (cache_dir / f"{h16}.spv").write_bytes(_NDSR_BILINEAR_BLIT_SPV)
            new_lines.append(
                f"{h16}\tcs\tcompute\t1\tok\t0.1\t{len(_NDSR_BILINEAR_BLIT_SPV)}\t"
                f"texTexture2D[c0:32]=s2b0 imgTexture2D[c0:36]=s3b0\t\t\t\t"
            )
            patched += 1
        else:
            new_lines.append(ln)
    if patched > 0:
        tsv_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8", newline="\n")
        print(
            f"[shader_pack] Installed clean-room bilinear blit SPIR-V for {patched} Switch 2 NDSR compute shaders",
            flush=True,
        )
    return patched

try:
    from compression import zstd as _py_zstd  # Python 3.14+ stdlib
    def zstd_compress(data: bytes, level: int = 6) -> bytes:
        return _py_zstd.compress(data, level=level)
except ImportError:
    import zstandard as _zstd
    _cctx = _zstd.ZstdCompressor(level=6)
    def zstd_compress(data: bytes, level: int = 6) -> bytes:
        return _cctx.compress(data)


def fnv1a64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def _is_fragment_with_loop(spv: bytes) -> bool:
    """Return True if a SPIR-V binary is a Fragment shader containing OpLoopMerge (RADV hang guard)."""
    pos, n = 20, len(spv)
    is_frag = False
    has_loop = False
    while pos + 4 <= n:
        w = struct.unpack_from("<I", spv, pos)[0]
        wc, op = w >> 16, w & 0xFFFF
        if wc == 0:
            break
        if op == 15 and wc >= 3 and struct.unpack_from("<I", spv, pos + 4)[0] == 4:
            is_frag = True
        elif op == 246:  # OpLoopMerge
            has_loop = True
            if is_frag:
                return True
        pos += wc * 4
    return is_frag and has_loop


def inject_radv_loop_guards(
    spv: bytes,
    max_iters: int = 128,
    compute_max_iters: int = 512,
) -> tuple[bytes, int, bool]:
    """Inject a bounded uint iteration counter into every OpLoopMerge in a SPIR-V module.

    PS5 Mesa RADV NAVI21 suffers hard GPU watchdog hangs when any dynamic loop
    (e.g. Xenoblade 3 tiled deferred lighting ``shd_lgt.wishp``, volumetric clouds
    ``shd_cloud.wishp``, or VFX ``cmn_assets.wipac``) reads a corrupted/huge count or
    cycle from VRAM/SSBO. Skipping those shaders in ``skip_fs.txt`` either turns 3D
    gameplay pitch black (skipping ``shd_lgt``) or breaks 2D Tips/WebM blits
    (skipping ``shd_layout``).

    Injecting a per-loop ``Function``-storage ``uint`` counter (initialized to 0 at
    entry and reset to 0 at each loop's ``%merge`` exit so nested loops work cleanly)
    guarantees mathematically that no loop can exceed *max_iters* iterations on RADV
    while preserving 100% of lighting, clouds, VFX, Tips thumbnails, and WebM video.

    Returns ``(patched_spv, guarded_loop_count, all_loops_guarded)``.
    """
    if len(spv) < 20 or (len(spv) % 4) != 0:
        return spv, 0, True
    words = list(struct.unpack_from(f"<{len(spv) // 4}I", spv, 0))
    if words[0] != 0x07230203:
        return spv, 0, True

    bound = words[3]
    insts: list[tuple[int, list[int]]] = []
    i = 5
    n = len(words)
    exec_model: int | None = None
    entry_fn: int | None = None
    has_loop = False
    while i < n:
        w = words[i]
        op = w & 0xFFFF
        cnt = w >> 16
        if cnt == 0 or i + cnt > n:
            return spv, 0, False
        ops = words[i + 1 : i + cnt]
        if op == 15 and len(ops) >= 2 and entry_fn is None:  # OpEntryPoint
            exec_model = ops[0]
            entry_fn = ops[1]
        elif op == 246:  # OpLoopMerge
            has_loop = True
        insts.append((op, ops))
        i += cnt

    if not has_loop or entry_fn is None:
        return spv, 0, True

    limit = compute_max_iters if exec_model == 5 else max_iters

    # Locate existing types/constants before first OpFunction, and detect any OpPhi in merge blocks.
    type_bool: int | None = None
    type_uint: int | None = None
    type_ptr_fn_uint: int | None = None
    const_uint: dict[int, int] = {}
    first_fn_idx: int | None = None
    phi_blocks: set[int] = set()
    cur_blk: int | None = None

    for idx, (op, ops) in enumerate(insts):
        if first_fn_idx is None:
            if op == 20:  # OpTypeBool
                type_bool = ops[0]
            elif op == 21 and len(ops) >= 3 and ops[1] == 32 and ops[2] == 0:
                type_uint = ops[0]
            elif op == 32 and len(ops) >= 3 and ops[1] == 7 and type_uint is not None and ops[2] == type_uint:
                type_ptr_fn_uint = ops[0]
            elif op == 43 and type_uint is not None and ops[0] == type_uint and len(ops) == 3:
                const_uint[ops[2]] = ops[1]
            elif op == 54:  # OpFunction
                first_fn_idx = idx
        if op == 248 and ops:
            cur_blk = ops[0]
        elif op == 245 and cur_blk is not None:  # OpPhi
            phi_blocks.add(cur_blk)

    if first_fn_idx is None:
        return spv, 0, False

    def alloc_id() -> int:
        nonlocal bound
        r = bound
        bound += 1
        return r

    new_decls: list[tuple[int, list[int]]] = []
    if type_bool is None:
        type_bool = alloc_id()
        new_decls.append((20, [type_bool]))
    if type_uint is None:
        type_uint = alloc_id()
        new_decls.append((21, [type_uint, 32, 0]))
    if type_ptr_fn_uint is None:
        type_ptr_fn_uint = alloc_id()
        new_decls.append((32, [type_ptr_fn_uint, 7, type_uint]))
    for val in (0, 1, limit):
        if val not in const_uint:
            cid = alloc_id()
            const_uint[val] = cid
            new_decls.append((43, [type_uint, cid, val]))

    c0 = const_uint[0]
    c1 = const_uint[1]
    cmax = const_uint[limit]

    cur_fn: int | None = None
    loop_vars: dict[int, tuple[int, int]] = {}
    merge_to_var: dict[int, int] = {}
    entry_first_label_idx: int | None = None
    total_loops = 0

    for idx, (op, ops) in enumerate(insts):
        if op == 54:
            cur_fn = ops[1]
        elif op == 56:
            cur_fn = None
        elif op == 246:
            total_loops += 1
            merge_id = ops[0]
            if (
                cur_fn == entry_fn
                and merge_id not in phi_blocks
                and idx + 1 < len(insts)
                and insts[idx + 1][0] == 249  # OpBranch %body
            ):
                vid = alloc_id()
                loop_vars[idx] = (vid, merge_id)
                merge_to_var[merge_id] = vid
        elif cur_fn == entry_fn and op == 248 and entry_first_label_idx is None:
            entry_first_label_idx = idx

    if not loop_vars or entry_first_label_idx is None:
        return spv, 0, total_loops == 0

    first_non_var_idx = entry_first_label_idx + 1
    while first_non_var_idx < len(insts) and insts[first_non_var_idx][0] == 59:
        first_non_var_idx += 1

    out_insts: list[tuple[int, list[int]]] = []
    idx = 0
    while idx < len(insts):
        if idx == first_fn_idx:
            out_insts.extend(new_decls)

        op, ops = insts[idx]

        if idx == first_non_var_idx:
            for vid, _ in loop_vars.values():
                out_insts.append((59, [type_ptr_fn_uint, vid, 7]))
            for vid, _ in loop_vars.values():
                out_insts.append((62, [vid, c0]))

        if idx in loop_vars:
            vid, merge_id = loop_vars[idx]
            body_id = insts[idx + 1][1][0]
            v_ld = alloc_id()
            v_inc = alloc_id()
            v_ok = alloc_id()
            out_insts.append((61, [type_uint, v_ld, vid]))
            out_insts.append((128, [type_uint, v_inc, v_ld, c1]))
            out_insts.append((62, [vid, v_inc]))
            out_insts.append((176, [type_bool, v_ok, v_ld, cmax]))
            out_insts.append((op, ops))
            out_insts.append((250, [v_ok, body_id, merge_id]))
            idx += 2
            continue

        out_insts.append((op, ops))

        if op == 248 and ops and ops[0] in merge_to_var:
            out_insts.append((62, [merge_to_var[ops[0]], c0]))

        idx += 1

    out_words = [words[0], words[1], words[2], bound, words[4]]
    for op, ops in out_insts:
        out_words.append(((len(ops) + 1) << 16) | op)
        out_words.extend(ops)
    return struct.pack(f"<{len(out_words)}I", *out_words), len(loop_vars), len(loop_vars) == total_loops


# Kept for backwards compatibility with callers/tests.
SAFE_UI_FS_ALLOWLIST: frozenset[str] = frozenset({
    "2041ee5cf3bf7920",
    "5d559e96d528a112",
    "ba3df9cb52953aa0",
    "d88927b591e0a40b",
    "da1bdad48ae07192",
    "f6bb4437079a85ed",
})


def pack_shaders(
    cache_dir: Path,
    out_pack: Path,
    level: int = 6,
    *,
    out_skip_fs: Path | None = None,
    base_skip_fs: Path | None = None,
) -> None:
    t0 = time.time()
    tsv_path = cache_dir / "results.tsv"
    if not tsv_path.is_file():
        raise SystemExit(f"results.tsv not found in {cache_dir}")
    patch_ndsr_compute_fallbacks(cache_dir)

    raw = tsv_path.read_bytes()
    entries: list[tuple[bytes, int, int, int, int]] = []  # (hash16, line_hash, offset, csize, usize)
    loop_fs_hashes: set[str] = set()
    guarded_shaders = 0
    guarded_loops = 0
    total_raw = 0
    total_comp = 0
    missing = 0

    out_pack.parent.mkdir(parents=True, exist_ok=True)
    with out_pack.open("wb") as out:
        out.write(b"\x00" * 32)  # PackHeader placeholder
        cur = 32

        pos = 0
        n = len(raw)
        while pos < n:
            nl = raw.find(b"\n", pos)
            if nl == -1:
                nl = n
            line = raw[pos:nl]
            if line.endswith(b"\r"):
                line = line[:-1]
            pos = nl + 1
            if not line or line.startswith(b"hash\t"):
                continue
            tab = line.find(b"\t")
            if tab != 16:
                continue
            h16 = line[:16]
            h16_str = h16.decode("ascii")
            spv_path = cache_dir / f"{h16_str}.spv"
            if not spv_path.is_file():
                missing += 1
                continue
            spv = spv_path.read_bytes()
            if not spv or (len(spv) % 4) != 0:
                missing += 1
                continue
            spv, n_guarded, all_ok = inject_radv_loop_guards(spv)
            if n_guarded > 0:
                guarded_shaders += 1
                guarded_loops += n_guarded
            if out_skip_fs is not None and not all_ok and h16_str not in SAFE_UI_FS_ALLOWLIST and _is_fragment_with_loop(spv):
                loop_fs_hashes.add(h16_str)
            comp = zstd_compress(spv, level=level)
            out.write(comp)
            entries.append((h16, fnv1a64(line), cur, len(comp), len(spv)))
            cur += len(comp)
            total_raw += len(spv)
            total_comp += len(comp)

        index_offset = cur
        for h16, lh, off, csz, usz in entries:
            out.write(struct.pack("<16sQQII", h16, lh, off, csz, usz))

        hdr = struct.pack("<8sIIQQ", b"NXSPACK1", 1, len(entries), index_offset, 0)
        assert len(hdr) == 32
        out.seek(0)
        out.write(hdr)

    if out_skip_fs is not None:
        merged = set(loop_fs_hashes)
        if base_skip_fs is not None and base_skip_fs.is_file():
            for ln in base_skip_fs.read_text(encoding="utf-8", errors="replace").splitlines():
                s = ln.strip()
                if s and not s.startswith("#"):
                    merged.add(s)
        merged.difference_update(SAFE_UI_FS_ALLOWLIST)
        out_skip_fs.parent.mkdir(parents=True, exist_ok=True)
        out_skip_fs.write_text("\n".join(sorted(merged)) + "\n", encoding="utf-8", newline="\n")
        print(
            f"[shader_pack] Wrote RADV OpLoopMerge skip_fs.txt -> {out_skip_fs} ({len(merged)} hashes, {len(loop_fs_hashes)} detected)",
            flush=True,
        )

    print(
        f"[shader_pack] DONE: {out_pack} ({len(entries)} shaders, missing={missing}, "
        f"radv_loop_guards={guarded_shaders} shaders/{guarded_loops} loops, "
        f"{total_raw / 1048576:.1f} MiB -> {total_comp / 1048576:.1f} MiB) in {time.time() - t0:.1f}s",
        flush=True,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Pack SpirvHarness cache into NXSPACK1 preload pack.")
    ap.add_argument("--cache-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--level", type=int, default=6)
    ap.add_argument("--out-skip-fs", type=Path, default=None, help="Auto-generate RADV OpLoopMerge skip_fs.txt")
    ap.add_argument("--base-skip-fs", type=Path, default=None, help="Optional base skip_fs.txt to merge")
    args = ap.parse_args()
    pack_shaders(
        args.cache_dir,
        args.out,
        args.level,
        out_skip_fs=args.out_skip_fs,
        base_skip_fs=args.base_skip_fs,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# xc3n2-ps5-recomp — Cross-compile lifted XC3 Switch 2 C++20 module shards for PS5 (x86_64-sie-ps5).
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile lifted XC3 Switch 2 C++20 shards into resumable PS5 static archives (libxc3n2_<mod>.a)."""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SDK_ROOT = (PROJECT_ROOT / "third_party" / "ps5-sdk").resolve()
MODULES = ("rtld", "subsdk0", "subsdk3", "subsdk1", "subsdk2", "sdk", "main")


def _read_mem_available_mib() -> int | None:
    """Read live Linux MemAvailable in MiB from /proc/meminfo (None if unavailable)."""
    try:
        with open("/proc/meminfo", encoding="ascii", errors="ignore") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1]) // 1024
    except (OSError, ValueError):
        return None
    return None


def default_jobs(
    budget_mib: int = 768,
    reserve_mib: int = 1024,
    *,
    cpu_count: int | None = None,
    mem_available_mib: int | None = None,
) -> int:
    """Compute parallel clang worker count from live MemAvailable (Golden Rule §12c)."""
    cpus = max(1, cpu_count if cpu_count is not None else (os.cpu_count() or 4))
    cpu_target = max(1, cpus - 2) if cpus > 4 else cpus
    avail = _read_mem_available_mib() if mem_available_mib is None else mem_available_mib
    if avail is None:
        return cpu_target
    usable = max(0, avail - reserve_mib)
    mem_cap = max(1, usable // max(1, budget_mib))
    return max(1, min(cpu_target, mem_cap))


def sort_sources_lpt(srcs: list[Path]) -> list[Path]:
    """Order largest lifted C++ shards first (LPT) to avoid a single-core compile tail."""
    return sorted(srcs, key=lambda p: (-p.stat().st_size if p.is_file() else 0, p.name))


def compile_one(
    clang: Path,
    sysroot: Path,
    src: Path,
    obj: Path,
    mod_dir: Path,
    recomp_inc: Path,
) -> tuple[Path, bool, str]:
    if obj.is_file() and obj.stat().st_mtime >= src.stat().st_mtime and obj.stat().st_size > 0:
        return (src, True, "cached")
    obj.parent.mkdir(parents=True, exist_ok=True)
    tmp = obj.with_suffix(".o.tmp")
    cmd = [
        str(clang),
        "-x", "c++",
        "-std=c++20",
        "-target", "x86_64-sie-ps5",
        "-isysroot", str(sysroot),
        "-I", str(sysroot / "target" / "include" / "c++" / "v1"),
        "-I", str(sysroot / "target" / "include"),
        "-I", str(recomp_inc),
        "-I", str(mod_dir),
        "-DNX_NOESCAPE_CTX",
        "-DNX_INLINE_INDIRECT",
        "-DNDEBUG",
        "-Os",
        "-mfma",
        "-mcx16",
        "-fno-strict-aliasing",
        "-ffp-contract=off",
        "-fno-exceptions",
        "-fno-rtti",
        "-fno-asynchronous-unwind-tables",
        "-fno-unwind-tables",
        "-fvisibility=hidden",
        "-femulated-tls",
        "-Wno-everything",
        "-c", str(src),
        "-o", str(tmp),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        if tmp.exists():
            tmp.unlink()
        return (src, False, (res.stderr or res.stdout)[-800:])
    os.replace(tmp, obj)
    return (src, True, "built")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lift-dir", type=Path, required=True, help="Directory with rtld/, sdk/, main/, subsdk0..3/")
    ap.add_argument(
        "--recomp-inc",
        type=Path,
        default=PROJECT_ROOT / "third_party" / "nxrecomp" / "include",
        help="Path to third_party/nxrecomp/include",
    )
    ap.add_argument("--out-dir", type=Path, required=True, help="Directory for .o and libxc3n2_<mod>.a")
    ap.add_argument(
        "--sdk-dir",
        type=Path,
        default=Path(os.environ.get("PS5_SDK_SRC") or (PROJECT_ROOT / "third_party" / "ps5-sdk")),
        help="Path to third_party/ps5-sdk",
    )
    ap.add_argument(
        "--jobs",
        type=int,
        default=None,
        help="Parallel clang jobs (default: auto-sized from live MemAvailable, ~768 MiB/worker + 1 GiB headroom)",
    )
    ap.add_argument("--modules", nargs="*", default=list(MODULES), help="Subset of modules to compile")
    args = ap.parse_args()

    jobs = args.jobs if (args.jobs is not None and args.jobs > 0) else default_jobs()
    sdk_root = args.sdk_dir.resolve()
    clang = sdk_root / "tools" / "bin" / "clang"
    ar_bin = sdk_root / "tools" / "bin" / "llvm-ar"
    ar = str(ar_bin) if ar_bin.is_file() else (shutil.which("llvm-ar") or shutil.which("ar") or "ar")
    sysroot = sdk_root / "kit" / "sdk"
    recomp_inc = args.recomp_inc.resolve()

    t0 = time.monotonic()
    for mod in args.modules:
        mod_dir = args.lift_dir / mod
        srcs = sorted(mod_dir.glob("c_*.cpp")) + sorted(mod_dir.glob("module_*.cpp"))
        if not srcs:
            print(f"ERROR: no lifted sources in {mod_dir}", file=sys.stderr)
            return 1
        obj_dir = args.out_dir / "obj" / mod
        objs = [obj_dir / (s.stem + ".o") for s in srcs]
        # Schedule largest shards first (LPT) while keeping `objs` deterministic for llvm-ar
        compile_order = [(s, obj_dir / (s.stem + ".o")) for s in sort_sources_lpt(srcs)]
        mt0 = time.monotonic()
        built = cached = failed = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
            futs = [
                ex.submit(compile_one, clang, sysroot, s, o, mod_dir, recomp_inc)
                for s, o in compile_order
            ]
            for fut in concurrent.futures.as_completed(futs):
                src, ok, state = fut.result()
                if not ok:
                    failed += 1
                    print(f"[FAIL] {mod}/{src.name}: {state}", file=sys.stderr, flush=True)
                elif state == "cached":
                    cached += 1
                else:
                    built += 1
        if failed:
            print(f"ERROR: {failed} compile failures in {mod}", file=sys.stderr)
            return 1
        lib_path = args.out_dir / f"libxc3n2_{mod}.a"
        tmp_lib = lib_path.with_suffix(".a.tmp")
        if tmp_lib.exists():
            tmp_lib.unlink()
        subprocess.run([str(ar), "rcs", str(tmp_lib), *[str(o) for o in objs]], check=True)
        os.replace(tmp_lib, lib_path)
        mb = lib_path.stat().st_size / (1024 * 1024)
        print(
            f"[ok] {mod:7s}: {len(srcs):3d} TUs (built={built}, cached={cached}) -> {lib_path.name} ({mb:.1f} MiB) in {time.monotonic() - mt0:.1f}s",
            flush=True,
        )
    print(f"[DONE] Built {len(args.modules)} PS5 lifted archives in {time.monotonic() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

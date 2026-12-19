#!/usr/bin/env python3
# xc3n2-ps5-recomp — Master PS5 Runtime Compiler & FSELF Linker (PPSA89208)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile universal third_party/nxrt + games/xc3ns2 + xc3/src + native PS5 backends and link signed eboot.bin."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SDK_ROOT = (PROJECT_ROOT / "third_party" / "ps5-sdk").resolve()
NXRT = PROJECT_ROOT / "third_party" / "nxrt"
WORK_DEFAULT = Path("/mnt/Games/Juegos/Switch 2/Xenoblade 3/Out-PS5/.work")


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
    budget_mib: int = 512,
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

# TUs replaced by native ps5/ backends or excluded as PC/Linux/NVIDIA/Intel-only (Golden Rule §18.1 & §19.1)
SKIP_RUNTIME_SRC = {
    "mem/memory.cpp",
    "gfx/overlay.cpp",
    "media/movie_mf.cpp",
    "media/movie_vdec_dav1d.cpp",
    "media/movie_vdec_nvdec.cpp",
    "media/movie_vdec_vpx.cpp",
    "media/video_nvdec.cpp",
    "services/audio_xaudio2.cpp",
    "services/audio_devices.cpp",
    "services/audio_sdl.cpp",
    "services/mods_dll.cpp",
    "services/album.cpp",
    "gfx/platform.cpp",
    "gfx/gpu_capture.cpp",
    "gfx/extras/win_display.cpp",
    "gfx/extras/nis_spatial.cpp",
    "gfx/extras/temporal_dlss.cpp",
    "gfx/extras/temporal_xess.cpp",
    "gfx/extras/framegen_ffx.cpp",
    "gfx/extras/framegen.cpp",
    "gfx/nvn/nvn_gpu_stub.cpp",
    "gfx/play/play_selftest.cpp",
    "gfx/play/play_vpad.cpp",
    "diag/cpu_info.cpp",
    "diag/crash.cpp",
    "diag/stackwalk.cpp",
    "diag/symbols.cpp",
    "gfx/haptic.cpp",
    "gfx/pad_diag.cpp",
    "kernel/starvation_guard.cpp",
    "mem/unmapped.cpp",
    "services/amiibo_posix.cpp",
    "services/audio_devices_sdl.cpp",
}


def stage_headers(work_dir: Path) -> tuple[Path, Path, Path]:
    stage_inc = PROJECT_ROOT / "third_party" / "vulkan-headers" / "include"
    if not (stage_inc / "vulkan" / "vulkan.h").is_file():
        stage_inc = PROJECT_ROOT / "third_party" / "vulkan-headers"
    if not (stage_inc / "vulkan" / "vulkan.h").is_file():
        stage_inc = work_dir / "ps5_stage_inc"
        stage_inc.mkdir(parents=True, exist_ok=True)
        # Golden Rule §17.3: symlink ONLY vulkan/ and vk_video/ (NEVER -I /usr/include)
        for sub in ("vulkan", "vk_video"):
            dst = stage_inc / sub
            src = Path("/usr/include") / sub
            if src.is_dir() and not dst.exists():
                os.symlink(src, dst)

    gen_dir = work_dir / "ps5_gen"
    gen_dir.mkdir(parents=True, exist_ok=True)
    cfg_keys = gen_dir / "config_keys.inc"
    if not cfg_keys.is_file():
        cfg_keys.write_text("/* generated placeholder config_keys.inc */\n", encoding="utf-8")

    volk_dir = PROJECT_ROOT / "third_party" / "volk"
    if not (volk_dir / "volk.c").is_file():
        volk_dir = work_dir / "deps" / "volk"
    return stage_inc, gen_dir, volk_dir


def compile_tu(
    clang: Path,
    common_flags: list[str],
    src: Path,
    obj: Path,
    extra: list[str] | None = None,
) -> tuple[Path, bool, str]:
    if obj.is_file() and obj.stat().st_mtime >= src.stat().st_mtime and obj.stat().st_size > 0:
        return (src, True, "cached")
    obj.parent.mkdir(parents=True, exist_ok=True)
    tmp = obj.with_suffix(".o.tmp")
    is_c = src.suffix == ".c"
    lang = ["-x", "c", "-std=c11"] if is_c else ["-x", "c++", "-std=c++20", "-fexceptions", "-frtti"]
    cmd = [str(clang), *lang, *common_flags, *(extra or []), "-c", str(src), "-o", str(tmp)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        if tmp.exists():
            tmp.unlink()
        errs = [l for l in (res.stderr or res.stdout).splitlines() if "error:" in l or "fatal error:" in l]
        return (src, False, " | ".join(errs[:2]) if errs else (res.stderr or res.stdout)[-400:])
    os.replace(tmp, obj)
    return (src, True, "built")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work-dir", type=Path, default=WORK_DEFAULT)
    ap.add_argument(
        "--sdk-dir",
        type=Path,
        default=Path(os.environ.get("PS5_SDK_SRC") or (PROJECT_ROOT / "third_party" / "ps5-sdk")),
        help="Path to third_party/ps5-sdk",
    )
    ap.add_argument("--out-dir", type=Path, default=None, help="Output PS5 title dir (default: out/<TITLE_ID>)")
    ap.add_argument(
        "--jobs",
        type=int,
        default=None,
        help="Parallel clang jobs (default: auto-sized from live MemAvailable, ~512 MiB/worker + 1 GiB headroom)",
    )
    ap.add_argument("--compile-only", action="store_true", help="Compile runtime TUs and report status without linking")
    args = ap.parse_args()

    jobs = args.jobs if (args.jobs is not None and args.jobs > 0) else default_jobs()
    work_dir = args.work_dir.resolve()
    sdk_root = args.sdk_dir.resolve()
    tp = PROJECT_ROOT / "third_party"
    deps_dir = work_dir / "deps"
    vma_inc = (tp / "vma") if (tp / "vma").is_dir() else (deps_dir / "vma")
    imgui_dir = (tp / "imgui") if (tp / "imgui").is_dir() else (deps_dir / "imgui")
    zstd_dir = (tp / "zstd" / "lib") if (tp / "zstd" / "lib").is_dir() else (deps_dir / "zstd" / "lib")
    recomp_inc = tp / "nxrecomp" / "include"

    clang = sdk_root / "tools" / "bin" / "clang"
    sysroot = sdk_root / "kit" / "sdk"
    stage_inc, gen_dir, volk_dir = stage_headers(work_dir)
    nvn_inc = NXRT / "src" / "gfx" / "nvn" / "third_party"

    common_flags = [
        "-target", "x86_64-sie-ps5",
        "-isysroot", str(sysroot),
        "-I", str(sysroot / "target" / "include" / "c++" / "v1"),
        "-I", str(sysroot / "target" / "include"),
        "-I", str(stage_inc),
        "-I", str(volk_dir),
        "-I", str(PROJECT_ROOT / "ps5"),
        "-I", str(PROJECT_ROOT / "ps5" / "include"),
        "-I", str(PROJECT_ROOT / "ps5" / "win32_compat"),
        "-I", str(gen_dir),
        "-I", str(NXRT / "include"),
        "-I", str(NXRT / "src"),
        "-I", str(NXRT / "src" / "os" / "win"),
        "-I", str(NXRT / "src" / "gfx"),
        "-I", str(NXRT / "src" / "gfx" / "play"),
        "-I", str(nvn_inc),
        "-I", str(PROJECT_ROOT / "games"),
        "-I", str(PROJECT_ROOT / "xc3" / "src"),
        "-I", str(recomp_inc),
        "-I", str(PROJECT_ROOT / "third_party" / "tiling" / "include"),
        "-I", str(PROJECT_ROOT / "third_party" / "textures" / "include"),
        "-I", str(vma_inc),
        "-I", str(vma_inc / "include"),
        "-I", str(imgui_dir),
        "-I", str(imgui_dir / "backends"),
        "-I", str(zstd_dir),
        "-I", str(PROJECT_ROOT / "ps5" / "include"),
        "-include", str(PROJECT_ROOT / "ps5" / "xc3n2_ps5_compat.h"),
        "-D__PROSPERO__",
        "-DNOMINMAX",
        "-DWIN32_LEAN_AND_MEAN",
        "-DNDEBUG",
        "-DVK_NO_PROTOTYPES",
        "-DIMGUI_IMPL_VULKAN_USE_VOLK",
        "-DZSTD_DISABLE_ASM",
        "-DNXRT_HAVE_DAV1D=0",
        "-DNXRT_HAVE_LIBVPX=1",
        "-DNXRT_HAVE_VORBIS=0",
        "-Os",
        "-mfma",
        "-mcx16",
        "-femulated-tls",
        "-Wno-everything",
    ]

    tus: list[tuple[Path, Path, list[str]]] = []
    obj_root = work_dir / "ps5_rt_obj"

    def add(src: Path, tag: str, extra: list[str] | None = None) -> None:
        rel = tag.replace("/", "__").replace("\\", "__") + ".o"
        tus.append((src, obj_root / rel, extra or []))

    # 1. Universal bundled third_party/nxrt/src (use os/win + ps5/win32_compat; skip os/posix & testtools)
    rt_src = NXRT / "src"
    for p in sorted(rt_src.rglob("*.cpp")):
        rel = str(p.relative_to(rt_src)).replace("\\", "/")
        if rel.startswith(("testtools/", "os/posix/")) or rel in SKIP_RUNTIME_SRC:
            continue
        extra = ["-include", "windows.h"] if rel == "gfx/nvn/nvn_gpl.cpp" else []
        add(p, f"rt/{rel}", extra)

    # 2. XC3 Switch 2 game module (games/xc3ns2)
    for p in sorted((PROJECT_ROOT / "games" / "xc3ns2").glob("*.cpp")):
        add(p, f"game/{p.name}")

    # 3. XC3 boot harness & SDK 21.4.4 audio/opus bridges
    for name in ("xc3_boot.cpp", "sdk_audio.cpp", "sdk_opus.cpp"):
        p = PROJECT_ROOT / "xc3" / "src" / name
        if p.is_file():
            add(p, f"xc3/{name}")

    # 4. Tegra block-linear tiling helper
    tiling_cpp = PROJECT_ROOT / "third_party" / "tiling" / "src" / "tegra_tiling.cpp"
    if tiling_cpp.is_file():
        add(tiling_cpp, "tiling/tegra_tiling")

    # 5. Native PS5 backends
    for name in (
        "xc3n2_memory_ps5.cpp",
        "xc3n2_audio_ps5.cpp",
        "xc3n2_movie_ps5.cpp",
        "port_video_ps5.c",
        "xc3n2_platform_ps5.cpp",
        "xc3n2_overlay_ps5.cpp",
        "xc3n2_stubs_ps5.cpp",
    ):
        p = PROJECT_ROOT / "ps5" / name
        if p.is_file():
            add(p, f"ps5/{name}")

    # 6. volk, imgui (+ Vulkan backend), zstd
    if (volk_dir / "volk.c").is_file():
        add(volk_dir / "volk.c", "deps/volk")
    for name in ("imgui.cpp", "imgui_draw.cpp", "imgui_tables.cpp", "imgui_widgets.cpp"):
        p = imgui_dir / name
        if p.is_file():
            add(p, f"imgui/{name}")
    imgui_vk = imgui_dir / "backends" / "imgui_impl_vulkan.cpp"
    if imgui_vk.is_file():
        add(imgui_vk, "imgui/imgui_impl_vulkan")
    for sub in ("common", "compress", "decompress"):
        for p in sorted((zstd_dir / sub).glob("*.c")):
            add(p, f"zstd/{sub}_{p.name}")

    t0 = time.monotonic()
    built = cached = 0
    failures: list[tuple[Path, str]] = []
    # Schedule largest runtime TUs first (LPT) while keeping `tus` order deterministic for ld.lld
    compile_order = sorted(tus, key=lambda item: (-item[0].stat().st_size if item[0].is_file() else 0, item[0].name))
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = [ex.submit(compile_tu, clang, common_flags, s, o, e) for s, o, e in compile_order]
        for fut in concurrent.futures.as_completed(futs):
            src, ok, msg = fut.result()
            if not ok:
                failures.append((src, msg))
            elif msg == "cached":
                cached += 1
            else:
                built += 1

    dt = time.monotonic() - t0
    print(f"[runtime] {len(tus) - len(failures)}/{len(tus)} PASS (built={built}, cached={cached}, fail={len(failures)}) in {dt:.1f}s", flush=True)
    for src, msg in sorted(failures):
        print(f"  FAIL {src.name}: {msg[:220]}")
    if failures or args.compile_only:
        return 1 if failures else 0

    # ---- Link llvm-pie.elf + ps5-native-tool link + self --sign ----
    kit = sdk_root / "kit"
    tools = sdk_root / "tools" / "bin"
    info = json.loads((kit / "kit.json").read_text(encoding="utf-8"))
    place = lambda s: s.replace("{kit}", str(kit))
    lk = info["link"]
    sdk_lib = kit / "sdk" / "target" / "lib"

    lifted_dir = work_dir / "lifted_ps5"
    lifted_libs = [
        str(lifted_dir / f"libxc3n2_{m}.a")
        for m in ("main", "sdk", "subsdk0", "subsdk1", "subsdk2", "subsdk3", "rtld")
    ]
    rt_objs = [str(o) for _, o, _ in tus]
    opus_objs = sorted(str(p) for p in (kit / "obj").glob("opus_*.o"))
    cxx_libs = [
        str(sdk_lib / "libc++.a"),
        str(sdk_lib / "libc++abi.a"),
    ]
    builtins = next((sdk_root / "tools" / "lib").rglob("libclang_rt.builtins-x86_64.a"), None)
    if builtins:
        cxx_libs.append(str(builtins))

    stubs = [str(kit / "lib" / "stubs" / n) for n in ("libSceAgc.so", "libSceAgcDriver.so")]
    ffmpeg_libs: list[str] = []
    if (kit / "lib" / "libavcodec.a").is_file():
        ffmpeg_libs = [
            "--start-group",
            str(kit / "lib" / "libavcodec.a"),
            str(kit / "lib" / "libdav1d.a"),
            str(kit / "lib" / "libavutil.a"),
            "--end-group",
        ]
    port_cfg = json.loads((PROJECT_ROOT / "port_config.json").read_text(encoding="utf-8"))
    title_id = str(port_cfg.get("title_id", "PPSA89208"))
    build_dir = work_dir / "build_ps5"
    out_dir = args.out_dir.resolve() if args.out_dir is not None else (PROJECT_ROOT / "out" / title_id)
    build_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    elf = build_dir / "llvm-pie.elf"
    link_map = build_dir / "xc3n2.map"
    rsp_path = build_dir / "link.rsp"

    link_args = (
        [
            "-m", "elf_x86_64", "-pie", "--eh-frame-hdr",
            "--no-dependent-libraries",
            "--wrap=fopen",
            "--wrap=lstat",
            "-z", "max-page-size=0x4000",
            "-mllvm", "-emulated-tls",
            "-T", str(PROJECT_ROOT / "ps5" / "ps5-port.ld"),
            "-L", str(kit / "link" / "native"),
        ]
        + [place(a) for a in lk["flags"]]
        + [
            "--version-script", str(kit / "link" / "native" / "app-symbols.map"),
            "--exclude-libs=ALL",
            "--gc-sections",
            "-e", "_start",
            f"-Map={link_map}",
            "-o", str(elf),
            str(kit / "obj" / "app_crt.o"),
            *rt_objs,
            *opus_objs,
            *lifted_libs,
            *ffmpeg_libs,
            *cxx_libs,
        ]
        + stubs
        + [place(a) for a in lk["inputs"]]
        + ["--as-needed"]
        + sorted(str(sdk_lib / f) for f in os.listdir(sdk_lib) if f.endswith(".so"))
        + ["--hash-style=gnu"]
    )

    def write_rsp(path: Path, items: list[str]) -> str:
        path.write_text("".join(f'"{a.replace(chr(92), "/")}"\n' for a in items), encoding="utf-8")
        return f"@{path}"

    print(f"[link] linking {len(rt_objs)} runtime objs + 7 lifted archives -> {elf.name} ...", flush=True)
    res = subprocess.run([str(tools / "ld.lld"), write_rsp(rsp_path, link_args)], capture_output=True, text=True)
    if res.returncode != 0:
        err_lines = (res.stderr or res.stdout).splitlines()
        undef = [l for l in err_lines if "undefined symbol:" in l]
        print(f"[link] FAILED (rc={res.returncode}), {len(undef)} undefined symbols:", file=sys.stderr)
        for l in undef[:40]:
            print(" ", l, file=sys.stderr)
        if not undef:
            print("\n".join(err_lines[-40:]), file=sys.stderr)
        return res.returncode

    exported = set((kit / "link" / "exported.txt").read_text(encoding="utf-8").split())
    nm = str(tools / "llvm-nm")

    def undefined(kinds: tuple[str, ...]) -> list[str]:
        out = subprocess.check_output([nm, "-D", "--undefined-only", str(elf)], text=True)
        syms: set[str] = set()
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0] in kinds:
                syms.add(parts[1].split("@")[0])
        return sorted(syms)

    weak_unexported = [s for s in undefined(("w", "v")) if s not in exported]
    if weak_unexported:
        link_args_weak = link_args + [f"--defsym={s}=0" for s in weak_unexported]
        subprocess.run([str(tools / "ld.lld"), write_rsp(rsp_path, link_args_weak)], check=True)

    unresolved = [s for s in undefined(("U",)) if s not in exported]
    if unresolved:
        print(f"[link] WARNING: {len(unresolved)} dynamic imports not in exported.txt: {unresolved[:20]}", file=sys.stderr)

    eboot_elf = build_dir / "eboot.elf.new"
    eboot_bin = out_dir / "eboot.bin"
    subprocess.run(
        [
            str(tools / "ps5-native-tool"), "link",
            "--in", str(elf),
            "--out", str(eboot_elf),
            "--stub-dir", str(sdk_lib),
            "--stub", str(kit / "lib" / "stubs" / "libSceAgc.so"),
            "--stub", str(kit / "lib" / "stubs" / "libSceAgcDriver.so"),
            "--module-sdk", "0x02000009",
            "--companion-sdk", "0x08050001",
            "--file-name", "eboot.elf",
        ],
        check=True,
    )
    subprocess.run(
        [
            str(tools / "ps5-native-tool"), "self", "--sign",
            "--in", str(eboot_elf),
            "--out", str(eboot_bin),
            "--magic", "0x1D3D154F",
        ],
        check=True,
    )
    subprocess.run(
        [str(tools / "ps5-native-tool"), "self", "--inspect", "--file", str(eboot_bin)],
        check=True,
    )

    # Stage sce_module/libc.prx, sce_sys/param.json, xc3n2.ini, and skip_fs.txt (DrvFS-safe copyfile)
    sce_mod_out = out_dir / "sce_module"
    sce_sys_out = out_dir / "sce_sys"
    sce_mod_out.mkdir(parents=True, exist_ok=True)
    sce_sys_out.mkdir(parents=True, exist_ok=True)
    libc_src = kit / "title" / "sce_module" / "libc.prx"
    if libc_src.is_file():
        shutil.copyfile(libc_src, sce_mod_out / "libc.prx")
    param_tpl = kit / "title" / "sce_sys" / "param.json"
    if param_tpl.is_file():
        param = json.loads(param_tpl.read_text(encoding="utf-8-sig"))
        app_title = str(port_cfg.get("display_title") or port_cfg.get("title") or "Xenoblade Chronicles 3 - Switch 2 Edition")
        digits = "".join(ch for ch in title_id if ch.isdigit()) or "89208"
        param["titleId"] = title_id
        param["conceptId"] = digits[-5:]
        param["contentId"] = f"UP9000-{title_id}_00-CLOUDINYXC3NS201"[:36]
        param["attribute3"] = 0x140040
        param.setdefault("kernel", {})["flexibleMemorySize"] = int(port_cfg.get("flexible_memory_bytes", 1073741824))
        param["localizedParameters"] = {
            "defaultLanguage": "en-US",
            "en-US": {"titleName": app_title},
            "es-MX": {"titleName": app_title},
            "es-ES": {"titleName": app_title},
        }
        (sce_sys_out / "param.json").write_text(json.dumps(param, indent=2) + "\n", encoding="utf-8")
    ini_dst = out_dir / str(port_cfg.get("ini_name", "xc3n2.ini"))
    if not ini_dst.is_file():
        ini_dst.write_text(
            "[system]\nlanguage = auto\n\n"
            "[am]\nresolution = 2560x1440\n\n"
            "[xc3n2]\nrender = 2560x1440\noutput = 2560x1440\nfps60 = 1\n\n"
            "[memory]\nheap_gb = 10\napp_memory_mb = 8192\n\n"
            "[hid]\nall_lifos = 1\n\n"
            "[nvn]\ngpl = false\ntex_prep_mb = 32\nasync_pipeline_threads = 1\n",
            encoding="utf-8",
        )
    skip_src = PROJECT_ROOT / "ps5" / "xc3n2_skip_fs_ps5.txt"
    if skip_src.is_file():
        shutil.copyfile(skip_src, out_dir / "skip_fs.txt")

    print(f"[OK] Built signed XC3N2 PS5 FSELF: {eboot_bin} ({eboot_bin.stat().st_size / (1024*1024):.2f} MiB)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

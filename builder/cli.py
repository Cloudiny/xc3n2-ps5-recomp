# ps5-switch-recomp-template — Bilingual ES/EN CLI for PS5PortBuilder.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Parameterized ES/EN command-line interface (check, layout, build, artwork, and safe FTP deploy)."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from builder import (
    APP_NAME,
    APP_TITLE,
    DATA_SLUG,
    DEFAULT_FPS_CAP,
    DEFAULT_HUD_POS,
    DEFAULT_RES,
    ENV_PREFIX,
    INI_NAME,
    PORT_SLUG,
    PROJECT_ROOT,
    RUNTIME_LIB_NAME,
    TITLE_ID,
    UPSTREAM_REPO_NAME,
    XLATE_BIN_NAME,
    __version__,
    env_get,
)
from builder.artwork import ArtworkOptions, generate_port_artwork
from builder.bc7_dds import generate_ps5_home_dds
from builder.ffpkg import build_ffpkg
from builder.ftp_deploy import (
    DATA_ROOT_MARKER_NAME,
    DEFAULT_PROMPTS_DIR,
    DEFAULT_SHADER_CACHE_DIR,
    DEFAULT_TITLE_DIR,
    SUPPORTED_STORAGE_ROOTS,
    default_prompts_dir,
    deploy_ffpkg,
    deploy_full_title,
    deploy_title_update,
    detect_installed_title,
    normalize_storage_root,
    prompts_dir_name_for_layout,
    storage_paths,
)
from builder.game_source import resolve_game_source

UPSTREAM_ROOT = (
    (PROJECT_ROOT / "third_party" / UPSTREAM_REPO_NAME)
    if (PROJECT_ROOT / "third_party" / UPSTREAM_REPO_NAME).is_dir()
    else (PROJECT_ROOT.parent / UPSTREAM_REPO_NAME)
)
SDK_DIR = PROJECT_ROOT / "third_party" / "ps5-sdk"
HEADERS_DIR = PROJECT_ROOT / "build" / "ps5-headers"
CAPS_PATH = PROJECT_ROOT / "docs" / "ps5_vk_caps.json"
RUNTIME_ARCHIVE = PROJECT_ROOT / "build" / RUNTIME_LIB_NAME
XLATE_BIN = PROJECT_ROOT / "build" / "xlate" / XLATE_BIN_NAME
VULKAN_EBOOT = PROJECT_ROOT / "out" / f"{TITLE_ID}-vulkan" / "eboot.bin"


def is_appimage_mode() -> bool:
    """Return True when running inside the packaged AppImage."""
    return bool(env_get("APPIMAGE_ROOT"))


def writable_work_root() -> Path:
    """Return a guaranteed writable workspace root (outside read-only SquashFS in AppImage mode)."""
    if is_appimage_mode():
        cwd = Path.cwd()
        if str(cwd).startswith("/tmp/.mount_") or not os.access(cwd, os.W_OK):
            return Path.home() / f"{APP_NAME}-out"
        if cwd == Path.home():
            appimage_bin = os.environ.get("APPIMAGE", "").strip()
            if appimage_bin:
                for parent in Path(appimage_bin).resolve().parents:
                    if (parent / "third_party" / "ps5-sdk").is_dir() and os.access(parent, os.W_OK):
                        return parent
            return Path.home() / f"{APP_NAME}-out"
        if cwd.name == "out" and os.access(cwd.parent, os.W_OK):
            return cwd.parent
        return cwd
    return PROJECT_ROOT


def default_title_dir() -> Path:
    """Return mutable default output bundle directory."""
    if is_appimage_mode():
        return writable_work_root() / "out" / f"{TITLE_ID}-vulkan"
    return DEFAULT_TITLE_DIR


def default_cli_prompts_dir(layout: str = "western") -> Path:
    """Return mutable default PlayStation prompt overlay directory."""
    if is_appimage_mode():
        return writable_work_root() / "build" / prompts_dir_name_for_layout(layout)
    return default_prompts_dir(layout)


def default_shaders_dir() -> Path:
    """Return mutable default PS5 shader cache directory."""
    if is_appimage_mode():
        return writable_work_root() / "build" / "shader-cache"
    return DEFAULT_SHADER_CACHE_DIR


def _is_valid_sdk(sdk_dir: Path) -> bool:
    return all(
        (sdk_dir / rel).is_file()
        for rel in (
            "kit/kit.json",
            "tools/bin/clang",
            "tools/bin/ld.lld",
            "tools/bin/ps5-native-tool",
        )
    )


def _is_valid_upstream(upstream_root: Path) -> bool:
    return (upstream_root / "runtime").is_dir() or (upstream_root / "src").is_dir()


def _appimage_search_roots() -> list[Path]:
    """Return candidate directories near cwd or the launching $APPIMAGE binary."""
    roots: list[Path] = []
    cwd = Path.cwd()
    for base in (cwd, cwd.parent, writable_work_root()):
        if base not in roots:
            roots.append(base)
    appimage_bin = os.environ.get("APPIMAGE", "").strip()
    if appimage_bin:
        for parent in Path(appimage_bin).resolve().parents:
            if parent not in roots:
                roots.append(parent)
            if len(roots) >= 10:
                break
    return roots


def resolve_sdk_dir() -> Path:
    """Resolve PS5 SDK directory via env var, repo symlink, ~/ps5-kit, or AppImage ancestor dirs."""
    env_sdk = env_get("PS5_SDK_SRC") or os.environ.get("PS5_SDK_SRC", "").strip()
    if env_sdk:
        return Path(env_sdk).expanduser()
    if _is_valid_sdk(SDK_DIR):
        return SDK_DIR
    standard_cands: list[Path] = [
        Path.home() / "ps5-kit",
        Path.home() / ".local" / "share" / "ps5-kit",
        Path("/opt/ps5-kit"),
    ]
    if is_appimage_mode():
        for root in _appimage_search_roots():
            standard_cands.append(root / "third_party" / "ps5-sdk")
            standard_cands.append(root / "ps5-kit")
    for cand in standard_cands:
        if _is_valid_sdk(cand):
            return cand
    if SDK_DIR.exists():
        return SDK_DIR
    return Path.home() / "ps5-kit"


def resolve_upstream_root() -> Path:
    """Resolve upstream PC recomp repo via env var, sibling path, or AppImage ancestor dirs."""
    env_upstream = env_get("UPSTREAM_SRC")
    if env_upstream:
        return Path(env_upstream).expanduser()
    if UPSTREAM_ROOT.exists():
        return UPSTREAM_ROOT
    if is_appimage_mode():
        for root in _appimage_search_roots():
            for cand in (root / UPSTREAM_REPO_NAME, root.parent / UPSTREAM_REPO_NAME):
                if _is_valid_upstream(cand) or cand.exists():
                    return cand
    return UPSTREAM_ROOT


MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "check_header": f"{APP_NAME} v{__version__} ({TITLE_ID}) — Readiness Check",
        "sdk": "PS5 SDK (third_party/ps5-sdk)",
        "headers": "Isolated PS5 headers (build/ps5-headers)",
        "upstream": f"Upstream recomp repo ({UPSTREAM_REPO_NAME})",
        "caps": "Locked Vulkan caps (docs/ps5_vk_caps.json)",
        "runtime": f"Static PS5 runtime (build/{RUNTIME_LIB_NAME})",
        "xlate": f"Shader translator (build/xlate/{XLATE_BIN_NAME})",
        "eboot": f"Signed FSELF (out/{TITLE_ID}-vulkan/eboot.bin)",
        "dotnet": ".NET SDK (shader translator)",
        "pyqt6": "PyQt6 (desktop GUI)",
        "ready": "READY",
        "missing": "MISSING",
        "external": "EXTERNAL",
        "built": "BUILT",
        "not_built": "NOT BUILT",
        "available": "AVAILABLE",
        "layout_header": f"PS5 Target Layout ({TITLE_ID}):",
        "need_game_dir": f"ERROR: --game-dir (or {ENV_PREFIX}_GAME_DIR env var) is required for --build.",
        "need_sdk_env": (
            f"ERROR: Valid PS5 SDK not found at {{path}}. "
            f"Set {ENV_PREFIX}_PS5_SDK_SRC=/path/to/ps5-sdk before running --build."
        ),
        "need_upstream_env": (
            f"ERROR: Valid upstream {UPSTREAM_REPO_NAME} repo not found at {{path}}. "
            f"Set {ENV_PREFIX}_UPSTREAM_SRC=/path/to/{UPSTREAM_REPO_NAME} before running --build."
        ),
        "build_done": f"Build + artwork + {INI_NAME} completed:",
        "deploy_done": "Deploy summary",
        "no_action": "Specify --check, --show-layout, --build, or --deploy-ftp <IP>. Use --help for options.",
    },
    "es": {
        "check_header": f"{APP_NAME} v{__version__} ({TITLE_ID}) — Verificación de Entorno",
        "sdk": "SDK de PS5 (third_party/ps5-sdk)",
        "headers": "Cabeceras PS5 aisladas (build/ps5-headers)",
        "upstream": f"Repositorio upstream ({UPSTREAM_REPO_NAME})",
        "caps": "Capacidades Vulkan bloqueadas (docs/ps5_vk_caps.json)",
        "runtime": f"Runtime estático PS5 (build/{RUNTIME_LIB_NAME})",
        "xlate": f"Traductor de shaders (build/xlate/{XLATE_BIN_NAME})",
        "eboot": f"FSELF firmado (out/{TITLE_ID}-vulkan/eboot.bin)",
        "dotnet": ".NET SDK (traductor de shaders)",
        "pyqt6": "PyQt6 (interfaz gráfica)",
        "ready": "LISTO",
        "missing": "FALTANTE",
        "external": "EXTERNO",
        "built": "COMPILADO",
        "not_built": "NO COMPILADO",
        "available": "DISPONIBLE",
        "layout_header": f"Estructura de Rutas en PS5 ({TITLE_ID}):",
        "need_game_dir": f"ERROR: --game-dir (o {ENV_PREFIX}_GAME_DIR) es obligatorio para --build.",
        "need_sdk_env": (
            f"ERROR: No se encontró un SDK de PS5 válido en {{path}}. "
            f"Define {ENV_PREFIX}_PS5_SDK_SRC=/ruta/al/ps5-sdk antes de ejecutar --build."
        ),
        "need_upstream_env": (
            f"ERROR: No se encontró un repositorio {UPSTREAM_REPO_NAME} válido en {{path}}. "
            f"Define {ENV_PREFIX}_UPSTREAM_SRC=/ruta/al/{UPSTREAM_REPO_NAME} antes de ejecutar --build."
        ),
        "build_done": f"Compilación + arte + {INI_NAME} completados:",
        "deploy_done": "Resumen de despliegue",
        "no_action": "Indica --check, --show-layout, --build o --deploy-ftp <IP>. Usa --help para ver opciones.",
    },
}


def collect_readiness() -> dict[str, Any]:
    """Probe local PS5 toolchain, isolated headers, upstream repo, and built artifacts."""
    appimage_mode = is_appimage_mode()
    sdk_dir = resolve_sdk_dir()
    upstream_root = resolve_upstream_root()

    sdk_ok = _is_valid_sdk(sdk_dir)
    headers_bundled = HEADERS_DIR.exists()
    headers_ok = (HEADERS_DIR / "vma" / "vk_mem_alloc.h").is_file() and (HEADERS_DIR / "zstd.h").is_file()
    upstream_ok = _is_valid_upstream(upstream_root)

    caps_ok = CAPS_PATH.is_file()
    caps_summary = ""
    if caps_ok:
        try:
            caps = json.loads(CAPS_PATH.read_text(encoding="utf-8"))
            caps_summary = (
                f"{caps.get('gpu', 'RADV NAVI21')} | Vulkan {caps.get('vulkan_api', '?')} | "
                f"ext_mem_host={caps.get('ext_mem_host', {}).get('status', '?')}"
            )
        except (OSError, ValueError):
            caps_ok = False

    runtime_ok = RUNTIME_ARCHIVE.is_file()
    runtime_size = RUNTIME_ARCHIVE.stat().st_size if runtime_ok else 0

    xlate_ok = XLATE_BIN.is_file()
    xlate_size = XLATE_BIN.stat().st_size if xlate_ok else 0

    eboot_path = default_title_dir() / "eboot.bin"
    eboot_ok = eboot_path.is_file()
    eboot_size = eboot_path.stat().st_size if eboot_ok else 0

    dotnet_bin = shutil.which("dotnet")
    dotnet_version = ""
    if dotnet_bin:
        proc = subprocess.run([dotnet_bin, "--version"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            dotnet_version = proc.stdout.strip()

    pyqt6_ok = importlib.util.find_spec("PyQt6") is not None

    return {
        "appimage_mode": appimage_mode,
        "sdk_dir": str(sdk_dir),
        "sdk_ok": sdk_ok,
        "headers_bundled": headers_bundled,
        "headers_ok": headers_ok,
        "upstream_root": str(upstream_root),
        "upstream_ok": upstream_ok,
        "caps_ok": caps_ok,
        "caps_summary": caps_summary,
        "runtime_ok": runtime_ok,
        "runtime_size": runtime_size,
        "xlate_ok": xlate_ok,
        "xlate_size": xlate_size,
        "eboot_path": str(eboot_path),
        "eboot_ok": eboot_ok,
        "eboot_size": eboot_size,
        "dotnet_ok": bool(dotnet_version),
        "dotnet_version": dotnet_version,
        "pyqt6_ok": pyqt6_ok,
    }


def format_check_report(info: dict[str, Any], lang: str = "en") -> tuple[str, int]:
    """Format bilingual readiness report and return ``(text, exit_code)``."""
    t = MESSAGES.get(lang, MESSAGES["en"])
    appimage_mode = bool(info.get("appimage_mode", False))
    lines = [t["check_header"], "=" * len(t["check_header"])]

    def _row(label: str, ok: bool, ok_txt: str, fail_txt: str, detail: str = "") -> None:
        tag = f"[{ok_txt}]" if ok else f"[{fail_txt}]"
        suffix = f" — {detail}" if detail else ""
        lines.append(f"  {tag:<14} {label}{suffix}")

    ext_fail_txt = t["external"] if appimage_mode else t["missing"]
    _row(t["sdk"], info["sdk_ok"], t["ready"], ext_fail_txt, info.get("sdk_dir", str(SDK_DIR)))
    _row(t["headers"], info["headers_ok"], t["ready"], t["missing"], str(HEADERS_DIR))
    _row(t["upstream"], info["upstream_ok"], t["ready"], ext_fail_txt, info.get("upstream_root", str(UPSTREAM_ROOT)))
    _row(t["caps"], info["caps_ok"], t["ready"], t["missing"], info["caps_summary"])
    _row(
        t["runtime"],
        info["runtime_ok"],
        t["built"],
        t["not_built"],
        f"{info['runtime_size']:,} B ({info['runtime_size'] / (1024 * 1024):.2f} MiB)"
        if info["runtime_ok"]
        else str(RUNTIME_ARCHIVE),
    )
    if appimage_mode or info.get("xlate_ok"):
        xlate_size = int(info.get("xlate_size", 0))
        _row(
            t["xlate"],
            bool(info.get("xlate_ok")),
            t["built"],
            t["not_built"],
            f"{xlate_size:,} B ({xlate_size / (1024 * 1024):.2f} MiB)"
            if info.get("xlate_ok")
            else str(XLATE_BIN),
        )
    _row(
        t["eboot"],
        info["eboot_ok"],
        t["built"],
        t["not_built"],
        f"{info['eboot_size']:,} B ({info['eboot_size'] / (1024 * 1024):.2f} MiB)"
        if info["eboot_ok"]
        else info.get("eboot_path", str(VULKAN_EBOOT)),
    )
    _row(t["dotnet"], info["dotnet_ok"], t["available"], t["missing"], info["dotnet_version"] or "dotnet")
    _row(t["pyqt6"], info["pyqt6_ok"], t["available"], t["missing"])

    if appimage_mode:
        headers_required = bool(info.get("headers_bundled", False))
        core_ok = bool(info["caps_ok"]) and (bool(info["headers_ok"]) if headers_required else True)
    else:
        core_ok = info["sdk_ok"] and info["headers_ok"] and info["upstream_ok"] and info["caps_ok"]
    return "\n".join(lines), (0 if core_ok else 1)


def format_layout(lang: str = "en", storage_root: str = "/data") -> str:
    """Render target PS5 installation tree under ``<storage>/homebrew/<TITLE_ID>/`` and ``<storage>/<DATA_SLUG>/``."""
    t = MESSAGES.get(lang, MESSAGES["en"])
    title_root, data_root = storage_paths(storage_root)
    return "\n".join(
        [
            t["layout_header"],
            f"{title_root}/",
            "├── eboot.bin",
            f"├── {DATA_ROOT_MARKER_NAME}",
            "├── sce_module/libc.prx",
            "├── sce_sys/icon0.png              (512x512)",
            "├── sce_sys/pic0.dds               (3840x2160 4K BC7_UNORM; pic0.png fallback)",
            "├── sce_sys/pic1.dds               (3840x2160 4K BC7_UNORM; pic1.png fallback)",
            "└── sce_sys/param.json             (uploaded strictly LAST)",
            "",
            f"{data_root}/",
            f"├── {INI_NAME}",
            "├── romfs-index.bin",
            "├── aoc-0/aoc-index.bin",
            "├── aoc-0/romfs.bin",
            "├── romfs-patches-ps/              (western layout: Cross Confirm)",
            "├── romfs-patches-ps-nintendo/     (nintendo layout: Circle Confirm)",
            "├── shader-cache/",
            "│   ├── shader-cache.pack",
            "│   ├── nvn2-origins.bin",
            f"│   └── {XLATE_BIN_NAME}.id",
            "├── mesa-cache/",
            "├── logs/",
            "├── saves/                         (PROTECTED: never overwritten/deleted)",
            "└── game/                          (staged ExeFS + packed merged romfs.bin)",
            "    ├── exefs/{main,sdk,rtld,main.npdm}",
            "    └── romfs/romfs.bin",
        ]
    )


def _run_logged(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    log_cb=None,
) -> None:
    """Execute *cmd* streaming stdout/stderr live to *log_cb* (never buffering silently)."""
    tail: list[str] = []
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.rstrip("\r\n")
        if line:
            tail.append(line)
            if len(tail) > 15:
                tail.pop(0)
            if log_cb is not None:
                log_cb(line)
            else:
                print(line)
    rc = proc.wait()
    if rc != 0:
        detail = "\n".join(tail[-10:]) if tail else f"exit status {rc}"
        raise RuntimeError(f"{Path(cmd[1]).name if len(cmd) > 1 else cmd[0]} failed (rc={rc}):\n{detail}")


def _has_exefs(game_dir: Path) -> bool:
    if (game_dir / "exefs").is_dir() or (game_dir / "program" / "1" / "exefs").is_dir():
        return True
    updates = game_dir / "updates"
    if updates.is_dir():
        return any((d / "exefs").is_dir() for d in updates.iterdir() if d.is_dir())
    return False


_XC3N2_MODULES: tuple[tuple[str, int, int, int], ...] = (
    ("main", 0x7100000000, 0, 64),
    ("sdk", 0x7500000000, 1, 32),
    ("subsdk0", 0x7600000000, 2, 4),
    ("rtld", 0x7700000000, 3, 1),
    ("subsdk1", 0x7640000000, 4, 32),
    ("subsdk2", 0x7680000000, 5, 16),
    ("subsdk3", 0x76C0000000, 6, 4),
)


_XC3N2_HUD_POS_INT: dict[str, int] = {
    "off": 0,
    "top_left": 1,
    "top_center": 2,
    "top_right": 3,
    "bottom_left": 4,
    "bottom_right": 5,
}


def _write_xc3n2_runtime_ini(
    ini_path: Path,
    *,
    res: str = DEFAULT_RES,
    hz: int = DEFAULT_FPS_CAP,
    fps_hud: bool = True,
    fps_hud_pos: str = DEFAULT_HUD_POS,
) -> Path:
    """Write PS5 runtime xc3n2.ini matching the Desktop Builder / CLI options and 4K DMEM trim."""
    norm_res = res if ("x" in res or "X" in res) else DEFAULT_RES
    is_4k = ("2160" in norm_res) or ("3840" in norm_res)
    app_mb = 7680 if is_4k else 8192
    tex_prep_mb = 16 if is_4k else 32
    hud_idx = _XC3N2_HUD_POS_INT.get(str(fps_hud_pos).lower(), 4) if fps_hud else 0
    fps60 = 1 if hz >= 60 else 0
    ini_text = (
        "[system]\n"
        "language = auto\n\n"
        "[am]\n"
        f"resolution = {norm_res}\n\n"
        "[xc3n2]\n"
        f"render = {norm_res}\n"
        f"output = {norm_res}\n"
        f"fps60 = {fps60}\n\n"
        "[memory]\n"
        "heap_gb = 10\n"
        f"app_memory_mb = {app_mb}\n\n"
        "[hid]\n"
        "all_lifos = 1\n\n"
        "[nvn]\n"
        "gpl = false\n"
        f"tex_prep_mb = {tex_prep_mb}\n"
        "async_pipeline_threads = 1\n\n"
        "[ps5]\n"
        f"fps_hud_pos = {hud_idx}\n"
    )
    ini_path.parent.mkdir(parents=True, exist_ok=True)
    ini_path.write_text(ini_text, encoding="utf-8")
    return ini_path


def _link_or_copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if dst.is_file() and not dst.is_symlink():
            try:
                if os.path.samefile(src, dst):
                    return
            except OSError:
                pass
        dst.unlink()
    if src.is_symlink():
        src = src.resolve(strict=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def _link_or_copy_tree_loose(src_dir: Path, dst_dir: Path) -> int:
    count = 0
    for item in sorted(src_dir.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(src_dir)
        _link_or_copy_file(item, dst_dir / rel)
        count += 1
    return count


def _stage_xc3n2_loose_data_dir(
    *,
    title_dir: Path,
    effective_game_dir: Path,
    include_shaders: bool,
    log_cb=None,
) -> Path:
    """Stage complete sibling data_<data_slug_underscored>/ payload for Loose Files builds (Golden Rule §12b)."""
    data_dir = title_dir.parent / f"data_{DATA_SLUG.replace('-', '_')}"
    data_dir.mkdir(parents=True, exist_ok=True)
    staged_files = 0

    for name in (INI_NAME, "skip_fs.txt"):
        src = title_dir / name
        if src.is_file():
            _link_or_copy_file(src, data_dir / name)
            staged_files += 1

    if include_shaders:
        pack_src = title_dir / "shader_cache.preload.pack"
        if pack_src.is_file():
            _link_or_copy_file(pack_src, data_dir / "shader_cache.preload.pack")
            staged_files += 1
        tsv_src = title_dir / "shader_cache" / "results.tsv"
        if tsv_src.is_file():
            _link_or_copy_file(tsv_src, data_dir / "shader_cache" / "results.tsv")
            staged_files += 1

    game_dst = data_dir / "game"
    has_s2_layout = (effective_game_dir / "program" / "1" / "exefs").is_dir()
    if has_s2_layout:
        staged_files += _link_or_copy_tree_loose(
            effective_game_dir / "program" / "1" / "exefs",
            game_dst / "program" / "1" / "exefs",
        )
        romfs_dst = game_dst / "program" / "1" / "romfs"
        romfs_dst.mkdir(parents=True, exist_ok=True)
        romfs_staged = 0
        if (effective_game_dir / "program" / "1" / "romfs").is_dir():
            romfs_staged = _link_or_copy_tree_loose(
                effective_game_dir / "program" / "1" / "romfs",
                romfs_dst,
            )
            staged_files += romfs_staged
        # Issue #6: .nup dumps have an empty program/1/romfs (all archives live under dlc/010074F013263009/romfs).
        # Write a 5-byte dummy.bin marker when empty so WSL2->Windows sync and PS5 FTP preserve program/1/romfs/.
        if romfs_staged == 0:
            dummy = romfs_dst / "dummy.bin"
            if not dummy.is_file():
                dummy.write_bytes(b"dummy")
            staged_files += 1
        if (effective_game_dir / "dlc").is_dir():
            staged_files += _link_or_copy_tree_loose(
                effective_game_dir / "dlc",
                game_dst / "dlc",
            )
    else:
        if (effective_game_dir / "exefs").is_dir():
            staged_files += _link_or_copy_tree_loose(
                effective_game_dir / "exefs",
                game_dst / "exefs",
            )
        if (effective_game_dir / "romfs").is_dir():
            staged_files += _link_or_copy_tree_loose(
                effective_game_dir / "romfs",
                game_dst / "romfs",
            )

    if log_cb is not None:
        log_cb(f"[loose] Staged complete PS5 data payload -> {data_dir} ({staged_files} files)")
    return data_dir


def _run_xc3n2_switch2_pipeline(
    *,
    effective_game_dir: Path,
    title_dir: Path,
    sub_cwd: Path,
    sdk_dir: Path,
    env: dict[str, str],
    jobs: int | None,
    res: str = DEFAULT_RES,
    hz: int = DEFAULT_FPS_CAP,
    fps_hud: bool = True,
    fps_hud_pos: str = DEFAULT_HUD_POS,
    artwork_options: ArtworkOptions | None,
    include_shaders: bool,
    resolved_shaders_dir: Path,
    build_ffpkg_out: Path | None,
    eboot_only: bool = False,
    log_cb,
) -> Path:
    def _log(msg: str) -> None:
        if log_cb is not None:
            log_cb(msg)

    lifted_ps5_dir = sub_cwd / "lifted_ps5"
    have_cached_lifted = all(
        (lifted_ps5_dir / f"libxc3n2_{mod_name}.a").is_file() for mod_name, _, _, _ in _XC3N2_MODULES
    )
    exefs_dir = None
    for cand in (
        effective_game_dir / "program" / "1" / "exefs",
        effective_game_dir / "game" / "program" / "1" / "exefs",
        effective_game_dir / "game" / "exefs",
        effective_game_dir / "exefs",
        effective_game_dir,
    ):
        if (cand / "main").is_file():
            exefs_dir = cand
            break
    if exefs_dir is None and not (eboot_only and have_cached_lifted):
        raise FileNotFoundError(f"Missing Switch 2 ExeFS 'main' under {effective_game_dir}")

    # 1. Lift all 7 AArch64 NSO modules via bundled pure-Python third_party/nxrecomp (clear PYTHONSAFEPATH)
    lift_dir = sub_cwd / "lift"
    lift_env = env.copy()
    lift_env.pop("PYTHONSAFEPATH", None)
    py_paths = [str(PROJECT_ROOT / "third_party" / "nxrecomp")]
    pydeps = PROJECT_ROOT / "_pydeps"
    if pydeps.is_dir():
        py_paths.append(str(pydeps))
    if lift_env.get("PYTHONPATH"):
        py_paths.append(lift_env["PYTHONPATH"])
    lift_env["PYTHONPATH"] = os.pathsep.join(py_paths)

    worker_jobs = str(jobs or max(1, (os.cpu_count() or 4) - 2))
    if eboot_only and have_cached_lifted:
        _log(f"[update] Reusing 7 cached PS5 lifted archives in {lifted_ps5_dir}")
    else:
        assert exefs_dir is not None
        for mod_name, base_va, mod_idx, shards in _XC3N2_MODULES:
            mod_out = lift_dir / mod_name
            sites_file = PROJECT_ROOT / "xc3" / "sites" / f"sites-{mod_name}.txt"
            expected_sites_sig = (
                hashlib.sha256(sites_file.read_bytes()).hexdigest()
                if sites_file.is_file()
                else "none"
            )
            sig_file = mod_out / ".sites.sha256"
            cached_sig = sig_file.read_text(encoding="utf-8").strip() if sig_file.is_file() else ""
            if list(mod_out.glob("module_*.cpp")) and cached_sig == expected_sites_sig:
                _log(f"[lift] {mod_name}: cached in {mod_out}")
                continue
            if mod_out.exists():
                shutil.rmtree(mod_out)
            # Invalidate stale lifted PS5 archive/objs for this module if sites changed
            stale_arch = lifted_ps5_dir / f"libxc3n2_{mod_name}.a"
            if stale_arch.is_file():
                stale_arch.unlink()
            stale_obj_dir = lifted_ps5_dir / "obj" / mod_name
            if stale_obj_dir.is_dir():
                shutil.rmtree(stale_obj_dir)
            mod_out.mkdir(parents=True, exist_ok=True)
            lift_cmd = [
                sys.executable,
                "-m",
                "nxrecomp",
                "lift",
                str(exefs_dir / mod_name),
                str(mod_out),
                "--game",
                "xc3ns2",
                "--base",
                hex(base_va),
                "--name",
                mod_name,
                "--index",
                str(mod_idx),
                "--shards",
                str(shards),
                "--jobs",
                worker_jobs,
            ]
            if sites_file.is_file():
                lift_cmd.extend(["--sites", str(sites_file)])
                _log(f"[lift] Lifting {mod_name} @ {hex(base_va)} ({shards} shards, sites={sites_file.name})...")
            else:
                _log(f"[lift] Lifting {mod_name} @ {hex(base_va)} ({shards} shards)...")
            _run_logged(
                lift_cmd,
                cwd=sub_cwd,
                env=lift_env,
                log_cb=log_cb,
            )
            sig_file.write_text(expected_sites_sig + "\n", encoding="utf-8")

        # 2. Cross-compile lifted C++20 shards -> PS5 static archives (post-codegen MemAvailable sizing)
        _log(f"[lifted] Cross-compiling 7 PS5 lifted archives -> {lifted_ps5_dir}...")
        lifted_cmd = [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "build_xc3n2_lifted_ps5.py"),
            "--lift-dir",
            str(lift_dir),
            "--out-dir",
            str(lifted_ps5_dir),
            "--sdk-dir",
            str(sdk_dir),
        ]
        if jobs is not None:
            lifted_cmd.extend(["--jobs", str(jobs)])
        _run_logged(
            lifted_cmd,
            cwd=sub_cwd,
            env=env,
            log_cb=log_cb,
        )

    # 3. Compile universal nxrt + native PS5 backends and link signed FSELF eboot.bin + param.json + xc3n2.ini
    _log(f"[link] Building signed PS5 FSELF -> {title_dir / 'eboot.bin'}...")
    rt_cmd = [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "build_xc3n2_ps5.py"),
        "--work-dir",
        str(sub_cwd),
        "--sdk-dir",
        str(sdk_dir),
        "--out-dir",
        str(title_dir),
    ]
    if jobs is not None:
        rt_cmd.extend(["--jobs", str(jobs)])
    _run_logged(
        rt_cmd,
        cwd=sub_cwd,
        env=env,
        log_cb=log_cb,
    )

    # 3.1. Write user-selected resolution, FPS, HUD position & 4K DMEM trim into xc3n2.ini
    ini_path = _write_xc3n2_runtime_ini(
        title_dir / INI_NAME,
        res=res,
        hz=hz,
        fps_hud=fps_hud,
        fps_hud_pos=fps_hud_pos,
    )
    _log(f"[ini] Wrote {ini_path} (res={res}, hz={hz}, hud={fps_hud_pos if fps_hud else 'off'})")

    if eboot_only:
        _log("[update] eboot_only=True — skipping offline shader extraction, RomFS, and .ffpkg.")
        return title_dir / "eboot.bin"

    # 3.5. Offline Switch 2 SPIR-V shader extraction + translation + NXSPACK1 preload pack
    if include_shaders:
        out_pack = title_dir / "shader_cache.preload.pack"
        out_tsv = title_dir / "shader_cache" / "results.tsv"
        corpus_ver_marker = title_dir / "shader_cache" / ".pack_v7"
        if out_pack.is_file() and out_tsv.is_file() and corpus_ver_marker.is_file():
            _log(f"[shaders] Offline shader pack cached: {out_pack} ({out_pack.stat().st_size / (1024**2):.1f} MiB)")
        else:
            harness_dll = PROJECT_ROOT / "tools" / "spirv_harness" / "spirv_harness.dll"
            dotnet_bin = shutil.which("dotnet")
            if not harness_dll.is_file():
                raise FileNotFoundError(f"Bundled spirv_harness.dll not found at {harness_dll}")
            if not dotnet_bin:
                raise RuntimeError(
                    "'.NET' runtime (dotnet) is required to pre-translate offline SPIR-V shaders. "
                    "Install dotnet-runtime-10.0 (or dotnet-sdk) and retry."
                )
            corpus_dir = sub_cwd / "shader_corpus"
            cache_dir = sub_cwd / "shader_cache"
            if not (corpus_dir / ".corpus_v4").is_file():
                if corpus_dir.exists():
                    shutil.rmtree(corpus_dir)
                if cache_dir.exists():
                    shutil.rmtree(cache_dir)
            if not (corpus_dir / "unique.tsv").is_file():
                _log(f"[shaders] Extracting full XC3 Switch 2 shader corpus (.wismda + .wipac + .wimdo + exefs/main) -> {corpus_dir}...")
                _run_logged(
                    [
                        sys.executable,
                        str(PROJECT_ROOT / "scripts" / "xc3_extract_shaders.py"),
                        "--game-dir",
                        str(effective_game_dir),
                        "--out-dir",
                        str(corpus_dir),
                        "--jobs",
                        worker_jobs,
                    ],
                    cwd=sub_cwd,
                    env=lift_env,
                    log_cb=log_cb,
                )
                (corpus_dir / ".corpus_v4").write_text("v4\n", encoding="utf-8")
            if not (cache_dir / "results.tsv").is_file():
                _log(f"[shaders] Translating Ampere shaders -> SPIR-V ({worker_jobs} jobs)...")
                _run_logged(
                    [
                        dotnet_bin,
                        str(harness_dll),
                        "--batch",
                        str(corpus_dir),
                        "--out",
                        str(cache_dir),
                        "--jobs",
                        worker_jobs,
                        "--no-val",
                    ],
                    cwd=sub_cwd,
                    env=env,
                    log_cb=log_cb,
                )
            _log(f"[shaders] Packing NXSPACK1 preload cache -> {out_pack}...")
            base_skip_fs = PROJECT_ROOT / "ps5" / f"{PORT_SLUG}_skip_fs_ps5.txt"
            pack_cmd = [
                sys.executable,
                str(PROJECT_ROOT / "scripts" / "pack_shader_preload.py"),
                "--cache-dir",
                str(cache_dir),
                "--out",
                str(out_pack),
                "--out-skip-fs",
                str(title_dir / "skip_fs.txt"),
            ]
            if base_skip_fs.is_file():
                pack_cmd.extend(["--base-skip-fs", str(base_skip_fs)])
            _run_logged(
                pack_cmd,
                cwd=sub_cwd,
                env=lift_env,
                log_cb=log_cb,
            )
            out_tsv.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cache_dir / "results.tsv", out_tsv)
            corpus_ver_marker.write_text("v7\n", encoding="utf-8")

    # 4. Generate 4K BC7 artwork (single-cover-only)
    generate_port_artwork(title_dir / "sce_sys", options=artwork_options)
    generate_ps5_home_dds(title_dir / "sce_sys", options=artwork_options)

    # 5. Optional All-in-One UFS2 .ffpkg packaging OR complete Loose-Files sibling data_<slug>/ staging (Rule 12b)
    if build_ffpkg_out is not None:
        shader_src = (
            title_dir
            if (include_shaders and (title_dir / "shader_cache.preload.pack").is_file())
            else (resolved_shaders_dir if (include_shaders and resolved_shaders_dir.exists()) else None)
        )
        build_ffpkg(
            title_dir,
            game_dir=effective_game_dir,
            shader_cache_dir=shader_src,
            out_ffpkg=build_ffpkg_out,
            progress_cb=log_cb,
        )
    else:
        _stage_xc3n2_loose_data_dir(
            title_dir=title_dir,
            effective_game_dir=effective_game_dir,
            include_shaders=include_shaders,
            log_cb=log_cb,
        )
    return title_dir / "eboot.bin"


def run_build_pipeline(
    *,
    game_dir: Path,
    title_dir: Path,
    res: str = DEFAULT_RES,
    hz: int = DEFAULT_FPS_CAP,
    frame_gen: str = "off",
    fps_hud: bool = True,
    fps_hud_pos: str = DEFAULT_HUD_POS,
    storage_root: str = "/data",
    include_prompts: bool = True,
    prompts_layout: str = "western",
    prompts_dir: Path | None = None,
    include_shaders: bool = True,
    shaders_dir: Path | None = None,
    jobs: int | None = None,
    artwork_options: ArtworkOptions | None = None,
    keys_path: Path | None = None,
    build_ffpkg_out: Path | None = None,
    eboot_only: bool = False,
    log_cb=None,
) -> Path:
    """Build full PS5 FSELF, offline shader cache, INI config, 4K BC7 artwork, and PS prompts."""
    def _log(msg: str) -> None:
        if log_cb is not None:
            log_cb(msg)

    using_custom_title = title_dir.resolve() != default_title_dir().resolve()
    sub_cwd = title_dir / ".work"
    sub_cwd.mkdir(parents=True, exist_ok=True)
    resolved_prompts_dir = (
        prompts_dir
        if prompts_dir is not None
        else (
            (title_dir / prompts_dir_name_for_layout(prompts_layout))
            if using_custom_title
            else default_cli_prompts_dir(prompts_layout)
        )
    )
    resolved_shaders_dir = (
        shaders_dir
        if shaders_dir is not None
        else ((title_dir / "shader-cache") if using_custom_title else default_shaders_dir())
    )
    upstream_root = resolve_upstream_root()
    sdk_dir = resolve_sdk_dir()
    if not _is_valid_sdk(sdk_dir):
        raise FileNotFoundError(
            f"Valid PS5 Homebrew SDK (ps5-kit-v1) not found at {sdk_dir}. "
            f"Extract ps5-kit-v1.tar.zst to ~/ps5-kit or set {ENV_PREFIX}_PS5_SDK_SRC."
        )

    env = os.environ.copy()
    env[f"{ENV_PREFIX}_PS5_SDK_SRC"] = str(sdk_dir)
    env[f"{ENV_PREFIX}_UPSTREAM_SRC"] = str(upstream_root)
    env["PS5_SDK_SRC"] = str(sdk_dir)
    env["PS5_UPSTREAM_SRC"] = str(upstream_root)
    if using_custom_title:
        env[f"{ENV_PREFIX}_WORK_ROOT"] = str(sub_cwd)
        env["PORT_WORK_ROOT"] = str(sub_cwd)

    effective_game_dir = game_dir
    if not eboot_only and (game_dir.is_file() or not _has_exefs(game_dir)):
        extract_work = sub_cwd / "extracted-dumps"
        effective_game_dir = resolve_game_source(
            game_dir,
            work_dir=extract_work,
            upstream_root=upstream_root,
            keys_path=keys_path,
            log_cb=log_cb,
        )

    norm_storage = normalize_storage_root(storage_root)
    if (PROJECT_ROOT / "scripts" / "build_xc3n2_ps5.py").is_file() and (
        (PROJECT_ROOT / "third_party" / "nxrt").is_dir()
    ):
        return _run_xc3n2_switch2_pipeline(
            effective_game_dir=effective_game_dir,
            title_dir=title_dir,
            sub_cwd=sub_cwd,
            sdk_dir=sdk_dir,
            env=env,
            jobs=jobs,
            res=res,
            hz=hz,
            fps_hud=fps_hud,
            fps_hud_pos=fps_hud_pos,
            artwork_options=artwork_options,
            include_shaders=include_shaders and not eboot_only,
            resolved_shaders_dir=resolved_shaders_dir,
            build_ffpkg_out=None if eboot_only else build_ffpkg_out,
            eboot_only=eboot_only,
            log_cb=log_cb,
        )

    build_script = PROJECT_ROOT / "scripts" / "build_port_ps5.py"
    build_cmd = [
        sys.executable,
        str(build_script),
        "--game-dir",
        str(effective_game_dir),
        "--mode",
        "vulkan",
        "--pack-romfs",
        "--storage",
        norm_storage,
        "--out-dir",
        str(title_dir),
    ]
    if jobs:
        build_cmd.extend(["--jobs", str(jobs)])
    _run_logged(build_cmd, cwd=sub_cwd, env=env, log_cb=log_cb)

    xlate_id_hex: str | None = None
    packed_romfs_dir = title_dir / "game" / "romfs"
    staged_exefs_dir = title_dir / "game" / "exefs"
    if include_shaders and (packed_romfs_dir / "romfs.bin").is_file() and (packed_romfs_dir / "index.json").is_file():
        xlate_dir = XLATE_BIN.parent if XLATE_BIN.is_file() else (sub_cwd / "build" / "xlate")
        _log(f"Preparing offline PS5 shader cache in {resolved_shaders_dir}...")
        shader_cmd = [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "prepare_ps5_shaders.py"),
            "--prepare-ps5-romfs",
            str(packed_romfs_dir),
            "--xlate-dir",
            str(xlate_dir),
            "--out-dir",
            str(resolved_shaders_dir),
        ]
        if staged_exefs_dir.is_dir():
            shader_cmd.extend(["--exefs", str(staged_exefs_dir)])
        _run_logged(shader_cmd, cwd=sub_cwd, env=env, log_cb=log_cb)

    for id_cand in (
        resolved_shaders_dir / f"{XLATE_BIN_NAME}.id",
        XLATE_BIN.with_suffix(".id"),
        sub_cwd / "build" / "xlate" / f"{XLATE_BIN_NAME}.id",
    ):
        if id_cand.is_file():
            raw_id = id_cand.read_text(encoding="ascii", errors="ignore").strip().lower()
            if len(raw_id) == 64:
                xlate_id_hex = raw_id
                break

    ini_out = title_dir / INI_NAME
    ini_cmd = [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "gen_ps5_ini.py"),
        "--res",
        res,
        "--hz",
        str(hz),
        "--frame-gen",
        frame_gen,
        "--fps-hud" if (fps_hud and fps_hud_pos != "off") else "--no-fps-hud",
        "--fps-hud-pos",
        fps_hud_pos,
        "--storage",
        norm_storage,
        "--packed-romfs",
        "--out",
        str(ini_out),
    ]
    if xlate_id_hex:
        ini_cmd.extend(["--xlate-id", xlate_id_hex])
    _run_logged(ini_cmd, cwd=sub_cwd, env=env, log_cb=log_cb)

    generate_port_artwork(title_dir / "sce_sys", options=artwork_options)
    generate_ps5_home_dds(title_dir / "sce_sys", options=artwork_options)

    prompts_script = PROJECT_ROOT / "scripts" / "ps_prompts.py"
    if include_prompts and prompts_script.is_file():
        prompts_cmd = [
            sys.executable,
            str(prompts_script),
            "--romfs-dir",
            str(effective_game_dir),
            "--out-dir",
            str(resolved_prompts_dir),
            "--layout",
            prompts_layout,
        ]
        _run_logged(prompts_cmd, cwd=sub_cwd, env=env, log_cb=log_cb)

    eboot_path = title_dir / "eboot.bin"
    if build_ffpkg_out is not None:
        build_ffpkg(
            title_dir,
            game_dir=effective_game_dir,
            shader_cache_dir=resolved_shaders_dir if include_shaders else None,
            out_ffpkg=build_ffpkg_out,
            progress_cb=log_cb,
        )
    return eboot_path


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m builder.cli",
        description=f"{APP_NAME} — Bilingual ES/EN CLI for {APP_TITLE} ({TITLE_ID}).",
    )
    parser.add_argument("--lang", choices=("en", "es"), default="en", help="UI language (en|es).")
    parser.add_argument("--check", action="store_true", help="Verify SDK, headers, upstream, caps, and artifacts.")
    parser.add_argument("--show-layout", action="store_true", help=f"Print <storage>/homebrew/{TITLE_ID}/ and <storage>/{DATA_SLUG}/ tree.")
    parser.add_argument("--build", action="store_true", help=f"Run full PS5 Vulkan build, {INI_NAME}, and artwork.")
    parser.add_argument("--deploy-ftp", metavar="IP", default=None, help="Deploy bundle to PS5 IP over passive FTP.")
    parser.add_argument("--port", type=int, default=2121, help="PS5 ftpsrv port (default: 2121).")
    parser.add_argument("--dry-run", action="store_true", help="Plan FTP deploy without opening any connection.")
    parser.add_argument("--force", action="store_true", help="Re-upload files even if remote SIZE matches.")
    parser.add_argument("--include-shaders", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--include-game", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--include-prompts", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--prompts-layout", choices=("western", "nintendo"), default="western")
    parser.add_argument("--game-dir", type=Path, default=None, help="Game dump folder or container/archive file.")
    parser.add_argument("--game-file", type=Path, default=None, help="Alias for --game-dir when passing a file.")
    parser.add_argument("--keys", type=Path, default=None, help="Optional prod.keys path (for encrypted .xci/.nsp).")
    parser.add_argument("--title-dir", type=Path, default=None, help=f"Staged {TITLE_ID} output directory.")
    parser.add_argument("--prompts-dir", type=Path, default=None, help="PlayStation prompt overlay directory.")
    parser.add_argument("--shaders-dir", type=Path, default=None, help="Prepared PS5 shader cache directory.")
    parser.add_argument("--res", choices=("1920x1080", "2560x1440", "3840x2160"), default=DEFAULT_RES)
    parser.add_argument("--hz", type=int, choices=(30, 60, 120), default=DEFAULT_FPS_CAP)
    parser.add_argument("--frame-gen", choices=("off", "fsr3"), default="off")
    parser.add_argument("--fps-hud", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument(
        "--fps-hud-pos",
        choices=("top_right", "top_center", "top_left", "bottom_left", "bottom_right", "off"),
        default=DEFAULT_HUD_POS,
    )
    parser.add_argument("--storage", choices=SUPPORTED_STORAGE_ROOTS, default="/data")
    parser.add_argument("--jobs", type=int, default=None, help="Parallel compile jobs for --build.")
    parser.add_argument("--cover-image", type=Path, default=None, help="Optional user-supplied cover image.")
    parser.add_argument("--logo-image", type=Path, default=None, help="Optional user-supplied transparent logo image.")
    parser.add_argument("--logo-on-icon", action="store_true", help="Overlay logo image onto 512x512 icon0.png (off by default).")
    parser.add_argument("--logo-on-pic0", action="store_true", help="Overlay logo image onto 4K pic0.dds background (off by default).")
    parser.add_argument("--generate-artwork", action="store_true", help="Generate/update sce_sys artwork without rebuilding eboot.")
    parser.add_argument("--detect-installed", action="store_true", help=f"Auto-detect whether {TITLE_ID} already exists on PS5 over FTP.")
    parser.add_argument("--update-only", action="store_true", help=f"Fast incremental FTP update for existing {TITLE_ID} (eboot.bin + sce_sys + appmeta).")
    parser.add_argument("--ffpkg", action="store_true", help=f"Build and/or deploy All-in-One UFS2 {TITLE_ID}.ffpkg for ShadowMountPlus.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    t = MESSAGES[args.lang]

    title_dir = args.title_dir if args.title_dir is not None else default_title_dir()
    using_custom_title = title_dir.resolve() != default_title_dir().resolve()
    prompts_dir = (
        args.prompts_dir
        if args.prompts_dir is not None
        else ((title_dir / prompts_dir_name_for_layout(args.prompts_layout)) if using_custom_title else default_cli_prompts_dir(args.prompts_layout))
    )
    shaders_dir = (
        args.shaders_dir
        if args.shaders_dir is not None
        else ((title_dir / "shader-cache") if using_custom_title else default_shaders_dir())
    )

    artwork_opts: ArtworkOptions | None = None
    if args.cover_image is not None or args.logo_image is not None:
        artwork_opts = ArtworkOptions(
            cover_image=args.cover_image,
            logo_image=args.logo_image,
            overlay_logo_on_icon=args.logo_on_icon,
            overlay_logo_on_pic0=args.logo_on_pic0,
        )

    ran_action = False
    if args.generate_artwork:
        ran_action = True
        written = generate_port_artwork(title_dir / "sce_sys", options=artwork_opts)
        dds_written = generate_ps5_home_dds(title_dir / "sce_sys", options=artwork_opts)
        all_names = sorted(list(written.keys()) + list(dds_written.keys()))
        print(f"Artwork written to {title_dir / 'sce_sys'}: {', '.join(all_names)}")

    if args.check:
        ran_action = True
        report, rc = format_check_report(collect_readiness(), lang=args.lang)
        print(report)
        if rc != 0 and not (args.show_layout or args.build or args.deploy_ftp is not None):
            return rc

    if args.show_layout:
        ran_action = True
        print(format_layout(lang=args.lang, storage_root=args.storage))

    resolved_game_dir: Path | None = None
    ffpkg_out: Path | None = (title_dir / f"{TITLE_ID}.ffpkg") if args.ffpkg else None
    if args.build:
        ran_action = True
        env_game = env_get("GAME_DIR")
        game_dir = args.game_file or args.game_dir or (Path(env_game) if env_game else None)
        resolved_game_dir = game_dir
        if game_dir is None:
            print(t["need_game_dir"], file=sys.stderr)
            return 2
        if is_appimage_mode():
            missing_env = False
            sdk_dir = resolve_sdk_dir()
            upstream_root = resolve_upstream_root()
            if not _is_valid_sdk(sdk_dir):
                print(t["need_sdk_env"].format(path=sdk_dir), file=sys.stderr)
                missing_env = True
            if not _is_valid_upstream(upstream_root):
                print(t["need_upstream_env"].format(path=upstream_root), file=sys.stderr)
                missing_env = True
            if missing_env:
                return 2
        eboot = run_build_pipeline(
            game_dir=game_dir,
            title_dir=title_dir,
            res=args.res,
            hz=args.hz,
            frame_gen=args.frame_gen,
            fps_hud=args.fps_hud,
            fps_hud_pos=args.fps_hud_pos,
            storage_root=args.storage,
            include_prompts=args.include_prompts,
            prompts_layout=args.prompts_layout,
            prompts_dir=prompts_dir,
            include_shaders=args.include_shaders,
            shaders_dir=shaders_dir,
            jobs=args.jobs,
            artwork_options=artwork_opts,
            keys_path=args.keys,
            build_ffpkg_out=ffpkg_out,
            log_cb=print,
        )
        print(f"{t['build_done']} {eboot}")

    if args.detect_installed:
        ran_action = True
        if not args.deploy_ftp:
            print("Pass --deploy-ftp <PS5_IP> with --detect-installed.", file=sys.stderr)
            return 2
        detected = detect_installed_title(args.deploy_ftp, args.port)
        if detected is None:
            print(f"[ps5] {TITLE_ID} not found on {args.deploy_ftp}:{args.port}.")
        else:
            sz = f"{detected.eboot_size / (1024 * 1024):.1f} MiB" if detected.eboot_size is not None else "n/a"
            print(
                f"[ps5] Detected {detected.title_id} at {detected.title_root} "
                f"(eboot={sz}, appmeta={detected.has_appmeta}, ffpkg={detected.has_ffpkg})"
            )

    if args.deploy_ftp is not None or args.dry_run:
        ran_action = True
        if args.update_only:
            target_storage = args.storage
            if args.deploy_ftp and not args.dry_run:
                detected = detect_installed_title(args.deploy_ftp, args.port)
                if detected is not None:
                    target_storage = detected.storage_root
                    print(f"[ps5] Auto-detected {detected.title_id} at {detected.title_root}; sending incremental update.")
            result = deploy_title_update(
                host=args.deploy_ftp or "",
                port=args.port,
                title_dir=title_dir,
                storage_root=target_storage,
                update_eboot=True,
                update_artwork=True,
                update_ini=False,
                sync_appmeta=True,
                dry_run=args.dry_run,
                progress_cb=print,
            )
        elif args.ffpkg:
            ffpkg_file = ffpkg_out or (title_dir / f"{TITLE_ID}.ffpkg")
            result = deploy_ffpkg(
                host=args.deploy_ftp or "",
                port=args.port,
                ffpkg_path=ffpkg_file,
                storage_root=args.storage,
                dry_run=args.dry_run,
                progress_cb=print,
            )
        else:
            deploy_game_dir = resolved_game_dir or args.game_file or args.game_dir
            result = deploy_full_title(
                host=args.deploy_ftp or "",
                port=args.port,
                title_dir=title_dir,
                game_dir=deploy_game_dir,
                storage_root=args.storage,
                prompts_dir=prompts_dir,
                prompts_layout=args.prompts_layout,
                shader_cache_dir=shaders_dir,
                include_shaders=args.include_shaders,
                include_prompts=args.include_prompts,
                include_game=args.include_game,
                force=args.force,
                dry_run=args.dry_run,
                progress_cb=print,
            )
        print(
            f"{t['deploy_done']}: dry_run={result.dry_run}, "
            f"uploaded={len(result.uploaded)}, skipped={len(result.skipped)}"
        )

    if not ran_action:
        print(t["no_action"], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

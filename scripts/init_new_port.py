#!/usr/bin/env python3
# ps5-switch-recomp-template — Bootstrap a new isolated Switch -> PS5 port repository.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Clone this self-contained template into a fresh port repo configured via port_config.json."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

TEMPLATE_ROOT = Path(__file__).resolve().parent.parent


SCENARIO_CHOICES: tuple[str, ...] = (
    "monolithic_platform",
    "switchrecomp_ue5",
    "cpp20_static_lifter",
    "nxrt_switch2",
    "from_scratch",
)

PROFILE_CHOICES: tuple[str, ...] = (
    "generic",
    "monolith_bf",
    "nintendoware",
    "unreal",
    "platinum_pkz",
    "ktgl",
    "unity",
)

PROFILE_GOLDEN_SECTIONS: dict[str, str] = {
    "monolith_bf": "§0 Studio/Engine Matrix, §19 nxrt Switch 2, §20 Monolith Soft",
    "nintendoware": "§0 Studio/Engine Matrix, §19 nxrt Switch 2, §17 C++20 Static Lifter",
    "unreal": "§0 Studio/Engine Matrix, §3 Large Engines / UE5, §6 Advanced PS5 Optimizations",
    "platinum_pkz": "§0 Studio/Engine Matrix, §17 C++20 Static Lifter",
    "ktgl": "§0 Studio/Engine Matrix, §16 Shader Variant Harvesting",
    "unity": "§0 Studio/Engine Matrix, §2 PS5 Hardware Rules",
    "generic": "§0 Studio/Engine Matrix, §2 PS5 Hardware Rules",
}


def bootstrap_new_port(
    *,
    slug: str,
    title: str,
    title_id: str,
    out_dir: Path,
    upstream_repo: str | None = None,
    github_repo: str = "",
    gb_game_id: int = 0,
    scenario: str = "monolithic_platform",
    engine_profile: str = "generic",
    code_base: str = "0x40000000",
    fmem_mib: int = 1024,
    git_init: bool = False,
) -> Path:
    """Copy clean template to *out_dir* with parameterized `port_config.json` and selective runtime bundling."""
    norm_slug = slug.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", norm_slug):
        raise SystemExit(f"Invalid --slug '{slug}': use lowercase letters, digits, '-' or '_'")
    if not re.fullmatch(r"PPSA\d{5}", title_id):
        raise SystemExit(f"Invalid --title-id '{title_id}': expected PPSA##### (required for PS5 Switcher icon)")

    dest = out_dir.expanduser().resolve()
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"Destination directory already exists and is non-empty: {dest}")

    needs_nxrt = scenario == "nxrt_switch2" or engine_profile == "monolith_bf"
    ignore_list = [
        ".git",
        "__pycache__",
        "*.pyc",
        "*.pyo",
        ".pytest_cache",
        "build",
        "out",
        "AppDir",
        "*~",
        "third_party",
        "runtimes",
    ]
    if not needs_nxrt:
        ignore_list.append("win32_compat")

    shutil.copytree(
        TEMPLATE_ROOT,
        dest,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(*ignore_list),
    )

    # Selective universal runtime copy: only bundle runtimes/nxrt for nxrt_switch2 / monolith_bf ports.
    if needs_nxrt:
        nxrt_src = TEMPLATE_ROOT / "runtimes" / "nxrt"
        if nxrt_src.is_dir():
            shutil.copytree(
                nxrt_src,
                dest / "third_party" / "nxrt",
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )

    c_prefix = norm_slug.replace("-", "_")
    env_prefix = norm_slug.upper().replace("-", "_")
    app_slug_pascal = "".join(part.capitalize() for part in re.split(r"[-_]+", norm_slug) if part)
    cfg = {
        "version": "0.1.0",
        "slug": norm_slug,
        "title": title.strip(),
        "display_title": title.strip(),
        "app_name": f"PS5{app_slug_pascal}Builder",
        "title_id": title_id,
        "upstream_repo": upstream_repo or ("nxrt" if needs_nxrt else f"{norm_slug}-pc-recomp"),
        "github_repo": github_repo.strip(),
        "gamebanana_game_id": int(gb_game_id),
        "default_res": "2560x1440",
        "default_fps_cap": 60,
        "default_hud_pos": "bottom_left",
        "supports_framegen": True,
        "data_slug": f"{norm_slug}-ps5",
        "ini_name": f"{norm_slug}.ini",
        "runtime_lib": f"lib{c_prefix}rt_ps5.a",
        "xlate_bin": f"{c_prefix}_xlate",
        "env_prefix": env_prefix,
        "c_prefix": c_prefix,
        "scenario": scenario,
        "engine_profile": engine_profile,
        "code_base": code_base,
        "flexible_memory_bytes": int(fmem_mib) * 1024 * 1024,
    }
    (dest / "port_config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    caps_path = dest / "docs" / "ps5_vk_caps.json"
    if caps_path.is_file():
        caps = json.loads(caps_path.read_text(encoding="utf-8"))
        caps["title_id"] = title_id
        caps_path.write_text(json.dumps(caps, indent=2) + "\n", encoding="utf-8")

    sections_hint = PROFILE_GOLDEN_SECTIONS.get(engine_profile, PROFILE_GOLDEN_SECTIONS["generic"])
    bootstrap = dest / "PORT_BOOTSTRAP.md"
    bootstrap.write_text(
        f"# {title} — PS5 Port Bootstrap (`{title_id}`)\n\n"
        f"- **Slug:** `{norm_slug}` | **Scenario:** `{scenario}` | **Engine Profile:** `{engine_profile}`\n"
        f"- **Builder App:** `{cfg['app_name']}` (`{env_prefix}_*` env vars)\n"
        f"- **Remote Data Root:** `<storage>/{cfg['data_slug']}/` (`/data`, `/mnt/ext1`, `/mnt/ext0`, `/mnt/usb0`)\n"
        f"- **Remote Title Root:** `<storage>/homebrew/{title_id}/`\n"
        f"- **Runtime INI:** `{cfg['ini_name']}` | **CODE_BASE:** `{code_base}` | **FMEM:** `{fmem_mib} MiB`\n"
        f"- **Golden Rule Start Here:** {sections_hint} ([docs/GOLDEN_RULE.es.md](docs/GOLDEN_RULE.es.md) · [docs/GOLDEN_RULE.md](docs/GOLDEN_RULE.md))\n\n"
        "## First Steps\n"
        "1. Run `python3 scripts/preflight_audit.py <dump-folder-or-file>` (works standalone on `.nup`/`.nx`/`.zip` and Switch 2 Upgrade Packs).\n"
        "2. Verify local tests immediately: `pytest -q`.\n"
        "3. Link the PS5 SDK via `python3 scripts/setup_ps5_sdk.py --sdk-src <path-to-ps5-sdk>`.\n"
        "4. Build & deploy (`python3 -m builder.cli --build --deploy-ftp <PS5_IP> --storage /mnt/ext1`).\n"
        "5. Run autonomous testing with `scripts/ps5_test_harness.py` following Phases 0 -> 5 in `docs/GOLDEN_RULE.md`.\n",
        encoding="utf-8",
    )

    if git_init:
        subprocess.run(["git", "init", "-b", "main"], cwd=dest, check=True)
    return dest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Initialize a new isolated Switch -> PS5 port repository.")
    ap.add_argument("--slug", required=True, help="Short lowercase project slug (e.g. smw, mk8, mp4)")
    ap.add_argument("--title", required=True, help="Human-readable game title (e.g. 'Mario Kart 8')")
    ap.add_argument("--title-id", required=True, help="Unique PS5 Title ID (e.g. PPSA99202)")
    ap.add_argument("--out", type=Path, required=True, help="Destination directory for the new port repo")
    ap.add_argument("--upstream-repo", default=None, help="Sibling PC recomp folder name (default: <slug>-pc-recomp or nxrt)")
    ap.add_argument("--github-repo", default="", help="GitHub owner/repo string for SDK URLs and discreet credit link")
    ap.add_argument("--gb-game-id", type=int, default=0, help="GameBanana game ID for Mods browser (0 disables remote browse)")
    ap.add_argument("--scenario", choices=SCENARIO_CHOICES, default="monolithic_platform")
    ap.add_argument("--profile", choices=PROFILE_CHOICES, default="generic", help="Studio/engine profile from preflight_audit.py")
    ap.add_argument("--code-base", default="0x40000000")
    ap.add_argument("--fmem-mib", type=int, default=1024)
    ap.add_argument("--git-init", action="store_true", help="Initialize a fresh git repo in --out")
    args = ap.parse_args(argv)

    dest = bootstrap_new_port(
        slug=args.slug,
        title=args.title,
        title_id=args.title_id,
        out_dir=args.out,
        upstream_repo=args.upstream_repo,
        github_repo=args.github_repo,
        gb_game_id=args.gb_game_id,
        scenario=args.scenario,
        engine_profile=args.profile,
        code_base=args.code_base,
        fmem_mib=args.fmem_mib,
        git_init=args.git_init,
    )
    print(
        f"[ok] Initialized new PS5 port at {dest} "
        f"(slug={args.slug}, title_id={args.title_id}, scenario={args.scenario}, profile={args.profile})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

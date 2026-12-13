# ps5-switch-recomp-template — Tests for port_config.json and init_new_port.py bootstrap.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify new isolated port repositories can be initialized cleanly and tested independently."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from builder import DEFAULT_PORT_CONFIG, PORT_CONFIG, load_port_config
from scripts import init_new_port

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_port_config_schema_and_consistency() -> None:
    cfg = load_port_config(PROJECT_ROOT)
    for key, default_val in DEFAULT_PORT_CONFIG.items():
        assert key in cfg
        if default_val is not None:
            assert cfg[key] is not None
    assert cfg["slug"]
    assert cfg["data_slug"] == f"{cfg['slug']}-ps5"
    assert cfg["ini_name"] == f"{cfg['slug']}.ini"
    assert PORT_CONFIG["app_name"].startswith("PS5")


def test_init_new_port_creates_isolated_git_repo(tmp_path: Path) -> None:
    target = tmp_path / "mk8-ps5-recomp"
    rc = init_new_port.main(
        [
            "--slug",
            "mk8",
            "--title",
            "Mario Kart 8 Deluxe",
            "--title-id",
            "PPSA99210",
            "--upstream-repo",
            "mk8-pc-recomp",
            "--scenario",
            "monolithic_platform",
            "--code-base",
            "0x40000000",
            "--fmem-mib",
            "1024",
            "--out",
            str(target),
            "--git-init",
        ]
    )
    assert rc == 0

    cfg = load_port_config(target)
    assert cfg["slug"] == "mk8"
    assert cfg["title"] == "Mario Kart 8 Deluxe"
    assert cfg["title_id"] == "PPSA99210"
    assert cfg["app_name"] == "PS5Mk8Builder"
    assert cfg["data_slug"] == "mk8-ps5"
    assert cfg["ini_name"] == "mk8.ini"
    assert cfg["runtime_lib"] == "libmk8rt_ps5.a"
    assert cfg["xlate_bin"] == "mk8_xlate"
    assert cfg["env_prefix"] == "MK8"
    assert cfg["flexible_memory_bytes"] == 1024 * 1024 * 1024

    caps = json.loads((target / "docs" / "ps5_vk_caps.json").read_text(encoding="utf-8"))
    assert caps["title_id"] == "PPSA99210"
    assert (target / "PORT_BOOTSTRAP.md").is_file()
    assert (target / "ps5" / "port_plat_ps5.h").is_file()
    assert (target / "scripts" / "build_port_ps5.py").is_file()
    # Non-nxrt scenario must NOT copy runtimes/nxrt or ps5/win32_compat.
    assert not (target / "runtimes").exists()
    assert not (target / "third_party" / "nxrt").exists()
    assert not (target / "ps5" / "win32_compat").exists()

    git_res = subprocess.run(
        ["git", "-C", str(target), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert git_res.stdout.strip() == "true"


def test_init_new_port_nxrt_switch2_selectively_copies_runtime(tmp_path: Path) -> None:
    target = tmp_path / "xc3-ps5-recomp"
    rc = init_new_port.main(
        [
            "--slug",
            "xc3",
            "--title",
            "Xenoblade Chronicles 3",
            "--title-id",
            "PPSA99207",
            "--scenario",
            "nxrt_switch2",
            "--profile",
            "monolith_bf",
            "--out",
            str(target),
        ]
    )
    assert rc == 0

    cfg = load_port_config(target)
    assert cfg["scenario"] == "nxrt_switch2"
    assert cfg["engine_profile"] == "monolith_bf"
    assert cfg["default_hud_pos"] == "bottom_left"
    assert cfg["upstream_repo"] == "nxrt"
    assert not (target / "runtimes").exists()
    if (PROJECT_ROOT / "runtimes" / "nxrt").is_dir():
        assert (target / "third_party" / "nxrt" / "CMakeLists.txt").is_file()
        assert (target / "third_party" / "nxrt" / "src" / "os" / "posix").is_dir()
    assert (target / "ps5" / "win32_compat" / "windows.h").is_file()
    bootstrap = (target / "PORT_BOOTSTRAP.md").read_text(encoding="utf-8")
    assert "monolith_bf" in bootstrap
    assert "§20 Monolith Soft" in bootstrap

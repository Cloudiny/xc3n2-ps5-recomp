# `runtimes/nxrt` — Universal Switch 2 `nxrt` Runtime Core (PS5 Template)

This directory contains the game-agnostic `nxrt` runtime core bundled inside `ps5-switch-recomp-template` so new Switch 2 PS5 ports bootstrapped with `--scenario nxrt_switch2` are 100% self-contained and do not depend on external third-party repositories remaining online.

- **Selective Copy:** `scripts/init_new_port.py` ignores `runtimes/` for non-`nxrt` scenarios and copies `runtimes/nxrt/` into `<new-port>/third_party/nxrt/` (alongside `ps5/win32_compat/`) only when `--scenario nxrt_switch2` (or `--profile monolith_bf`) is selected.
- **Game-Agnostic:** Per-game hooks, `sites-*.txt`, and `games/<slug>/` modules never live here; they belong in each individual port repository.
- **License & Attribution:** Licensed under `GPL-3.0-or-later` (see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). Derived from the open-source `nxrt` / `fefw-recomp` / `xc2-ns2-recomp` / `xc3-ns2-recomp` (`oakosb`) POSIX-enabled runtime lineage, with AMD FidelityFX (`ffx_fsr1`, `amd_ffx_api`, `amd_ffx_api_fg`) kept intact and PC/NVIDIA-only blobs excluded for PS5 RDNA2.

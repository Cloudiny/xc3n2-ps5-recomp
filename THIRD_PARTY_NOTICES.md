# Third-Party Notices & Open-Source Licenses (`xc3n2-ps5-recomp`)

This repository (`xc3n2-ps5-recomp`) is distributed under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)** — see [LICENSE](LICENSE) and [NOTICE](NOTICE).

In addition to original PS5 port engineering, packaging, and builder code by **Cloudiny** (`https://github.com/Cloudiny`), this project incorporates or builds upon the following open-source components. Every bundled upstream license and notice file is preserved intact in this repository:

| Component | Role in `xc3n2-ps5-recomp` | License | Bundled License / Notice File |
|---|---|---|---|
| **`nxrt`** | Switch 2 static-recompilation runtime core (`third_party/nxrt/`) | `GPL-3.0-or-later` | [third_party/nxrt/LICENSE](third_party/nxrt/LICENSE) · [third_party/nxrt/THIRD_PARTY_NOTICES.md](third_party/nxrt/THIRD_PARTY_NOTICES.md) |
| **`nxrecomp`** | AArch64 → C++20 static lifter (`third_party/nxrecomp/`) | `GPL-3.0-or-later` | [third_party/nxrecomp/LICENSE](third_party/nxrecomp/LICENSE) · [third_party/nxrecomp/THIRD_PARTY.md](third_party/nxrecomp/THIRD_PARTY.md) |
| **`nxshader` / `xlate`** | Offline Ampere/Maxwell → SPIR-V shader translator (`tools/nxshader/`) | `GPL-3.0-or-later` / `MIT` | [tools/nxshader/LICENSE.txt](tools/nxshader/LICENSE.txt) · [tools/nxshader/NOTICE.txt](tools/nxshader/NOTICE.txt) · [LICENSE-nxnative.txt](tools/nxshader/xlate_bin/LICENSE-nxnative.txt) · [LICENSE-Ryujinx.txt](tools/nxshader/xlate_bin/LICENSE-Ryujinx.txt) |
| **`UFS2Tool`** | Clean-room UFS2 `.ffpkg` image builder (`tools/ufs2tool/`) | `BSD-2-Clause` | [tools/ufs2tool/LICENSE](tools/ufs2tool/LICENSE) |
| **`Dear ImGui`** | PS5 Control Deck & FPS HUD overlay (`third_party/imgui/`) | `MIT` | [third_party/imgui/LICENSE.txt](third_party/imgui/LICENSE.txt) |
| **`VulkanMemoryAllocator` (VMA)** | GPU memory allocator (`third_party/vma/`) | `MIT` | [third_party/nxrt/THIRD_PARTY_NOTICES.md](third_party/nxrt/THIRD_PARTY_NOTICES.md) |
| **`volk`** | Vulkan meta-loader (`third_party/volk/`) | `MIT` | [third_party/nxrt/THIRD_PARTY_NOTICES.md](third_party/nxrt/THIRD_PARTY_NOTICES.md) |
| **`Zstandard` (`zstd`)** | Preload shader pack & archive compression (`third_party/zstd/`) | `BSD-3-Clause` | [third_party/zstd/LICENSE](third_party/zstd/LICENSE) |
| **`tegra_tiling` (Ryubing / SuperMarioWonderRecomp)** | Tegra block-linear texture deswizzling (`third_party/tiling/`) | `MIT` | [LICENSE.Ryubing.MIT](third_party/tiling/licenses/LICENSE.Ryubing.MIT) · [LICENSE.SuperMarioWonderRecomp.MIT](third_party/tiling/licenses/LICENSE.SuperMarioWonderRecomp.MIT) |
| **`astc-encoder`, `bc7enc_rdo`, `ispc`** | ASTC→BC7 texture transcoding (`third_party/textures/`) | `Apache-2.0` / `MIT` / `BSD-3-Clause` | [third_party/textures/THIRD_PARTY.md](third_party/textures/THIRD_PARTY.md) · [LICENSE.astc-encoder.Apache-2.0](third_party/textures/licenses/LICENSE.astc-encoder.Apache-2.0) · [LICENSE.bc7enc_rdo](third_party/textures/licenses/LICENSE.bc7enc_rdo) · [LICENSE.ispc.BSD-3-Clause](third_party/textures/licenses/LICENSE.ispc.BSD-3-Clause) |
| **`Mesa RADV` (`NAVI21`)** | Open-source PS5 AMD RDNA 2 Vulkan driver (linked from `ps5-kit`) | `MIT` | https://gitlab.freedesktop.org/mesa/mesa |
| **`FFmpeg` / `libvpx` / `libopus`** | 4K VP9 video & Opus audio decoding (linked from `ps5-kit`) | `LGPL` / `BSD-3-Clause` | https://ffmpeg.org/ · https://chromium.googlesource.com/webm/libvpx |
| **`PS5 Homebrew SDK` / `OpenOrbis`** | `x86_64-sie-ps5` cross-compilation toolchain & FSELF signing | Open Source | [docs/PS5_SDK_SETUP.md](docs/PS5_SDK_SETUP.md) |
| **`PyQt6`, `Pillow`, `capstone`, `zstandard`** | Desktop Builder GUI, artwork generation, and lifter host dependencies | `GPL-3.0` / `MIT-CMU` / `BSD-3-Clause` | [requirements.txt](requirements.txt) |

---

## Upstream Attribution & Additional Credits

See [CREDITS.md](CREDITS.md) for the full bilingual attribution table and engineering heritage, and [NOTICE](NOTICE) for GPLv3 Section 7(b) Appropriate Legal Notices.

## Trademark & Non-Affiliation Notice

This repository contains **original open-source tooling and compatibility code only**. It is **not affiliated with, authorized by, or endorsed by Nintendo, Monolith Soft, or Sony Interactive Entertainment**, and grants no rights to any copyrighted game assets, ROM dumps, encryption keys, or trademarks.

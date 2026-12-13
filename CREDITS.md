> 🌐 **Language / Idioma:** **English & Español (Bilingual)**

# Credits, Third-Party Licenses & Legal Notice / Créditos, Licencias de Terceros y Aviso Legal

---

## License / Licencia

- **EN:** `xc3n2-ps5-recomp` is distributed under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)** — see [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). All upstream copyleft and permissive notices are preserved intact. This license grants **no rights** to any copyrighted game data, executable code, artwork, or trademarks belonging to Nintendo, Monolith Soft, Sony Interactive Entertainment, or third-party studios.
- **ES:** `xc3n2-ps5-recomp` se distribuye bajo la licencia **GNU General Public License v3.0 o posterior (`GPL-3.0-or-later`)** — consulta [LICENSE](LICENSE), [NOTICE](NOTICE) y [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Todos los avisos de licencia upstream se conservan intactos. Esta licencia **no otorga ningún derecho** sobre datos del juego, ejecutables, arte o marcas registradas de Nintendo, Monolith Soft, Sony Interactive Entertainment ni estudios terceros.

---

## Upstream & Engineering Heritage / Herencia Upstream y Créditos Técnicos

This starter template consolidates lessons and non-proprietary PS5 infrastructure forged across four PS5 Switch 1 & Switch 2 ports and the open-source recompilation ecosystem:

| Project / Component | Contribution to this Template (EN) | Contribución a este Template (ES) | License |
|---|---|---|---|
| **TOTK PS5 Recomp (`totk-ps5-recomp`)** | First Switch 1 `NVN1` → PS5 bring-up patterns, static Opus/FFmpeg/zstd linkage, `ps5-kit` layout | Primeros patrones Switch 1 `NVN1` → PS5, enlace estático Opus/FFmpeg/zstd y estructura `ps5-kit` | `GPL-3.0-or-later` / Open Source |
| **OOT PS5 Recomp (`oot-ps5-recomp` / Longshot)** | `119.88 Hz` HDMI cadence, `kDiskHold` 60 ms audio smoothing, `attribute3` FMEM/Base+Pro discipline | Cadencia HDMI `119.88 Hz`, suavizado de audio `kDiskHold` 60 ms y disciplina `attribute3` | Open Source |
| **DK Bananza PS5 Recomp (`dkb-ps5-recomp` / `dkb-pc-recomp`)** | Hardware-proven `ps5/` native layer, `SHADOW=0` UMA, private-VA 64K DMEM zeroing, FSR 3.1 2x FrameGen over FIFO + `+1` swapchain, Obsidian/Obsidian-Gold AppImage builder, multi-drive `data_root.txt`, 4K `BC7_UNORM` DDS generator, `LoadExec("exit")` | Capa nativa `ps5/` probada en consola, `SHADOW=0` UMA, zeroing en VA privada, FSR 3.1 2x sobre FIFO + swapchain `+1`, Builder AppImage, `data_root.txt` multi-unidad, generador 4K `BC7_UNORM`, `LoadExec("exit")` | `GPL-3.0-or-later` |
| **Orbitals PS5 Recomp (`orbitals-ps5-recomp` / `SwitchRecomp`)** | UE5 large-binary architecture: `CODE_BASE=0x40000000`, `1 GiB` FMEM, `-Oz -fno-unwind-tables`, `.bss/.rodata` DMEM offload, FW `13.40` `<= 16 GiB` 3-window VA map, `16 KiB` pages, `sigsetjmp`, indexed shader packs, `eboot.bin`-before-`param.json`, ShadowMount+ HTTP `:10101` | Arquitectura UE5 gran escala: `CODE_BASE=0x40000000`, `1 GiB` FMEM, `-Oz -fno-unwind-tables`, descarga DMEM, mapa VA de 3 ventanas en FW `13.40`, páginas `16 KiB`, `sigsetjmp`, packs indexados de shaders, orden `shadowmount` y ShadowMount+ HTTP `:10101` | `GPL-3.0-or-later` / `AGPL-3.0` upstream research |
| **`nxrt` Switch 2 Runtime & `nxrecomp` Lifter (`fefw-recomp` / `xc2-ns2-recomp` / `oakosb/xc3-ns2-recomp` / `nxrecomp` / `nxnative`)** | Bundled `third_party/nxrt/` runtime core, `third_party/nxrecomp/` AArch64→C++20 static lifter, and XC3 Switch 2 Edition profile/hooks (`games/xc3ns2/`, `xc3/`); original `LICENSE`, `THIRD_PARTY.md`, and `THIRD_PARTY_NOTICES.md` preserved intact | Runtime `third_party/nxrt/`, lifter estático AArch64→C++20 `third_party/nxrecomp/` y perfil/hooks XC3 Switch 2 Edition (`games/xc3ns2/`, `xc3/`); `LICENSE`, `THIRD_PARTY.md` y `THIRD_PARTY_NOTICES.md` originales conservados | `GPL-3.0-or-later` / `MIT` |
| **Tegra Tiling & ASTC→BC7 (`tegra_tiling`, `astc-encoder`, `bc7enc_rdo`, `ispc`)** | Block-linear texture deswizzling and ASTC-to-BC7 transcoding helpers (`third_party/tiling/`, `third_party/textures/`) | Deswizzling block-linear Tegra y transcodificación ASTC→BC7 (`third_party/tiling/`, `third_party/textures/`) | `MIT` / `Apache-2.0` / `BSD-3-Clause` |
| **[Eglantine (Eden Emulator Project)](https://git.eden-emu.dev/Franseven/PokeDinner-a-Eglantine-Fork) & [Ryujinx](https://github.com/Ryujinx/Ryujinx)** | Ampere-to-Maxwell shader lowering and SPIR-V translation ecosystem | Lowering Ampere-a-Maxwell y ecosistema de traducción SPIR-V | `GPL-3.0-or-later` / `MIT` |
| **[Mesa RADV & NAK](https://gitlab.freedesktop.org/mesa/mesa)** | Open-source AMD RDNA 2 (`NAVI21`) Vulkan driver (`libvulkan_radeon.ps5.a`) | Driver Vulkan abierto AMD RDNA 2 (`NAVI21`) (`libvulkan_radeon.ps5.a`) | `MIT` |
| **PS5 Homebrew Community, OpenOrbis, `ftpsrv`, `shadowmount` & [`orbit-play-ps5`](https://github.com/saawant12/orbit-play-ps5)** | `x86_64-sie-ps5` toolchain, `ps5-native-tool`, FTP server, ShadowMount+ HTTP control, Orbit Play autonomous launcher | Toolchain `x86_64-sie-ps5`, `ps5-native-tool`, servidor FTP, control ShadowMount+ y lanzador Orbit Play | Open Source |
| **[AMD FidelityFX FSR 3.1](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK), [FFmpeg](https://ffmpeg.org/), [libvpx](https://chromium.googlesource.com/webm/libvpx), [zstd](https://github.com/facebook/zstd)** | Upscaling/frame interpolation, VP9 software video, Zstandard decompression | Reescalado/interpolación, decodificación VP9 por software y descompresión Zstandard | `MIT` / `LGPL` / `BSD-3-Clause` |
| **[SciresM / `hactool`](https://github.com/SciresM/hactool), [PyQt6](https://riverbankcomputing.com/software/pyqt/), [Pillow](https://python-pillow.org/)** | Optional encrypted container unpacking and Linux desktop GUI / PNG processing | Desempaquetado opcional de contenedores y GUI Linux / procesamiento PNG | `ISC` / `GPL-3.0` / `MIT-CMU` |

---

## Trademark & Non-Affiliation Disclaimer / Aviso de Marcas y No Afiliación

- **EN:** `xc3n2-ps5-recomp` is an independent, non-commercial open-source project and is **not affiliated with, authorized by, or endorsed by Nintendo, Monolith Soft, or Sony Interactive Entertainment**. No copyrighted game assets, ROM dumps, encryption keys, or third-party artwork are included.
- **ES:** `xc3n2-ps5-recomp` es un proyecto técnico independiente de código abierto y sin fines de lucro; **no está afiliado, autorizado ni respaldado por Nintendo, Monolith Soft ni por Sony Interactive Entertainment**. No se incluyen volcados de juegos, claves criptográficas ni arte con derechos de autor.

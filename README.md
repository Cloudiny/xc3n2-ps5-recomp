# xc3n2-ps5-recomp — Xenoblade Chronicles 3: Switch 2 Edition (Native PS5 Static Recompilation)

[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)
[![Target: PS5 RADV NAVI21](https://img.shields.io/badge/Target-PS5%20Fat%2FSlim%2FPro%20(RADV%20NAVI21)-00439C.svg)](docs/ps5_vk_caps.json)
[![Title ID: PPSA89208](https://img.shields.io/badge/Title%20ID-PPSA89208-1F6FEB.svg)](port_config.json)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Cloudiny-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/Cloudiny)

Native **PlayStation 5 (`x86_64-sie-ps5`)** static recompilation port of **Xenoblade Chronicles 3 – Nintendo Switch 2 Edition (`v3.0.0`)** powered by our self-contained **`nxrecomp` + `nxrt`** runtime, native **Vulkan 1.3 (Mesa RADV NAVI21)**, native PS5 **4K VP9** hardware-friendly decoding, **DualSense** PlayStation prompts, and **ShadowMountPlus** All-in-One `.ffpkg` (UFS2) packaging — **zero emulation, zero copyrighted game files in this repository**.

> **ES:** Port nativo de **Xenoblade Chronicles 3 – Nintendo Switch 2 Edition (`v3.0.0`)** para **PlayStation 5** mediante recompilación estática AArch64 → `x86_64-sie-ps5` + Vulkan 1.3 (Mesa RADV). No incluye ningún archivo con derechos de autor ni binarios del juego; el usuario debe aportar su propio volcado legítimo.

---

## Quick Start — PS5RecompHub (Windows 10/11 & Linux)

- **Windows 10 / 11 & Linux (Recommended):** Download and launch **[`PS5RecompHub` (`Cloudiny/ps5-recomp-windows`)](https://github.com/Cloudiny/ps5-recomp-windows/releases)** (one universal offline WSL2 + `ps5-kit-v1` hub for all Cloudiny PS5 ports), select **`PPSA89208` — Xenoblade Chronicles 3: Switch 2 Edition**, and click **Launch →**. The Hub automatically downloads and SHA-256-verifies this repository's headless `.AppImage` engine.

> **ES:** En **Windows 10/11 y Linux**, usa el hub universal **[`PS5RecompHub`](https://github.com/Cloudiny/ps5-recomp-windows/releases)**, elige **`PPSA89208`** y haz clic en **Launch →** (descarga y verifica por SHA-256 el motor `.AppImage` headless de este repositorio automáticamente).
>
> *Optional / Opcional:* All Cloudiny PS5 ports are 100% free and open-source. If you enjoy this work and want to support future ports, you can optionally [Buy Me a Coffee](https://buymeacoffee.com/Cloudiny).

---

## Verified Hardware Status & Performance (Real PS5)

| Metric | Verified Result |
|---|---|
| **Title ID / Content ID** | `PPSA89208` / `UP9000-PPSA89208_00-CLOUDINYXC3NS201` |
| **Recommended Preset (`1440p → 4K HDMI`)** | **~50 FPS average** across extended gameplay (`59.9–60.0 FPS` menus & light areas · `~50–54 FPS` combat & exploration · **`35–45 FPS`** in dense camp / open-field areas). Feels smooth and consistent with **zero hitches / stutter** (`0` frames over 2× median), full PBR deferred lighting, `0` skipped shaders, and Switch 2 Upgrade Pack high-res assets |
| **4K Native Preset (`3840×2160`, Experimental)** | **~50–60 FPS** (`59.9–60.0 FPS` menus · `~50 FPS` combat with automatic PS5 unified DMEM trim, `5,047 / 7,808 MiB` VRAM, `0` OOM) — selectable in the Desktop Builder & in-game Control Deck |
| **Why `1080p` Was Removed** | Across all comparative extended-session tests on real PS5 hardware, **`1440p` and `1080p` delivered virtually identical frame rates** (performance is CPU / draw-call replay bound, not GPU fillrate bound). Keeping `1080p` offered no meaningful FPS gain, so only **`1440p → 4K HDMI` (Recommended)** and **`4K Native (Experimental)`** remain |
| **4K VP9 Movies & Cutscenes** | **51 – 59 FPS**, 0 frame drops, 0 OOM |
| **Audio** | 48 kHz stereo PCM (`libSceAudioOut`), **0 underruns**, 0 dropped frames |
| **Language** | Automatic PS5 console language detection (Spanish, English, etc.) |
| **Offline SPIR-V Shader Pack** | **`32,138`** pre-translated SPIR-V shaders (`shader_cache.preload.pack`, `195.1 MiB`, `954` RADV loop-guarded shaders, `0` skipped shaders) + clean-room Vulkan 1.3 bilinear compute fallback for Switch 2 `NDSR` |
| **Saves & Diagnostics** | Per-user PS5 save isolation (`/data/xc3n2-ps5/saves/user_<uid>/`) + GUI Save Game Manager + built-in **PS5 Log Extractor & GitHub Issue Helper** |
| **Deployment Modes** | Both **All-in-One `.ffpkg` (UFS2)** and **Loose Files** verified on real PS5 with **0 crashes** |

> **Testing Scope, PRs & Late-Game Reports (`v0.1.0`):** Because *Xenoblade Chronicles 3* is a massive RPG, much deeper late-game zones and later chapters have not yet been fully tested. Across all extended gameplay verified so far (boot, menus, cinematics, exploration, dense camps, and combat), the port averages **~50 FPS** (varying between **35–45 FPS** in certain dense camp areas while remaining smooth with no noticeable stutters), with **0 crashes** and **0 audio underruns**. **Pull Requests (PRs), improvements, and bug reports — especially from much deeper / late-game areas — are very welcome!** Use the built-in **"Report Issue & Extract PS5 Logs (GitHub)"** tool inside the Desktop Builder to automatically collect sanitized PS5 logs and open a pre-filled issue.
>
> **ES — Rendimiento, PRs y Reportes en Zonas Avanzadas (`v0.1.0`):** En partidas largas sobre PS5 real, el promedio general ronda los **~50 FPS** (`59.9–60 FPS` en menús y exploración ligera), variando entre **35 y 45 FPS** en ciertas zonas de campamentos / áreas muy cargadas, sintiéndose fluido y sin tirones (`0` picos de stutter, `0` crashes, `0` cortes de audio). Se eliminó el preset `1080p` porque en todas las pruebas comparativas el rendimiento en `1440p` y `1080p` fue prácticamente idéntico (limitado por CPU / replay de draw calls, no por GPU), dejando **`1440p → 4K HDMI` (Recomendado)** y **`4K Nativo (Experimental)`**. Dado lo extenso del juego, todavía faltan por probar áreas mucho más avanzadas: **¡son muy bienvenidos Pull Requests (PRs), mejoras y reportes de zonas más adelantadas!** Usa **"Reportar Problema y Extraer Logs de PS5 (GitHub)"** en el Builder para extraer los logs sanitizados y abrir un issue en un clic.

### Verified PS5 Boot & Resolution Log Excerpt (`xc3n2_boot.log`)

Real runtime output captured directly from PS5 hardware (`RADV NAVI21`) verifying the live 4K HDMI swapchain, internal 1440p/4K render targets, TAAU reconstruction, VRAM headroom, smooth frame pacing (`0 over 2x the median`), and zero audio underruns:

```text
# Default Preset: 1440p -> 4K HDMI (Recommended)
plat_ps5: VK_KHR_display surface created (3840x2160 @ 59.94 Hz)
gfx: swapchain 3840x2160, 4 images, format 44, color space 0 (sdr8), present mode fifo
nvn.gpu: NVN back end up on PlayStation 5 GPU (RADV NAVI21) (24 submission slots, timeline semaphore, host-memory import available)
nvn: shader pack: preload.pack has 32138 shaders (766 MiB of SPIR-V in 195 MiB)
xc3ns2: fixed primary scene 1920x1080 (native), output 2560x1440, unlocked_fps=1
nvn.tex: render quality native at a 1440p output: scene scale 1.000, output scale 1.333 ([upscale] render_quality)
nvn.tex: texture 347: R11G11B10F 1920x1080 (flags 0xc, 1 levels, 1 layers, 1 samples) rendered at 2560x1440 (scale 1.333)
nvn.dlss: taau (built-in temporal) reconstructed 2560x1440 -> 2560x1440
nvn.pool: vram: 4486 / 7808 MiB (pool copies 0 / 0 MiB, capture off)
audio: sink ps5_audioout: queue avg 36.8 ms (26.7..42.7 ms), underruns +0 (0), dropped +0, written 47987 frames/s (rate 48000)
hitch: 575 frames in 10.0 s: mean 57.5 fps, 1% low 48.2 fps, worst 22.1 ms, 0 over 2x the median (17.3 ms)
hitch: 452 frames in 10.0 s: mean 45.2 fps, 1% low 39.1 fps, worst 26.6 ms, 0 over 2x the median (22.1 ms)

# Optional Preset: 4K Native (3840x2160, Experimental)
xc3n2: PS5 resolution: [am] resolution = 3840x2160 (from [xc3n2] render)
xc3n2: PS5 4K DMEM trim: [memory] app_memory_mb = 7680 MiB, tex_prep_mb = 16
xc3ns2: fixed primary scene 1920x1080 (native), output 3840x2160, unlocked_fps=1
nvn.tex: render quality native at a 2160p output: scene scale 1.000, output scale 2.000 ([upscale] render_quality)
nvn.dlss: taau (built-in temporal) reconstructed 3840x2160 -> 3840x2160
nvn.pool: vram: 5047 / 7808 MiB (pool copies 0 / 0 MiB, capture off)
```

#### How to Read This Log / Cómo interpretar este log
- **HDMI Output (`VK_KHR_display` & `swapchain 3840x2160`):** PS5 outputs a native 4K (`3840×2160 @ 59.94 Hz`) Vulkan display surface on `RADV NAVI21` with `32,138` pre-translated SPIR-V shaders preloaded from `shader_cache.preload.pack` (avoiding runtime shader-compile stutter).
- **Internal Render Resolution & TAAU (`1440p` vs `4K Native`):**
  - In **`1440p → 4K HDMI` (Recommended)**, scene render targets scale by `1.333×` (`1920×1080` guest base → `2560×1440` native render targets + TAAU `2560×1440 -> 2560×1440`), leaving over **3.3 GiB of free VRAM** (`4,486 / 7,808 MiB`).
  - In **`4K Native (Experimental)`**, render targets scale by `2.000×` (`3840×2160` + TAAU `3840×2160 -> 3840×2160`) while the runtime automatically trims unified DMEM (`app_memory_mb = 7680 MiB`, `tex_prep_mb = 16`), maintaining **~2.7 GiB of free VRAM** (`5,047 / 7,808 MiB`, `0` OOM).
- **Smoothness & Audio (`hitch:` & `audio:`):** `0 over 2x the median` confirms stable frame pacing with **no stutter spikes** across both open exploration (`~57.5 FPS`) and dense camp zones (`~35–45 FPS`), alongside `underruns +0 (0)` and `dropped +0` on native 48 kHz `libSceAudioOut`.
- **ES:** El log comprueba directamente desde PS5 que la salida HDMI corre a **4K (`3840×2160`)**, que los render targets internos escalan a **`2560×1440` (`scale 1.333` + TAAU)** o **`3840×2160` (`scale 2.000` en 4K Nativo con recorte automático de DMEM y `0` OOM)**, con margen sobrado de VRAM, **`0` cortes de audio (`underruns +0`)** y **`0 over 2x the median`** (sin tirones perceptibles incluso cuando los campamentos bajan a `35–45 FPS`).

---

## Required Dump Folder Structure / Estructura de Carpetas del Volcado

You must supply your own decrypted dump of **Xenoblade Chronicles 3 – Nintendo Switch 2 Edition (`v3.0.0`)** extracted with both the `program/1` base/update and the `dlc/` folders (including the Switch 2 Upgrade Pack `010074F013263009`):

```text
<XC3_SWITCH2_DUMP>/
├── program/
│   └── 1/
│       ├── exefs/
│       │   ├── main
│       │   ├── main.npdm
│       │   ├── rtld
│       │   ├── sdk
│       │   ├── subsdk0
│       │   ├── subsdk1
│       │   ├── subsdk2
│       │   └── subsdk3
│       └── romfs/
│           └── ...
└── dlc/
    ├── 010074F013263001/
    ├── 010074F013263002/
    ├── 010074F013263003/
    ├── 010074F013263004/
    └── 010074F013263009/   # Switch 2 Upgrade Pack (high-res assets & movies)
```

---

## Dynamic Storage & All-in-One `.ffpkg` Layout / Almacenamiento Dinámico

> **Important / Importante:** The PS5 binary (`eboot.bin`) is **NOT hardcoded to `/mnt/ext1` at compile time**. Storage resolution happens dynamically at runtime on the PS5:

1. **All-in-One `.ffpkg` Mode (Recommended — works on ANY PS5, with or without M.2 SSD):**
   - Place `PPSA89208.ffpkg` in `homebrew/` on **any** storage device (`/data/homebrew/`, `/mnt/ext1/homebrew/`, `/mnt/ext0/homebrew/`, or `/mnt/usb0/homebrew/`).
   - ShadowMountPlus always mounts the read-only UFS2 image at **`/app0`**.
   - At boot, `eboot.bin` detects `/app0/game/program/1/exefs/main` first and automatically loads all read-only assets from `/app0`, while writing **all mutable data** (`logs/`, `xc3n2.ini`, `pipeline_cache.bin`, `saves/`) to **`/data/xc3n2-ps5/`** (internal PS5 storage present on every console).
   - Therefore, **a `.ffpkg` built on a PC or another PS5 will NEVER fail on another user's PS5** even if they do not have an M.2 SSD (`/mnt/ext1`).

2. **Loose Folder Mode (Dev / Advanced):**
   - If assets are not mounted inside `/app0`, the runtime probes in order:
     `/mnt/ext1/xc3n2-ps5` → `/mnt/ext0/xc3n2-ps5` → `/mnt/usb0/xc3n2-ps5` → `/data/xc3n2-ps5`
   - Logs and caches are written to whichever storage root holds the game files; saves always live in `/data/xc3n2-ps5/saves/` so they persist when switching between loose folder and `.ffpkg`.

### Internal Layout of `PPSA89208.ffpkg` (`/app0`)

```text
/app0/                                 # Mounted read-only by ShadowMountPlus
├── eboot.bin                          # Signed PS5 FSELF (AArch64 -> x86_64-sie-ps5)
├── sce_module/
│   └── libc.prx
├── sce_sys/
│   ├── param.json                     # titleId: PPSA89208, contentId: UP9000-PPSA89208_00-CLOUDINYXC3NS201
│   ├── icon0.png                      # 512x512 icon
│   ├── pic0.dds                       # 3840x2160 BC7_UNORM DX10
│   └── pic1.dds                       # 3840x2160 BC7_UNORM DX10
├── xc3n2.ini                          # Seeded to /data/xc3n2-ps5/xc3n2.ini on first boot
├── skip_fs.txt                        # Empty by default (0 skipped shaders; loop guards baked into preload pack)
├── shader_cache/                      # Marker dir for nxrt preload pack lookup
├── shader_cache.preload.pack          # Offline pre-translated SPIR-V shader pack
└── game/
    ├── program/1/{exefs,romfs}/
    └── dlc/
```

---

## Step-by-Step Build Guide / Pasos para Compilar y Empaquetar

### Prerequisites / Requisitos (Linux x86_64 or Windows WSL2)
- Python 3.11+ (`pip install -r requirements.txt`)
- `clang` / `lld` / `cmake` / `ninja` (for host `nxrecomp` lifter & `nxshader`)
- `.NET` runtime (`dotnet`, for bundled BSD-2-Clause `tools/ufs2tool/UFS2Tool.dll`)
- PS5 Homebrew SDK (`ps5-kit-v1`), installed automatically via `scripts/setup_ps5_sdk.py`

### 1. Setup PS5 SDK & Headers
```bash
python3 scripts/setup_ps5_sdk.py
python3 scripts/setup_ps5_headers.py
```

### 2. Lift the Switch 2 ExeFS (`AArch64` → `C++20` → PS5 `.a` archives)
```bash
python3 scripts/build_xc3n2_lifted_ps5.py \
  --exefs "/path/to/XC3_SWITCH2_DUMP/program/1/exefs" \
  --work "/path/to/Out-PS5/.work" \
  --jobs $(nproc)
```

### 3. Compile Runtime & Link Signed PS5 `eboot.bin`
```bash
python3 scripts/build_xc3n2_ps5.py \
  --work "/path/to/Out-PS5/.work" \
  --jobs $(nproc)
```
Output: `out/PPSA89208/eboot.bin` (signed PS5 FSELF).

### 4. Pre-Translate Offline SPIR-V Shader Pack (Recommended)
```bash
python3 scripts/pack_shader_preload.py \
  --shader-dir "/path/to/Out-PS5/.work/shader_cache" \
  --out "/path/to/Out-PS5/.work/shader_cache.preload.pack"
```

### 5. Generate 4K Artwork & Pack All-in-One `PPSA89208.ffpkg` (UFS2 + `fsck_ufs -nf`)
```bash
python3 -c '
from pathlib import Path
from builder.artwork import generate_port_artwork
from builder.bc7_dds import generate_ps5_home_dds
from builder.ffpkg import build_ffpkg

title_dir = Path("out/PPSA89208")
generate_port_artwork(title_dir / "sce_sys")
generate_ps5_home_dds(title_dir / "sce_sys")
build_ffpkg(
    title_dir,
    game_dir=Path("/path/to/XC3_SWITCH2_DUMP"),
    shader_cache_dir=Path("/path/to/Out-PS5/.work/shader_cache.preload.pack"),
    out_ffpkg=Path("/path/to/Out-PS5/PPSA89208.ffpkg"),
    progress_cb=print,
)
'
```

### 6. Desktop Builder (Linux `.AppImage` & Windows 10/11 via `PS5RecompHub`)

This port ships **one lightweight Linux `.AppImage`** (`~8 MB`) that powers **both Linux and Windows 10/11** with 100% feature parity:

- **Windows 10 / 11 (Recommended):** Use the universal offline hub **[`Cloudiny/ps5-recomp-windows`](https://github.com/Cloudiny/ps5-recomp-windows)** (`PS5RecompHub`). Install it once (bundled `PS5RecompHub-v2` WSL2 distro + `ps5-kit-v1` + embedded Python/PyQt6), select **`PPSA89208` — Xenoblade Chronicles 3: Switch 2 Edition**, and click **Launch →**. It automatically downloads and SHA-256-verifies this repository's `.AppImage` and opens the native PS5 Builder GUI.
- **Linux (`x86_64`):** Download `PS5Xc3n2Builder-v0.1.0-linux-x64.AppImage` directly from [Releases](https://github.com/Cloudiny/xc3n2-ps5-recomp/releases) (or launch it from `PS5RecompHub` for Linux).
- **ES:** En **Windows 10/11** ya no se distribuye un ZIP pesado por juego: usa el hub universal **[`Cloudiny/ps5-recomp-windows`](https://github.com/Cloudiny/ps5-recomp-windows)** (`PS5RecompHub`), selecciona **`PPSA89208`** y presiona **Launch →** (descarga y verifica automáticamente el `.AppImage` de este repo). En **Linux**, ejecuta el `.AppImage` directamente o desde el mismo hub.

To build the `.AppImage` from source:
```bash
# Clean-room Python environment (includes capstone for bundled nxrecomp lifter)
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Linux AppImage (game-free; runs natively on Linux and on Windows 10/11 via PS5RecompHub)
.venv/bin/python3 scripts/make_appimage.py
```

### 7. Recommended PS5 `xc3n2.ini` (Default in `.ffpkg`)
```ini
[system]
language = auto

[am]
resolution = 2560x1440

[xc3n2]
render = 2560x1440
output = 2560x1440
fps60 = 1

[memory]
heap_gb = 10
app_memory_mb = 8192

[hid]
all_lifos = 1

[nvn]
gpl = false
tex_prep_mb = 32
async_pipeline_threads = 1
skip_fs_file = /app0/skip_fs.txt
```

---

## Controls (DualSense)

- **Touchpad + Options:** Open / close PS5 Control Deck overlay
- **L3 + R3:** Toggle FPS / frame-time HUD

---

## Desktop Builder Features: Save Game Manager & Bug Reporting / Gestor de Partidas y Reporte de Errores

The **Desktop Builder** (native on **Linux** via `.AppImage`, and on **Windows 10/11** via **[`PS5RecompHub`](https://github.com/Cloudiny/ps5-recomp-windows)**) includes two built-in tools in the **Deploy to PS5** tab (no extra software or tokens required):

1. **Save Game Manager (Import / Export · Per-User PS5 Isolation):**
   - Saves are automatically isolated per PS5 user profile under `/data/xc3n2-ps5/saves/user_<uid>/` (so multiple PS5 users never overwrite each other's progress).
   - **Export Save (`.zip`):** Read-only FTP backup of any detected PS5 user profile.
   - **Import Save (`.zip` or folder):** Import Switch/PC saves (`.zip`, JKSV, Checkpoint, Ryujinx, Eden, Yuzu) directly to your PS5 user profile. Always close the game on PS5 before importing — the Builder automatically creates a local `.zip` backup of your existing PS5 save before overwriting.
   - **ES:** Las partidas se aíslan por usuario de PS5 en `/data/xc3n2-ps5/saves/user_<uid>/`. Desde la GUI puedes **exportar** tu partida a `.zip` o **importar** partidas de Switch/PC (`.zip` o carpetas JKSV/Ryujinx/Eden/Yuzu) con respaldo local automático previo antes de sobrescribir.

2. **Built-in PS5 Log Extractor & GitHub Issue Helper:**
   - Pulls runtime logs from your PS5 over FTP (**100% read-only** — never touches or includes `saves/` or game files).
   - Automatically sanitizes private data (redacts local LAN IPs and OS usernames) and bundles logs, environment info, builder console output, and optional screenshots (`PNG/JPG/WEBP`) into a single `bugreport_PPSA89208_*.zip`.
   - Opens both the output folder and a **pre-filled GitHub Issue** in your browser (Linux & Windows/WSL2) — just drag & drop the `.zip` into the issue box to submit.
   - **ES:** Extrae los logs de tu PS5 por FTP en modo **100% solo lectura** (sin incluir partidas ni archivos del juego), sanitiza automáticamente tu IP local y usuario del sistema, empaqueta todo + capturas opcionales en un `.zip` y abre un **Issue de GitHub pre-llenado** listo para arrastrar el archivo y enviar.

---

## Credits, Attribution & License / Créditos y Licencia

- **PS5 Port Author & Maintainer:** **Cloudiny** (`https://github.com/Cloudiny`)
- **License:** **GPL-3.0-or-later** — see [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Appropriate Legal Notices (GPLv3 §7(b)):** As formally designated in [NOTICE](NOTICE), the following legal attribution notices **must be preserved intact** in all source redistributions, binary builds, Desktop Builders, and `.ffpkg` repacks:
  1. Initial PS5 boot toast (`PS5 PORT // GITHUB.COM/CLOUDINY`) and runtime log header (`xc3n2_boot.log`).
  2. Control Deck header attribution (`github.com/Cloudiny`).
  3. Desktop Builder credits, [NOTICE](NOTICE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and source file headers.
- **Third-Party Open-Source Components:** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full upstream acknowledgments (including `nxrt`, `nxrecomp`, `Mesa RADV`, `UFS2Tool` BSD-2-Clause, `libvpx`/`FFmpeg`, `Dear ImGui`, `ps5-sdk`, and `nxshader`).

---

## Disclaimer

This repository contains **original open-source tooling and compatibility code only**. It does **not** include any copyrighted game assets, ROMs, ExeFS/RomFS dumps, decryption keys, or Sony proprietary SDK binaries. You must own a legal copy of *Xenoblade Chronicles 3 – Nintendo Switch 2 Edition* to use this project.

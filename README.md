# GMN AI — point-and-click control panel for local LLMs (llama.cpp)

**Created by G.M.N TechLab.** GMN AI is a Windows desktop app that loads and runs GGUF language models with
[llama.cpp](https://github.com/ggml-org/llama.cpp) (`llama-server.exe`) **without typing a single command**.
Pick a model, press one button, and any OpenAI-compatible client (VS Code, Roo Code, Continue, Cline, OpenCode…)
can talk to it. Everything runs on your own PC; nothing leaves it unless you turn on a feature that needs the internet.

> **Interface language:** English (default). Switch to **Español** or **中文** in Appearance → Language (restart to apply).

![Llama.cpp Control Center v11 — dashboard en vivo](docs/cc1.png)
![Llama.cpp Control Center v11 — catálogo de opciones](docs/cc2.png)
![Gestor MoE — modelos GGUF](docs/cc3.png)

## Download

Get **`gmn-ai-v1.1.13.zip`** from the [Releases page](https://github.com/jediknightgeorge-ship-it/gmn-ai/releases/latest)
(the latest release, **v1.1.14**, also ships **`LlamaControlCenterV11.exe`** — the Control Center v11 companion app).
Unzip the app anywhere and run `interfaz_agentes.exe`. No installer, no Python needed.

You also need **your own `llama-server.exe`** (the app does not bundle llama.cpp). Download the build that matches
your hardware from <https://github.com/ggml-org/llama.cpp/releases> — *CUDA* for NVIDIA GPUs, *Vulkan* for AMD/Intel
GPUs, or the *CPU* build if you have no GPU — and point the app to it once (TurboQuant page → "llama-server.exe Location").

**Requirements:** Windows 10/11 64-bit · GGUF models (the app can download them from Hugging Face) · a GPU is recommended but not required.

## Llama.cpp Control Center v11 — companion app

From **v1.1.14** the release also ships **LlamaControlCenterV11.exe** — a second, independent app: a single-file
compiled control center for your llama.cpp binaries (`llama-server`, `llama-cli`, `llama-completion`).
It does not replace GMN AI; it manages the engine side: hardware detection (CPU/RAM/GPU via `nvidia-smi` and Win32
APIs), engine discovery and catalog parsing, option/flag tuning, server jobs, VRAM/RAM fitting estimates and a
dark/light HTML dashboard. Source: `releases/v1.1.14/gmn_ai_llama_v11.py` (stdlib-only Python, Windows-first, no
third-party dependencies). It reads real data from your disk; if nothing has been scanned it falls back to a
labeled DEMO mode. Data directory: `~/.llama_control_center`. Verify a build with `--selftest`
(the `.exe` exits 0 on a healthy install).

> Windows SmartScreen / antivirus may warn about the `.exe` because it is not code-signed. That is a false positive
> for a freshly built unsigned app; the full source code is in this repository.

## Quick start

1. **Models** page: add the folder(s) where your `.gguf` files are (➕ Add). You can add several folders.
2. **TurboQuant** page: select `llama-server.exe` once, then click one of the **profile buttons** at the top.
3. Back on **Models**, select a model and press **🚀 Load model (1 click)**.
4. Try it in **Chat / Playground**, or copy the endpoint from the **Connection** page into your coding tool.

## Interface languages

Switch any time in **Appearance → Language** — the app asks to restart automatically:

| | Language |
|---|---|
| 🇬🇧 | **English** (default) |
| 🇪🇸 | **Español** |
| 🇨🇳 | **中文** |

## One-click profiles (TurboQuant → Configuration Profiles)

Built-in profiles only change performance/memory options (not your model, port, API key or sampling).
Save your own with 💾 Save.

| Profile | What it does | Use it when |
|---|---|---|
| ⚡ **Fast on my GPU** | Whole model on GPU, 8k context, quantized KV cache | Model fits in your VRAM |
| 📚 **Big context, fast** | Auto-computes largest context that fits in free VRAM | You want maximum context |
| 🐘 **Big model (GPU+RAM)** | As many layers as fit on GPU, rest in RAM | Model is bigger than your VRAM |
| 🧩 **Big MoE model** | Shared layers on GPU, experts in RAM, large batches | MoE models (Nemotron, Qwen 35B-A3B…) |
| 🛡️ **Safe** | 4k context, 1 GB VRAM margin, small batches | PC is used for other things simultaneously |
| ⚡ **Qwen 3.5 4B Q4 + vision (ultra-light)** | 2.7 GB, full GPU, KV q8_0, 32k ctx | Agents & IDEs on any GPU |
| 🔵 **Qwen3.8-27B IQ2 on 2080 Ti (full GPU)** | All layers on GPU, ctx checkpoints, KV q4_0, MTP spec | Qwen3.8-27B IQ2_XS on 11 GB card |
| 🔵 **Qwen3.8-27B Q3 on 2080 Ti (RAM+GPU)** | Auto-fit, ctx checkpoints, batch 1024/512 | Q3 with partial RAM offload |
| 🔵 **Qwen3.8-27B IQ2 + MTP draft (max speed)** | Full speculative decoding with draft backend sampling | Maximum tok/s on 11 GB card |
| 🟡 **Qwen3.8-14B Turbo IQ4_XS (2080 Ti)** | 8.41 GB full GPU, 16k ctx, MTP, checkpoints=2 | Max quality in 11 GB |
| 🟡 **Qwen3.8-14B Turbo IQ3_S (2080 Ti)** | 7.01 GB full GPU, 32k ctx, checkpoints=4 | Max context in 11 GB |
| 🟣 **Qwen 3.6 35B-A3B IQ2 (fast MoE, 2080 Ti)** | 10.3 GB full GPU, KV q4_0, MTP, checkpoints=2 | 35B quality at small-model speed |
| 🟣 **Qwen3.6 35B-A3B Q4 (small GPU MoE, 64K)** | Experts in RAM, <4 GB VRAM, 64k ctx | 6 GB+ GPU, long context |

## Everything the app does

**Loading & memory**
- **Visual model picker** for GGUF files across multiple folders, with colour hints for 11 GB VRAM.
- **TurboQuant (KV-cache quantization)** — shrinks the KV cache so you fit more context in less VRAM. Flash Attention enabled automatically.
- **Context window up to 1,000,000 tokens** (editable list; type any value).
- **Auto-fit (`--fit`) with VRAM safety margin** — the engine picks the biggest context that fits, keeping e.g. 512 MB free.
- **GPU layers (`-ngl`)** with `auto` / `all` / any number, CPU threads, batch/ubatch sizes, NUMA.
- **Load mode** (`--load-mode`: auto / mmap / mlock / none).
- **MoE offload** (`--cpu-moe`, `--n-cpu-moe`) — run models much larger than your VRAM.
- **LoRA adapters** (`--lora`, `--lora-scaled`).
- **Vision models** (`--mmproj`).
- **Context extension with YaRN** (×2 / ×4) beyond the model's training context.
- **Multi-GPU**: devices, split proportions, split mode (layer / row / tensor) and main GPU.
- **Router mode**: serve several models at once from a folder, auto-loaded on demand.

**Speed**
- **Speculative decoding**: N-gram (no extra model), **MTP** (the model's own multi-token-prediction head), or a separate draft model.
- **Context checkpoints** (`--ctx-checkpoints`) for faster reuse of long contexts.
- **Reasoning preserve** (`--reasoning-preserve`) — keep thinking state across turns.

**Quality & behaviour**
- **Sampling panel**: temperature, top-p / top-k / min-p, repetition & presence penalties, **DRY**, with presets (Anti-loops, Precise code, Creative).
- **Reasoning budget** (`--reasoning-budget`) — cap how many tokens a thinking model may spend before answering.

**Using the model**
- **Chat / Playground** with Markdown rendering and a **built-in web search tool** (DuckDuckGo, no API key needed).
- **Cloud providers catalog**: 28 pre-configured providers (17 free, 11 paid) — select from the catalog, auto-fills URL and model. Covers Groq, Google Gemini, Mistral, NVIDIA NIM, OpenRouter, Cerebras, Cohere, OpenAI, Anthropic, Azure, Together AI, Fireworks, Perplexity, DeepSeek, xAI Grok, Ollama, LM Studio and more. Use any API alongside your local models in the same Chat window.
- **Connection page**: ready-made config snippets for **Continue**, **Cline** and **OpenCode**.
- **Hugging Face downloader**: search models by name, pick a file, download — always with a confirmation step.
- **Remote tunnel** (cloudflared) — expose your local server outside your network (optional; needs `cloudflared.exe`).
- **Server security**: optional API key, CORS origins and timeout.

**Monitoring & looks**
- **Live monitor**: GPU usage, VRAM, temperature, CPU, RAM, and detected hardware (works with NVIDIA, AMD, Intel, or CPU-only).
- **Apple-style design**: rounded cards, one-click ☀️/🌙 mode switch, automatic colour mixing for any accent colour, WCAG-checked text contrast.
- **Multi-language UI**: 🇬🇧 English · 🇪🇸 Español · 🇨🇳 中文 — switch in Appearance, auto-restarts to apply.

## Real numbers (measured, not marketing)

Tested with llama-server b11223 on an **RTX 2080 Ti (11 GB) + AMD FX-8320E + 28 GB DDR3**:

| Model | Setup | Speed |
|---|---|---|
| Qwen 3.8 27B **IQ2_XS** | All on GPU | **≈ 19.8 tok/s** |
| Qwen 3.8 27B **IQ2_XS + MTP speculative** | All on GPU | **≈ 22–25 tok/s** |
| Qwen 3.8 27B Q3_K_M | Auto-fit, partial RAM | ≈ 3–5 tok/s |
| Qwen 3.8 27B Q4_K_M | Mostly in RAM | ≈ 1.3 tok/s |

A model that fits entirely in VRAM is dramatically faster than one that spills into RAM.

## Known limitations

- The **Agents (Crew)** tab is currently broken (CrewAI API mismatch). The rest of the app is unaffected. A fix is planned.
- Windows only.
- API keys for cloud providers are stored in plain text in a local JSON file (they never leave your PC).
- The local server has no password by default — set an API key in TurboQuant → Server Security if other devices can reach your machine.
- Some llama.cpp flags (`--fit`, `--spec-type draft-mtp`, `--split-mode tensor`) require a recent `llama-server.exe`.

## Build from source

```bash
pip install pyinstaller crewai langchain-openai psutil pillow mcp beautifulsoup4 requests
pyinstaller interfaz_agentes.spec --noconfirm
# output: releases/v1.1.6/interfaz_agentes.exe
```

Run without compiling: `python interfaz_agentes.py`

Source files:

| File | Purpose |
|---|---|
| `interfaz_agentes.py` | Main app (~4 000 lines) |
| `i18n.py` | Translation strings — EN / ES / ZH (~100 keys) |
| `estilo_apple.py` | Rounded Apple-style widgets |
| `interfaz_agentes.spec` | PyInstaller build recipe |

## Changelog

### v1.1.14 — 2026-12-23
- **New app: Llama.cpp Control Center v11** — single-file compiled exe (`LlamaControlCenterV11.exe`, ~11 MB) plus its single-file Python source `gmn_ai_llama_v11.py` (~3 700 lines, stdlib only). Companion control panel for llama.cpp engines: hardware monitoring (CPU/RAM/GPU, PCIe bandwidth estimates), engine catalog & flag options, server jobs, draft/speculative decoding options (`--spec-draft-p-min`, `--spec-draft-p-split`, `--spec-draft-n-min`), KV-cache quantization guidance, VRAM fitting estimates and a dark/light dashboard. Falls back to a labeled DEMO mode when no data is on disk. Ships in `releases/v1.1.14/`.

### v1.1.13 — 2026-10-17
- **New model profile**: Qwen3.8-Flash-Next 125B-A6B (MoE) — experts in RAM via `--cpu-moe`; includes `-ot per_layer_token_embd=CPU` to offload the 51B embedding table; requires ≥64 GB system RAM.
- **New model profile**: Bonsai 27B 1-bit Q1_0 — 3.5 GB on disk, runs on standard llama.cpp (no fork), ≈89% of FP16 quality; 65k context auto-fitted on 11 GB cards.
- **New MoE field**: Override tensor (`-ot`) — comma-separated tensor overrides passed as `-ot` flags; essential for models with large embedding tables.
- **Bug fix**: "Solo gratis" checkbox in Cloud Providers now shows correct text/background color in dark mode.

### v1.1.11 — 2026-10-15
- **Smooth hover animation** on all buttons: 60fps exponential interpolation (≈150ms) instead of instant color swap.
- **Glow ring** on hovered buttons — a subtle glow border that fades in with the hover.
- **Animated progress bars** on the Monitor page: GPU/VRAM/CPU/RAM bars slide smoothly to their new value instead of jumping.
- **Spinner animation**: the loading state now shows a spinning Braille indicator (`⠋⠙⠹…`) at 10fps instead of static dots.
- **3 new dark themes**: Cosmos (deep indigo), Carbón Dorado (carbon + gold), Aurora (midnight teal). Now 9 themes total.

### v1.1.10 — 2026-10-13
- **4 new model profiles** from community video research:
  - `⚡ Qwen 3.5 4B Q4 con visión (ultra ligero)` — 2.7 GB, full GPU, KV q8_0, 32k context; ideal for agents and IDEs (Roo Code, Qwen Code, AnythingLLM). Tip from [@nichonauta](https://www.youtube.com/@nichonauta): a well-tuned 4B beats a slow large model in practice.
  - `🟣 Qwen3.6 35B-A3B Q4 (MoE GPU pequeña, 64K)` — Q4_K_M (19 GB) with all MoE experts in RAM → <4 GB VRAM. Works from 6 GB GPUs up. 64k context, ubatch 1024 for fast prompt reads. Based on [@IALocalGratis](https://www.youtube.com/shorts/U5rZPmK5cVg).
  - `🟣 Qwen 3.6 35B-A3B IQ2 (MoE rápido 2080 Ti)` — IQ2_XXS (~10.3 GB) fully on GPU; KV q4_0, ctx_checkpoints=2. Based on [@Ricardo_Bertran](https://github.com/RicardoBertran/qwen3.6-35b-a3b-144T-S) (142 tok/s on RTX 5070).
  - `🟣 Qwen3.8-14B Turbo IQ3_S (contexto máx 2080 Ti)` — i1-IQ3_S (7.01 GB), 32k context, 4 GB free for KV cache on 11 GB cards.

### v1.1.9 — 2026-10-13
- **2 new model profiles** for Qwen3.8-14B Turbo and Qwen3.6 35B-A3B:
  - `🟡 Qwen3.8-14B Turbo IQ4_XS (calidad máx 2080 Ti)` — i1-IQ4_XS (8.41 GB), near Q4_K_M quality, 16k context with 2.6 GB free for KV.
  - `🟡 Qwen3.8-14B Turbo IQ3_S (contexto máx 2080 Ti)` — i1-IQ3_S (7.01 GB), 32k context, checkpoints=4.

### v1.1.8 — 2026-10-12
- **2 new model profiles** based on community benchmarks:
  - `✍️ Gemma 4 12B QAT (redacción ES)` — Google QAT at 4-bit keeps ~100% quality; fastest for Spanish writing. MTP in Q4 precision for extra speed.
  - `🤖 Qwen 3.5-9B + MTP interno (código/agentes)` — MTP head built into the GGUF; no separate draft file needed. Best for coding and agentic use.

### v1.1.7 — 2026-10-11
- **Provider badges**: each provider in the catalog now shows a coloured FREE / PAID badge at a glance.
- **2 new providers**: Chutes AI and Featherless AI added to the 28-provider catalog.
- **Provider test button**: test the connection to any cloud provider directly from the catalog — no need to open Chat first.

### v1.1.6 — 2026-10-10
- **Cloud providers catalog**: 28 providers pre-configured (Groq, Google Gemini, Mistral, NVIDIA NIM, OpenRouter, Cerebras, Cohere, Cloudflare, Hugging Face, LLM7.io, Kilo Code, SambaNova, DeepSeek, xAI Grok, Zhipu GLM, Ollama, LM Studio — plus OpenAI, Anthropic, Azure, Together AI, Fireworks, Perplexity and more paid providers). Just click a provider → choose a model → paste your API key.
- **Provider catalog search & filter**: live text filter and "Free only" checkbox to find providers instantly.
- **Suggested model combo**: each provider shows its best models in a dropdown, pre-selected automatically.
- **Clean build output**: `compilar_interfaz.bat` now copies each build to `releases\vX.X.X\` — no more `dist_v2` / `dist_nuevo` clutter.

### v1.1.5 — 2026-10-10
- **Language switcher auto-restarts** — no more manual restart needed; the app offers a restart dialog the moment you change language
- **2 new Prism ML sampling presets** for Ternary Bonsai models: `🟤 Bonsai (Prism ML - pensar)` (thinking mode) and `🟤 Bonsai (Prism ML - directo)` (instruct mode)
- **5 new model profiles** inspired by the [Nichonauta](https://www.youtube.com/@nichonauta) channel:
  - `🟤 Bonsai 27B Ternary (PrismML fork)` — Ternary-Bonsai-2-27B on RTX 2080 Ti; requires PrismML fork of llama.cpp
  - `🟠 Qwen 3.5-27B IQ2 (GPU pequeña)` — Qwen 3.5-27B in extreme IQ2_XXS quantisation for 10–11 GB GPUs
  - `🟢 Qwen 3.5-9B (agéntico / rápido)` — Qwen 3.5-9B Q4_K_M, full GPU, large context, ideal for agentic use
  - `💜 Gemma 4 27B (equilibrio calidad)` — Gemma 4 27B Q4_K_M, auto-fit GPU+RAM
  - `📐 Doble contexto (KV Cache q8_0)` — doubles effective context by quantising the KV cache to q8_0

### v1.1.4 — 2026-10-09
- **Multi-language UI**: English (default) · Español · 中文 — switch in Appearance → Language
- **3 new Qwen3.8-27B profiles** optimised for RTX 2080 Ti (IQ2 full GPU · Q3 RAM+GPU · IQ2+MTP max speed)
- All UI strings extracted to `i18n.py` with ~100 translation keys
- Window title updated to `GMN AI v1.1.4`

### v1.1.3
- Qwen3.8-27B performance benchmarks, minor fixes

### v1.1.2
- Speculative decoding (N-gram / MTP / draft model)
- Reasoning budget & context checkpoints
- Context-checkpoint profiles

## Credits

Created by **G.M.N TechLab**. Built on [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT).
Inspired by the local-AI community, including the Nichonauta channel.

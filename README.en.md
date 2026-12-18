# memefy-agent

[![CI](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**English** ｜ [繁體中文 README](README.md)

End your AI coding & chat replies with real community reaction memes & GIFs—never AI-generated slop, zero interference with facts, commands, or security boundaries.

## What It Looks Like

```text
> Dev   Found the root cause: movement input cleared on death, but the attack
>       queue was still running. Patched & regression tests 8/8 passing. Mobile untested.
```

- **Desktop (Orca / Markdown / iTerm2)**: Appends an inline 340px reaction meme/GIF card cleanly below the reply.
- **Mobile Chat (Muse / Grok)**: Automatically prefers landscape, crops to `4:3`, caps display size at `240×180px`, and generates `≤ 150KB` thumbnails while keeping originals intact.
- **Strict Fact Fidelity**: Removing the meme leaves all technical facts, metrics, and next steps 100% intact.

## Host Support Matrix

| Host | Support Tier | Quick Install / Usage | Notes |
|---|---|---|---|
| **Meta Muse** | **Full (Mobile Card)** | Tell your Muse: `Install https://github.com/aaa913121/memefy-agent` | Uses built-in [`hosts/muse/`](hosts/muse/INSTALL.md) with workspace-local storage |
| **Claude Code / Codex / Gemini / agy / Orca** | **Full (CLI + Skill)** | `pipx install .` or `./scripts/install.sh` (writes `agy` inline wrapper by default; pass `--no-wrap-cli` to skip) | Standard `SKILL.md`; `./scripts/install.sh` enables `agy` wrapper by default |
| **Grok Bot (Chat-only)** | **Prompt-Only** | Paste [`hosts/grok/PROMPT_ONLY.md`](hosts/grok/PROMPT_ONLY.md) | No filesystem required |
| **Generic Web Chat** | **Text / Curator** | Paste [`prompts/standalone.md`](prompts/standalone.md) | Zero local dependencies |

## Quick Start

```bash
# 1. Install via pipx / uv / install.sh (shell rc untouched by default)
pipx install .
# or: ./scripts/install.sh

# 2. Initialize ~/.memefy/config.toml (default frequency = "notable")
memefy-fetch config init

# 3. Optional: pre-download from the built-in 340+ popular URL catalog, or warm up trending memes
memefy-fetch preload --status
memefy-fetch preload --download --all --count 2 --background
memefy-fetch sync --all --count 3 --background

# 4. Pick a meme (cache-first, < 150ms, 800ms online latency budget)
memefy-ender --mood fixed --host muse --format json
```

## Key Features (v0.5.0)

- **15 Built-in Scenarios**: 6 daily chat (`greeting`, `chat`, `thinking`, `thanks`, `laugh`, `farewell`) + 9 engineering work (`fixed`, `broken`, `waiting`, `claimed`, `shipped`, `merge_conflict`, `flaky_test`, `docs_done`, `refactor_done`).
- **Frequency Control (`~/.memefy/config.toml`)**: `notable` (public default—only key events), `always`, or `rare` (cooldown + probability).
- **Persistent Rotation & Feedback**: Never repeats a meme in the same mood until the entire pool is cycled; supports `memefy-fetch feedback like|dislike <path>`.
- **Preloaded Popular URL Catalog & Optional Local Pre-download**: Ships with 340+ verified high-popularity meme URLs across all 15 scenarios (`preload_catalog = true`), usable directly or pre-downloaded locally (`memefy-fetch preload --download --all --background`), always displaying visible source attribution (`show_attribution = true`).
- **Periodic Background Refresh**: When online sources are enabled, automatically refreshes 1–2 new memes in a detached background process when 24h has elapsed (`refresh_interval_hours = 24.0`) or the mood pool is running low (`refresh_low_pool_threshold = 2`).
- **Safe Curator Import**: `title + query + post_url` resolution via KLIPY / GIPHY / keyless `classic` (Imgflip + Memegen), SSRF-safe HTTPS redirect validation, max 4096px dimension checks, and `*.meta.json` attribution sidecars.

## Copyright & Attribution

- Source code and original sticker assets in `assets/` are licensed under [MIT](LICENSE).
- Third-party memes/GIFs fetched from KLIPY, GIPHY, Imgflip, Memegen, or Reddit remain the property of their respective owners and platforms. They are cached locally for personal use only, never committed to this repo, and include `*.meta.json` attribution sidecars (`Powered By GIPHY`, `Powered By KLIPY`, etc.).

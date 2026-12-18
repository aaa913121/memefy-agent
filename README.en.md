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

- **Native Image GUI / Desktop Hosts (Orca / IDE / Antigravity App — Recommended)**: Renders reaction memes/GIFs natively below the reply with full scrollback persistence and zero interference with commands.
- **Mobile Chat (Meta Muse / Grok)**: Automatically prefers landscape, crops to `4:3`, caps display size at `240×180px`, and generates `≤ 150KB` thumbnails while keeping originals intact.
- **Terminal TUI CLIs (`agy` / iTerm2 — Experimental)**: Uses `memefy-wrap` with a 7-row zero-tool-call `[memefy:<mood>]` placeholder (~4ms local lookup) to render inline images cleanly inside the active viewport; older turns pushed into terminal scrollback may revert to tag text (see known limits below).
- **Strict Fact Fidelity**: Removing the meme leaves all technical facts, metrics, and next steps 100% intact.

## Applicable Scenarios & Host Support Matrix

> **Best used in hosts with native image rendering** (Orca, Meta Muse, Antigravity App / IDE chat panels). Full-viewport redrawing terminal TUIs (such as Ink-based `agy`) only store plain text internally, and VT100/iTerm2 cannot rewrite lines already pushed into scrollback—so terminal `inline` mode is **Experimental**.

| Host | Support Tier | Quick Install / Usage | Notes & Known Limits |
|---|---|---|---|
| **Orca Chat** | **Recommended · Full (Native Card)** | `./scripts/install.sh` or `pipx install .` | Native `::orca-visual` card with full scrollback persistence |
| **Meta Muse** | **Recommended · Full (Mobile Card)** | Tell your Muse: `Install https://github.com/aaa913121/memefy-agent` | Uses built-in [`hosts/muse/`](hosts/muse/INSTALL.md) with workspace-local storage |
| **Markdown-Image GUIs / IDEs** | **Recommended · Full** | `pipx install .` or `./scripts/install.sh` | Standard `SKILL.md` emitting `![...](/path)` rendered natively by the host |
| **Terminal TUI CLIs (`agy` / Claude Code / Codex / Gemini CLI + iTerm2)** | **Experimental (opt-in)** | `./scripts/install.sh --wrap-cli` (shell rc untouched by default; only activates in iTerm2 / Kitty / WezTerm outside `tmux`) | Zero-tool-call `[memefy:<mood>]` renders in ~4ms inside the active viewport; **Known limit**: older turns scrolled above row 0 into scrollback may revert to `[memefy:...]` text. Use split-pane `memefy-hud` or `memefy-wrap --mode overlay` to avoid TUI scrollback limits |
| **Grok Bot (Chat-only)** | **Prompt-Only** | Paste [`hosts/grok/PROMPT_ONLY.md`](hosts/grok/PROMPT_ONLY.md) | No filesystem required |
| **Generic Web Chat** | **Text / Curator** | Paste [`prompts/standalone.md`](prompts/standalone.md) | Zero local dependencies |

### Terminal CLI Known Limitations

When using `memefy-agent` inside general terminal CLIs (`agy`, Claude Code, Codex, Gemini CLI), terminal protocols impose the following inherent limitations:

1. **Terminal Emulator Image Protocol Required**: Inline rendering requires a terminal that supports iTerm2 Inline Images (`OSC 1337`) or Kitty Graphics (e.g., iTerm2, WezTerm, Kitty). macOS `Terminal.app`, plain SSH sessions, or `tmux` without passthrough automatically degrade to plain text/path output.
2. **Scrollback Rewriting Limit in Full-Viewport TUIs**: Ink-based TUIs (such as `agy`) only keep plain text in memory. When new turns push older replies above row 0 into terminal scrollback, VT100/iTerm2 provides no escape sequence to rewrite lines already in scrollback—so older scrolled-up memes may revert to `[memefy:...]` tag text (while memes inside the active viewport render normally).
3. **Brief Flash on Full TUI Redraws**: Adding newlines, opening `/` slash menus, or resizing causes the host CLI to redraw raw tag text first, followed ~25ms later by `memefy-wrap` repainting the image.
4. **Automatic Environment Guard (Safe Fallback in Plain Terminals)**:
   - `memefy-ender --host auto` uses an environment allowlist: it only emits when running inside **Orca** (`ORCA_CHAT_SCRATCH_DIR`), a **native-image IDE/App** (`TERM_PROGRAM=vscode|cursor|windsurf`, `ANTIGRAVITY_IDE`/`ANTIGRAVITY_APP`), an explicit `MEMEFY_HOST` (takes precedence over auto-detection, including inside Orca), or an active `memefy-wrap` session (`MEMEFY_WRAPPED=1`). In plain terminals, it silently returns `emitted: false` (`reason: unsupported_terminal`) with zero output. Override explicitly with `--host markdown` or `MEMEFY_ALLOW_PLAIN_TERMINAL=1`.
   - `./scripts/install.sh` leaves shell rc untouched by default; even with `--wrap-cli`, the generated `agy()` wrapper automatically falls back to plain `command agy` in macOS `Terminal.app` or `tmux`.
5. **Workarounds**: To avoid TUI redraw and scrollback limits inside a terminal, use split-pane `memefy-hud` or top-right `memefy-wrap --mode overlay`. For full inline scrollback persistence, use a native image host (**Orca, Meta Muse, or a Markdown-image IDE/App**).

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
- **Safe Curator Import**: `title + query + post_url` resolution via KLIPY / GIPHY / keyless `classic` (Imgflip + Memegen, plus animated `r/reactiongifs` GIFs fetched by background sync; tune with `MEMEFY_CLASSIC_GIF_RATIO=0..1`), SSRF-safe HTTPS redirect validation, max 4096px dimension checks, and `*.meta.json` attribution sidecars.

## Copyright & Attribution

- Source code and original sticker assets in `assets/` are licensed under [MIT](LICENSE).
- Third-party memes/GIFs fetched from KLIPY, GIPHY, Imgflip, Memegen, or Reddit remain the property of their respective owners and platforms. They are cached locally for personal use only, never committed to this repo, and include `*.meta.json` attribution sidecars (`Powered By GIPHY`, `Powered By KLIPY`, etc.).

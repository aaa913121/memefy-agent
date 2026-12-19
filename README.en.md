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
5. **Design decision: terminals stay silent by default**: because these protocol limits kept causing small unfixable issues, plain terminals always stay silent and get no memes. To see memes, use a native image host (**Orca, Meta Muse, or a Markdown-image IDE/App**). `memefy-wrap` / `memefy-hud` remain experimental opt-ins and are not a recommended setup.

## Quick Start

**Automatic replies in new chats.** Run `./scripts/install.sh` to add a marked block to detected Codex, Claude Code, Gemini, Kiro, Copilot CLI, OpenCode and Kilo user instructions. Rerun after adding an agent. Use `--no-agent-rules` to skip this step or `./scripts/uninstall.sh` to remove managed blocks. Copying SKILL.md or installing CLI tools via pipx alone does not add rules. The host must load instructions, allow tools and support images.

**Offline library.** The catalog contains URLs. Run `~/.local/bin/memefy-fetch preload --download --all --count 342` to fetch available images. For an empty library the installer downloads up to two starter images per mood from Imgflip and Memegen. Pass `--offline` to skip downloads. Rotation uses multiple tags per cached image, deduplicates identical content and avoids the last 12 picks when possible. The chaos setting controls text only.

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

- **15 Built-in Scenarios (all enabled by default)**: 6 daily chat (`greeting`, `chat`, `thinking`, `thanks`, `laugh`, `farewell`) + 9 engineering work (`fixed`, `broken`, `waiting`, `claimed`, `shipped`, `merge_conflict`, `flaky_test`, `docs_done`, `refactor_done`).
- **Frequency Control (`~/.memefy/config.toml`)**: `notable` (public default—only key events), `always`, or `rare` (cooldown + probability).
- **Persistent Rotation & Feedback**: Never repeats a meme in the same mood until the entire pool is cycled; supports `memefy-fetch feedback like|dislike <path>`.
- **Preloaded Popular URL Catalog & Optional Local Pre-download**: Ships with 340+ verified high-popularity meme URLs across all 15 scenarios (`preload_catalog = true`), usable directly or pre-downloaded locally (`memefy-fetch preload --download --all --background`), always displaying visible source attribution (`show_attribution = true`).
- **Periodic Background Refresh**: When online sources are enabled, automatically refreshes 1–2 new memes in a detached background process when 24h has elapsed (`refresh_interval_hours = 24.0`) or the mood pool is running low (`refresh_low_pool_threshold = 2`), then prunes expired cache.
- **Safe Curator Import**: `title + query + post_url` resolution via KLIPY / GIPHY / keyless `classic`, SSRF-safe HTTPS redirect validation, max 4096px dimension checks, and `*.meta.json` attribution sidecars.

## 3 Ways to Get Real Memes (No AI-Generated Images)

1. **Ask your own Meta Muse / Grok Bot to find trending real memes, then import them** (closest to what the community is using right now):
   Use the prompt in [`prompts/muse-grok-curator.md`](prompts/muse-grok-curator.md) so Muse / Grok returns a JSON list of direct links, then import it in one step:
   ```bash
   memefy-fetch import muse-memes.json
   ```
2. **Drop files into `~/.memefy/memes/` (no setup)** or add a single meme:
   ```text
   ~/.memefy/memes/
   ├── fixed/      # fixed it, tests passing, shipping celebration
   ├── broken/     # errors, failed repro, everything on fire
   ├── waiting/    # blocked, waiting on someone, unclaimed handoff
   └── <custom>/   # any custom folder (.gif / .jpg / .png / .webp)
   ```
   ```bash
   memefy-fetch add --mood broken https://example.com/this-is-fine.gif
   ```
3. **Use public reaction GIF / meme APIs (auto-cached in `~/.memefy/cache/`)**:
   - `KLIPY_API_KEY` set → **KLIPY** reaction GIF search first
   - `GIPHY_API_KEY` set → **GIPHY** reaction GIF search
   - Neither set → keyless **`classic`**: curated instantly-readable reaction templates from Imgflip + Memegen (Absolute Cinema, Leonardo Cheers, Stonks, This Is Fine, Waiting Skeleton, …). About 35% of background syncs fetch an **animated GIF** from keyless `r/reactiongifs` (NSFW-filtered, ≤ 6MB) into the cache so it shows instantly next time; tune with `MEMEFY_CLASSIC_GIF_RATIO=0..1` (`0` disables). The 800ms foreground budget only fetches static templates. For a specific meme (e.g. Giga Chad), save it with `memefy-fetch add` or set `KLIPY_API_KEY`; use `--source meme-api` to pull from Reddit explicitly.

> Google's Tenor external API was shut down on 2026-06-30—use KLIPY or GIPHY instead.

## Usage

- **On by default after install (image-first, for both chat and work replies)**: after a normal chat reply, a greeting, or a work report, one real meme matching the scenario is attached at the end. Gates skip the meme automatically for command-only / JSON replies, high-risk security topics, permission boundaries, and disabled scenarios.
- **Add, edit, or toggle scenarios**: list them with `memefy-ender --list-scenarios`, and write `~/.memefy/scenarios.json` with `memefy-fetch scenarios init|set|enable|disable|remove`.
- "Turn on the deadpan persona for `memefy-agent` and roast in text too." (optional text persona)
- "Just give me the commands this time." (skip the meme and decoration once)
- "Turn off `memefy-agent`." (stays off for the current conversation until you say "turn on `memefy-agent`")

```bash
# Global install (all project directories get memefy-ender / memefy-fetch and the global Skill)
./scripts/install.sh
# Allow fetching from public real-meme sources when nothing is local (Orca shows an inline card)
memefy-ender --mood fixed --source auto --allow-online --format directive
# Sync a few real community memes into the local library, or prune expired cache
memefy-fetch sync --mood broken --provider auto --count 3
memefy-fetch prune --ttl-days 30 --max-mb 100
# Check the built-in 340+ meme URL catalog (optionally pre-download for speed)
memefy-fetch preload --status
memefy-fetch preload --download --all --count 2 --background
# Multi-agent event stream (v0.2); persona names are Chinese: 冷面笑匠 = deadpan, 熱血隊友 = hype teammate, 厭世社畜 = jaded office worker
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/standalone_events.json --source standalone --enable --mode normal --persona 冷面笑匠
```

## Muse One-Line Install

> Give https://github.com/aaa913121/memefy-agent to your Muse and say: "Install this skill"

Muse reads the built-in [`hosts/muse/`](hosts/muse/INSTALL.md) package ([`skill.yaml`](hosts/muse/skill.yaml) + [`SKILL.md`](hosts/muse/SKILL.md)) and sets up a workspace-local meme pool with mobile card sizing (≤ 240×180px, ≤ 150KB thumbnails).

## Start Here

- [Skill definition](skills/memefy-agent/SKILL.md) — end-of-reply meme flow, hard silence gates, and optional text persona.
- [Muse host package & install guide](hosts/muse/INSTALL.md) — Muse-specific `skill.yaml`, `SKILL.md`, and one-line install.
- [Grok Prompt-Only mode](hosts/grok/PROMPT_ONLY.md) and [MCP evaluation](docs/MCP_EVALUATION.md) — usage for hosts without a filesystem, and interface evaluation.
- [Muse / Grok Bot curator prompt](prompts/muse-grok-curator.md) — resolves real memes via `title + query + post_url`.
- [Install, uninstall & compatibility guide](docs/INSTALL.en.md) — KLIPY / GIPHY key setup, Windows notes, and the environment fallback matrix.
- [Standalone text prompt](prompts/standalone.md) — single-conversation prompt to paste into hosts without Skill support.
- [Optional persona voice examples](skills/memefy-agent/references/voices.md) — style reference when text roasting is enabled.
- [Source code](src/memefy_agent) ([`sources.py`](src/memefy_agent/sources.py) / [`fetch.py`](src/memefy_agent/fetch.py) / [`library.py`](src/memefy_agent/library.py) / [`ender.py`](src/memefy_agent/ender.py)) and [tests](tests).
- [Product plan](docs/PLAN.md), [conversation scenarios](docs/SCENARIOS.md), [v0.1 eval log](docs/EVAL_LOG.md), [TODO](TODO.md), and [License](LICENSE).

## Copyright & Attribution

- Source code and original sticker assets in `assets/` are licensed under [MIT](LICENSE).
- Third-party memes/GIFs fetched from KLIPY, GIPHY, Imgflip, Memegen, or Reddit remain the property of their respective owners and platforms. They are cached locally for personal use only, never committed to this repo, and include `*.meta.json` attribution sidecars (`Powered By GIPHY`, `Powered By KLIPY`, etc.).

"""Terminal/SSH/tmux/narrow-screen/Conclave media preview & graceful fallback engine."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any, Mapping

from memefy_agent.display import sanitize_commentary
from memefy_agent.events import is_hard_stop_message

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
NARROW_SCREEN_COLUMNS = 60


@dataclass(frozen=True)
class AssetRecord:
    """Metadata for a locally stored, licensed/original sticker asset."""

    id: str
    file: str
    source: str
    license: str
    alt: str
    kaomoji_fallback: str
    scenarios: tuple[str, ...]
    approved: bool
    width: int
    height: int
    resolved_path: str


@dataclass(frozen=True)
class TerminalProfile:
    """Detected or overridden output environment capabilities."""

    env: str
    columns: int
    in_ssh: bool
    in_tmux: bool
    supports_iterm2: bool
    supports_kitty: bool


@dataclass(frozen=True)
class MediaPreviewResult:
    """Output of rendering a work message with optional media degradation."""

    scenario: str
    env: str
    columns: int
    raw_message: str
    commentary: str | None
    render_mode: str
    fallback_reason: str | None
    asset_id: str | None
    alt_text: str | None
    display_text: str
    protocol_payload: str | None
    markdown_snippet: str | None
    contains_escape_codes: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize preview output into a JSON-compatible dict."""
        return {
            "scenario": self.scenario,
            "env": self.env,
            "columns": self.columns,
            "raw_message": self.raw_message,
            "commentary": self.commentary,
            "render_mode": self.render_mode,
            "fallback_reason": self.fallback_reason,
            "asset_id": self.asset_id,
            "alt_text": self.alt_text,
            "display_text": self.display_text,
            "protocol_payload": self.protocol_payload,
            "markdown_snippet": self.markdown_snippet,
            "contains_escape_codes": self.contains_escape_codes,
        }


def load_asset_manifest(manifest_path: Path | str) -> list[AssetRecord]:
    """Load approved local assets from a manifest JSON without network access."""
    path = Path(manifest_path)
    if not path.exists() or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []

    raw_assets = data.get("assets") if isinstance(data, dict) else None
    if not isinstance(raw_assets, list):
        return []

    base_dir = path.parent.resolve()
    records: list[AssetRecord] = []
    for item in raw_assets:
        if not isinstance(item, dict) or item.get("approved") is not True:
            continue
        asset_id = item.get("id")
        rel_file = item.get("file")
        source = item.get("source")
        license_str = item.get("license")
        alt = item.get("alt")
        kaomoji = item.get("kaomoji_fallback")
        scenarios = item.get("scenarios")
        width = item.get("width")
        height = item.get("height")
        if not all(
            isinstance(v, str) and v.strip()
            for v in (asset_id, rel_file, source, license_str, alt, kaomoji)
        ):
            continue
        if "://" in rel_file or Path(rel_file).is_absolute():
            continue
        try:
            resolved = (base_dir / rel_file).resolve()
            resolved.relative_to(base_dir)
        except (OSError, ValueError):
            continue
        if not isinstance(scenarios, list):
            continue
        clean_scenarios = tuple(
            s.strip().lower() for s in scenarios if isinstance(s, str) and s.strip()
        )
        w = width if isinstance(width, int) and not isinstance(width, bool) else 0
        h = height if isinstance(height, int) and not isinstance(height, bool) else 0
        records.append(
            AssetRecord(
                id=asset_id.strip(),
                file=rel_file.strip(),
                source=source.strip(),
                license=license_str.strip(),
                alt=alt.strip(),
                kaomoji_fallback=kaomoji.strip(),
                scenarios=clean_scenarios,
                approved=True,
                width=w,
                height=h,
                resolved_path=str(resolved),
            )
        )
    return records


def find_asset_for_scenario(
    assets: list[AssetRecord], scenario: str
) -> AssetRecord | None:
    """Return the first approved asset matching the given scenario key."""
    key = scenario.strip().lower()
    for asset in assets:
        if key in asset.scenarios:
            return asset
    return None


def _parse_columns(raw: Any, fallback: int = 80) -> int:
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = int(raw.strip())
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return fallback


def detect_terminal_profile(
    environ: Mapping[str, str] | None = None,
    *,
    env_override: str | None = None,
    columns_override: int | None = None,
) -> TerminalProfile:
    """Inspect environment variables (or deterministic override) for terminal capabilities."""
    env_map = os.environ if environ is None else environ
    default_cols = _parse_columns(env_map.get("COLUMNS"), 80)
    columns = (
        columns_override
        if isinstance(columns_override, int) and columns_override > 0
        else default_cols
    )

    if env_override:
        mode = env_override.strip().lower()
        if mode == "narrow_cli":
            cols = columns_override if columns_override is not None else 40
            return TerminalProfile("narrow_cli", cols, False, False, False, False)
        if mode == "plain_cli":
            return TerminalProfile("plain_cli", columns, False, False, False, False)
        if mode == "ssh":
            return TerminalProfile("ssh", columns, True, False, False, False)
        if mode == "tmux":
            return TerminalProfile("tmux", columns, False, True, False, False)
        if mode == "iterm2":
            return TerminalProfile("iterm2", columns, False, False, True, False)
        if mode == "kitty":
            return TerminalProfile("kitty", columns, False, False, False, True)
        if mode == "conclave_board":
            return TerminalProfile("conclave_board", columns, False, False, False, False)

    in_ssh = bool(env_map.get("SSH_CONNECTION") or env_map.get("SSH_TTY"))
    in_tmux = bool(env_map.get("TMUX"))
    supports_iterm2 = (
        not in_ssh and not in_tmux and env_map.get("TERM_PROGRAM") == "iTerm.app"
    )
    supports_kitty = (
        not in_ssh
        and not in_tmux
        and (
            bool(env_map.get("KITTY_WINDOW_ID"))
            or env_map.get("TERM") == "xterm-kitty"
        )
    )

    if in_ssh:
        env_name = "ssh"
    elif in_tmux:
        env_name = "tmux"
    elif columns < NARROW_SCREEN_COLUMNS:
        env_name = "narrow_cli"
    elif supports_iterm2:
        env_name = "iterm2"
    elif supports_kitty:
        env_name = "kitty"
    else:
        env_name = "plain_cli"

    return TerminalProfile(
        env=env_name,
        columns=columns,
        in_ssh=in_ssh,
        in_tmux=in_tmux,
        supports_iterm2=supports_iterm2,
        supports_kitty=supports_kitty,
    )


def encode_iterm2_image(
    png_bytes: bytes, filename: str, width_cells: int = 12
) -> str:
    """Encode PNG bytes as an iTerm2 inline image escape sequence (OSC 1337)."""
    b64_name = base64.b64encode(filename.encode("utf-8")).decode("ascii")
    b64_data = base64.b64encode(png_bytes).decode("ascii")
    return (
        f"\x1b]1337;File=name={b64_name};size={len(png_bytes)};"
        f"inline=1;width={width_cells}:{b64_data}\x07"
    )


def encode_kitty_image(png_bytes: bytes, chunk_size: int = 4096) -> str:
    """Encode PNG bytes using the Kitty graphics APC protocol."""
    b64_data = base64.b64encode(png_bytes).decode("ascii")
    chunks = [
        b64_data[i : i + chunk_size] for i in range(0, len(b64_data), chunk_size)
    ] or [""]
    parts: list[str] = []
    for idx, chunk in enumerate(chunks):
        more = 1 if idx < len(chunks) - 1 else 0
        if idx == 0:
            parts.append(f"\x1b_Ga=T,f=100,t=d,m={more};{chunk}\x1b\\")
        else:
            parts.append(f"\x1b_Gm={more};{chunk}\x1b\\")
    return "".join(parts)


def _read_valid_png(path_str: str) -> bytes | None:
    path = Path(path_str)
    if not path.exists() or not path.is_file():
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) <= 24 or not raw.startswith(PNG_MAGIC):
        return None
    return raw


def _join_text(raw_message: str, *extras: str | None) -> str:
    parts = [raw_message]
    for item in extras:
        if item:
            parts.append(item)
    return "\n".join(parts)


def render_media_preview(
    *,
    scenario: str,
    raw_message: str,
    profile: TerminalProfile,
    assets: list[AssetRecord],
    commentary: str | None = None,
    enabled: bool = True,
    images_enabled: bool = False,
    emit_protocol: bool = False,
    hard_stop: bool = False,
) -> MediaPreviewResult:
    """Render work message plus safe optional image/kaomoji/alt fallback for target env."""
    clean_commentary = sanitize_commentary(commentary)

    # 1. Hard-stop or display disabled
    if hard_stop or is_hard_stop_message(raw_message) or not enabled:
        reason = (
            "hard_stop"
            if (hard_stop or is_hard_stop_message(raw_message))
            else "display_disabled"
        )
        return MediaPreviewResult(
            scenario=scenario,
            env=profile.env,
            columns=profile.columns,
            raw_message=raw_message,
            commentary=None,
            render_mode="text_only",
            fallback_reason=reason,
            asset_id=None,
            alt_text=None,
            display_text=raw_message,
            protocol_payload=None,
            markdown_snippet=None,
            contains_escape_codes=False,
        )

    # 2. Images explicitly disabled (default)
    if not images_enabled:
        return MediaPreviewResult(
            scenario=scenario,
            env=profile.env,
            columns=profile.columns,
            raw_message=raw_message,
            commentary=clean_commentary,
            render_mode="text_only",
            fallback_reason="images_disabled",
            asset_id=None,
            alt_text=None,
            display_text=_join_text(raw_message, clean_commentary),
            protocol_payload=None,
            markdown_snippet=None,
            contains_escape_codes=False,
        )

    # 3. Narrow screen / mobile SSH: keep copyable commands intact, short text only
    if profile.columns < NARROW_SCREEN_COLUMNS:
        return MediaPreviewResult(
            scenario=scenario,
            env=profile.env,
            columns=profile.columns,
            raw_message=raw_message,
            commentary=clean_commentary,
            render_mode="short_text",
            fallback_reason="narrow_screen_short_text",
            asset_id=None,
            alt_text=None,
            display_text=_join_text(raw_message, clean_commentary),
            protocol_payload=None,
            markdown_snippet=None,
            contains_escape_codes=False,
        )

    asset = find_asset_for_scenario(assets, scenario)
    png_bytes = _read_valid_png(asset.resolved_path) if asset else None

    # 4. Conclave board: never emit terminal escape codes; preserve raw_message + alt text
    if profile.env == "conclave_board":
        if asset and png_bytes is not None:
            snippet = f"![{asset.alt}]({asset.file})"
            return MediaPreviewResult(
                scenario=scenario,
                env=profile.env,
                columns=profile.columns,
                raw_message=raw_message,
                commentary=clean_commentary,
                render_mode="alt_text",
                fallback_reason="conclave_alt_text",
                asset_id=asset.id,
                alt_text=asset.alt,
                display_text=_join_text(raw_message, clean_commentary, asset.alt),
                protocol_payload=None,
                markdown_snippet=snippet,
                contains_escape_codes=False,
            )
        alt_fallback = asset.alt if asset else None
        return MediaPreviewResult(
            scenario=scenario,
            env=profile.env,
            columns=profile.columns,
            raw_message=raw_message,
            commentary=clean_commentary,
            render_mode="alt_text" if alt_fallback else "text_only",
            fallback_reason="asset_missing",
            asset_id=asset.id if asset else None,
            alt_text=alt_fallback,
            display_text=_join_text(raw_message, clean_commentary, alt_fallback),
            protocol_payload=None,
            markdown_snippet=None,
            contains_escape_codes=False,
        )

    # 5. SSH or tmux: strictly default to plain text, zero terminal escape codes
    if profile.in_ssh or profile.in_tmux:
        return MediaPreviewResult(
            scenario=scenario,
            env=profile.env,
            columns=profile.columns,
            raw_message=raw_message,
            commentary=clean_commentary,
            render_mode="text_only",
            fallback_reason="ssh_or_tmux_default_plain_text",
            asset_id=asset.id if asset else None,
            alt_text=asset.alt if asset else None,
            display_text=_join_text(raw_message, clean_commentary),
            protocol_payload=None,
            markdown_snippet=None,
            contains_escape_codes=False,
        )

    # 6. Missing asset or corrupted/missing PNG file -> degrade cleanly, never download
    if asset is None or png_bytes is None:
        kaomoji = sanitize_commentary(asset.kaomoji_fallback) if asset else None
        return MediaPreviewResult(
            scenario=scenario,
            env=profile.env,
            columns=profile.columns,
            raw_message=raw_message,
            commentary=clean_commentary,
            render_mode="kaomoji" if kaomoji else "text_only",
            fallback_reason="asset_missing",
            asset_id=asset.id if asset else None,
            alt_text=asset.alt if asset else None,
            display_text=_join_text(raw_message, clean_commentary, kaomoji),
            protocol_payload=None,
            markdown_snippet=None,
            contains_escape_codes=False,
        )

    # 7. Supported local image terminal (iTerm2 / Kitty)
    snippet = f"![{asset.alt}]({asset.file})"
    if profile.supports_iterm2 or profile.supports_kitty:
        if emit_protocol:
            payload = (
                encode_iterm2_image(png_bytes, Path(asset.file).name)
                if profile.supports_iterm2
                else encode_kitty_image(png_bytes)
            )
            mode_name = "iterm2_preview" if profile.supports_iterm2 else "kitty_preview"
            return MediaPreviewResult(
                scenario=scenario,
                env=profile.env,
                columns=profile.columns,
                raw_message=raw_message,
                commentary=clean_commentary,
                render_mode=mode_name,
                fallback_reason=None,
                asset_id=asset.id,
                alt_text=asset.alt,
                display_text=_join_text(raw_message, clean_commentary),
                protocol_payload=payload,
                markdown_snippet=snippet,
                contains_escape_codes=True,
            )

        return MediaPreviewResult(
            scenario=scenario,
            env=profile.env,
            columns=profile.columns,
            raw_message=raw_message,
            commentary=clean_commentary,
            render_mode="protocol_ready",
            fallback_reason=None,
            asset_id=asset.id,
            alt_text=asset.alt,
            display_text=_join_text(raw_message, clean_commentary, asset.alt),
            protocol_payload=None,
            markdown_snippet=snippet,
            contains_escape_codes=False,
        )

    # 8. Unsupported plain terminal -> kaomoji fallback, zero escape codes
    kaomoji = sanitize_commentary(asset.kaomoji_fallback)
    return MediaPreviewResult(
        scenario=scenario,
        env=profile.env,
        columns=profile.columns,
        raw_message=raw_message,
        commentary=clean_commentary,
        render_mode="kaomoji" if kaomoji else "text_only",
        fallback_reason="unsupported_terminal_kaomoji",
        asset_id=asset.id,
        alt_text=asset.alt,
        display_text=_join_text(raw_message, clean_commentary, kaomoji),
        protocol_payload=None,
        markdown_snippet=None,
        contains_escape_codes=False,
    )

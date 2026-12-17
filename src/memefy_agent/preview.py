"""Standalone CLI preview command for memefy-agent v0.3 media & terminal fallback."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from memefy_agent.media import (
    detect_terminal_profile,
    load_asset_manifest,
    render_media_preview,
)

DEFAULT_SCENARIO_MESSAGES: dict[str, tuple[str, str]] = {
    "fix_passed": (
        "已修復讀檔後金幣翻倍。回歸測試 8/8 通過，手機尚未測試。",
        "央行可以鬆口氣了。",
    ),
    "test_failed": (
        "角色死亡後仍能揮刀，已重現 3 次。",
        "死後的出勤率倒是很穩定。",
    ),
    "handoff_delivered": (
        "交接單已送達給 QA，尚未有領取紀錄。",
        "交接單已放在桌上，等待對方簽收。",
    ),
    "handoff_claimed": (
        "QA 已領取交接單並開始驗收。",
        "對方終於領走交接單，流程接上軌道了。",
    ),
    "blocked": (
        "收件人: @backend-lead | 狀態: [blocked] | 內容: 第三方沙盒 API 回傳 503，等待恢復。",
        "今天的進度先交給對方的伺服器狀態頁決定了。",
    ),
}

DEFAULT_MANIFEST = Path(__file__).resolve().parents[2] / "assets" / "manifest.json"


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for standalone terminal preview."""
    parser = argparse.ArgumentParser(
        prog="memefy-agent-preview",
        description="Preview v0.3 original stickers and terminal/SSH/tmux fallback behavior.",
    )
    parser.add_argument(
        "--scenario",
        choices=sorted(DEFAULT_SCENARIO_MESSAGES),
        default="fix_passed",
        help="Synthetic work scenario to preview (default: fix_passed).",
    )
    parser.add_argument(
        "--env",
        choices=(
            "plain_cli",
            "narrow_cli",
            "ssh",
            "tmux",
            "iterm2",
            "kitty",
            "conclave_board",
        ),
        default=None,
        help="Override terminal environment instead of auto-detecting.",
    )
    parser.add_argument(
        "--columns",
        type=int,
        default=None,
        help="Override terminal width in columns.",
    )
    parser.add_argument(
        "--images",
        action="store_true",
        help="Explicitly enable image/sticker preview (default: off).",
    )
    parser.add_argument(
        "--emit-protocol",
        action="store_true",
        help="Emit raw iTerm2/Kitty escape sequences when supported locally.",
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST),
        help="Path to assets/manifest.json.",
    )
    parser.add_argument(
        "--message",
        default=None,
        help="Optional custom work message instead of the built-in synthetic sample.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json", "markdown"),
        default="text",
        help="Output format (default: text).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute the standalone preview CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    default_msg, default_comment = DEFAULT_SCENARIO_MESSAGES[args.scenario]
    raw_message = args.message if args.message is not None else default_msg
    commentary = default_comment if args.message is None else None

    profile = detect_terminal_profile(
        env_override=args.env, columns_override=args.columns
    )
    assets = load_asset_manifest(args.manifest)
    result = render_media_preview(
        scenario=args.scenario,
        raw_message=raw_message,
        profile=profile,
        assets=assets,
        commentary=commentary,
        enabled=True,
        images_enabled=args.images,
        emit_protocol=args.emit_protocol,
    )

    if args.format == "json":
        sys.stdout.write(json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n")
        return 0

    if args.format == "markdown":
        parts = [result.raw_message]
        if result.commentary:
            parts.append(result.commentary)
        if result.markdown_snippet:
            parts.append(result.markdown_snippet)
        sys.stdout.write("\n".join(parts) + "\n")
        return 0

    sys.stdout.write(result.display_text + "\n")
    if args.emit_protocol and result.protocol_payload:
        sys.stdout.write(result.protocol_payload + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

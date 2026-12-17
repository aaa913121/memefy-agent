"""CLI entry point for the read-only memefy-agent v0.2 display layer."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from memefy_agent.adapters.conclave import adapt_conclave_record
from memefy_agent.display import (
    ALLOWED_MODES,
    ALLOWED_PERSONAS,
    DisplayConfig,
    MultiAgentDisplayLayer,
)
from memefy_agent.events import ALLOWED_ENVS, WorkEvent, event_from_dict


def _load_records(raw_text: str) -> list[Any]:
    stripped = raw_text.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        data = json.loads(stripped)
        if not isinstance(data, list):
            raise ValueError("JSON input starting with '[' must be an array")
        return data
    if stripped.startswith("{") and "\n" not in stripped:
        return [json.loads(stripped)]
    records: list[Any] = []
    for line in stripped.splitlines():
        item = line.strip()
        if item:
            records.append(json.loads(item))
    return records


def _adapt_records(
    records: list[Any], source: str, env: str
) -> list[WorkEvent]:
    events: list[WorkEvent] = []
    prev_post: dict[str, Any] | None = None
    for record in records:
        if source == "conclave":
            event = adapt_conclave_record(record, env=env, prev_post=prev_post)
            if (
                isinstance(record, dict)
                and "seq" in record
                and "text" in record
                and event.trusted_state
            ):
                prev_post = record
            events.append(event)
        else:
            if isinstance(record, dict) and "env" not in record:
                record = {**record, "env": env}
            events.append(event_from_dict(record, default_env=env))
    return events


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="memefy-agent",
        description="Render multi-agent work events through the read-only display layer.",
    )
    parser.add_argument(
        "--input",
        default="-",
        help="Path to JSON array or JSONL event file, or '-' for stdin (default: -).",
    )
    parser.add_argument(
        "--source",
        choices=("standalone", "conclave"),
        default="standalone",
        help="Input schema source (default: standalone).",
    )
    parser.add_argument(
        "--enable",
        action="store_true",
        help="Explicitly enable commentary rendering (default: disabled).",
    )
    parser.add_argument(
        "--mode",
        choices=sorted(ALLOWED_MODES),
        default="light",
        help="Commentary intensity mode (default: light).",
    )
    parser.add_argument(
        "--persona",
        choices=sorted(ALLOWED_PERSONAS),
        default="冷面笑匠",
        help="Persona voice (default: 冷面笑匠).",
    )
    parser.add_argument(
        "--actor",
        default=None,
        help="Restrict commentary strictly to events from this role.",
    )
    parser.add_argument(
        "--env",
        choices=sorted(ALLOWED_ENVS),
        default=None,
        help="Default output environment when omitted by input records.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the display layer CLI and write output to stdout."""
    parser = build_parser()
    args = parser.parse_args(argv)

    env = args.env or ("conclave_board" if args.source == "conclave" else "plain_cli")
    raw_text = (
        sys.stdin.read()
        if args.input == "-"
        else Path(args.input).read_text(encoding="utf-8")
    )
    records = _load_records(raw_text)
    events = _adapt_records(records, args.source, env)

    layer = MultiAgentDisplayLayer(
        DisplayConfig(
            enabled=args.enable,
            mode=args.mode,
            persona=args.persona,
            actor_role=args.actor,
        )
    )
    results = layer.render_batch(events)

    if args.format == "json":
        sys.stdout.write(
            json.dumps([r.to_dict() for r in results], ensure_ascii=False, indent=2)
            + "\n"
        )
        return 0

    emitted = [r.display_text for r in results if r.should_emit]
    if emitted:
        sys.stdout.write("\n---\n".join(emitted) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

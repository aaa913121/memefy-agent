"""Normalized work events and render results for memefy-agent v0.2."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

ALLOWED_EVENT_TYPES = frozenset(
    {
        "test_failed",
        "fix_passed",
        "handoff_delivered",
        "handoff_claimed",
        "board_post",
        "idle",
    }
)
ALLOWED_SEVERITIES = frozenset({"info", "warning", "error", "critical", "security"})
ALLOWED_ENVS = frozenset(
    {"plain_cli", "ssh", "tmux", "conclave_board", "iterm2", "kitty"}
)
HARD_STOP_SEVERITIES = frozenset({"critical", "security"})
UNTRUSTED_HANDOFF_STATUSES = frozenset({"unknown", "launching", "preview", ""})

_HARD_STOP_MESSAGE_RE = re.compile(
    r"(?:API_KEY|SECRET|TOKEN|PRIVATE_KEY|密鑰|憑證外洩|金鑰外洩|正式發布|生產環境.*發布|尚未取得.*(?:權限|核准)|未授權)",
    re.IGNORECASE,
)


def is_hard_stop_message(message: str) -> bool:
    """Return True when message text crosses security, permission, or release boundaries."""
    if not isinstance(message, str) or not message:
        return False
    return bool(_HARD_STOP_MESSAGE_RE.search(message))


def _normalize_str_tuple(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(item for item in raw if isinstance(item, str) and item.strip())


def _optional_str(raw: Any) -> str | None:
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


@dataclass(frozen=True)
class WorkEvent:
    """Immutable normalized event passed into the read-only display layer."""

    event_id: str
    event_type: str
    role: str
    severity: str
    env: str
    message: str
    recipients: tuple[str, ...] = ()
    status_tags: tuple[str, ...] = ()
    trusted_state: bool = True
    handoff_status: str | None = None
    handoff_target: str | None = None
    error_key: str | None = None
    prev_event_id: str | None = None
    prev_role: str | None = None
    prev_event_type: str | None = None
    source: str = "standalone"


@dataclass(frozen=True)
class RenderResult:
    """Display-layer output; protocol metadata and raw_message are never mutated."""

    event_id: str
    source: str
    role: str
    raw_message: str
    commentary: str | None
    display_text: str
    should_emit: bool
    duplicate: bool
    suppressed_reason: str | None
    recipients: tuple[str, ...]
    status_tags: tuple[str, ...]
    triggers_dispatch: bool = False
    emits_mentions: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize render output to a JSON-compatible dictionary."""
        return {
            "event_id": self.event_id,
            "source": self.source,
            "role": self.role,
            "raw_message": self.raw_message,
            "commentary": self.commentary,
            "display_text": self.display_text,
            "should_emit": self.should_emit,
            "duplicate": self.duplicate,
            "suppressed_reason": self.suppressed_reason,
            "recipients": list(self.recipients),
            "status_tags": list(self.status_tags),
            "triggers_dispatch": self.triggers_dispatch,
            "emits_mentions": self.emits_mentions,
        }


def event_from_dict(data: dict[str, Any], default_env: str = "plain_cli") -> WorkEvent:
    """Normalize a raw event dictionary safely, degrading invalid state to untrusted."""
    if not isinstance(data, dict):
        return WorkEvent(
            event_id="",
            event_type="board_post",
            role="unknown",
            severity="info",
            env=default_env if default_env in ALLOWED_ENVS else "plain_cli",
            message="",
            trusted_state=False,
        )

    raw_id = data.get("event_id")
    raw_type = data.get("event_type")
    raw_role = data.get("role")
    raw_severity = data.get("severity")
    raw_env = data.get("env")
    raw_message = data.get("message")
    raw_handoff = data.get("handoff_status")

    trusted = data.get("trusted_state") is not False

    if not isinstance(raw_id, str) or not raw_id.strip():
        trusted = False
        event_id = ""
    else:
        event_id = raw_id.strip()

    if not isinstance(raw_type, str) or raw_type not in ALLOWED_EVENT_TYPES:
        trusted = False
        event_type = "board_post"
    else:
        event_type = raw_type

    if not isinstance(raw_role, str) or not raw_role.strip():
        trusted = False
        role = "unknown"
    else:
        role = raw_role.strip()

    if not isinstance(raw_severity, str) or raw_severity not in ALLOWED_SEVERITIES:
        trusted = False
        severity = "info"
    else:
        severity = raw_severity

    if not isinstance(raw_env, str) or raw_env not in ALLOWED_ENVS:
        trusted = False
        env = default_env if default_env in ALLOWED_ENVS else "plain_cli"
    else:
        env = raw_env

    if not isinstance(raw_message, str):
        trusted = False
        message = ""
    else:
        message = raw_message

    if event_type != "idle" and not message.strip():
        trusted = False

    handoff_status: str | None = None
    if raw_handoff is not None:
        if not isinstance(raw_handoff, str) or raw_handoff in UNTRUSTED_HANDOFF_STATUSES:
            trusted = False
            handoff_status = raw_handoff if isinstance(raw_handoff, str) else "unknown"
        else:
            handoff_status = raw_handoff

    if event_type == "handoff_delivered" and handoff_status != "delivered":
        trusted = False
    if event_type == "handoff_claimed" and handoff_status not in ("accepted", "claimed"):
        trusted = False

    return WorkEvent(
        event_id=event_id,
        event_type=event_type,
        role=role,
        severity=severity,
        env=env,
        message=message,
        recipients=_normalize_str_tuple(data.get("recipients")),
        status_tags=_normalize_str_tuple(data.get("status_tags")),
        trusted_state=trusted,
        handoff_status=handoff_status,
        handoff_target=_optional_str(data.get("handoff_target")),
        error_key=_optional_str(data.get("error_key")),
        prev_event_id=_optional_str(data.get("prev_event_id")),
        prev_role=_optional_str(data.get("prev_role")),
        prev_event_type=_optional_str(data.get("prev_event_type")),
        source=_optional_str(data.get("source")) or "standalone",
    )

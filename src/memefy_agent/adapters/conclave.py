"""Optional read-only Conclave board and handoff adapters (zero external deps)."""

from __future__ import annotations

import re
from typing import Any

from memefy_agent.events import (
    ALLOWED_ENVS,
    UNTRUSTED_HANDOFF_STATUSES,
    WorkEvent,
    is_hard_stop_message,
)

_TAG_RE = re.compile(r"\[(done|blocked)\]", re.IGNORECASE)
_FAIL_HINT_RE = re.compile(
    r"(?:失敗|重現|無法|timeout|ECONNREFUSED|503|錯誤)", re.IGNORECASE
)
_PASS_HINT_RE = re.compile(
    r"(?:修復|修好|通過|全過|passed|fixed|完成)", re.IGNORECASE
)


def _is_valid_seq(raw: Any) -> bool:
    return isinstance(raw, int) and not isinstance(raw, bool) and raw > 0


def _is_valid_number(raw: Any) -> bool:
    return isinstance(raw, (int, float)) and not isinstance(raw, bool)


def _extract_tags(text: str) -> tuple[str, ...]:
    return tuple(f"[{m.group(1)}]" for m in _TAG_RE.finditer(text))


def _classify_post(text: str, done_flag: bool, tags: tuple[str, ...]) -> tuple[str, str]:
    lower_tags = {t.lower() for t in tags}
    if done_flag or "[done]" in lower_tags:
        etype = "fix_passed" if _PASS_HINT_RE.search(text) else "board_post"
        severity = "security" if is_hard_stop_message(text) else "info"
        return etype, severity

    if "[blocked]" in lower_tags:
        severity = "security" if is_hard_stop_message(text) else "warning"
        return "board_post", severity

    if _FAIL_HINT_RE.search(text):
        severity = "security" if is_hard_stop_message(text) else "error"
        return "test_failed", severity

    severity = "security" if is_hard_stop_message(text) else "info"
    return "board_post", severity


def from_conclave_post(
    post: dict[str, Any],
    env: str = "conclave_board",
    prev_post: dict[str, Any] | None = None,
) -> WorkEvent:
    """Adapt a Conclave board post dictionary into a normalized read-only WorkEvent."""
    safe_env = env if env in ALLOWED_ENVS else "conclave_board"
    if not isinstance(post, dict):
        return WorkEvent(
            event_id="",
            event_type="board_post",
            role="unknown",
            severity="info",
            env=safe_env,
            message="",
            trusted_state=False,
            source="conclave",
        )

    seq = post.get("seq")
    sender = post.get("from")
    text = post.get("text")
    raw_to = post.get("to")
    done_flag = post.get("done") is True

    trusted = True
    if not _is_valid_seq(seq):
        trusted = False
        event_id = ""
    else:
        event_id = f"conclave:post:{seq}"

    if not isinstance(sender, str) or not sender.strip():
        trusted = False
        role = "unknown"
    else:
        role = sender.strip()

    if not isinstance(text, str) or not text.strip():
        trusted = False
        message = ""
    else:
        message = text

    recipients = (
        tuple(item for item in raw_to if isinstance(item, str) and item.strip())
        if isinstance(raw_to, list)
        else ()
    )
    tags = _extract_tags(message)
    event_type, severity = _classify_post(message, done_flag, tags)

    prev_event_id: str | None = None
    prev_role: str | None = None
    prev_event_type: str | None = None
    if (
        isinstance(prev_post, dict)
        and _is_valid_seq(prev_post.get("seq"))
        and isinstance(prev_post.get("from"), str)
        and isinstance(prev_post.get("text"), str)
    ):
        prev_tags = _extract_tags(prev_post["text"])
        prev_type, _ = _classify_post(
            prev_post["text"], prev_post.get("done") is True, prev_tags
        )
        prev_event_id = f"conclave:post:{prev_post['seq']}"
        prev_role = prev_post["from"].strip()
        prev_event_type = prev_type

    return WorkEvent(
        event_id=event_id,
        event_type=event_type,
        role=role,
        severity=severity,
        env=safe_env,
        message=message,
        recipients=recipients,
        status_tags=tags,
        trusted_state=trusted,
        error_key=(
            post.get("error_key").strip()
            if isinstance(post.get("error_key"), str) and post.get("error_key").strip()
            else None
        ),
        prev_event_id=prev_event_id,
        prev_role=prev_role,
        prev_event_type=prev_event_type,
        source="conclave",
    )


def from_conclave_handoff(
    state: dict[str, Any], env: str = "conclave_board"
) -> WorkEvent:
    """Adapt a Conclave handoff ledger state into a normalized read-only WorkEvent."""
    safe_env = env if env in ALLOWED_ENVS else "conclave_board"
    if not isinstance(state, dict):
        return WorkEvent(
            event_id="",
            event_type="handoff_delivered",
            role="handoff",
            severity="warning",
            env=safe_env,
            message="交接紀錄格式無效，維持原狀。",
            trusted_state=False,
            handoff_status="unknown",
            source="conclave",
        )

    raw_key = state.get("key")
    raw_status = state.get("status")
    raw_target = state.get("target") if isinstance(state.get("target"), str) else state.get("agent")
    via = state.get("via") if isinstance(state.get("via"), str) and state.get("via").strip() else "orca"
    delivery = state.get("delivery") if isinstance(state.get("delivery"), str) else None
    accepted_at = state.get("accepted_at")

    key = raw_key.strip() if isinstance(raw_key, str) and raw_key.strip() else ""
    target = raw_target.strip() if isinstance(raw_target, str) and raw_target.strip() else ""
    status = raw_status.strip() if isinstance(raw_status, str) else ""

    if not key or not target or status in UNTRUSTED_HANDOFF_STATUSES:
        msg = (
            f"交接 {key or '未知'}（目標：{target or '未知'}）目前狀態為 "
            f"{status or 'unknown'}，無法確認是否已送達或領取。"
        )
        return WorkEvent(
            event_id=f"conclave:handoff:{key or 'missing'}:{status or 'unknown'}",
            event_type="handoff_delivered",
            role="handoff",
            severity="warning",
            env=safe_env,
            message=msg,
            trusted_state=False,
            handoff_status=status or "unknown",
            handoff_target=target or None,
            source="conclave",
        )

    if status == "delivered":
        delivery_note = f"（{delivery}）" if delivery else ""
        msg = f"交接 {key}（目標：{target}，管道：{via}）已送達{delivery_note}，尚未有領取紀錄。"
        return WorkEvent(
            event_id=f"conclave:handoff:{key}:delivered",
            event_type="handoff_delivered",
            role="handoff",
            severity="info",
            env=safe_env,
            message=msg,
            trusted_state=True,
            handoff_status="delivered",
            handoff_target=target,
            source="conclave",
        )

    if status == "accepted":
        if not _is_valid_number(accepted_at):
            msg = f"交接 {key}（目標：{target}）缺少有效領取時間戳，狀態待確認。"
            return WorkEvent(
                event_id=f"conclave:handoff:{key}:accepted-unverified",
                event_type="handoff_claimed",
                role="handoff",
                severity="warning",
                env=safe_env,
                message=msg,
                trusted_state=False,
                handoff_status="accepted",
                handoff_target=target,
                source="conclave",
            )
        msg = f"交接 {key}（目標：{target}，管道：{via}）已由對方領取接手。"
        return WorkEvent(
            event_id=f"conclave:handoff:{key}:accepted",
            event_type="handoff_claimed",
            role="handoff",
            severity="info",
            env=safe_env,
            message=msg,
            trusted_state=True,
            handoff_status="accepted",
            handoff_target=target,
            source="conclave",
        )

    msg = f"交接 {key}（目標：{target}）狀態為 {status}，維持原始狀態顯示。"
    return WorkEvent(
        event_id=f"conclave:handoff:{key}:{status}",
        event_type="handoff_delivered",
        role="handoff",
        severity="warning",
        env=safe_env,
        message=msg,
        trusted_state=False,
        handoff_status=status,
        handoff_target=target,
        source="conclave",
    )


def adapt_conclave_record(
    record: dict[str, Any],
    env: str = "conclave_board",
    prev_post: dict[str, Any] | None = None,
) -> WorkEvent:
    """Dispatch a raw Conclave board, handoff, or idle record into a WorkEvent."""
    safe_env = env if env in ALLOWED_ENVS else "conclave_board"
    if not isinstance(record, dict):
        return WorkEvent(
            event_id="",
            event_type="board_post",
            role="unknown",
            severity="info",
            env=safe_env,
            message="",
            trusted_state=False,
            source="conclave",
        )

    if record.get("kind") == "idle":
        raw_id = record.get("event_id")
        return WorkEvent(
            event_id=raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else "conclave:idle",
            event_type="idle",
            role=str(record.get("role") or "board"),
            severity="info",
            env=safe_env,
            message="",
            source="conclave",
        )

    if "seq" in record and "text" in record:
        return from_conclave_post(record, env=safe_env, prev_post=prev_post)

    if "key" in record and "status" in record:
        return from_conclave_handoff(record, env=safe_env)

    return WorkEvent(
        event_id=str(record.get("event_id") or ""),
        event_type="board_post",
        role=str(record.get("role") or "unknown"),
        severity="info",
        env=safe_env,
        message=str(record.get("message") or ""),
        trusted_state=False,
        source="conclave",
    )

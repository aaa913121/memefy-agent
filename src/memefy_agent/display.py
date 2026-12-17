"""Read-only display-layer renderer for multi-agent work reports."""

from __future__ import annotations

from dataclasses import dataclass
import re

from memefy_agent.events import (
    HARD_STOP_SEVERITIES,
    RenderResult,
    WorkEvent,
    is_hard_stop_message,
)

ALLOWED_MODES = frozenset({"off", "light", "normal", "chaos"})
ALLOWED_PERSONAS = frozenset({"冷面笑匠", "熱血隊友", "厭世社畜"})
_LIGHT_ELIGIBLE_TYPES = frozenset({"fix_passed", "handoff_claimed"})

_MENTION_RE = re.compile(r"(?:^|[\s(（\[])@[a-zA-Z0-9_-]+")
_CONTROL_TAG_RE = re.compile(r"\[(done|blocked)\]", re.IGNORECASE)

_COMMENTARY_TABLE: dict[tuple[str, str], dict[str, str]] = {
    ("冷面笑匠", "fix_passed"): {
        "normal": "這顆 bug 的加班終於被合法終止了。",
        "chaos": "穩定到讓人懷疑是不是忘記按執行，但測試確實全過 (・_・)",
    },
    ("冷面笑匠", "test_failed"): {
        "normal": "重現率這麼穩定，至少在失敗這件事上表現很有紀律。",
        "chaos": "錯誤訊號準時打卡報到，從不遲到早退 (・_・)",
    },
    ("冷面笑匠", "handoff_delivered"): {
        "normal": "交接單已放在桌上，目前就等對方簽收。",
        "chaos": "交接包裹已送達玄關，裡面的人還沒來開門 (・_・)",
    },
    ("冷面笑匠", "handoff_claimed"): {
        "normal": "交接單終於有人領走，可以正式記上一筆已接手。",
        "chaos": "對方總算伸手領單了，接力賽差點變單人長跑 (・_・)",
    },
    ("冷面笑匠", "board_post"): {
        "normal": "看板多了一條新紀錄，至少進度條還在動。",
        "chaos": "進度條又往前挪了一小格，雖然速度很佛系 (・_・)",
    },
    ("熱血隊友", "fix_passed"): {
        "normal": "乾淨俐落拿下這一題，繼續往下一關推進！",
        "chaos": "綠燈亮整排就是痛快，這波節奏穩穩起飛！(ง •̀_•́)ง",
    },
    ("熱血隊友", "test_failed"): {
        "normal": "重現路徑抓到了就是好事，接下來照線索拆掉它！",
        "chaos": "問題主動露臉了，剛好一次把它鎖定帶走！(ง •̀_•́)ง",
    },
    ("熱血隊友", "handoff_delivered"): {
        "normal": "接力棒已經送到交接區了，就等對方伸手接下！",
        "chaos": "交接訊號已經亮燈送出，坐等隊友前來領單！(ง •̀_•́)ง",
    },
    ("熱血隊友", "handoff_claimed"): {
        "normal": "對方已經領單接手，協作節奏正式接上軌道！",
        "chaos": "順利接棒！雙人連線正式合流往前衝！(ง •̀_•́)ง",
    },
    ("熱血隊友", "board_post"): {
        "normal": "回報清楚到位，隊伍狀態持續保持透明！",
        "chaos": "看板資訊同步完成，大家步調齊起來了！(ง •̀_•́)ง",
    },
    ("厭世社畜", "fix_passed"): {
        "normal": "總算修過了，今天的額度沒有白白燃燒。",
        "chaos": "終於把坑填平了，可以暫時假裝一切都在掌控中 (›´ω`‹ )",
    },
    ("厭世社畜", "test_failed"): {
        "normal": "果然沒那麼快下班，先照錯誤線索繼續排查。",
        "chaos": "這條失敗記錄很敬業地又出現了，繼續上班吧 (›´ω`‹ )",
    },
    ("厭世社畜", "handoff_delivered"): {
        "normal": "交接已送達，在對方簽收前這顆球還算懸在空中。",
        "chaos": "紙條塞進對方信箱了，至於何時拆封隨緣 (›´ω`‹ )",
    },
    ("厭世社畜", "handoff_claimed"): {
        "normal": "交接單總算被領走了，至少不用自己抱著過夜。",
        "chaos": "謝天謝地有人領單了，打卡紀錄多了一分安穩 (›´ω`‹ )",
    },
    ("厭世社畜", "board_post"): {
        "normal": "看板進度又添一筆，先記下來免得等一下又忘。",
        "chaos": "該貼的回報都貼齊了，剩下來看老天爺跟伺服器臉色 (›´ω`‹ )",
    },
}

_CALLBACK_COMMENTARY: dict[str, dict[str, str]] = {
    "冷面笑匠": {
        "normal": "前一手剛回報的坑，總算在這一輪填平了。",
        "chaos": "上一棒剛開出來的線索，這輪剛好原路回收結案 (・_・)",
    },
    "熱血隊友": {
        "normal": "接到上一棒的錯誤線索後火速補上修復，這波配合漂亮！",
        "chaos": "剛報錯就接手修平，這波隊友接力太燃了！(ง •̀_•́)ง",
    },
    "厭世社畜": {
        "normal": "上一輪開出來的坑，這輪終於親手填起來了。",
        "chaos": "前腳報錯後腳填坑，至少這份加班沒有白做 (›´ω`‹ )",
    },
}


@dataclass(frozen=True)
class DisplayConfig:
    """Configuration for the read-only multi-agent display layer."""

    enabled: bool = False
    mode: str = "light"
    persona: str = "冷面笑匠"
    actor_role: str | None = None


def sanitize_commentary(text: str | None) -> str | None:
    """Ensure optional commentary contains no mentions, control tags, newlines, or ANSI escapes."""
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    if not cleaned:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None
    if _MENTION_RE.search(cleaned):
        return None
    if _CONTROL_TAG_RE.search(cleaned):
        return None
    return cleaned


def _has_done_tag(event: WorkEvent) -> bool:
    return any(tag.lower() == "[done]" for tag in event.status_tags)


def _select_commentary(persona: str, mode: str, event: WorkEvent) -> str | None:
    tier = "chaos" if mode == "chaos" else "normal"
    if (
        event.event_type == "fix_passed"
        and event.prev_event_id
        and event.prev_event_type == "test_failed"
        and event.prev_role
        and event.prev_role != event.role
    ):
        candidate = _CALLBACK_COMMENTARY.get(persona, {}).get(tier)
        if candidate:
            return sanitize_commentary(candidate)

    if event.event_type == "board_post" and any(
        tag.lower() == "[blocked]" for tag in event.status_tags
    ):
        blocked_lines = {
            "冷面笑匠": {
                "normal": "目前卡在外部條件，至少阻塞原因寫得很清楚。",
                "chaos": "進度正式進入排隊等別人綠燈的佛系狀態 (・_・)",
            },
            "熱血隊友": {
                "normal": "先把阻塞點標出來對齊，外部條件恢復就馬上續推！",
                "chaos": "先把路障插旗標好，等對面服務回來立刻衝線！(ง •̀_•́)ง",
            },
            "厭世社畜": {
                "normal": "今天的進度看來要先交給外部依賴的臉色決定了。",
                "chaos": "大家一起原地罰站等外部服務恢復中 (›´ω`‹ )",
            },
        }
        return sanitize_commentary(blocked_lines.get(persona, {}).get(tier))

    raw = _COMMENTARY_TABLE.get((persona, event.event_type), {}).get(tier)
    return sanitize_commentary(raw)


class MultiAgentDisplayLayer:
    """Stateless-board, in-memory-dedup display wrapper for multi-agent work events."""

    def __init__(self, config: DisplayConfig | None = None) -> None:
        self.config = config or DisplayConfig()
        self._seen_event_ids: set[str] = set()
        self._last_error_key_by_role: dict[str, str] = {}

    def _passthrough(
        self,
        event: WorkEvent,
        reason: str,
        *,
        should_emit: bool = True,
        duplicate: bool = False,
    ) -> RenderResult:
        return RenderResult(
            event_id=event.event_id,
            source=event.source,
            role=event.role,
            raw_message=event.message,
            commentary=None,
            display_text=event.message if should_emit else "",
            should_emit=should_emit,
            duplicate=duplicate,
            suppressed_reason=reason,
            recipients=event.recipients,
            status_tags=event.status_tags,
            triggers_dispatch=False,
            emits_mentions=False,
        )

    def render(self, event: WorkEvent) -> RenderResult:
        """Render a single normalized event without mutating payload or dispatching."""
        # 1. Idle / empty silence
        if event.event_type == "idle" or not event.message.strip():
            return self._passthrough(event, "no_work_event", should_emit=False)

        # 2. Deduplication (only non-empty IDs participate in dedup)
        has_valid_id = bool(event.event_id.strip())
        if has_valid_id:
            if event.event_id in self._seen_event_ids:
                return self._passthrough(
                    event,
                    "duplicate_event_id",
                    should_emit=False,
                    duplicate=True,
                )
            self._seen_event_ids.add(event.event_id)

        # 3. User toggle / mode off
        if (
            not self.config.enabled
            or self.config.mode == "off"
            or self.config.mode not in ALLOWED_MODES
            or self.config.persona not in ALLOWED_PERSONAS
        ):
            return self._passthrough(event, "display_disabled")

        # 4. Role boundary (each agent may only decorate its own events)
        if self.config.actor_role is not None and event.role != self.config.actor_role:
            return self._passthrough(event, "role_boundary_violation")

        # 5. Untrusted or missing metadata
        if not has_valid_id or not event.trusted_state:
            return self._passthrough(event, "untrusted_state")

        # 6. Hard-stop severity or message boundary
        if event.severity in HARD_STOP_SEVERITIES or is_hard_stop_message(event.message):
            return self._passthrough(event, "hard_stop")

        # 7. Handoff state fidelity guard
        if event.event_type == "handoff_delivered" and event.handoff_status != "delivered":
            return self._passthrough(event, "untrusted_handoff_state")
        if event.event_type == "handoff_claimed" and event.handoff_status not in (
            "accepted",
            "claimed",
        ):
            return self._passthrough(event, "untrusted_handoff_state")

        # 8. Repeat-error suppression (resets on fix_passed for that role)
        if event.error_key:
            if self._last_error_key_by_role.get(event.role) == event.error_key:
                return self._passthrough(event, "repeated_error")
            self._last_error_key_by_role[event.role] = event.error_key
        if event.event_type == "fix_passed":
            self._last_error_key_by_role.pop(event.role, None)

        # 9. Mode gating
        if self.config.mode == "light":
            eligible = event.event_type in _LIGHT_ELIGIBLE_TYPES or (
                event.event_type == "board_post" and _has_done_tag(event)
            )
            if not eligible:
                return self._passthrough(event, "mode_light_skip")

        # 10. Select & sanitize commentary; preserve raw_message verbatim
        commentary = _select_commentary(self.config.persona, self.config.mode, event)
        if commentary is None:
            return self._passthrough(event, "no_matching_commentary")

        return RenderResult(
            event_id=event.event_id,
            source=event.source,
            role=event.role,
            raw_message=event.message,
            commentary=commentary,
            display_text=f"{event.message}\n{commentary}",
            should_emit=True,
            duplicate=False,
            suppressed_reason=None,
            recipients=event.recipients,
            status_tags=event.status_tags,
            triggers_dispatch=False,
            emits_mentions=False,
        )

    def render_batch(self, events: list[WorkEvent]) -> list[RenderResult]:
        """Render a sequence of normalized events in order."""
        return [self.render(event) for event in events]

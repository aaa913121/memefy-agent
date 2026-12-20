"""Preset and user-customizable meme scenarios for general chat and work replies."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping, Sequence

DEFAULT_SCENARIOS_FILE = Path.home() / ".memefy" / "scenarios.json"
SCENARIOS_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ScenarioSpec:
    """Definition of a meme scenario (preset or user-customized)."""

    name: str
    label: str
    category: str = "custom"
    enabled: bool = True
    aliases: tuple[str, ...] = ()
    query: str = ""
    subreddit: str = "memes"
    imgflip_ids: tuple[str, ...] = ()
    memegen_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize scenario specification to a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "label": self.label,
            "category": self.category,
            "enabled": self.enabled,
            "aliases": list(self.aliases),
            "query": self.query,
            "subreddit": self.subreddit,
            "imgflip_ids": list(self.imgflip_ids),
            "memegen_ids": list(self.memegen_ids),
        }


BUILTIN_SCENARIOS: dict[str, ScenarioSpec] = {
    # General chat & everyday conversation presets
    "greeting": ScenarioSpec(
        name="greeting",
        label="打招呼／問候",
        category="chat",
        enabled=True,
        aliases=(
            "greeting",
            "greet",
            "hello",
            "hi",
            "hey",
            "welcome",
            "morning",
            "打招呼",
            "你好",
            "妳好",
        ),
        query="hello wave hi",
        subreddit="wholesomememes",
        imgflip_ids=("135256802", "5496396"),
        memegen_ids=("bongo", "doge", "feelsgood", "fellow-kids", "handshake", "icanhas", "mini-keanu"),
    ),
    "chat": ScenarioSpec(
        name="chat",
        label="一般閒聊／日常互動",
        category="chat",
        enabled=True,
        aliases=(
            "chat",
            "casual",
            "smalltalk",
            "chill",
            "vibe",
            "talk",
            "閒聊",
            "聊天",
        ),
        query="chill vibe nodding",
        subreddit="memes",
        imgflip_ids=("370867422", "163573", "61556", "16464531"),
        memegen_ids=("bongo", "cat-inside", "cheems", "doge", "hipster", "icanhas", "interesting", "kermit", "mini-keanu", "ntot", "persian"),
    ),
    "thinking": ScenarioSpec(
        name="thinking",
        label="思考／討論／疑問",
        category="chat",
        enabled=True,
        aliases=(
            "thinking",
            "think",
            "hmm",
            "idea",
            "question",
            "brainstorm",
            "curious",
            "ponder",
            "思考",
            "疑問",
        ),
        query="thinking hmm curious",
        subreddit="memes",
        imgflip_ids=("89370399", "110163934", "92084495", "133946291", "14371066"),
        memegen_ids=("boat", "keanu", "math-lady", "philosoraptor", "rollsafe", "yoda"),
    ),
    "thanks": ScenarioSpec(
        name="thanks",
        label="感謝／稱讚／認同",
        category="chat",
        enabled=True,
        aliases=(
            "thanks",
            "thank",
            "thx",
            "appreciate",
            "nice",
            "awesome",
            "agree",
            "謝謝",
            "感謝",
        ),
        query="thank you appreciate cheers",
        subreddit="wholesomememes",
        imgflip_ids=("135256802", "5496396", "239659130"),
        memegen_ids=("cheers", "feelsgood", "ggg", "handshake", "soa"),
    ),
    "laugh": ScenarioSpec(
        name="laugh",
        label="搞笑／吐槽／覺得好笑",
        category="chat",
        enabled=True,
        aliases=(
            "laugh",
            "funny",
            "lol",
            "haha",
            "joke",
            "roast",
            "comedy",
            "好笑",
            "搞笑",
        ),
        query="laughing funny lol",
        subreddit="memes",
        imgflip_ids=("114585149", "259237855"),
        memegen_ids=("atis", "drunk", "laughing-leo", "ll", "seagull"),
    ),
    "farewell": ScenarioSpec(
        name="farewell",
        label="道別／晚安／下班",
        category="chat",
        enabled=True,
        aliases=(
            "farewell",
            "bye",
            "goodbye",
            "gn",
            "goodnight",
            "seeya",
            "later",
            "再見",
            "下班",
            "晚安",
        ),
        query="goodbye wave see you",
        subreddit="wholesomememes",
        imgflip_ids=("124822590", "99683372", "5496396"),
        memegen_ids=("cheers", "exit", "jetpack", "leo"),
    ),
    # Engineering & work presets
    "fixed": ScenarioSpec(
        name="fixed",
        label="修好／測試通過／任務完成",
        category="work",
        enabled=True,
        aliases=(
            "fixed",
            "fix_passed",
            "done",
            "pass",
            "passed",
            "success",
            "solved",
            "lgtm",
        ),
        query="celebration victory",
        subreddit="ProgrammerHumor",
        imgflip_ids=("505705955", "5496396", "190327839", "307215814", "239659130", "218727635"),
        memegen_ids=("cheers", "crowd", "feelsgood", "firsttry", "perfection", "soa", "stonks", "success"),
    ),
    "broken": ScenarioSpec(
        name="broken",
        label="報錯／測試失敗／撞牆",
        category="work",
        enabled=True,
        aliases=(
            "broken",
            "test_failed",
            "fail",
            "failed",
            "bug",
            "error",
            "crash",
            "panic",
        ),
        query="this is fine panic",
        subreddit="ProgrammerHumor",
        imgflip_ids=("97984", "55311130", "27813981", "119215120", "61585", "226297822", "118898153", "194187074"),
        memegen_ids=("blb", "cryingfloor", "disastergirl", "fine", "gone", "michael-scott", "panik-kalm-panik"),
    ),
    "waiting": ScenarioSpec(
        name="waiting",
        label="等待／阻塞／交接未領",
        category="work",
        enabled=True,
        aliases=(
            "waiting",
            "blocked",
            "handoff_delivered",
            "pending",
            "loading",
            "slow",
        ),
        query="waiting skeleton",
        subreddit="ProgrammerHumor",
        imgflip_ids=("80707627", "4087833", "67452763", "3218037", "316466202"),
        memegen_ids=("cmon", "pablo", "squidward", "trophy", "whatyear"),
    ),
    "claimed": ScenarioSpec(
        name="claimed",
        label="已接手／開工",
        category="work",
        enabled=True,
        aliases=("claimed", "handoff_claimed", "started", "onit", "letsgo"),
        query="thumbs up lets go",
        subreddit="ProgrammerHumor",
        imgflip_ids=("135256802", "29562797", "29617627"),
        memegen_ids=("bender", "bongo", "captain", "handshake"),
    ),
    "merge_conflict": ScenarioSpec(
        name="merge_conflict",
        label="合併衝突／Git 地獄",
        category="work",
        enabled=True,
        aliases=("merge_conflict", "conflict", "rebase", "git_conflict", "合併衝突"),
        query="git merge conflict panic",
        subreddit="ProgrammerHumor",
        imgflip_ids=("188390779", "206151308", "110133729", "134797956"),
        memegen_ids=("chair", "spiderman", "woman-cat"),
    ),
    "flaky_test": ScenarioSpec(
        name="flaky_test",
        label="偶發失敗／時好時壞",
        category="work",
        enabled=True,
        aliases=("flaky_test", "flaky", "intermittent", "heisenbug", "偶發失敗"),
        query="confused works on my machine",
        subreddit="ProgrammerHumor",
        imgflip_ids=("322841258", "148909805", "61585", "226297822", "61520", "194187074"),
        memegen_ids=("blb", "dbg", "fry", "kombucha", "panik-kalm-panik"),
    ),
    "shipped": ScenarioSpec(
        name="shipped",
        label="上線發布／正式交付",
        category="work",
        enabled=True,
        aliases=("shipped", "ship", "deploy", "deployed", "release", "上線", "發布"),
        query="rocket launch ship it celebration",
        subreddit="ProgrammerHumor",
        imgflip_ids=("505705955", "28251713", "5496396", "190327839", "293516660", "203559909"),
        memegen_ids=("cheers", "crowd", "happening", "leo", "oprah", "success"),
    ),
    "docs_done": ScenarioSpec(
        name="docs_done",
        label="文件寫完／補齊說明",
        category="work",
        enabled=True,
        aliases=("docs_done", "docs", "readme", "changelog", "documented", "文件"),
        query="writing documentation relief",
        subreddit="ProgrammerHumor",
        imgflip_ids=("123999232", "307215814"),
        memegen_ids=("bihw", "dwight", "jim", "made", "scroll", "tap-sign"),
    ),
    "refactor_done": ScenarioSpec(
        name="refactor_done",
        label="重構完成／程式碼變乾淨",
        category="work",
        enabled=True,
        aliases=("refactor_done", "refactor", "cleanup", "clean_code", "重構"),
        query="clean tidy satisfying relief",
        subreddit="ProgrammerHumor",
        imgflip_ids=("178591752", "247375501", "206938699", "139370401"),
        memegen_ids=("buff-doge", "glasses", "ive", "perfection", "pooh", "saltbae"),
    ),
    "choice": ScenarioSpec(
        name="choice",
        label="兩難／比較方案",
        category="chat",
        aliases=("choice", "選擇"),
        query="two choices dilemma",
        imgflip_ids=("181913649", "87743020", "217743513", "124822590", "309868304", "129315248", "309668311", "91998305", "139370401"),
        memegen_ids=("both", "drake", "ds", "exit", "kombucha", "trade", "two-paths", "who-would-win"),
    ),
    "skeptical": ScenarioSpec(
        name="skeptical",
        label="半信半疑／待查證",
        category="chat",
        aliases=("skeptical", "懷疑"),
        query="skeptical squint",
        imgflip_ids=("322841258", "129242436", "148909805", "61520", "322540291"),
        memegen_ids=("afraid", "cmm", "fry", "jw", "kombucha", "rock", "sk", "snek"),
    ),
    "confused": ScenarioSpec(
        name="confused",
        label="看不懂／資訊矛盾",
        category="chat",
        aliases=("confused", "困惑"),
        query="confused math",
        imgflip_ids=("100777631", "177682295", "316466202", "142009471", "322540291"),
        memegen_ids=("afraid", "crazypills", "gandalf", "kramer", "math-lady", "millers", "noah", "pigeon", "whatyear"),
    ),
    "surprised": ScenarioSpec(
        name="surprised",
        label="意外發現／驚訝",
        category="chat",
        aliases=("surprised", "驚訝"),
        query="surprised reaction",
        imgflip_ids=("177682295", "155067746", "170049790", "242174121"),
        memegen_ids=("box", "ermg", "happening", "millers", "pikachu", "rock", "tornado", "vince"),
    ),
    "awkward": ScenarioSpec(
        name="awkward",
        label="尷尬／說溜嘴",
        category="chat",
        aliases=("awkward", "尷尬"),
        query="awkward look away",
        imgflip_ids=("27813981", "148909805", "165673254"),
        memegen_ids=("ams", "awesome-awkward", "awkward", "cb", "hagrid", "harold", "regret"),
    ),
    "facepalm": ScenarioSpec(
        name="facepalm",
        label="自己犯了低級錯誤",
        category="chat",
        aliases=("facepalm", "捂臉"),
        query="facepalm mistake",
        imgflip_ids=("79132341", "195515965"),
        memegen_ids=("badchoice", "ch", "facepalm", "hagrid", "mmm", "regret", "touch"),
    ),
    "insight": ScenarioSpec(
        name="insight",
        label="恍然大悟／靈光一閃",
        category="chat",
        aliases=("insight", "頓悟"),
        query="sudden realization",
        imgflip_ids=("93895088", "89370399", "163573", "293516660", "218727635", "242174121"),
        memegen_ids=("away", "gb", "glasses", "morpheus", "rollsafe", "scc"),
    ),
    "applause": ScenarioSpec(
        name="applause",
        label="佩服／精彩表現",
        category="chat",
        aliases=("applause", "佩服"),
        query="standing ovation",
        imgflip_ids=("505705955", "5496396", "190327839", "206938699", "203559909"),
        memegen_ids=("cheers", "crowd", "perfection", "saltbae", "soa", "vince"),
    ),
    "exhausted": ScenarioSpec(
        name="exhausted",
        label="累了／心累",
        category="chat",
        aliases=("exhausted", "心累"),
        query="tired exhausted",
        imgflip_ids=("80707627", "27813981", "119215120", "99683372", "118898153", "119156987", "165673254"),
        memegen_ids=("aint-got-time", "cryingfloor", "grumpycat", "harold", "headaches", "pablo", "sadfrog"),
    ),
    "investigating": ScenarioSpec(
        name="investigating",
        label="追查線索／排查中",
        category="work",
        aliases=("investigating", "排查"),
        query="investigation clues",
        imgflip_ids=("370867422", "92084495", "61520"),
        memegen_ids=("cat-inside", "fry", "glasses", "keanu", "kramer", "math-lady"),
    ),
    "root_cause": ScenarioSpec(
        name="root_cause",
        label="確認根因／揭曉真相",
        category="work",
        aliases=("root_cause", "找到原因"),
        query="mystery solved reveal",
        imgflip_ids=("252600902", "145139900", "162372564", "123999232", "203559909"),
        memegen_ids=("astronaut", "glasses", "reveal", "scc", "scroll"),
    ),
    "retry": ScenarioSpec(
        name="retry",
        label="換方法再試一次",
        category="work",
        aliases=("retry", "重試"),
        query="once again try again",
        imgflip_ids=("222403160", "224015000", "124055727", "72525473", "218727635"),
        memegen_ids=("firsttry", "say", "yallgot"),
    ),
    "regression": ScenarioSpec(
        name="regression",
        label="老問題復發",
        category="work",
        aliases=("regression", "又壞了"),
        query="days without accidents",
        imgflip_ids=("427308417", "234202281", "170049790", "119156987"),
        memegen_ids=("days-without", "gone", "michael-scott", "remembers", "tornado"),
    ),
    "relief": ScenarioSpec(
        name="relief",
        label="有驚無險／鬆一口氣",
        category="work",
        aliases=("relief", "鬆一口氣"),
        query="relief safe",
        imgflip_ids=("161865971", "5496396", "206938699"),
        memegen_ids=("awkward-awesome", "cheers", "feelsgood", "nice", "sohappy"),
    ),
    "workaround": ScenarioSpec(
        name="workaround",
        label="暫時繞過／權宜方案",
        category="work",
        aliases=("workaround", "暫解"),
        query="temporary fix flex tape",
        imgflip_ids=("77045868", "89370399", "166969924"),
        memegen_ids=("flex", "khaby-lame", "older", "patrick", "rollsafe", "stew"),
    ),
    "explain": ScenarioSpec(
        name="explain",
        label="逐步解說／教學",
        category="work",
        aliases=("explain", "教學"),
        query="explaining whiteboard",
        imgflip_ids=("131940431", "533936279", "133946291", "14371066", "307215814"),
        memegen_ids=("dwight", "gru", "jim", "light", "midwit", "morpheus", "ptj", "tap-sign", "wallet", "yoda"),
    ),
    "wildcard": ScenarioSpec(
        name="wildcard",
        label="其他模板／僅供手動挑選",
        category="custom",
        aliases=("wildcard", "手動選圖"),
        query="miscellaneous meme",
        imgflip_ids=("112126428", "131087935", "91538330"),
        memegen_ids=("3hd", "aag", "ackbar"),
    ),
}


def _clean_name(raw: str) -> str:
    return raw.strip().lower()


def _dedupe_tokens(tokens: Sequence[str], *, ensure_first: str | None = None) -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()
    if ensure_first:
        tok = ensure_first.strip().lower()
        if tok:
            seen.add(tok)
            ordered.append(tok)
    for item in tokens:
        if not isinstance(item, str):
            continue
        tok = item.strip().lower()
        if tok and tok not in seen:
            seen.add(tok)
            ordered.append(tok)
    return tuple(ordered)


def default_scenarios_file(repo_root: Path | None = None) -> Path:
    """Return the active user scenarios configuration path."""
    del repo_root  # Reserved for API parity with find_readable_scenarios_file.
    env_file = os.environ.get("MEMEFY_SCENARIOS_FILE", "").strip()
    if env_file:
        return Path(env_file).expanduser()
    return DEFAULT_SCENARIOS_FILE


def find_readable_scenarios_file(
    config_path: Path | str | None = None,
    repo_root: Path | None = None,
) -> Path | None:
    """Locate the first readable scenarios.json without raising on permission errors."""
    candidates: list[Path] = []
    if config_path is not None:
        candidates.append(Path(config_path).expanduser())
    else:
        env_file = os.environ.get("MEMEFY_SCENARIOS_FILE", "").strip()
        if env_file:
            candidates.append(Path(env_file).expanduser())
        candidates.append(DEFAULT_SCENARIOS_FILE)
        root = repo_root if repo_root is not None else Path(__file__).resolve().parents[2]
        candidates.append(root / "scenarios.json")

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _merge_scenario_spec(
    name: str,
    raw_override: Mapping[str, Any],
    base: ScenarioSpec | None,
) -> ScenarioSpec:
    clean = _clean_name(name)
    label = (
        str(raw_override["label"]).strip()
        if isinstance(raw_override.get("label"), str) and raw_override["label"].strip()
        else (base.label if base else clean)
    )
    category = (
        str(raw_override["category"]).strip().lower()
        if isinstance(raw_override.get("category"), str) and raw_override["category"].strip()
        else (base.category if base else "custom")
    )
    enabled = (
        bool(raw_override["enabled"])
        if isinstance(raw_override.get("enabled"), bool)
        else (base.enabled if base else True)
    )
    if isinstance(raw_override.get("aliases"), (list, tuple)):
        aliases = _dedupe_tokens(
            [str(a) for a in raw_override["aliases"]],
            ensure_first=clean,
        )
    else:
        aliases = _dedupe_tokens(base.aliases if base else (), ensure_first=clean)

    query = (
        str(raw_override["query"]).strip()
        if isinstance(raw_override.get("query"), str)
        else (base.query if base else clean)
    )
    subreddit = (
        str(raw_override["subreddit"]).strip()
        if isinstance(raw_override.get("subreddit"), str) and raw_override["subreddit"].strip()
        else (base.subreddit if base else "memes")
    )
    imgflip_ids = (
        tuple(str(x).strip() for x in raw_override["imgflip_ids"] if str(x).strip())
        if isinstance(raw_override.get("imgflip_ids"), (list, tuple))
        else (base.imgflip_ids if base else ())
    )
    memegen_ids = (
        tuple(str(x).strip() for x in raw_override["memegen_ids"] if str(x).strip())
        if isinstance(raw_override.get("memegen_ids"), (list, tuple))
        else (base.memegen_ids if base else ())
    )
    return ScenarioSpec(
        name=clean,
        label=label,
        category=category,
        enabled=enabled,
        aliases=aliases,
        query=query,
        subreddit=subreddit,
        imgflip_ids=imgflip_ids,
        memegen_ids=memegen_ids,
    )


def load_scenarios(
    config_path: Path | str | None = None,
    *,
    repo_root: Path | None = None,
) -> dict[str, ScenarioSpec]:
    """Load built-in scenarios merged with user overrides/custom scenarios."""
    merged: dict[str, ScenarioSpec] = dict(BUILTIN_SCENARIOS)
    target = find_readable_scenarios_file(config_path, repo_root=repo_root)
    if target is None:
        return merged

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return merged

    if not isinstance(payload, dict):
        return merged
    raw_scenarios = payload.get("scenarios")
    if not isinstance(raw_scenarios, dict):
        return merged

    for raw_name, raw_obj in raw_scenarios.items():
        if not isinstance(raw_name, str) or not isinstance(raw_obj, dict):
            continue
        clean = _clean_name(raw_name)
        if not clean:
            continue
        merged[clean] = _merge_scenario_spec(clean, raw_obj, merged.get(clean))
    return merged


def resolve_scenario_name(
    mood: str,
    scenarios: Mapping[str, ScenarioSpec] | None = None,
) -> str:
    """Resolve an input mood or alias to its canonical scenario name."""
    cleaned = _clean_name(mood)
    if not cleaned:
        return ""
    table = scenarios if scenarios is not None else BUILTIN_SCENARIOS
    if cleaned in table:
        return cleaned
    for canonical, spec in table.items():
        if cleaned in spec.aliases:
            return canonical
    return cleaned


def read_user_scenario_overrides(config_path: Path) -> dict[str, dict[str, Any]]:
    """Read raw user scenario overrides from config_path (empty dict if missing/invalid)."""
    try:
        if not config_path.exists() or not config_path.is_file():
            return {}
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict) or not isinstance(payload.get("scenarios"), dict):
        return {}
    overrides: dict[str, dict[str, Any]] = {}
    for key, val in payload["scenarios"].items():
        if isinstance(key, str) and key.strip() and isinstance(val, dict):
            overrides[_clean_name(key)] = dict(val)
    return overrides


def write_user_scenario_overrides(
    config_path: Path,
    overrides: Mapping[str, Mapping[str, Any]],
) -> Path:
    """Atomically write user scenario overrides to config_path."""
    target = Path(config_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": SCENARIOS_SCHEMA_VERSION,
        "scenarios": {k: dict(v) for k, v in overrides.items()},
    }
    fd, tmp_name = tempfile.mkstemp(
        prefix=".scenarios-", suffix=".json.tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def upsert_scenario(
    config_path: Path | str,
    name: str,
    *,
    label: str | None = None,
    aliases: Sequence[str] | None = None,
    query: str | None = None,
    subreddit: str | None = None,
    enabled: bool | None = None,
    category: str | None = None,
) -> ScenarioSpec:
    """Create or update a scenario entry in config_path and return the merged ScenarioSpec."""
    clean = _clean_name(name)
    if not clean:
        raise ValueError("Scenario name must not be empty")
    target = Path(config_path).expanduser()
    overrides = read_user_scenario_overrides(target)
    entry = dict(overrides.get(clean, {}))
    base = BUILTIN_SCENARIOS.get(clean)

    if label is not None:
        entry["label"] = label.strip()
    elif "label" not in entry and base is None:
        entry["label"] = clean

    if category is not None:
        entry["category"] = category.strip().lower()
    elif "category" not in entry and base is None:
        entry["category"] = "custom"

    if aliases is not None:
        entry["aliases"] = list(_dedupe_tokens(aliases, ensure_first=clean))
    elif "aliases" not in entry and base is None:
        entry["aliases"] = [clean]

    if query is not None:
        entry["query"] = query.strip()
    elif "query" not in entry and base is None:
        entry["query"] = clean

    if subreddit is not None:
        entry["subreddit"] = subreddit.strip()
    elif "subreddit" not in entry and base is None:
        entry["subreddit"] = "memes"

    if enabled is not None:
        entry["enabled"] = bool(enabled)
    elif "enabled" not in entry and base is None:
        entry["enabled"] = True

    overrides[clean] = entry
    write_user_scenario_overrides(target, overrides)
    return _merge_scenario_spec(clean, entry, base)


def set_scenario_enabled(
    config_path: Path | str,
    name: str,
    enabled: bool,
) -> ScenarioSpec:
    """Enable or disable a preset or custom scenario in config_path."""
    return upsert_scenario(config_path, name, enabled=enabled)


def remove_scenario_override(config_path: Path | str, name: str) -> bool:
    """Remove a custom scenario or reset a built-in override in config_path."""
    clean = _clean_name(name)
    target = Path(config_path).expanduser()
    overrides = read_user_scenario_overrides(target)
    if clean not in overrides:
        return False
    del overrides[clean]
    write_user_scenario_overrides(target, overrides)
    return True


def init_scenarios_file(
    config_path: Path | str,
    *,
    overwrite: bool = False,
) -> Path:
    """Write a starter scenarios.json populated with all built-in presets."""
    target = Path(config_path).expanduser()
    if target.exists() and not overwrite:
        return target
    starter = {
        name: {
            "label": spec.label,
            "category": spec.category,
            "enabled": spec.enabled,
            "aliases": list(spec.aliases),
            "query": spec.query,
            "subreddit": spec.subreddit,
        }
        for name, spec in BUILTIN_SCENARIOS.items()
    }
    return write_user_scenario_overrides(target, starter)

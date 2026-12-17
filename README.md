# memefy-agent Skill

讓 AI 同事在回報工作時，偶爾講一句你會想截圖的話。

**目前進度**　v0.1 純文字 Skill（`agy 1.6.0` 12/12 PASS，已備妥 [盲測包](docs/BLIND_TEST.md)）、v0.2 多代理唯讀顯示層／Conclave 選配轉接，以及 v0.3 原創貼圖素材／終端降級預覽與 [安裝相容性文件](docs/INSTALL.md) 皆已完成並通過自動化測試；已採用 [MIT 授權](LICENSE)，尚待 P1 人工盲測與公開前確認。

## 一場戰鬥測試

以下為虛構示範。三則訊息各自對應一次必要的工作回報。

> **QA**　角色死亡後仍能揮刀，已重現 3 次。死後的出勤率倒是很穩定。
>
> **開發**　找到原因了。死亡時清掉了移動輸入，但攻擊佇列還在。我會補上清除邏輯和回歸測試。
>
> **QA**　同一關重測 10 次，死亡後都沒再出刀。可以安心下班了。

玩家看得懂發生了什麼，開發者也知道下一步要做什麼。拿掉最後一句笑話，工作資訊仍然完整。

## 預期用法

- 「這個對話開 memefy-agent，走冷面笑匠路線。」
- 「可以更鬧一點，但測試結果放第一行。」
- 「先認真，接下來只給我技術結論。」

第一版先做繁體中文純文字。本儲存庫已透過 [`.agents/skills.json`](.agents/skills.json) 設定工作區探索，於 `agy` 開啟專案時即可明確點名載入 [`skills/memefy-agent/SKILL.md`](skills/memefy-agent/SKILL.md)；其他聊天工具可複製 [`prompts/standalone.md`](prompts/standalone.md) 使用。

v0.2 多代理唯讀顯示層（[`src/memefy_agent/`](src/memefy_agent)）與 v0.3 終端降級預覽支援獨立事件流、Conclave 看板／交接選配轉接與本機原創貼圖，且不修改原訊息或觸發派工：

```bash
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/standalone_events.json --source standalone --enable --mode normal --persona 冷面笑匠
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/conclave_board_and_handoff.json --source conclave --enable --mode normal --persona 熱血隊友
PYTHONPATH=src python3 -m memefy_agent.preview --scenario fix_passed --env ssh --images
```

## 從這裡開始

- [安裝、移除與相容性指南](docs/INSTALL.md) — 跨宿主安裝、卸載與終端降級矩陣。
- [Skill 核心定義](skills/memefy-agent/SKILL.md) — 明確呼叫規格、硬性靜默閘門與會話狀態控制。
- [角色語氣範例](skills/memefy-agent/references/voices.md) — 三種角色 × 強度正反例與邊界示範。
- [純文字獨立版提示詞](prompts/standalone.md) — 給無 Skill 宿主複製貼上使用的單對話提示。
- [v0.1 驗收紀錄](docs/EVAL_LOG.md) — `agy 1.6.0` 上 12 項合成案例的實測結果與字數差異。
- [v0.1 盲測包](docs/BLIND_TEST.md) — 3 組交錯對照任務與人工評分彙整表。
- [多代理與媒體降級原始碼](src/memefy_agent) 與測試（[`test_multi_agent.py`](tests/test_multi_agent.py)、[`test_media_and_packs.py`](tests/test_media_and_packs.py)）。
- [原創貼圖清單](assets/manifest.json)、[BYO 離線梗包 Schema](schemas/local_pack.schema.json)、[合成事件範例](examples/standalone_events.json) 與 [Conclave 看板／交接範例](examples/conclave_board_and_handoff.json)。
- [產品與技術規劃](docs/PLAN.md) — 第一版範圍、互動規則、圖片與多代理整合。
- [對話驗收案例](docs/SCENARIOS.md) — 同一件事如何換語氣，哪些時候該閉嘴。
- [工作清單](TODO.md) — 依賴順序與交付條件。
- [授權條款](LICENSE) — MIT 授權。

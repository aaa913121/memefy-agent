# memefy-agent 工作清單

## P0　規劃與範圍 [Assignee: Gemini-Pro]

- [x] 建立獨立專案、產品方向、角色範例與驗收情境。
- [x] 審閱 [第一版範圍](docs/PLAN.md)，確認先在單一代理上測試的宿主（確認先以 `agy` 單代理驗證）。

## P1　可試用的純文字 Skill

- [x] 撰寫明確呼叫的 SKILL.md，補齊啟用、切換、停用與嚴肅模式。
- [x] 建立三種口氣的範例，提供無 Skill 宿主使用的純文字版本。
- [x] 逐項執行 [12 個驗收案例](docs/SCENARIOS.md)，記錄失敗與修正（見 [驗收紀錄](docs/EVAL_LOG.md)）。
- [ ] 完成小規模盲測（使用 [盲測包](docs/BLIND_TEST.md)），決定是否進入多代理整合。

## P2　多代理互動

- [x] 用合成事件測試去重、角色邊界、無訊息循環和狀態保真（見 [`tests/test_multi_agent.py`](tests/test_multi_agent.py)）。
- [x] 驗證獨立使用與 Conclave 選配整合兩條路徑（見 [`examples/`](examples) 與 [`src/memefy_agent/`](src/memefy_agent)）。

## P3　圖片與開源準備

- [x] 製作具替代文字的原創素材，驗證窄螢幕、SSH、tmux 及不支援圖片的終端（見 [`assets/`](../assets) 與 [`tests/test_media_and_packs.py`](tests/test_media_and_packs.py)）。
- [x] 決定授權（採 [MIT 授權](LICENSE)）並補齊 [安裝、移除與相容性文件](docs/INSTALL.md)（公開前另行確認）。

# 變更紀錄

## 未發布 [QA: Gemini-Pro]

- 建立 memefy-agent 規劃草案、分階段工作清單與 12 個驗收案例。尚未實作或安裝技能。
- 2026-12-18 恢復規劃文件，將專案與預定的 Skill 路徑統一改名為 memefy-agent。
- 2026-12-18 實作 v0.1 純文字 Skill（`skills/memefy-agent/SKILL.md`、`references/voices.md`）、無 Skill 獨立提示詞（`prompts/standalone.md`）與工作區探索設定（`.agents/skills.json`），並於 `agy 1.6.0` 完成 12 項合成驗收案例驗證（記錄於 `docs/EVAL_LOG.md`）。
- 2026-12-18 實作 v0.2 多代理唯讀顯示層（`src/memefy_agent/`）、Conclave 選配轉接器（`src/memefy_agent/adapters/conclave.py`）、合成測資（`examples/`）與自動化測試（`tests/test_multi_agent.py`）；補齊 v0.1 盲測包（`docs/BLIND_TEST.md`），並於 `docs/PLAN.md` 記錄 v0.3 BYO 離線社群熱梗策展界線。
- 2026-12-18 實作 v0.3 原創 128×128 PNG 貼圖產生器與清單（`scripts/generate_assets.py`、`assets/stickers/*.png`、`assets/manifest.json`）、終端／SSH／tmux／窄螢幕／Conclave 降級預覽（`src/memefy_agent/media.py`、`preview.py`）、BYO 離線梗包 Schema 與載入器（`schemas/local_pack.schema.json`、`packs.py`）、自動化測試（`tests/test_media_and_packs.py`）與安裝相容性指南（`docs/INSTALL.md`）；尚待確認開源授權。
- 2026-12-18 新增 MIT `LICENSE`，並將 `scripts/generate_assets.py` 與 `assets/manifest.json` 的素材授權同步更新為 `MIT`。

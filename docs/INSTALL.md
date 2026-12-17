# 安裝、移除與相容性指南

`memefy-agent` 不需要背景常駐程序、外部資料庫或第三方 Python 套件。你可以依使用的 AI 宿主只安裝純文字 Skill，或搭配 Python 3.9+ 使用 v0.2 多代理顯示層與 v0.3 終端降級預覽。

---

## 1. 安裝方式

### A. Antigravity（`agy`）
- **專案工作區探索（已內建）**：本儲存庫已包含 [`.agents/skills.json`](../.agents/skills.json)，只要在專案根目錄啟動 `agy`，即可明確呼叫 `memefy-agent`。
- **全域安裝（跨專案使用）**：
  ```bash
  mkdir -p ~/.gemini/config/skills
  ln -s /Users/apple/Documents/Projects/memefy-agent/skills/memefy-agent ~/.gemini/config/skills/memefy-agent
  ```

### B. Claude Code / Codex / Gemini CLI（通用 Skill 目錄）
將 [`skills/memefy-agent/`](../skills/memefy-agent) 連結或複製到對應宿主的 Skill 目錄（依你使用的工具擇一）：

```bash
# Claude Code / 通用 .agents
mkdir -p ~/.agents/skills
ln -s /Users/apple/Documents/Projects/memefy-agent/skills/memefy-agent ~/.agents/skills/memefy-agent

# Codex（若使用獨立目錄）
mkdir -p ~/.codex/skills
ln -s /Users/apple/Documents/Projects/memefy-agent/skills/memefy-agent ~/.codex/skills/memefy-agent
```

> 建議只在明確開啟時使用（例如：「這個對話開 `memefy-agent`，走冷面笑匠路線。」）。

### C. 無 Skill 支援的聊天介面
直接複製 [`prompts/standalone.md`](../prompts/standalone.md) 中的提示詞貼在對話開頭。

### D. v0.2 顯示層與 v0.3 終端預覽（選配）
僅需 **Python 3.9+** 標準函式庫，免 `pip install`：

```bash
# 多代理顯示層（v0.2）
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/standalone_events.json --source standalone --enable --mode normal --persona 冷面笑匠

# 終端／圖片降級預覽（v0.3）
PYTHONPATH=src python3 -m memefy_agent.preview --scenario fix_passed --env ssh --images
```

---

## 2. 完整移除方式

1. **停用對話內角色**：在對話中說「先關掉 `memefy-agent`」。
2. **移除全域 symlink（若有建立）**：
   ```bash
   rm -f ~/.gemini/config/skills/memefy-agent ~/.agents/skills/memefy-agent ~/.codex/skills/memefy-agent
   ```
3. **移除工作區探索（若不想在專案啟用）**：刪除 `.agents/skills.json`。
4. **移除選配 BYO 本機梗包**：刪除你自行存放於本機的自訂 JSON 梗包即可（本專案無背景守護程序或系統常駐設定）。

---

## 3. 相容性矩陣

### 代理宿主（純文字 v0.1）

| 宿主 | 載入路徑 | 驗證狀態 | 備註 |
|---|---|---|---|
| **Antigravity (`agy 1.6.0`)** | `.agents/skills.json` → `skills/memefy-agent/` | **已實測 12/12 PASS** | 見 [驗收紀錄](EVAL_LOG.md) |
| Claude Code | `~/.claude/skills/` 或 `~/.agents/skills/` | 待實機驗證 | 採標準 `SKILL.md` YAML frontmatter |
| Codex CLI | `~/.codex/skills/` 或 `~/.agents/skills/` | 待實機驗證 | 採標準 `SKILL.md` YAML frontmatter |
| Gemini CLI | `~/.gemini/skills/` 或 `~/.agents/skills/` | 待實機驗證 | 採標準 `SKILL.md` YAML frontmatter |
| 一般網頁／聊天室 | 貼入 `prompts/standalone.md` | 通用純文字 | 無需檔案系統存取 |

### 終端與輸出環境（v0.3 降級規則）

| 環境 | 預設圖片開啟時行為 | 實際輸出控制碼 | 失敗／缺失保底 |
|---|---|---|---|
| 純文字 CLI | 降級為 `kaomoji` 短顏文字 | 否（0 控制碼） | 純文字工作回報 |
| 窄螢幕（`< 60` 欄）／手機 SSH | 僅輸出 `short_text`，不切斷指令 | 否 | 純文字工作回報 |
| SSH（`SSH_CONNECTION`／`SSH_TTY`） | 強制降級為 `text_only` | 否 | 純文字工作回報 |
| tmux（`TMUX`） | 強制降級為 `text_only` | 否 | 純文字工作回報 |
| 本機 iTerm2 | `protocol_ready`；加 `--emit-protocol` 輸出 OSC 1337 | 僅 `--emit-protocol` 時輸出 | 缺檔改 `kaomoji` |
| 本機 Kitty | `protocol_ready`；加 `--emit-protocol` 輸出 APC | 僅 `--emit-protocol` 時輸出 | 缺檔改 `kaomoji` |
| Conclave 看板 | 保留原訊息與 `@收件人`/`[blocked]`，附 `alt_text` 與 Markdown | 否 | 純文字＋替代文字 |

---

## 4. 公開開源前檢查項

- [x] 確認並建立根目錄 [`LICENSE`](../LICENSE)（MIT），並同步更新 [`assets/manifest.json`](../assets/manifest.json) 的 `license` 欄位。
- [ ] 完成 [`docs/BLIND_TEST.md`](BLIND_TEST.md) 的小規模人工盲測，確認通過第一版門檻。
- [ ] 確認沒有將個人 BYO 離線梗包或真實專案日誌加入版本控制。

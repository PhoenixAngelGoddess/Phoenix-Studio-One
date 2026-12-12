# Phoenix Studio One

鳳凰女神虛擬主播直播室。歸屬 **Phoenix Studio**。

基於開源專案 [大肥魚直播室 v0.7.2](https://github.com/gityuanbao/big-fat-fish-live-room)（MIT，Copyright (c) 2026 git源宝）二次開發，保留原版權聲明與授權條款。

**語言：** [简体中文](README.md) · **繁體中文** · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

---

## 這是什麼

一套跑在 Windows 本機的虛擬主播工作台：接抖音 / B 站直播間彈幕 → 模型生成回覆 → 本機合成語音 → 舞台上的鳳凰女神開口、做動作、切換表情，OBS 直接取用即為直播畫面。

- **虛擬直播**：10 套鳳凰女神造型（01 黑金禮服為主形象），舞台按 1–0 即時換裝
- **嘴型同步**：語音合成後依 PCM 音量計算 30fps 嘴型時間軸，瀏覽器只收時間軸、由本機播放器出聲，不會影音錯位
- **朗讀聯動**：沿用上游「大肥魚朗讀」鏈路，彈幕→回覆→發聲→舞台字幕一體
- **即時彈幕應答**：進房、關注、送禮、上艦、醒目留言、點讚可分別設定範本或 AI 回覆
- **AI 大腦**：人設、回覆長度、固定詞回覆、封鎖詞、對話記憶
- **5 種介面語言**：简体中文 / 繁體中文 / English / 日本語 / 한국어，側欄可切換並自動記住

## 本機優先

預設不依賴任何公共中轉：

| 能力 | 預設 | 可選 |
| --- | --- | --- |
| 對話模型 | 本機 Ollama `http://127.0.0.1:11434/v1`（qwen2.5:7b-instruct） | 本機 LM Studio，或自填雲端位址作為備援 |
| 語音合成 | Windows 內建 SAPI，離線、零設定 | 本機 Piper 模型、或自有的語音 API |
| 語音辨識 | 本機 faster-whisper（選用安裝） | — |

雲端僅為**選用備援**：只有本機連不上時才會退回你填的那一個位址，不經過任何第三方中轉。

### 讓本機模型跑起來（兩步）

1. 安裝 [Ollama](https://ollama.com/download)（約 700MB，裝完常駐背景）
2. 取得模型：`ollama pull qwen2.5:7b-instruct`（約 4.7GB，7B 建議 8GB 以上記憶體/顯存）

裝好後不必改設定，工作台「連接與回覆 → 回覆模型」服務商選「本機 Ollama（推薦）」即可。改用 LM Studio 就把位址填 `http://127.0.0.1:1234/v1`。沒有本機模型時，可在同一面板填雲端位址作為備援，或直接使用內建快捷話術。

### 開啟語音對話（選用）

本機語音辨識未內建（避免多背 100MB 依賴與模型下載）：

```
pip install faster-whisper sounddevice
```

首次辨識會下載 small 模型（約 75MB）到本機快取，之後完全離線；音訊不會離開這台電腦。

## 快速開始

**安裝包**：執行 `Phoenix-Studio-One-1.1.0-Setup-x64.exe`，預設裝到 `%LOCALAPPDATA%\Phoenix Studio One`，不需要管理員權限。安裝介面支援 5 種語言。

**免安裝版**：解壓 `Phoenix-Studio-One-1.1.0-portable-x64.zip`，雙擊 `启动-Phoenix Studio One.cmd`。

啟動後瀏覽器開啟 `http://127.0.0.1:8787/`。首次啟動會在程式目錄產生 `config.json`。

## 頁面與介面

| 網址 | 用途 |
| --- | --- |
| `/` | 工作台（直播間、連接與回覆、語音、動作詞庫） |
| `/phoenix` | 鳳凰女神舞台（直播畫面，可用 `?skin=02` 指定造型） |
| `/stage` | 上游原版影片舞台（鯨魚素材，功能完整保留） |
| `/ws?stage=1` | 舞台 WebSocket，與上游同一套事件 |
| `/api/identity` | 產品名稱、版本、上游版本 |
| `/api/voice/status` | 本機語音辨識狀態 |
| `/api/voice/listen` | 錄一段話並本機轉寫 |
| `/api/voice/say` | 說話 → 轉寫 → 本機模型回覆 → 合成發聲 |

## 5 種語言怎麼運作

以簡體中文原文作為字典鍵值，`web/i18n.js` 直接就地替換文字節點與少數屬性，因此不動上游標記；沒有譯文的字串會維持中文，不會破版。可在側欄切換（`#langSel`），或以 `?lang=en|ja|ko|zh-TW` 開啟，選擇會存進 `localStorage`。

## 授權與散布

Phoenix Studio One 永久免費，個人使用。

- 內建多平台直播彈幕預留介面。
- 提供簡體中文、繁體中文、English、日本語、한국어 五種語言的安裝包與免安裝包。
- 僅將專案實際用到、授權條款要求公開的程式碼進行開源。
- Copyright (c) 2026 Phoenix Studio

## 授權

程式碼：MIT（見 `LICENSE`）。上游版權與第三方授權見 `UPSTREAM.md`、`THIRD-PARTY-NOTICES.md`、`licenses/`。

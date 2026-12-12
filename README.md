# Phoenix Studio One

凤凰女神虚拟主播直播室。归属 **Phoenix Studio**。

基于开源项目 [大肥鱼直播室 v0.7.2](https://github.com/gityuanbao/big-fat-fish-live-room)（MIT，Copyright (c) 2026 git源宝）二次开发，保留原版权声明与许可证。

**语言：** **简体中文** · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

![凤凰女神舞台](docs/studio-preview.png)

## 授权与分发

Phoenix Studio One 永久免费，个人使用。

- 内置多平台直播弹幕预留接口。
- 提供简体中文、繁體中文、English、日本語、한국어 五种语言的安装包与便携包。
- 仅将项目实际用到、协议要求公开的代码进行开源。
- Copyright (c) 2026 Phoenix Studio
- 公开仓库：[PhoenixAngelGoddess/Phoenix-Studio-One](https://github.com/PhoenixAngelGoddess/Phoenix-Studio-One)（首页截图见 `docs/repo-github.png`）

凤凰女神立绘、10 套皮肤与品牌标识不随 MIT 开放，见 [`ASSETS-LICENSE.md`](ASSETS-LICENSE.md)。素材不进 Git（`.gitignore` 已排除 `phoenix-assets/`），只随安装包与便携包分发；`.gitattributes` 对品牌图标标注了 vendored。

---

## 它是什么

一套跑在 Windows 本机的虚拟主播工作台：接抖音 / B 站直播间弹幕 → 模型生成回复 → 本机合成语音 → 舞台上的凤凰女神开口、做动作、切表情，OBS 直接采集成直播画面。

- **虚拟直播**：10 套凤凰女神皮肤（01 黑金礼服为主形象），数字键 1–0 实时换装
- **口型跟随**：语音合成后按 PCM 音量算 30fps 口型时间轴，浏览器只收时间轴、本地播放器出声，不会音画错位
- **朗读联动**：沿用上游「大肥鱼朗读」链路，弹幕→回复→发声→舞台字幕一体
- **实时弹幕应答**：进房、关注、礼物、上舰、醒目留言、点赞分别可配模板或 AI 回应
- **AI 识别大脑**：人设、回复长度、固定词回复、屏蔽词、上下文记忆

## 本地优先

默认不依赖任何公共中转，开箱即用：

| 能力 | 默认 | 可选 |
| --- | --- | --- |
| 对话模型 | 本机 Ollama `http://127.0.0.1:11434/v1`（qwen2.5:7b-instruct） | 本机 LM Studio，或自填一个云端地址兜底 |
| 语音合成 | Windows 自带 SAPI，离线、零配置 | 本地 Piper 模型、原语音 API |
| 语音识别 | 本机 faster-whisper（可选安装） | — |

云端只作为**可选兜底**：只有本机连不上时才会退回你填的那一个地址，不经过任何第三方中转。

### 把本机模型跑起来（两步）

1. 装 [Ollama](https://ollama.com/download)（约 700MB，装完常驻后台）
2. 拉模型：`ollama pull qwen2.5:7b-instruct`（约 4.7GB，7B 需要 8GB 以上内存/显存）

装好后不用改任何设置，工作台「回复模型 API」里服务商选「本机 Ollama」即可。换成 LM Studio 就把地址填 `http://127.0.0.1:1234/v1`。没装本机模型时也能用：在同一个面板填一个云端地址作为兜底，或直接用内置快捷回复。

### 开启语音对话（可选）

本机语音识别不在安装包里（避免多背 100MB 依赖和模型下载）。要用「对着麦克风说话 → 凤凰女神回答」：

```
pip install faster-whisper sounddevice
```

首次识别会自动下载 small 模型（约 75MB）。工作台「语音」页保持「本机离线语音」即可，识别与合成都在本机完成，不出网。

## 快速开始

**安装包**：运行 `Phoenix-Studio-One-1.1.0-Setup-x64.exe`，默认装到 `%LOCALAPPDATA%\Phoenix Studio One`，不需要管理员权限。

**便携包**：解压 `Phoenix-Studio-One-1.1.0-portable-x64.zip`，双击 `启动-Phoenix Studio One.cmd`。

启动后浏览器打开 `http://127.0.0.1:8787/`。首次启动会在程序目录生成 `config.json`。

**从源码跑**：

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

皮肤素材（`phoenix-assets/`，约 114 MB）不随仓库分发，只放在安装包与便携包里；纯源码运行时舞台立绘会缺失，用安装包或便携包体验完整形象。

## 页面与接口

| 地址 | 用途 |
| --- | --- |
| `/` | 工作台（直播间、连接与回复、语音、动作词库） |
| `/phoenix` | 凤凰女神舞台（直播画面，可 `?skin=02` 指定皮肤） |
| `/stage` | 上游原版视频舞台（鲸鱼娘素材，功能完整保留） |
| `/ws?stage=1` | 舞台 WebSocket，与上游同一套事件 |
| `/api/identity` | 返回产品名、版本、上游版本 |
| `/api/voice/status` | 本机语音识别状态 |
| `/api/voice/listen` | 录一段话并本机转写 |
| `/api/voice/say` | 说话 → 转写 → 本机模型回复 → 合成并发声 |

## 目录

```
web/                 界面（phoenix-theme.css 黑金主题，phoenix/ 凤凰舞台）
phoenix-assets/      10 套皮肤运行期资产（透明底 + 四表情 + character.json）
phoenix_bridge.py    口型时间轴与舞台事件桥接
voice_input.py       本机语音输入（faster-whisper）
config.py            配置与默认值（含本地优先开关）
build-phoenix.ps1    一键打包：dist → 便携 zip → 安装包
PhoenixStudioOne.iss Inno Setup 安装脚本
```

## 上游能力（完整保留）

回复模型 API、主播人设、语音 API 与音色试听、动作词库与多节点视频、四向走动与转向、自由拖放与抓起落地、随机才艺、网易云点歌、OBS 场景同步、布置编辑器。详见上游 README 与 `docs/`。

## 许可

软件代码：MIT（见 `LICENSE`）。上游版权声明与第三方许可见 `UPSTREAM.md`、`THIRD-PARTY-NOTICES.md`、`licenses/`。
凤凰女神立绘与皮肤素材：Phoenix Studio 所有，不适用 MIT，条款见 [`ASSETS-LICENSE.md`](ASSETS-LICENSE.md)。

Phoenix Studio One 永久免费、个人使用；仅将项目实际用到、协议要求公开的代码进行开源。© 2026 Phoenix Studio。

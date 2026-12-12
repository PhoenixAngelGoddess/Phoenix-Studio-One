# Phoenix Studio One

Phoenix Goddess virtual live studio. Owned by **Phoenix Studio**.

Modified from [Big Fat Fish Live Room v0.7.2](https://github.com/gityuanbao/big-fat-fish-live-room) (MIT, Copyright (c) 2026 git源宝). Original copyright and license are kept.

**Languages:** [简体中文](README.md) · [繁體中文](README.zh-TW.md) · **English** · [日本語](README.ja.md) · [한국어](README.ko.md)

---

## What it is

A Windows-first virtual streamer workbench: it reads Douyin / Bilibili live chat → the model writes a reply → voice is synthesized on this machine → the Phoenix Goddess on stage speaks, moves and changes expression — capture the page in OBS and you are live.

- **Virtual live**: 10 Phoenix Goddess outfits (01 Black Gold Gown is the main look), press 1–0 on the stage to switch
- **Lip sync**: voice is synthesized, then a 30 fps mouth timeline is computed from PCM energy; the browser only receives the timeline and the local player does the audio, so there is no drift
- **Reading pipeline**: keeps the upstream "Big Fat Fish reading" chain — chat → reply → speech → stage caption
- **Live chat replies**: enter / follow / gift / subscribe / super chat / like each get a template or an AI answer
- **AI brain**: persona, reply length, keyword replies, blocked words, conversation memory
- **5 UI languages**: 简体中文 / 繁體中文 / English / 日本語 / 한국어, switchable in the sidebar and remembered

## Local first

No public relay by default:

| Capability | Default | Optional |
| --- | --- | --- |
| Chat model | local Ollama `http://127.0.0.1:11434/v1` (qwen2.5:7b-instruct) | local LM Studio, or your own cloud endpoint as fallback |
| Speech | Windows built-in SAPI, offline, no setup | local Piper model, or your own voice API |
| Speech recognition | local faster-whisper (optional install) | — |

The cloud is only an **optional fallback**: it is used when the local model cannot be reached, and never through a third-party relay.

### Run the local model (two steps)

1. Install [Ollama](https://ollama.com/download) (about 700 MB, runs in the background)
2. Pull a model: `ollama pull qwen2.5:7b-instruct` (about 4.7 GB; 7B wants 8 GB+ RAM/VRAM)

Then in the workbench open Connect & replies → Reply model and pick "Local Ollama (recommended)". For LM Studio use `http://127.0.0.1:1234/v1`. No local model? Fill a cloud endpoint as fallback, or rely on the built-in canned replies.

### Enable voice conversation (optional)

Speech recognition is not bundled (avoids 100 MB of dependencies plus a model download):

```
pip install faster-whisper sounddevice
```

The first recognition downloads the small model (~75 MB) into the local cache. Audio never leaves this machine.

## Quick start

**Installer**: run `Phoenix-Studio-One-1.1.0-Setup-x64.exe`. It installs to `%LOCALAPPDATA%\Phoenix Studio One` and needs no admin rights. The installer UI is available in 5 languages.

**Portable**: unzip `Phoenix-Studio-One-1.1.0-portable-x64.zip` and double-click `启动-Phoenix Studio One.cmd`.

The workbench opens at `http://127.0.0.1:8787/`. `config.json` is created next to the program on first launch.

## Pages and endpoints

| URL | Purpose |
| --- | --- |
| `/` | Workbench (live room, connect & replies, voice, action library) |
| `/phoenix` | Phoenix Goddess stage (live画面; `?skin=02` picks an outfit) |
| `/stage` | Upstream video stage (whale assets, fully kept) |
| `/ws?stage=1` | Stage WebSocket, same events as upstream |
| `/api/identity` | Product name, version, upstream version |
| `/api/voice/status` | Local speech recognition status |
| `/api/voice/listen` | Record a line and transcribe locally |
| `/api/voice/say` | Speak → transcribe → local reply → synthesize |

## How the 5 languages work

The Chinese source text is the dictionary key. `web/i18n.js` translates text nodes and a few attributes in place, so the upstream markup is untouched and untranslated strings simply stay in Chinese instead of breaking. Pick a language in the sidebar (`#langSel`) or open `?lang=en|ja|ko|zh-TW`; the choice is stored in `localStorage`.

## License and distribution

Phoenix Studio One is free forever, for personal use.

- Multi-platform live chat slots are built in, ready for connection.
- Installs and portable builds are shipped in five languages: Simplified Chinese, Traditional Chinese, English, Japanese, Korean.
- Only the code this project actually uses, and that its licenses require to be public, is open-sourced.
- Copyright (c) 2026 Phoenix Studio

## License

Code: MIT (see `LICENSE`). Upstream copyright and third-party licenses: `UPSTREAM.md`, `THIRD-PARTY-NOTICES.md`, `licenses/`.

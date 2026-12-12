# Phoenix Studio One v1.1.0 · 便携版

欢迎使用凤凰女神直播室。这是一套在 Windows 本机运行的虚拟直播软件：观众发弹幕，凤凰女神用本机模型生成回复、用本机语音说出来，舞台上的立绘同步口型与表情。也可以先在虚拟直播间里自己扮演观众。

## 三步开始

1. **把整个 ZIP 解压到一个可以写入的文件夹**（例如 `D:\PhoenixStudioOne`）。不要直接在压缩软件里双击 EXE，也不要只把快捷方式拖出来。
2. 双击 **启动-Phoenix Studio One.cmd**，或直接运行 **Phoenix Studio One.exe**。不需要安装 Python。
3. 浏览器自动打开工作台。若没有打开，访问 **http://127.0.0.1:8787/**。

程序窗口是本地服务，使用时请保持运行；关掉它就等于停止服务。只关闭浏览器页面不等于退出。

## 第一次配置（全部在本机）

- **对话模型**：装好 Ollama 后 `ollama pull qwen2.5:7b-instruct`，工作台里点「测试模型回复」即可。本机模型不需要 Key。
- **声音**：语音页「发声方式」默认「本机离线语音（Windows 自带）」，不用配置就能说话。想更好听可换本地 Piper 或自己的语音 API。
- **舞台**：OBS 加浏览器源 `http://127.0.0.1:8787/phoenix`，1920×1080。

完整图文说明见同目录 **使用说明.md**，或软件里「使用指南」。

## 便携版说明

- 所有配置写在程序目录的 `config.json`，换电脑把整个文件夹拷走即可，不留注册表痕迹。
- 皮肤在 `phoenix-assets\`，每套一个文件夹（透明底 + 四张表情）。换成自己的立绘时保持文件名与 `character.json` 对应。
- 本机语音识别是可选能力：`pip install faster-whisper` 后可用，首次运行会下载 small 模型到本机缓存，之后离线。
- 调试时用同目录 **调试-带控制台启动.cmd**，能看到错误输出。

## 许可

软件代码 MIT。基于 [大肥鱼直播室 v0.7.2](https://github.com/gityuanbao/big-fat-fish-live-room)（Copyright (c) 2026 git源宝）二次开发，原版权声明与第三方许可见同目录 `LICENSE`、`UPSTREAM.md`、`THIRD-PARTY-NOTICES.md` 与 `licenses\`。凤凰女神立绘与皮肤素材版权归 Phoenix Studio。

Phoenix Studio One 永久免费，个人使用。内置多平台直播弹幕预留接口；提供简体中文、繁體中文、English、日本語、한국어 五种语言的安装包与便携包；仅将项目实际用到、协议要求公开的代码进行开源。Copyright (c) 2026 Phoenix Studio。

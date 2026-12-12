# 第三方组件与许可

v0.6.3 的 git源宝像素小猫标识来自用户提供的频道头像，仅作本软件频道展示；代码许可证不额外授予该标识的再授权权利。内置指南使用本地图片，无外部追踪资源。

git源宝新增和重写的软件实现适用根目录 MIT 许可。项目沿革及历史许可保留在 UPSTREAM.md、licenses/WhaleTalk-historical-MIT.txt；本文件中的第三方组件仍属于各自作者。角色、音色、歌曲和频道标识不属于代码 MIT 授权范围。

| 组件 | 许可 | 用途/来源 |
|---|---|---|
| blivedm | MIT | B站连接；仓库内 blivedm/LICENSE |
| aiohttp / yarl / multidict / frozenlist | Apache-2.0（以组件原文为准） | HTTP 与 WebSocket |
| Brotli | MIT | 消息解压 |
| pure-protobuf | MIT | 协议依赖 |
| numpy | BSD-3-Clause | 音频处理 |
| sounddevice / PortAudio | MIT | 本地播放 |
| miniaudio | MIT / Public Domain | 音频解码 |
| qrcode | BSD-3-Clause | 登录二维码 |
| Playwright / pyee / greenlet | Apache-2.0 / MIT / MIT+PSF（以组件原文为准） | 独立 Edge 浏览器连接 |
| obsws-python / websocket-client | MIT / Apache-2.0 | OBS 连接 |
| imageio-ffmpeg | BSD-2-Clause | FFmpeg 查找与调用；许可证附于 licenses/ |
| FFmpeg 7.1 essentials, gyan.dev build | GPL-3.0-or-later | 独立进程执行视频转换；未修改；构建信息与 GPL 原文附于 licenses/ |
| PyInstaller | GPL-2.0-with-exception | 打包运行时；冻结程序适用其分发例外 |

FFmpeg Windows 可执行文件来自 imageio-ffmpeg 0.7.0 Windows x64 wheel，其上游构建为 https://www.gyan.dev/ffmpeg/builds/ 。对应 FFmpeg 源码版本：https://github.com/FFmpeg/FFmpeg/tree/n7.1 ，源码归档：https://ffmpeg.org/releases/ffmpeg-7.1.tar.xz 。构建及依赖来源见该构建站与 https://github.com/m-ab-s/media-autobuild_suite 。FFmpeg 作为可替换的外部程序运行；可用 IMAGEIO_FFMPEG_EXE 指定兼容可执行文件。原二进制构建参数见 licenses/FFmpeg-build.txt。

v0.4 默认分发包不含 Live2D Cubism/Pixi 运行时、Live2D 皮套、GPT-SoVITS、Qoder、Piper 运行时或音色模型。自行配置 Piper 时应保留运行时与音色原许可。

现有鲸鱼娘视频由用户提供，背景为项目生成素材；本项目代码许可证不授予第三方角色或素材的权利。语音 API、B站、抖音与 OBS 分别适用其自身条款。API 服务不随本程序分发。

阿里百炼为可选外部语音服务，适用其自身条款；用户参考声音素材与账号复刻音色不属于本项目 MIT 许可范围，也不内置在公共发行包。

v0.7.0 网易云请求与目录适配已重新实现，未内置第三方音乐库或歌曲文件；网易云音乐服务及曲目遵循其自身条款。四段表演视频、原走路循环、四方向走路及原地转身视频由用户授权生成并用于该直播间。

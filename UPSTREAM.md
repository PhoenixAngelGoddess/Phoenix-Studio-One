# 项目沿革与第三方边界

## 本项目

**Phoenix Studio One**　归属：Phoenix Studio。

基于开源项目 [大肥鱼直播室](https://github.com/gityuanbao/big-fat-fish-live-room)（MIT，Copyright (c) 2026 git源宝）二次开发。原始版权声明、MIT 许可证全文与第三方许可清单一并保留在仓库内（`LICENSE`、`licenses/`、`THIRD-PARTY-NOTICES.md`）。二次开发部分版权归 Phoenix Studio。

## 上游沿革

大肥鱼由 git源宝维护。项目早期从 WhaleTalk 开始，之后加入抖音接入、视频舞台、动作节点、语音 API、点歌、拖放和布置功能。

历史参考仓库：https://github.com/helplesspur/WhaleTalk-
历史基准：`e02e312493d2cb28f17ea9ffea3a2f20b1df514c`（2026-10-27 取得）。

v0.7.0 对仍沿用的业务模块进行了替换，范围与验证见 [实现替换记录](docs/REWRITE.md)。旧配置字段保留兼容。历史 MIT 文本存放于 `licenses/WhaleTalk-historical-MIT.txt`。

`blivedm/` 继续作为第三方 MIT 协议依赖分发，不宣称为 git源宝原创。其他第三方组件见 `THIRD-PARTY-NOTICES.md`。

抖音协议字段曾参考 https://github.com/Primusse/douyin-ai-assist 的公开协议描述；不包含该仓库源文件、签名程序或生成的 protobuf 模块。

网易云功能使用服务接口进行搜索和账号权限内的播放，没有内置歌曲或绕过会员权限。

## 二次开发改了什么

| 区域 | 变更 |
| --- | --- |
| 品牌 | 应用名、控制台标题、身份接口、数据目录环境变量改为 Phoenix Studio One / Phoenix Studio |
| 形象 | 新增凤凰女神舞台 `/phoenix`（10 套皮肤、表情映射、口型叠加），原视频舞台 `/stage` 完整保留 |
| 界面 | 新增 `web/phoenix-theme.css` 黑金主题与凤凰 Logo/图标，替换配色与文案，未改动页面结构 |
| 模型 | 默认走本机（Ollama / LM Studio，OpenAI 兼容），支持可选的单一云端兜底；不再依赖任何公共中转 |
| 语音 | 新增 Windows 本机 SAPI 离线发声后端（零配置），保留原语音 API 与 Piper 本地模型 |
| 语音输入 | 新增 `voice_input.py`：麦克风 + faster-whisper 本机转写，可选依赖 |
| 打包 | 新增 `build-phoenix.ps1`、`PhoenixStudioOne.iss`，产出便携包与安装包 |

上游原有的业务逻辑（弹幕接入、动作节点、点歌、OBS 场景、布置编辑器）保持原样。

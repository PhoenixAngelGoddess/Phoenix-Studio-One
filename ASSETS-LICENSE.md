# Phoenix Studio 素材许可（非 MIT）

本文件说明 `phoenix-assets/` 目录与 Phoenix 品牌标识的使用范围。

版权所有：Copyright (c) 2026 Phoenix Studio，保留所有权利。

## 包含范围

- `phoenix-assets/` 下的全部内容：凤凰女神立绘、10 套皮肤（01 黑金礼服为主形象，02–10 为换装）、
  四表情差分图、透明底分层、`character.json` 等运行期配置。
- Phoenix 品牌标识：`web/phoenix.png`、`web/phoenix.ico`、安装包图标与安装向导图。

## 授权范围

上述素材**不适用**本仓库根目录 `LICENSE` 中的 MIT 许可，也不在开源范围内。

- 你可以：随本程序（安装包或便携包）一起使用这些素材，在本机运行 Phoenix Studio One。
- 你不可以：单独提取、再分发、二次销售这些素材；把它们用于其它软件、模型训练或素材库；
  修改后以自己名义发布；去掉版权声明后使用。

## 代码与素材的边界

- 代码：仓库内除上述范围外的源代码与文档，按 MIT 授权（见 `LICENSE`），基于
  大肥鱼直播室 v0.7.2（MIT，Copyright (c) 2026 git源宝）二次开发，原版权声明保留在 `UPSTREAM.md`。
- 素材：按本文件授权，仅限随程序使用。

## 标记方式

`.gitattributes` 已对 `phoenix-assets/**` 与品牌图标标注 `linguist-vendored`、`export-ignore`：
GitHub 不把这些素材计入仓库语言统计，`git archive` 打包时默认跳过。

如需商用授权或定制皮肤，联系 Phoenix Studio。

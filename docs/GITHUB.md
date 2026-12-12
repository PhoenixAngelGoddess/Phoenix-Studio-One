# GitHub 上传说明

本项目仓库为 [`gityuanbao/big-fat-fish-live-room`](https://github.com/gityuanbao/big-fat-fish-live-room)，项目显示名“大肥鱼直播间 / Big Fat Fish Live Room”，工作室名称“git源宝工作室”。不要把你自己的 `config.json`、登录浏览器目录或 API 密钥上传。

当前发布提供 v0.7.2 源码。Windows 免安装包尚未上传；以下运行包发布步骤供后续维护时使用。

1. 完整解压 `大肥鱼-GitHub源码-v0.7.2.zip`。
2. 解压后，以里面的 `dafeiyu` 文件夹内容更新现有仓库根目录（打开后直接能看到 `README.md`），保留仓库的 `.git` 历史。可使用 GitHub Desktop 检查并提交版本差异。
3. 推荐通过 Git 客户端推送整个文件夹；源码包含动作视频，不适合逐个网页拖拽上传。
4. `README.md` 会显示使用说明、小猫标志和界面截图。已有 `LICENSE`、第三方许可、问题模板和 CI 测试配置。
5. 到仓库的 Releases 新建 `v0.7.2`，上传另一个 Windows ZIP 与同名 `.sha256` 文件。EXE 不放进源码仓库。
6. 从 Releases 下载 Windows ZIP 的用户无需安装 Python；从源码启动的用户按 README 安装依赖。

源码包内不含 `.git` 历史、个人配置、账号 Cookie、日志、测试截图原始目录或旧 EXE。发布包由允许清单重新组装，并扫描疑似密钥。仓库内保留 `UPSTREAM.md` 及第三方许可证用于说明历史与依赖。

如修改角色视频，请同步更新素材授权说明。源宝频道标识不开放为其他项目的通用品牌素材。

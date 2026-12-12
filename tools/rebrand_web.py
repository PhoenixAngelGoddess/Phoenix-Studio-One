"""把上游 Web 界面文案与图标换成 Phoenix Studio One 黑金凤凰版本。

只改文案、图标与样式引用，不动交互逻辑，方便与上游 diff。
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")

REPLACEMENTS = {
    "studio.html": [
        ("<title>大肥鱼</title>", "<title>Phoenix Studio One · 凤凰女神虚拟主播</title>"),
        ('href="/static/dafeiyu.ico"', 'href="/static/phoenix.ico"'),
        ('<link rel="stylesheet" href="/static/brand.css?v=0.7.2"></head>',
         '<link rel="stylesheet" href="/static/brand.css?v=0.7.2"><link rel="stylesheet" href="/static/phoenix-theme.css?v=1.0.0"></head>'),
        ('<img class="brand-avatar" src="/static/dafeiyu.png" alt="">大肥鱼<small>视频直播间 · 0.7.2</small>',
         '<img class="brand-avatar" src="/static/phoenix.png" alt="">Phoenix Studio One<small>凤凰女神 · v1.0.0</small>'),
        ('<img src="/static/yuanbao-cat.png" alt="源宝像素墨镜小猫">',
         '<img src="/static/phoenix.png" alt="Phoenix Studio 凤徽">'),
        ("<b>git源宝工作室</b><small>大肥鱼 · 虚拟直播</small>",
         "<b>Phoenix Studio</b><small>凤凰女神 · 虚拟直播</small>"),
        ("© 2026 git源宝<br>软件代码与第三方许可见使用指南",
         "© 2026 Phoenix Studio<br>基于大肥鱼直播室 v0.7.2（MIT · © 2026 git源宝）二次开发"),
        ("<span>本地部署 · OBS 播出</span>", "<span>本地模型 · 本地部署</span>"),
    ],
    "stage.html": [
        ("<title>大肥鱼 · 直播画面</title>", "<title>Phoenix Studio One · 直播画面</title>"),
        ('href="/static/dafeiyu.ico"', 'href="/static/phoenix.ico"'),
        ("<b id=\"title\">鲸鱼娘的小客厅</b><small>AI 虚拟主播 · 陪你聊聊天</small>",
         "<b id=\"title\">凤凰神殿</b><small>凤凰女神 · AI 虚拟主播</small>"),
        ("url('/static/stage-media/undersea-room.png')", "url('/static/stage-media/phoenix-hall.png')"),
        ("background:#102a50", "background:#08080a"),
        ('<link rel="stylesheet" href="/static/room-layout.css?v=0.7.2">',
         '<link rel="stylesheet" href="/static/room-layout.css?v=0.7.2"><link rel="stylesheet" href="/static/phoenix-theme.css?v=1.0.0">'),
    ],
    "studio.js": [
        ("live:['鲸鱼娘的直播间','弹幕到来，声音、字幕与动作一起回应。']",
         "live:['凤凰女神直播间','弹幕到来，声音、字幕与动作一起回应。']"),
        ("frame.src='/stage?preview=1&v=0.7.2'", "frame.src='/phoenix?preview=1&v=1.0.0'"),
    ],
}

GENERIC = [
    ("鲸鱼娘", "凤凰女神"),
    ("大肥鱼 · 直播画面", "Phoenix Studio One · 直播画面"),
]


def convert(name, text):
    for old, new in REPLACEMENTS.get(name, []):
        text = text.replace(old, new)
    return text


def main():
    for name in ("studio.html", "stage.html", "studio.js", "guide.html"):
        path = os.path.join(WEB, name)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        before = text
        text = convert(name, text)
        for old, new in GENERIC:
            text = text.replace(old, new)
        if text != before:
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            print("updated", name)
        else:
            print("unchanged", name)


if __name__ == "__main__":
    main()

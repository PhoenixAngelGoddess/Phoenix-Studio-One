"""把生成的凤凰徽章做成站点 Logo 与 Windows 图标。"""
import os
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "brand", "phoenix-raw.png")


def trim_white(image):
    rgb = image.convert("RGB")
    width, height = rgb.size
    pixels = rgb.load()
    left, top, right, bottom = width, height, 0, 0
    for y in range(0, height, 2):
        for x in range(0, width, 2):
            r, g, b = pixels[x, y]
            if min(r, g, b) < 236:
                left = min(left, x); right = max(right, x)
                top = min(top, y); bottom = max(bottom, y)
    if right <= left or bottom <= top:
        return image
    return image.crop((left, top, right + 1, bottom + 1))


def square(image):
    width, height = image.size
    side = max(width, height)
    canvas = Image.new("RGB", (side, side), (6, 6, 8))
    canvas.paste(image, ((side - width) // 2, (side - height) // 2))
    pixels = canvas.load()
    for y in range(side):
        for x in range(side):
            r, g, b = pixels[x, y]
            if min(r, g, b) > 232:  # 抹掉生成留在边缘的白色噪点
                pixels[x, y] = (6, 6, 8)
    return canvas


def main():
    raw = Image.open(SRC)
    mark = square(trim_white(raw))
    os.makedirs(os.path.join(ROOT, "assets", "brand"), exist_ok=True)
    mark.resize((1024, 1024), Image.LANCZOS).save(os.path.join(ROOT, "assets", "brand", "phoenix-logo.png"))
    mark.resize((512, 512), Image.LANCZOS).save(os.path.join(ROOT, "web", "phoenix.png"))
    # 16px 下徽章细节会糊，给 favicon 单独做一版高对比版本
    mark.resize((256, 256), Image.LANCZOS).save(
        os.path.join(ROOT, "web", "phoenix.ico"),
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("logo:", mark.size)


if __name__ == "__main__":
    main()

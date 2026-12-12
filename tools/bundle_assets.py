"""把凤凰女神运行期资产（透明底 + 四表情）收进仓库 phoenix-assets/。

只拷运行时要用的图，PSD 与拆分辅助图不进包，安装包体积可控。
"""
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.abspath(os.path.join(ROOT, "..", "..", "phoenix-vtuber"))
DST = os.path.join(ROOT, "phoenix-assets")

SKINS = {
    "01": ("01-主皮肤-黑金礼服", "透明底-黑金礼服.png", "表情-透明底"),
    "02": ("02-备用皮肤-圣光凤凰", "透明底-圣光凤凰.png", "表情-统一画布"),
    "03": ("03-备用皮肤-旗袍女神", "透明底-旗袍女神.png", "表情-统一画布"),
    "04": ("04-备用皮肤-日常轻礼服", "透明底-日常轻礼服.png", "表情-统一画布"),
    "05": ("05-备用皮肤-战斗女神", "透明底-战斗女神.png", "表情-统一画布"),
    "06": ("06-备用皮肤-烈焰战神", "透明底-烈焰战神.png", "表情-统一画布"),
    "07": ("07-备用皮肤-金羽休闲", "透明底-金羽休闲.png", "表情-统一画布"),
    "08": ("08-备用皮肤-凤纹旗袍", "透明底-凤纹旗袍.png", "表情-统一画布"),
    "09": ("09-备用皮肤-圣光金翼", "透明底-圣光金翼.png", "表情-统一画布"),
    "10": ("10-备用皮肤-金翼礼服", "透明底-金翼礼服.png", "表情-统一画布"),
}
FACES = ("微笑", "眨眼", "惊讶", "自信")


def main():
    if not os.path.isdir(SRC):
        raise SystemExit(f"找不到资产库：{SRC}")
    os.makedirs(DST, exist_ok=True)
    copied = 0
    for _id, (folder, base, face_dir) in SKINS.items():
        source_dir = os.path.join(SRC, folder)
        target_dir = os.path.join(DST, folder)
        os.makedirs(os.path.join(target_dir, face_dir), exist_ok=True)
        base_src = os.path.join(source_dir, base)
        if not os.path.isfile(base_src):
            # 06-10 的立绘是 .jpg 后缀
            base_src = os.path.splitext(base_src)[0] + ".jpg"
            base = os.path.basename(base_src)
        if os.path.isfile(base_src):
            shutil.copy2(base_src, os.path.join(target_dir, base))
            copied += 1
        for face in FACES:
            face_src = os.path.join(source_dir, face_dir, face + ".png")
            if os.path.isfile(face_src):
                shutil.copy2(face_src, os.path.join(target_dir, face_dir, face + ".png"))
                copied += 1
    # 角色配置：跟着资产一起走
    cfg_src = os.path.join(ROOT, "web", "phoenix", "character.json")
    with open(cfg_src, encoding="utf-8") as handle:
        character = json.load(handle)
    character["project"] = "Phoenix Studio One"
    with open(os.path.join(DST, "character.json"), "w", encoding="utf-8") as handle:
        json.dump(character, handle, ensure_ascii=False, indent=1)
    total = sum(os.path.getsize(os.path.join(root, name))
                for root, _dirs, files in os.walk(DST) for name in files)
    print(f"copied {copied} images -> {DST} ({total/1024/1024:.1f} MB)")


if __name__ == "__main__":
    main()

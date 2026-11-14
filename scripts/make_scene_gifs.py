#!/usr/bin/env python3
"""時計画面シーン GIF 生成スクリプト。

docs/scene_src/<scene>.webp（生成静止画）を入力に、シーン固有の
エフェクトアニメーションを重ねて app/assets/scenes/<scene>.gif
（240x240 / 16フレーム / 10fps）を出力する。

エフェクトは「全体の位置ずらし」ではなく、シーンの内容に結びついた
動き（花びら・雪・雨・落葉・湯気・波・提灯の揺れ・光の明滅など）を
粒子／ワープ／明暗で付ける。

使い方:
    python3 scripts/make_scene_gifs.py              # 原画のある全シーン
    python3 scripts/make_scene_gifs.py osechi ski   # 指定シーンのみ
"""
from __future__ import annotations

import math
import sys
import zlib
from pathlib import Path
from random import Random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

REPO = Path(__file__).resolve().parents[1]
SRC_DIR = REPO / "docs" / "scene_src"
OUT_DIR = REPO / "app" / "assets" / "scenes"
SIZE = 240
FRAMES = 16
DURATION_MS = 100  # 10fps

# シーン -> エフェクト
EFFECTS: dict[str, str] = {
    # フラッグシップ（動画化は後日差し替え予定。当面はエフェクト版）
    "fireworks": "sparkle",
    "joya": "snow",
    "beach": "waves",
    "hanami": "petals",
    "sunrise": "glow",
    "bonodori": "sway",
    # その日だけ・行事
    "osechi": "breathe",
    "hatsuuri": "confetti",
    "kagami_mochi": "sparkle",
    "seijin": "sparkle",
    "setsubun": "confetti",
    "ehomaki": "breathe",
    "valentine": "sparkle",
    "hinamatsuri": "petals",
    "shunbun": "petals",
    "nyuugaku": "petals",
    "koinobori": "sway",
    "kashiwa": "breathe",
    "hahanohi": "sparkle",
    "chichinohi": "sparkle",
    "tanabata": "sparkle",
    "doyo": "steam",
    "keirou": "breathe",
    "shubun": "leaves",
    "tsukimi": "glow",
    "halloween": "glow",
    "shichigosan": "confetti",
    "touji": "steam",
    "christmas": "snow",
    "toshikoshi": "steam",
    # 春
    "nanohana": "petals",
    "tulip": "petals",
    "picnic": "petals",
    "shiohigari": "waves",
    "takenoko": "breathe",
    "shincha": "breathe",
    "gw": "sparkle",
    "ichigogari": "sparkle",
    "sakuramochi": "petals",
    # 夏
    "ajisai": "rain",
    "amayadori": "rain",
    "kakigori": "sparkle",
    "nagashi_somen": "waves",
    "asagao": "breathe",
    "himawari": "glow",
    "pool": "waves",
    "bbq": "steam",
    "camp": "fireflies",
    "matsuri": "glow",
    "suika": "breathe",
    "ice": "sparkle",
    "senpuki": "sway",
    "fuurin": "sway",
    "radio_taiso": "breathe",
    "katorisenko": "steam",
    # 秋
    "momiji": "leaves",
    "kurihiroi": "leaves",
    "yakiimo": "steam",
    "sanma": "steam",
    "shinmai": "breathe",
    "undokai": "confetti",
    "kansha": "confetti",
    "hoshigaki": "sway",
    "ochiba": "leaves",
    "donguri": "leaves",
    # 冬
    "yukidaruma": "snow",
    "yukikaki": "snow",
    "kotatsu": "breathe",
    "nabe": "steam",
    "oosouji": "sparkle",
    "nengajo": "breathe",
    "kakizome": "breathe",
    "ski": "snow",
    "onsen": "steam",
    "mochitsuki": "breathe",
    "kamakura": "snow",
    "amazake": "steam",
    # 店舗
    "shinadashi": "breathe",
    "kenpin": "breathe",
    "nefuda": "breathe",
    "shishoku": "sparkle",
    "yuichi": "confetti",
    "junkai": "breathe",
    "cart": "breathe",
    "yuudou": "breathe",
    "ouen": "breathe",
    "kaiten": "glow",
    "heiten": "glow",
    "tanaoroshi": "breathe",
    "pop": "sparkle",
    "haitatsu": "breathe",
    "chirashi": "confetti",
    # 日常
    "sentaku": "sway",
    "soujiki": "breathe",
    "curry": "steam",
    "okashi": "sparkle",
    "gardening": "sparkle",
    "tsuri": "waves",
    "cycling": "breathe",
    "jogging": "breathe",
    "yoga": "breathe",
    "karaoke": "sparkle",
    "game": "glow",
    "eiga": "glow",
    "knitting": "breathe",
    "shogi": "breathe",
    "piano": "sparkle",
    "sauna": "steam",
    "neko": "breathe",
    # 店舗オペレーション
    "hacchu": "breathe",
    "receipt": "breathe",
    "kinko": "sparkle",
    "tsurisen": "sparkle",
    "tanafuda": "breathe",
    "haiki": "breathe",
    "kenshu": "breathe",
    "ondo": "breathe",
    "sendo": "breathe",
    "label": "breathe",
    "denshi": "sparkle",
    "kago": "sparkle",
    "annai": "breathe",
    "flier": "confetti",
    "uketsuke": "breathe",
    "denwa": "breathe",
    "packing": "sparkle",
    # お客様としての Muse
    "kaimono": "breathe",
    "yasai": "breathe",
    "sakana": "breathe",
    "hanaya": "sparkle",
    "dogu": "breathe",
    "pet": "bubbles",
    "selfregi": "sparkle",
    "foodcourt": "breathe",
    "ecobag": "breathe",
    "kuruma": "breathe",
}

# フラッグシップは *_src.webp を原画に使う場合の対応
SRC_ALIASES = {
    "fireworks": "fireworks_src",
    "joya": "joya_src",
    "beach": "beach_src",
    "hanami": "hanami_src",
    "sunrise": "sunrise_src",
    "bonodori": "bonodori_src",
}


def load_base(scene: str) -> Image.Image | None:
    names = [scene]
    if scene in SRC_ALIASES:
        names.insert(0, SRC_ALIASES[scene])
    for name in names:
        for ext in (".webp", ".png", ".jpg", ".jpeg"):
            p = SRC_DIR / f"{name}{ext}"
            if p.exists():
                im = Image.open(p).convert("RGB")
                w, h = im.size
                s = min(w, h)
                im = im.crop(((w - s) // 2, (h - s) // 2,
                              (w - s) // 2 + s, (h - s) // 2 + s))
                return im.resize((SIZE, SIZE), Image.LANCZOS)
    return None


def warp_rows(img: Image.Image, offsets: list[int]) -> Image.Image:
    """横帯（4px）ごとに x オフセットを付ける。端は端ピクセルで埋める。"""
    out = Image.new("RGB", img.size)
    band = 4
    for y0 in range(0, SIZE, band):
        strip = img.crop((0, y0, SIZE, min(y0 + band, SIZE)))
        dx = offsets[y0 // band]
        if dx > 0:
            pad = strip.crop((0, 0, 1, strip.height)).resize((dx, strip.height))
            out.paste(pad, (0, y0))
            out.paste(strip.crop((0, 0, SIZE - dx, strip.height)), (dx, y0))
        elif dx < 0:
            pad = strip.crop((SIZE - 1, 0, SIZE, strip.height)).resize((-dx, strip.height))
            out.paste(pad, (SIZE + dx, y0))
            out.paste(strip.crop((-dx, 0, SIZE, strip.height)), (0, y0))
        else:
            out.paste(strip, (0, y0))
    return out


def petal_sprite(color, w=11, h=7) -> Image.Image:
    sp = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(sp)
    d.ellipse([w // 2, h // 2, w // 2 + w, h // 2 + h], fill=color + (235,))
    d.ellipse([w // 2 + 2, h // 2 + 2, w // 2 + w - 3, h // 2 + h - 2],
              fill=(255, 255, 255, 60))
    return sp


def star_sprite(size: int, color) -> Image.Image:
    sp = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(sp)
    cx = cy = size
    r = size
    pts = []
    for i in range(8):
        ang = math.pi / 2 * i
        rr = r if i % 2 == 0 else r * 0.28
        pts.append((cx + rr * math.cos(ang), cy - rr * math.sin(ang)))
    d.polygon(pts, fill=color + (255,))
    return sp


class Particles:
    def __init__(self, seed_key: str, n: int):
        rng = Random(zlib.crc32(seed_key.encode()))
        self.items = [
            {
                "x": rng.uniform(0, SIZE),
                "y": rng.uniform(0, SIZE),
                "speed": rng.uniform(0.6, 1.6),
                "phase": rng.uniform(0, math.tau),
                "size": rng.uniform(0.7, 1.4),
                "rot": rng.uniform(0, 360),
            }
            for _ in range(n)
        ]


def apply_effect(base: Image.Image, effect: str, scene: str) -> list[Image.Image]:
    frames: list[Image.Image] = []
    parts = Particles(scene, 16)
    petal = petal_sprite((248, 168, 196))
    leaf = petal_sprite((216, 118, 44), 12, 8)
    star = star_sprite(9, (255, 224, 130))

    for t in range(FRAMES):
        ph = math.tau * t / FRAMES
        img = base.copy()

        # --- ワープ系（土台の動き） ---
        if effect == "sway":
            offs = [round(4.5 * (y / SIZE) * math.sin(ph + y * 0.012))
                    for y in range(0, SIZE, 4)]
            img = warp_rows(img, offs)
        elif effect == "waves":
            offs = []
            for y in range(0, SIZE, 4):
                k = max(0.0, (y / SIZE - 0.5) / 0.5)
                offs.append(round(4 * k * math.sin(ph * 1.0 + y * 0.10)))
            img = warp_rows(img, offs)
        elif effect == "breathe":
            big = base.resize((SIZE + 8, SIZE + 8), Image.LANCZOS)
            dy = int(2 + 2 * math.sin(ph))
            img = big.crop((4, dy, 4 + SIZE, dy + SIZE))
            img = ImageEnhance.Brightness(img).enhance(1.0 + 0.02 * math.sin(ph))

        if effect == "glow":
            img = ImageEnhance.Brightness(img).enhance(1.0 + 0.07 * math.sin(ph))
            warm = Image.new("RGB", (SIZE, SIZE), (255, 176, 92))
            img = Image.blend(img, Image.blend(img, warm, 0.25),
                              0.5 + 0.5 * math.sin(ph))

        # --- 粒子系（前景の動き） ---
        overlay = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)

        if effect in ("petals", "leaves"):
            sprite = petal if effect == "petals" else leaf
            for p in parts.items:
                yy = (p["y"] + t * 3.2 * p["speed"]) % (SIZE + 24) - 12
                xx = p["x"] + 10 * math.sin(t * 0.45 + p["phase"])
                sp = sprite.rotate(p["rot"] + t * 9 * p["speed"],
                                   resample=Image.BILINEAR, expand=True)
                overlay.paste(sp, (int(xx), int(yy)), sp)
        elif effect == "snow":
            for p in parts.items:
                yy = (p["y"] + t * 2.0 * p["speed"]) % (SIZE + 12) - 6
                xx = p["x"] + 6 * math.sin(t * 0.4 + p["phase"])
                r = 2.2 * p["size"]
                d.ellipse([xx - r, yy - r, xx + r, yy + r],
                          fill=(255, 255, 255, 235))
        elif effect == "rain":
            for p in parts.items:
                yy = (p["y"] + t * 26 * p["speed"]) % (SIZE + 30) - 15
                xx = p["x"] - yy * 0.12
                d.line([xx, yy, xx - 3, yy + 11],
                       fill=(178, 205, 238, 170), width=2)
        elif effect == "confetti":
            colors = [(235, 84, 110), (86, 178, 235), (250, 199, 72),
                      (112, 205, 118), (168, 120, 230)]
            for i, p in enumerate(parts.items):
                yy = (p["y"] + t * 3.6 * p["speed"]) % (SIZE + 16) - 8
                xx = p["x"] + 7 * math.sin(t * 0.5 + p["phase"])
                wdt = 5 * p["size"] * abs(math.cos(t * 0.6 + p["phase"]))
                d.rectangle([xx, yy, xx + max(1.5, wdt), yy + 4],
                            fill=colors[i % len(colors)] + (235,))
        elif effect == "sparkle":
            for i, p in enumerate(parts.items[:10]):
                s = 0.55 + 0.45 * math.sin(ph * 2 + p["phase"])
                sz = int(9 * p["size"] * s)
                if sz < 3:
                    continue
                sp = star_sprite(max(3, sz // 2), (255, 224, 130))
                overlay.paste(sp, (int(p["x"]), int(p["y"])), sp)
            for p in parts.items[10:]:
                d.ellipse([p["x"], p["y"], p["x"] + 2.5, p["y"] + 2.5],
                          fill=(255, 240, 190, 220))
        elif effect == "fireflies":
            glow_layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow_layer)
            for p in parts.items[:12]:
                xx = p["x"] + 16 * math.sin(t * 0.22 + p["phase"])
                yy = p["y"] + 10 * math.cos(t * 0.17 + p["phase"] * 2)
                a = int(120 + 110 * math.sin(ph * 2 + p["phase"]))
                gd.ellipse([xx - 5, yy - 5, xx + 5, yy + 5],
                           fill=(214, 246, 130, max(0, a)))
            glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(3))
            overlay = Image.alpha_composite(overlay, glow_layer)
            d = ImageDraw.Draw(overlay)
            for p in parts.items[:12]:
                xx = p["x"] + 16 * math.sin(t * 0.22 + p["phase"])
                yy = p["y"] + 10 * math.cos(t * 0.17 + p["phase"] * 2)
                d.ellipse([xx - 1.6, yy - 1.6, xx + 1.6, yy + 1.6],
                          fill=(240, 255, 180, 255))
        elif effect == "steam":
            steam_layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
            sd = ImageDraw.Draw(steam_layer)
            for p in parts.items[:9]:
                prog = ((t * 0.07 * p["speed"] + p["phase"] / math.tau) % 1.0)
                yy = SIZE * 0.78 - prog * SIZE * 0.52
                xx = p["x"] * 0.5 + SIZE * 0.25 + 8 * math.sin(prog * 5 + p["phase"])
                r = 7 + prog * 15
                a = int(105 * math.sin(prog * math.pi))
                sd.ellipse([xx - r, yy - r * 0.7, xx + r, yy + r * 0.7],
                           fill=(255, 255, 255, max(0, a)))
            steam_layer = steam_layer.filter(ImageFilter.GaussianBlur(4))
            overlay = Image.alpha_composite(overlay, steam_layer)
        elif effect == "bubbles":
            for p in parts.items[:12]:
                yy = (p["y"] - t * 3.4 * p["speed"]) % (SIZE + 16) - 8
                xx = p["x"] + 5 * math.sin(t * 0.5 + p["phase"])
                r = 3.5 * p["size"]
                d.ellipse([xx - r, yy - r, xx + r, yy + r],
                          outline=(220, 245, 255, 200), width=1)
                d.ellipse([xx - r * 0.4, yy - r * 0.5, xx, yy - r * 0.1],
                          fill=(255, 255, 255, 120))

        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        frames.append(img)
    return frames


def save_gif(frames: list[Image.Image], out: Path) -> None:
    """ffmpeg の palettegen/paletteuse で保存する（PIL 直保存の約半分の
    サイズになる）。ffmpeg が無い環境では PIL 保存にフォールバック。"""
    import shutil
    import subprocess
    import tempfile

    if shutil.which("ffmpeg"):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            for i, f in enumerate(frames):
                f.save(tdp / f"f{i:02d}.png")
            fps = 1000 // DURATION_MS
            subprocess.run(
                ["ffmpeg", "-y", "-framerate", str(fps), "-i",
                 str(tdp / "f%02d.png"), "-vf",
                 "palettegen=max_colors=128:stats_mode=diff",
                 str(tdp / "pal.png")],
                check=True, capture_output=True)
            subprocess.run(
                ["ffmpeg", "-y", "-framerate", str(fps), "-i",
                 str(tdp / "f%02d.png"), "-i", str(tdp / "pal.png"),
                 "-lavfi",
                 "paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle",
                 str(out)],
                check=True, capture_output=True)
        return
    frames[0].save(out, save_all=True, append_images=frames[1:],
                   duration=DURATION_MS, loop=0, optimize=True)


def main() -> int:
    targets = sys.argv[1:] or sorted(EFFECTS)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    done, missing = [], []
    for scene in targets:
        if scene not in EFFECTS:
            print(f"skip (no effect def): {scene}")
            continue
        base = load_base(scene)
        if base is None:
            missing.append(scene)
            continue
        frames = apply_effect(base, EFFECTS[scene], scene)
        out = OUT_DIR / f"{scene}.gif"
        save_gif(frames, out)
        done.append(scene)
        print(f"ok {scene} ({EFFECTS[scene]}) -> {out.name}")
    print(f"\ndone: {len(done)}, missing src: {len(missing)}")
    if missing:
        print("missing:", ", ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""②提案の完成画像を作る（元ポータル完コピ仕様 §7）。

- post  (縦4:5)  1080×1350 … 元写真を中央で切り抜くだけ（文字なし）
- square(正方形) 1080×1080 … 中央で切り抜く（手動投稿のみ）
- story (9:16)   1080×1920 … 中央で切り抜き＋本文2行を画像に焼き込む

ストーリーの文字入れ（§7-2 の実測に合わせる）:
- 画面の下半分に、下に向かって濃くなる黒グラデ（上60%≈135／70%≈70／下端≈40 の明るさ感）
- 1行目（見出し）: 白の太字・横中央・文字高さ≈画像幅の6%(約64px)・縦位置 上から約62%・長いと2行に折り返し
- 2行目（一言）  : 白の普通・約30px・見出しのすぐ下
- 文字に影を付けて明るい写真でも読めるように
- 折り返しは「文節・記号の前では切らない」。1行に収まらなければ文字を小さくする（元システムの“語の途中で改行”の不具合を是正）
- カラー絵文字（🍷🍻🐣 等）は NotoColorEmoji で描画する（テキストは Noto Sans CJK）

CLI: python proposal_image.py story <入力写真> <出力.jpg> "1行目" "2行目"
     python proposal_image.py post  <入力写真> <出力.jpg>
"""
import os
import re
from PIL import Image, ImageDraw, ImageFont

_F = "/usr/share/fonts/opentype/noto"
FONT_BOLD = os.path.join(_F, "NotoSansCJK-Bold.ttc")
FONT_REG = os.path.join(_F, "NotoSansCJK-Regular.ttc")
FONT_EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"

W_STORY, H_STORY = 1080, 1920
W_POST, H_POST = 1080, 1350
W_SQ = 1080

# 絵文字（主要レンジ＋ZWJ連結・異体字セレクタ・肌色修飾・地域旗）をひとかたまりで拾う。
_EMOJI = re.compile(
    "(?:[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002190-\U000021FF\U00002B00-\U00002BFF\U0000FE00-\U0000FE0F\U0001F900-\U0001F9FF\U000024C2\U00002122\U00002139\U0000203C\U00002049]"
    "[\U0000FE0F\U0000200D\U0001F3FB-\U0001F3FF\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF]*)")


def _is_emoji(s):
    return bool(_EMOJI.fullmatch(s))


def crop_cover(img, tw, th):
    """中央トリミングで (tw,th) を埋める（アスペクトを保ったまま cover）。"""
    img = img.convert("RGB")
    w, h = img.size
    scale = max(tw / w, th / h)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    left = (nw - tw) // 2
    top = (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))


def make_post(src, out):
    crop_cover(Image.open(src), W_POST, H_POST).save(out, "JPEG", quality=92)
    return out


def make_square(src, out):
    crop_cover(Image.open(src), W_SQ, W_SQ).save(out, "JPEG", quality=92)
    return out


# ── ストーリー文字入れ ────────────────────────────────────────────────
def _tokens(line):
    """行を「絵文字トークン」「テキストトークン」に分割（描画順を保つ）。"""
    out, i = [], 0
    for m in _EMOJI.finditer(line):
        if m.start() > i:
            out.append(("t", line[i:m.start()]))
        out.append(("e", m.group()))
        i = m.end()
    if i < len(line):
        out.append(("t", line[i:]))
    return out


_EMOJI_F = None
_EMOJI_CACHE = {}


def _emoji_img(s, size):
    """絵文字1つを目標の高さ(size*1.05)のカラー画像で返す（NotoColorEmojiは109pxのみ）。"""
    key = (s, size)
    if key in _EMOJI_CACHE:
        return _EMOJI_CACHE[key]
    global _EMOJI_F
    if _EMOJI_F is None:
        try:
            _EMOJI_F = ImageFont.truetype(FONT_EMOJI, 109)
        except Exception:
            _EMOJI_F = False
    img = None
    if _EMOJI_F:
        try:
            tmp = Image.new("RGBA", (160, 150), (0, 0, 0, 0))
            ImageDraw.Draw(tmp).text((4, 4), s, font=_EMOJI_F, embedded_color=True)
            b = tmp.getbbox()
            if b:
                crop = tmp.crop(b)
                th = max(1, int(size * 1.05))
                scale = th / crop.height
                img = crop.resize((max(1, int(crop.width * scale)), th), Image.LANCZOS)
        except Exception:
            img = None
    _EMOJI_CACHE[key] = img
    return img


def _line_width(draw, toks, tfont, efont, size):
    w = 0
    for k, s in toks:
        if k == "t":
            w += int(draw.textlength(s, font=tfont))
        else:
            im = _emoji_img(s, size)
            w += (im.width + int(size * 0.06)) if im else int(size)
    return w


def _draw_line(img, draw, toks, cx, y, tfont, efont, size, shadow=True):
    """トークン列を中央寄せで (cx,y) に描く。テキストは白＋影、絵文字はカラー画像を合成。"""
    total = _line_width(draw, toks, tfont, efont, size)
    x = cx - total // 2
    sh = max(2, size // 22)
    for k, s in toks:
        if k == "t":
            if shadow:
                for dx, dy in ((sh, sh), (-sh, sh), (sh, -sh), (-sh, -sh), (0, sh)):
                    draw.text((x + dx, y + dy), s, font=tfont, fill=(0, 0, 0, 170))
            draw.text((x, y), s, font=tfont, fill=(255, 255, 255, 255))
            x += int(draw.textlength(s, font=tfont))
        else:
            im = _emoji_img(s, size)
            if im:
                img.paste(im, (int(x), int(y + size * 0.08)), im)
                x += im.width + int(size * 0.06)
            else:
                x += int(size)


def _good_split(toks):
    """2行に割る時の“良い”切れ目（文節・記号の前では切らない）。
    割った後の行頭が閉じ記号にならず、行末が開き括弧にならない位置から、左右が最も揃う所を選ぶ。"""
    # トークンを文字単位へ（テキストは1文字ずつ、絵文字は1かたまり）。
    units = []
    for k, s in toks:
        if k == "t":
            for ch in s:
                units.append(("t", ch))
        else:
            units.append(("e", s))
    n = len(units)
    if n < 2:
        return None
    close = set("、。，．・！？!?）)】」』〉》”’…ー〜%％円")  # 行頭に来てほしくない
    openb = set("（(【「『〈《“‘")                               # 行末に来てほしくない
    best, bestcost = None, 10 ** 9
    for i in range(1, n):
        prev = units[i - 1][1]
        nxt = units[i][1]
        if nxt and nxt[-1] in close:
            continue
        if prev and prev[-1] in openb:
            continue
        cost = abs(i - n / 2)
        if cost < bestcost:
            bestcost, best = cost, i
    if best is None:
        return None
    return [units[:best], units[best:]]


def _units_to_toks(units):
    toks, buf = [], ""
    for k, s in units:
        if k == "t":
            buf += s
        else:
            if buf:
                toks.append(("t", buf)); buf = ""
            toks.append(("e", s))
    if buf:
        toks.append(("t", buf))
    return toks


def make_story(src, out, line1, line2=""):
    base = crop_cover(Image.open(src), W_STORY, H_STORY).convert("RGBA")
    # 下半分の黒グラデ（下ほど濃く）。上60%≈薄/下端≈濃。
    grad = Image.new("L", (1, H_STORY), 0)
    gpx = grad.load()
    half = H_STORY * 0.5
    for y in range(H_STORY):
        if y <= half:
            a = 0
        else:
            t = (y - half) / (H_STORY - half)        # 0..1
            a = int(255 * min(0.85, 0.85 * (t ** 0.6)))
        gpx[0, y] = a
    grad = grad.resize((W_STORY, H_STORY))
    overlay = Image.new("RGBA", (W_STORY, H_STORY), (0, 0, 0, 255))
    overlay.putalpha(grad)
    base = Image.alpha_composite(base, overlay)

    draw = ImageDraw.Draw(base)
    cx = W_STORY // 2
    margin = 80
    maxw = W_STORY - margin * 2

    # 1行目（見出し）：64px 目安から、2行に収めつつ必要なら縮小。
    size1 = int(W_STORY * 0.06)                       # ≈64
    toks1 = _tokens(line1.strip())
    lines1, f1, ef1 = None, None, None
    while size1 >= 44:
        f1 = ImageFont.truetype(FONT_BOLD, size1)
        ef1 = None
        if _line_width(draw, toks1, f1, ef1, size1) <= maxw:
            lines1 = [toks1]
            break
        sp = _good_split(toks1)
        if sp:
            l1 = _units_to_toks(sp[0]); l2 = _units_to_toks(sp[1])
            if max(_line_width(draw, l1, f1, ef1, size1),
                   _line_width(draw, l2, f1, ef1, size1)) <= maxw:
                lines1 = [l1, l2]
                break
        size1 -= 4
    if lines1 is None:
        f1 = ImageFont.truetype(FONT_BOLD, 44); ef1 = None
        sp = _good_split(toks1)
        lines1 = [_units_to_toks(sp[0]), _units_to_toks(sp[1])] if sp else [toks1]

    # 2行目（一言）：30px 目安、1行に収まるよう必要なら少し縮小。
    size2 = 30
    toks2 = _tokens(line2.strip()) if line2 else []
    f2 = ImageFont.truetype(FONT_REG, size2); ef2 = None
    while toks2 and size2 >= 22 and _line_width(draw, toks2, f2, ef2, size2) > maxw:
        size2 -= 2
        f2 = ImageFont.truetype(FONT_REG, size2); ef2 = None

    # 縦位置：見出しの1行目を上から約62%に。複数行は上に積む。
    gap1 = int(size1 * 1.28)
    y0 = int(H_STORY * 0.62)
    for idx, ln in enumerate(lines1):
        _draw_line(base, draw, ln, cx, y0 + idx * gap1, f1, ef1, size1)
    if toks2:
        y2 = y0 + len(lines1) * gap1 + int(size1 * 0.35)
        _draw_line(base, draw, toks2, cx, y2, f2, ef2, size2)

    base.convert("RGB").save(out, "JPEG", quality=92)
    return out


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    if not a:
        print("usage: proposal_image.py story|post|square <src> <out> [line1] [line2]")
        raise SystemExit(1)
    kind, src, out = a[0], a[1], a[2]
    if kind == "story":
        make_story(src, out, a[3] if len(a) > 3 else "", a[4] if len(a) > 4 else "")
    elif kind == "post":
        make_post(src, out)
    elif kind == "square":
        make_square(src, out)
    print("wrote", out)

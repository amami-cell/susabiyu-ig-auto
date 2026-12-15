# -*- coding: utf-8 -*-
"""鮨処すさび湯（京都・四条烏丸）フィード投稿画像（4:5・1080x1350）の和モダン意匠。
三条/ぎふやと同じ「写真全面＋文字焼き込み」方式（gifuya_design のヘルパーを流用）だが、
見た目はストーリーで作った和モダン（墨×生成り×金・明朝）に統一。上品・完全個室の世界観。

3案:
  ① render_tate  縦書き大明朝（軸装風）
  ② render_obi   生成りの帯（献立エディトリアル）
  ③ render_maru  円窓（まる窓）

  from karasuma_feed_design import render_tate, render_obi, render_maru
  render_obi("in.jpg", "out.jpg", "まぐろ中とろ", "とろける脂と赤身の甘み、中とろ。", sub="SUSHI")
"""
import os
import urllib.request
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from gifuya_design import _cover, _font, _SERIF_PATH, _GOTHIC_PATH

W, H = 1080, 1350
HERE = os.path.dirname(os.path.abspath(__file__))

# 和モダン配色（ストーリーの YTHEMES.wamodan と揃える）
BASE = (20, 16, 12)        # 墨
INK = (244, 237, 221)      # 生成り
SUB = (203, 190, 159)      # 淡い金生成り
ACCENT = (216, 179, 106)   # 金
SLAB = (123, 59, 46)       # 弁柄
CREAM = (240, 233, 216)    # 生成りの帯地
CREAM_INK = (38, 30, 24)   # 帯上の文字（墨）

# 烏丸(上品)は三条の大衆ロゴを使わず、既定は明朝の屋号テキスト。
# ロゴ画像を使いたい時だけ環境変数 KARASUMA_FEED_LOGO にパスを渡す（実行時に参照）。


def _mincho(size):
    return _font(_SERIF_PATH, size)


def _gothic(size):
    return _font(_GOTHIC_PATH, size)


# 地名「四条烏丸」の書体。候補を増やして提案できるようにレジストリ化。
# ・毛筆系: kouzan(青柳衡山毛筆/apt), yujimai(行書), yujiboku(行草), yujisyuku(楷書)
# ・明朝系: mincho(IPA明朝), shippori(しっぽり明朝), zenold(Zen Old明朝), hina(ひな明朝), kaisei(解星), notoserif(Noto Serif)
# ・その他: klee(楷書・手書き風), gothic(ゴシック)
# Yuji系は「四条烏丸」の漢字字形が同一のため見分けが付きにくい点に注意。
# 既定は自然なウェイト（faux-boldはOFF）。太らせたい時だけ KARASUMA_BRUSH_STROKE_RATIO を上げる。
_BRUSH_FAMILY = os.environ.get("KARASUMA_BRUSH_FAMILY", "kouzan")
_BRUSH_STROKE_RATIO = float(os.environ.get("KARASUMA_BRUSH_STROKE_RATIO", "0.0"))

# family -> (localパス候補, GoogleFonts oflディレクトリ, GoogleFontsファイル名)
# builtin("mincho"/"gothic")は _mincho/_gothic を直接使う。
_FONT_REG = {
    "kouzan":    (["/usr/share/fonts/truetype/aoyagi-kouzan-t/AoyagiKouzanT.ttf"], None, None),
    "yujimai":   ([], "yujimai", "YujiMai-Regular.ttf"),
    "yujiboku":  ([], "yujiboku", "YujiBoku-Regular.ttf"),
    "yujisyuku": ([], "yujisyuku", "YujiSyuku-Regular.ttf"),
    "shippori":  ([], "shipporimincho", "ShipporiMincho-Regular.ttf"),
    "zenold":    ([], "zenoldmincho", "ZenOldMincho-Regular.ttf"),
    "hina":      ([], "hinamincho", "HinaMincho-Regular.ttf"),
    "kaisei":    ([], "kaiseitokumin", "KaiseiTokumin-Regular.ttf"),
    "klee":      ([], "kleeone", "KleeOne-Regular.ttf"),
    # notoserif = ぎふや福岡系の Noto Serif CJK JP（クセのない明朝・太め）。
    # fonts-noto-cjk-extra は weight別ttc(SemiBold/Medium/Black等)で入るためSemiBoldを優先。
    "notoserif": ([
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-SemiBold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Medium.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Black.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJKjp-Bold.otf",
    ], None, None),
}

_name_family = _BRUSH_FAMILY
_name_override = None   # ギャラリー等で全意匠を同一書体にしたい時に設定
_name_cache = {}   # family -> 解決済みパス("" なら明朝フォールバック)

# 確定した地名の書体（意匠ごと）。09(縦ロゴ+地名)=yujiboku(筆) / 10(地名特大)=kaisei(明朝)。
# 環境変数 KARASUMA_FONT_09 / KARASUMA_FONT_10 で上書き可。
FONT_TATE_J = os.environ.get("KARASUMA_FONT_09", "yujiboku")
FONT_TATE_K = os.environ.get("KARASUMA_FONT_10", "notoserif")


# 屋号・ハンドル・地名・ジャンル表記の差し替え口。既定は鮨処すさび湯（karasuma）＝
# 既定値のままなら karasuma の出力は一切変わらない。他店（例：熊の鳥焼）を同じ和モダン
# 意匠で焼く時だけ set_brand() で上書きする（nagagutsu_feed の wamodan 分岐が使用）。
BRAND = "鮨処すさび湯"
HANDLE = "@susabiyu_kyoto"
PLACE = "四条烏丸"
KICKER = "SUSHI・KYOTO"


def set_brand(brand=None, handle=None, place=None, kicker=None):
    """和モダン意匠の屋号/ハンドル/地名/ジャンルを差し替える。None の項目は現状維持。"""
    global BRAND, HANDLE, PLACE, KICKER
    if brand is not None:
        BRAND = brand
    if handle is not None:
        HANDLE = handle
    if place is not None:
        PLACE = place
    if kicker is not None:
        KICKER = kicker


def set_name_font(family):
    """地名の書体をランタイムで全意匠一括切替（ギャラリー生成用）。Noneで解除。"""
    global _name_override
    _name_override = family


def _brush_for(default_family, size):
    """意匠ごとの既定書体で地名フォントを返す。ギャラリーoverride中はそちらを優先。"""
    global _name_family
    _name_family = _name_override or default_family
    return _brush(size)


def _bstroke(size):
    return max(0, int(round(size * _BRUSH_STROKE_RATIO)))


def _resolve_font_path(family):
    if family in _name_cache:
        return _name_cache[family]
    # 既定familyのみ KARASUMA_BRUSH_FONT / KARASUMA_BRUSH_URLS の上書きを尊重
    path = ""
    ov = os.environ.get("KARASUMA_BRUSH_FONT", "") if family == _BRUSH_FAMILY else ""
    if ov and os.path.exists(ov):
        path = ov
        print("[KARASUMA][FONT] %s ローカル指定:" % family, ov)
    reg = _FONT_REG.get(family)
    if not path and reg:
        locals_, gfdir, gffile = reg
        for lp in locals_:
            if os.path.exists(lp) and os.path.getsize(lp) > 50000:
                path = lp
                print("[KARASUMA][FONT] %s ローカル候補:" % family, lp, os.path.getsize(lp), "B")
                break
        if not path and gfdir:
            cache = os.path.join(HERE, "_font_%s.ttf" % family)
            urls = [u for u in os.environ.get("KARASUMA_BRUSH_URLS", "").split(",")
                    if u.strip() and family == _BRUSH_FAMILY] or [
                "https://raw.githubusercontent.com/google/fonts/main/ofl/%s/%s" % (gfdir, gffile),
                "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/%s/%s" % (gfdir, gffile),
            ]
            if os.path.exists(cache) and os.path.getsize(cache) > 50000:
                path = cache
                print("[KARASUMA][FONT] %s キャッシュ:" % family, cache)
            else:
                for u in urls:
                    try:
                        req = urllib.request.Request(u.strip(), headers={"User-Agent": "Mozilla/5.0"})
                        with urllib.request.urlopen(req, timeout=40) as r:
                            data = r.read()
                        if len(data) > 50000 and data[:4] in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
                            with open(cache, "wb") as f:
                                f.write(data)
                            path = cache
                            print("[KARASUMA][FONT] %s 取得OK:" % family, u, len(data), "B")
                            break
                        print("[KARASUMA][FONT] %s 不正データ(%dB) skip: %s" % (family, len(data), u))
                    except Exception as e:
                        print("[KARASUMA][FONT] %s 取得失敗 skip: %s %r" % (family, u, e))
    if not path:
        print("[KARASUMA][FONT] %s 解決できず→明朝フォールバック" % family)
    _name_cache[family] = path
    return path


def _brush(size):
    fam = _name_family
    if fam == "mincho":
        return _mincho(size)
    if fam == "gothic":
        return _gothic(size)
    p = _resolve_font_path(fam)
    if p:
        try:
            return _font(p, size)
        except Exception as e:
            print("[KARASUMA][FONT] _font失敗→明朝:", repr(e), "path=", p)
    return _mincho(size)


def _logo_white(max_w, max_h=190):
    """ロゴを幅・高さ両方に収めて返す（縦長ワードマークが巨大化しないよう高さ基準も効かせる）。"""
    cands = [p for p in [os.environ.get("KARASUMA_FEED_LOGO", "")] if p]
    for p in cands:
        if os.path.exists(p):
            try:
                im = Image.open(p).convert("RGBA")
                r = min(max_w / im.width, max_h / im.height, 1.0)
                if r < 1.0:
                    im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
                return im
            except Exception:
                continue
    return None


def _shadow_text(img, xy, text, font, fill=INK, anchor=None, sh=(0, 0, 0, 150), off=((2, 2), (3, 3)), stroke=0):
    d = ImageDraw.Draw(img)
    x, y = xy
    mfill = fill + (255,) if len(fill) == 3 else fill
    for dx, dy in off:
        d.text((x + dx, y + dy), text, font=font, fill=sh, anchor=anchor,
               stroke_width=stroke, stroke_fill=sh)
    d.text((x, y), text, font=font, fill=mfill, anchor=anchor,
           stroke_width=stroke, stroke_fill=mfill)


def _wrap(text, font, max_w):
    """句読点/読点で優先的に折り、無ければ文字数で折る。"""
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    def w(s):
        b = d.textbbox((0, 0), s, font=font); return b[2] - b[0]
    if w(text) <= max_w:
        return [text]
    lines, cur = [], ""
    for ch in text:
        if w(cur + ch) > max_w and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines[:3]


def _grad_top_bottom(base, top=300, top_a=150, bot=460, bot_a=190):
    ov = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(ov)
    for y in range(0, top):
        d.line([(0, y), (W, y)], fill=int(top_a * (1 - y / top)))
    for y in range(H - bot, H):
        t = (y - (H - bot)) / bot
        d.line([(0, y), (W, y)], fill=int(bot_a * t))
    ov = ov.filter(ImageFilter.GaussianBlur(18))
    black = Image.new("RGB", (W, H), (8, 6, 4))
    return Image.composite(black, base, ov).convert("RGBA")


def _place_logo_or_text(img, x, y, max_w=360):
    lg = _logo_white(max_w, 200)
    if lg is not None:
        img.alpha_composite(lg, (x, y))
        return y + lg.height
    _shadow_text(img, (x, y), "鮨処すさび湯", _mincho(72), fill=INK)
    return y + 92


# ── 案①：縦書き大明朝（軸装風）──────────────────────────────
def render_tate(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    base = _cover(Image.open(src), W, H).convert("RGBA")
    base = _grad_top_bottom(base, top=320, top_a=140, bot=520, bot_a=170)
    # 右側もほんのり沈めて縦書きを読ませる
    ov = Image.new("L", (W, H), 0); d = ImageDraw.Draw(ov)
    for x in range(W - 360, W):
        d.line([(x, 0), (x, H)], fill=int(120 * ((x - (W - 360)) / 360)))
    ov = ov.filter(ImageFilter.GaussianBlur(24))
    base = Image.composite(Image.new("RGB", (W, H), (8, 6, 4)), base, ov).convert("RGBA")

    d = ImageDraw.Draw(base)
    # 左上：白ロゴ＋SUSHI・KYOTO
    yb = _place_logo_or_text(base, 60, 56, 380)
    _shadow_text(base, (62, yb + 8), "SUSHI・KYOTO", _gothic(24), fill=ACCENT)
    # 右上：上品バッジ
    bf = _gothic(26)
    bb = d.textbbox((0, 0), badge, font=bf)
    _shadow_text(base, (W - 60 - (bb[2] - bb[0]), 64), badge, bf, fill=INK)
    # 右：金の縦罫＋縦書き料理名（大明朝）
    d.rectangle([W - 96, 250, W - 93, 250 + 360], fill=ACCENT)
    vf = _mincho(96 if len(name) <= 7 else (78 if len(name) <= 10 else 62))
    from gifuya_design import _draw_vertical
    _draw_vertical(base, name, right_x=W - 120, top_y=250, font=vf, fill=INK)
    # 左下：金の短罫＋説明文
    d.rectangle([60, H - 300, 168, H - 297], fill=ACCENT)
    df = _mincho(40)
    y = H - 268
    for ln in _wrap(desc, df, W - 380):
        _shadow_text(base, (60, y), ln, df, fill=(241, 231, 210)); y += 58
    _shadow_text(base, (60, H - 90), "@susabiyu_kyoto", _gothic(26), fill=ACCENT)
    base.convert("RGB").save(out, quality=quality)
    return out


# ── 案②：生成りの帯（献立エディトリアル）───────────────────────
def render_obi(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    BAND = int(H * 0.36)
    photo = _cover(Image.open(src), W, H - BAND + 40).convert("RGBA")
    base = Image.new("RGBA", (W, H), CREAM + (255,))
    base.alpha_composite(photo, (0, 0))
    d = ImageDraw.Draw(base)
    # 帯（生成り）＋上辺に金の細線
    by = H - BAND
    d.rectangle([0, by, W, H], fill=CREAM + (255,))
    d.rectangle([0, by, W, by + 4], fill=ACCENT)
    # 写真右上：上品バッジ（墨地の小札）
    bf = _gothic(26); bb = d.textbbox((0, 0), badge, font=bf)
    d.rounded_rectangle([W - 96 - (bb[2] - bb[0]), 48, W - 40, 100], radius=8, fill=(16, 12, 10, 210))
    d.text((W - 68 - (bb[2] - bb[0]), 60), badge, font=bf, fill=INK + (255,))
    # 写真左上：白ロゴ
    _place_logo_or_text(base, 56, 52, 360)
    # 帯の中：欧文サブ → 料理名（明朝・墨・大）→ 説明文 → 罫 → ロゴ的テキスト＋handle
    x = 70
    d.text((x, by + 44), sub, font=_gothic(26), fill=SLAB + (255,))
    nf = _mincho(84 if len(name) <= 9 else (66 if len(name) <= 13 else 54))
    d.text((x, by + 84), name, font=nf, fill=CREAM_INK + (255,))
    df = _mincho(38)
    y = by + 84 + nf.size + 22
    for ln in _wrap(desc, df, W - 140):
        d.text((x, y), ln, font=df, fill=(70, 58, 46, 255)); y += 54
    d.rectangle([x, H - 96, x + 96, H - 93], fill=ACCENT)
    d.text((x, H - 78), "鮨処すさび湯　@susabiyu_kyoto", font=_gothic(28), fill=CREAM_INK + (255,))
    base.convert("RGB").save(out, quality=quality)
    return out


# ── 案③：円窓（まる窓）─────────────────────────────────────
def render_maru(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    base = Image.new("RGBA", (W, H), BASE + (255,))
    # 墨地に微かな縦グラデ
    ov = Image.new("L", (W, H), 0); dd = ImageDraw.Draw(ov)
    for y in range(H):
        dd.line([(0, y), (W, y)], fill=int(30 * (y / H)))
    base = Image.composite(Image.new("RGB", (W, H), (6, 5, 4)), base.convert("RGB"), ov).convert("RGBA")
    d = ImageDraw.Draw(base)
    # 円窓（中央やや上）
    D = 760
    cx, cy = W // 2, 600
    photo = _cover(Image.open(src), D, D).convert("RGBA")
    mask = Image.new("L", (D, D), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, D, D], fill=255)
    base.paste(photo, (cx - D // 2, cy - D // 2), mask)
    # 金の細いリング
    for wgt, col in ((6, ACCENT), (2, (150, 120, 70))):
        d.ellipse([cx - D // 2 - wgt, cy - D // 2 - wgt, cx + D // 2 + wgt, cy + D // 2 + wgt],
                  outline=col, width=wgt)
    # 上：屋号＋SUSHI・KYOTO（中央）
    yb = 60
    lg = _logo_white(360, 180)
    if lg is not None:
        base.alpha_composite(lg, (cx - lg.width // 2, yb)); yb2 = yb + lg.height + 6
    else:
        _shadow_text(base, (cx, yb), "鮨処すさび湯", _mincho(68), fill=INK, anchor="ma"); yb2 = yb + 84
    d.text((cx, yb2), "SUSHI・KYOTO", font=_gothic(24), fill=ACCENT + (255,), anchor="ma")
    # 下：料理名（中央・大明朝）＋説明文＋バッジ
    ny = cy + D // 2 + 44
    nf = _mincho(76 if len(name) <= 10 else 60)
    d.text((cx, ny), name, font=nf, fill=INK + (255,), anchor="ma")
    df = _mincho(36)
    y = ny + nf.size + 20
    for ln in _wrap(desc, df, W - 200):
        d.text((cx, y), ln, font=df, fill=SUB + (255,), anchor="ma"); y += 50
    d.text((cx, H - 78), "【 " + badge + " 】", font=_gothic(26), fill=ACCENT + (255,), anchor="ma")
    base.convert("RGB").save(out, quality=quality)
    return out


DESIGNS = [("tate", "案① 縦書き大明朝(軸装風)", render_tate),
           ("obi", "案② 生成りの帯(献立)", render_obi),
           ("maru", "案③ 円窓(まる窓)", render_maru)]


# ── 案①（縦書き大明朝）ベースの構成バリエーション ─────────────────
def _prep(src, top_a=140, bot_a=180, right_a=110):
    base = _cover(Image.open(src), W, H).convert("RGBA")
    base = _grad_top_bottom(base, top=320, top_a=top_a, bot=520, bot_a=bot_a)
    if right_a:
        ov = Image.new("L", (W, H), 0); d = ImageDraw.Draw(ov)
        for x in range(W - 380, W):
            d.line([(x, 0), (x, H)], fill=int(right_a * ((x - (W - 380)) / 380)))
        ov = ov.filter(ImageFilter.GaussianBlur(24))
        base = Image.composite(Image.new("RGB", (W, H), (8, 6, 4)), base, ov).convert("RGBA")
    return base


def _vfont(name, big=96):
    return _mincho(big if len(name) <= 7 else (int(big * 0.81) if len(name) <= 10 else int(big * 0.65)))


# ①B：表紙風（上中央の屋号＋上下の金横罫＋右の縦書き大＋下中央にキャッチ1行）
def render_tate_b(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    from gifuya_design import _draw_vertical
    base = _prep(src, top_a=175, bot_a=205, right_a=120)
    d = ImageDraw.Draw(base)
    d.text((W // 2, 52), "鮨処すさび湯", font=_mincho(72), fill=INK + (255,), anchor="ma")
    d.text((W // 2, 136), "SUSHI・KYOTO", font=_gothic(24), fill=ACCENT + (255,), anchor="ma")
    d.rectangle([90, 188, W - 90, 191], fill=ACCENT)
    d.rectangle([90, H - 176, W - 90, H - 173], fill=ACCENT)
    _draw_vertical(base, name, right_x=W - 96, top_y=230, font=_vfont(name, 100), fill=INK)
    df = _mincho(38)
    _shadow_text(base, (W // 2, H - 150), _wrap(desc, df, W - 300)[0], df, fill=(241, 231, 210), anchor="ma")
    _shadow_text(base, (92, 60), badge, _gothic(24), fill=SUB)
    base.convert("RGB").save(out, quality=quality)
    return out


# ①D：右の縦書き＋足元に生成りの細帯（説明を墨文字で最も読みやすく）
def render_tate_d(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    from gifuya_design import _draw_vertical
    band = 156
    base = _prep(src, top_a=140, bot_a=40, right_a=120)
    d = ImageDraw.Draw(base)
    _place_logo_or_text(base, 60, 54, 300)
    _shadow_text(base, (62, 120), "SUSHI・KYOTO", _gothic(22), fill=ACCENT)
    bf = _gothic(24); bb = d.textbbox((0, 0), badge, font=bf)
    _shadow_text(base, (W - 60 - (bb[2] - bb[0]), 62), badge, bf, fill=INK)
    d.rectangle([W - 96, 214, W - 93, 214 + 330], fill=ACCENT)
    _draw_vertical(base, name, right_x=W - 120, top_y=214, font=_vfont(name, 92), fill=INK)
    by = H - band
    d.rectangle([0, by, W, H], fill=CREAM + (255,))
    d.rectangle([0, by, W, by + 4], fill=ACCENT)
    df = _mincho(36)
    d.text((64, by + 34), _wrap(desc, df, W - 128)[0], font=df, fill=CREAM_INK + (255,))
    d.text((64, by + 92), "鮨処すさび湯　@susabiyu_kyoto", font=_gothic(24), fill=CREAM_INK + (255,))
    base.convert("RGB").save(out, quality=quality)
    return out


# ①E：額装風（四隅の金L字＋上中央の屋号＋右の縦書き＋左下に金二本罫＋説明）
def render_tate_e(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    from gifuya_design import _draw_vertical
    base = _prep(src, top_a=155, bot_a=195, right_a=110)
    d = ImageDraw.Draw(base)
    m, L, t = 46, 74, 6
    for x, y, dx, dy in [(m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)]:
        d.line([(x, y), (x + dx * L, y)], fill=ACCENT, width=t)
        d.line([(x, y), (x, y + dy * L)], fill=ACCENT, width=t)
    d.text((W // 2, 60), "鮨処すさび湯", font=_mincho(68), fill=INK + (255,), anchor="ma")
    d.text((W // 2, 142), "SUSHI・KYOTO", font=_gothic(22), fill=ACCENT + (255,), anchor="ma")
    _draw_vertical(base, name, right_x=W - 104, top_y=228, font=_vfont(name, 88), fill=INK)
    d.rectangle([84, H - 250, 192, H - 247], fill=ACCENT)
    d.rectangle([84, H - 236, 192, H - 233], fill=ACCENT)
    df = _mincho(38)
    y = H - 206
    for ln in _wrap(desc, df, W - 360):
        _shadow_text(base, (84, y), ln, df, fill=(241, 231, 210)); y += 56
    base.convert("RGB").save(out, quality=quality)
    return out


# 案①ファミリー（ベース＋構成違い）
TATE_VARIANTS = [
    ("tateA", "①A 軸装(ベース)", render_tate),
    ("tateB", "①B 表紙風(上下金罫・中央屋号)", render_tate_b),
    ("tateD", "①D 縦書き＋生成り足元帯", render_tate_d),
    ("tateE", "①E 額装風(四隅の金飾り)", render_tate_e),
]


def _logo_at(base, x, y, max_w, center=False, max_h=130):
    """ロゴ画像(KARASUMA_FEED_LOGO)を置く。無ければ明朝の屋号テキストにフォールバック。
    戻り値=(下端y, 幅)。"""
    lg = _logo_white(max_w, max_h)
    if lg is None:
        if center:
            ImageDraw.Draw(base).text((x, y), BRAND, font=_mincho(72), fill=INK + (255,), anchor="ma")
            return (y + 92, 420)
        _shadow_text(base, (x, y), BRAND, _mincho(72), fill=INK)
        return (y + 92, 420)
    base.alpha_composite(lg, (x - lg.width // 2 if center else x, y))
    return (y + lg.height, lg.width)


# ①F ロゴ軸装：左上にロゴ＋金線＋「京都・四条烏丸」／右に縦書き名／左下に説明
def render_tate_f(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    from gifuya_design import _draw_vertical
    base = _prep(src, top_a=155, bot_a=190, right_a=118)
    d = ImageDraw.Draw(base)
    yb, _ = _logo_at(base, 60, 54, 440, max_h=210)
    d.rectangle([62, yb + 14, 62 + 300, yb + 18], fill=ACCENT)
    _shadow_text(base, (62, yb + 30), "京都・四条烏丸", _gothic(46), fill=ACCENT)
    d.rectangle([W - 96, 264, W - 93, 264 + 356], fill=ACCENT)
    _draw_vertical(base, name, right_x=W - 120, top_y=264, font=_vfont(name, 96), fill=INK)
    d.rectangle([60, H - 300, 168, H - 297], fill=ACCENT)
    df = _mincho(40); y = H - 268
    for ln in _wrap(desc, df, W - 380):
        _shadow_text(base, (60, y), ln, df, fill=(241, 231, 210)); y += 58
    _shadow_text(base, (60, H - 90), "@susabiyu_kyoto", _gothic(26), fill=ACCENT)
    base.convert("RGB").save(out, quality=quality)
    return out


# ①G ロゴ表紙：上中央にロゴ＋「四条烏丸｜完全個室」＋上下金罫／右に縦書き名／下中央にキャッチ
def render_tate_g(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    from gifuya_design import _draw_vertical
    base = _prep(src, top_a=180, bot_a=205, right_a=120)
    d = ImageDraw.Draw(base)
    yb, _ = _logo_at(base, W // 2, 46, 480, center=True, max_h=210)
    d.text((W // 2, yb + 10), "四条烏丸｜完全個室", font=_gothic(38), fill=ACCENT + (255,), anchor="ma")
    d.rectangle([90, yb + 64, W - 90, yb + 67], fill=ACCENT)
    d.rectangle([90, H - 176, W - 90, H - 173], fill=ACCENT)
    _draw_vertical(base, name, right_x=W - 96, top_y=max(238, yb + 92), font=_vfont(name, 100), fill=INK)
    df = _mincho(38)
    _shadow_text(base, (W // 2, H - 150), _wrap(desc, df, W - 300)[0], df, fill=(241, 231, 210), anchor="ma")
    base.convert("RGB").save(out, quality=quality)
    return out


# ①H 地名意匠：左上ロゴ／右に縦書き名／左に「四条烏丸」を金の縦書きで意匠化／左下に説明
def render_tate_h(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    from gifuya_design import _draw_vertical
    base = _prep(src, top_a=155, bot_a=190, right_a=122)
    d = ImageDraw.Draw(base)
    yb, _ = _logo_at(base, 60, 54, 380, max_h=200)
    _shadow_text(base, (62, yb + 10), "SUSHI・KYOTO", _gothic(22), fill=ACCENT)
    d.rectangle([W - 96, 250, W - 93, 250 + 344], fill=ACCENT)
    _draw_vertical(base, name, right_x=W - 120, top_y=250, font=_vfont(name, 92), fill=INK)
    # 左に地名を金の縦書きで大きく（意匠）
    gy = yb + 54
    d.rectangle([188, gy, 191, gy + 372], fill=ACCENT)
    _draw_vertical(base, "四条烏丸", right_x=176, top_y=gy, font=_mincho(88), fill=ACCENT)
    df = _mincho(38); y = H - 210
    for ln in _wrap(desc, df, W - 430):
        _shadow_text(base, (60, y), ln, df, fill=(241, 231, 210)); y += 54
    _shadow_text(base, (60, H - 92), "@susabiyu_kyoto", _gothic(24), fill=ACCENT)
    base.convert("RGB").save(out, quality=quality)
    return out


# 案①ロゴ入りファミリー（ロゴ使用＋地名を意匠に）
TATE_LOGO_VARIANTS = [
    ("logoF", "①F ロゴ軸装＋京都・四条烏丸", render_tate_f),
    ("logoG", "①G ロゴ表紙＋四条烏丸｜完全個室", render_tate_g),
    ("logoH", "①H 地名意匠(四条烏丸を金縦書き)", render_tate_h),
]


def _logo_h(max_w, max_h):
    """横向きロゴ(KARASUMA_FEED_LOGO_H)。無ければ縦ロゴにフォールバック。"""
    for env in ("KARASUMA_FEED_LOGO_H", "KARASUMA_FEED_LOGO"):
        p = os.environ.get(env, "")
        if p and os.path.exists(p):
            try:
                im = Image.open(p).convert("RGBA")
                r = min(max_w / im.width, max_h / im.height, 1.0)
                if r < 1.0:
                    im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
                return im
            except Exception:
                continue
    return None


def _hname(base, name, x, y, maxw, max_px=96, min_px=44, align="center", color=INK):
    """料理名を横書きで（1行に収まるようフィット）。戻り値=使用フォントpx。"""
    d = ImageDraw.Draw(base)
    sz = max_px
    while sz > min_px:
        if d.textbbox((0, 0), name, font=_mincho(sz))[2] <= maxw:
            break
        sz -= 3
    _shadow_text(base, (x, y), name, _mincho(sz), fill=color, anchor=("ma" if align == "center" else "la"))
    return sz


# ①I 横ロゴ：横向きロゴを上部中央に、料理名は下部に横書き（大明朝）
def render_tate_i(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    base = _prep(src, top_a=180, bot_a=210, right_a=0)
    d = ImageDraw.Draw(base)
    lg = _logo_h(900, 300)
    if lg is not None:
        base.alpha_composite(lg, (W // 2 - lg.width // 2, 60)); yb = 60 + lg.height
    else:
        d.text((W // 2, 66), "鮨処すさび湯", font=_mincho(76), fill=INK + (255,), anchor="ma"); yb = 168
    d.text((W // 2, yb + 14), badge, font=_gothic(30), fill=ACCENT + (255,), anchor="ma")
    # 下部：金の短罫＋料理名（横・大）＋説明
    d.rectangle([W // 2 - 60, H - 320, W // 2 + 60, H - 317], fill=ACCENT)
    _hname(base, name, W // 2, H - 288, W - 200, max_px=100, align="center")
    df = _mincho(38)
    _shadow_text(base, (W // 2, H - 150), _wrap(desc, df, W - 240)[0], df, fill=(241, 231, 210), anchor="ma")
    _shadow_text(base, (W // 2, H - 92), "@susabiyu_kyoto", _gothic(24), fill=ACCENT, anchor="ma")
    base.convert("RGB").save(out, quality=quality)
    return out


# ①J 縦ロゴを右上に大きく＋料理名は下部に横書き
def render_tate_j(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    base = _prep(src, top_a=165, bot_a=210, right_a=150)
    d = ImageDraw.Draw(base)
    lg = _logo_white(520, 640)
    if lg is not None:
        base.alpha_composite(lg, (W - 48 - lg.width, 48))
    else:
        _shadow_text(base, (W - 360, 56), BRAND, _mincho(72), fill=INK)
    _shadow_text(base, (60, 58), KICKER, _gothic(24), fill=ACCENT)
    # 地名を大きく・筆書体（「完全個室」は入れない）＋真下に金ライン
    gf = _brush_for(FONT_TATE_J, 88)
    _shadow_text(base, (60, 94), PLACE, gf, fill=INK, stroke=_bstroke(gf.size))
    gbb = d.textbbox((60, 94), PLACE, font=gf)
    d.rectangle([60, gbb[3] + 12, gbb[2], gbb[3] + 17], fill=ACCENT)
    # 下部：金の短罫＋料理名（横・大・左寄せ）＋説明＋handle
    d.rectangle([64, H - 322, 172, H - 319], fill=ACCENT)
    _hname(base, name, 64, H - 300, W - 128, max_px=104, align="left")
    df = _mincho(38); y = H - 168
    for ln in _wrap(desc, df, W - 128)[:1]:
        _shadow_text(base, (64, y), ln, df, fill=(241, 231, 210))
    _shadow_text(base, (64, H - 96), HANDLE, _gothic(24), fill=ACCENT)
    base.convert("RGB").save(out, quality=quality)
    return out


# ①K 地名を特大で右端に乗せる（四条烏丸の縦書き大）＋左上ロゴ小＋料理名は下横書き
def render_tate_k(src, out, name, desc, sub="SUSHI", badge="四条烏丸｜完全個室", quality=92):
    from gifuya_design import _draw_vertical
    base = _prep(src, top_a=155, bot_a=205, right_a=175)
    d = ImageDraw.Draw(base)
    _logo_at(base, 60, 48, 620, max_h=330)
    # 右端に地名を特大の縦書き（生成り）。金の縦罫は“文字列の左”に間隔をあけて置く（重ならない）。
    big = _brush_for(FONT_TATE_K, 150)
    col_right = W - 60
    _draw_vertical(base, PLACE, right_x=col_right, top_y=150, font=big, fill=INK,
                   stroke_width=_bstroke(big.size))
    rule_x = col_right - big.size - 30          # 文字列(左端=col_right-size)よりさらに左
    d.rectangle([rule_x, 156, rule_x + 3, 156 + int(big.size * 1.15) * 4], fill=ACCENT)
    # 左下：金の短罫＋料理名（横）＋説明
    d.rectangle([64, H - 300, 172, H - 297], fill=ACCENT)
    _hname(base, name, 64, H - 278, W - 260, max_px=84, align="left")
    df = _mincho(36)
    _shadow_text(base, (64, H - 168), _wrap(desc, df, W - 300)[0], df, fill=(241, 231, 210))
    _shadow_text(base, (64, H - 96), HANDLE, _gothic(24), fill=ACCENT)
    base.convert("RGB").save(out, quality=quality)
    return out


# 案①：ロゴ向き・地名エッジのバリエーション
TATE_EDGE_VARIANTS = [
    ("logoI", "①I 横ロゴ＋商品名を下に横書き", render_tate_i),
    ("logoJ", "①J 縦ロゴ右上大＋商品名を下に横書き", render_tate_j),
    ("edgeK", "①K 地名を右端に特大(四条烏丸)", render_tate_k),
]

# 全構成を分かりやすく 01〜10 に通し番号（比較・選定用）。
ALL_VARIANTS = [
    ("v01", "01 縦書き軸装(屋号テキスト)", render_tate),
    ("v02", "02 表紙風(上下金罫・中央屋号)", render_tate_b),
    ("v03", "03 縦書き＋生成りの足元帯", render_tate_d),
    ("v04", "04 額装風(四隅の金飾り)", render_tate_e),
    ("v05", "05 ロゴ軸装＋京都・四条烏丸", render_tate_f),
    ("v06", "06 ロゴ表紙＋四条烏丸｜完全個室", render_tate_g),
    ("v07", "07 地名意匠(四条烏丸を金縦書き)", render_tate_h),
    ("v08", "08 横ロゴ＋商品名を下に横書き", render_tate_i),
    ("v09", "09 縦ロゴ右上大＋商品名を下に横書き", render_tate_j),
    ("v10", "10 地名を右端に特大(四条烏丸)", render_tate_k),
]

# -*- coding: utf-8 -*-
"""実写真1枚から“動く”シズルリール(MP4)を生成する新規ワーカー（アプリ上の名称は「リール」）。
AIモデル・有料API一切なし（Pillow＋ffmpegのみ）。料理写真は無改変で、寄り(Ken Burns)＋
手続き的な湯気＋下部に料理名/サブ＋左上に対象店ロゴ（無ければ屋号テキスト）を載せる。

仕組み（compose と同じ相乗り方式。GAS無改造・新cron無し）：
  確認アプリ → GAS api=schedule に kind=motion 行（media=自店の生写真 f_*.jpg /
  caption=JSON{name,sub?,style:"motion"} / account=配信dir）。
  このワーカー（regen_feed.yml から実行）が拾い、pwa/<dir>/reels/ に rl_<hash>.mp4＋poster を作り、
  pwa/<dir>/reels.json に先頭追加 → commit → deploy_pwa で配信 → アプリの🎬リールで確認。
  post_reservations は kind=motion を投稿しない（_looks_motion でガード済み）。
  ※種別トークンに 'motion' を使うのは、post_reservations の投稿種別 'reel'（＝本物のIGリール投稿）と
    衝突させないため。ユーザー向けの呼称は「リール」、パイプライン内部キーは motion。

  列: A token / B when / C kind(=motion) / D media(=f_<slug>.jpg) / E caption(=JSON) / G status / J account

試し焼き（シート不要・1本）：
  python reel_feed.py --test <dir> <media f_*.jpg> "<料理名>" ["<サブ>"]
"""
import os
import sys
import json
import time
import math
import base64
import hashlib
import random
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import poster
import stores            # noqa: F401 (compose_feed 経由で使用)
import regen_feed        # _read_rows/_set/_naga_account_for/_now を再利用
import compose_feed      # _resolve_brand/_build_logo/_creds を再利用

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920
FPS, SECS = 30, 6
GOLD = (231, 198, 107)
# 品質優先フォント：Noto Sans CJK（CIで fonts-noto-cjk 導入済）→ 無ければ IPA ゴシック。
_FONT_CANDIDATES = (
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJKjp-Bold.otf", 0),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc", 0),
    ("/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf", None),
    ("/usr/share/fonts/truetype/fonts-japanese-gothic.ttf", None),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", None),
)
_FONT_PATH = None
_FONT_INDEX = 0
for _p, _i in _FONT_CANDIDATES:
    if os.path.exists(_p):
        _FONT_PATH, _FONT_INDEX = _p, (_i or 0)
        break


def _font(sz):
    try:
        if _FONT_PATH and _FONT_PATH.lower().endswith(".ttc"):
            return ImageFont.truetype(_FONT_PATH, sz, index=_FONT_INDEX)
        if _FONT_PATH:
            return ImageFont.truetype(_FONT_PATH, sz)
    except Exception:
        pass
    try:
        return ImageFont.truetype("/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf", sz)
    except Exception:
        return ImageFont.load_default()


def _cover(im, w, h):
    iw, ih = im.size
    s = max(w/iw, h/ih)
    im = im.resize((int(iw*s)+1, int(ih*s)+1), Image.LANCZOS)
    x = (im.width-w)//2
    y = (im.height-h)//2
    return im.crop((x, y, x+w, y+h))


def _smoother(t):
    """smootherstep（0..1）。加減速のある自然な動き。"""
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return t*t*t*(t*(t*6 - 15) + 10)


def _grade(im):
    """映像的グレード＋ブルーム（ハイライト発光）＋ビネット。下地に1回だけ焼く（高品質＆高速）。"""
    from PIL import ImageEnhance, ImageChops
    im = ImageEnhance.Color(im).enhance(1.14)
    im = ImageEnhance.Contrast(im).enhance(1.08)
    im = ImageEnhance.Brightness(im).enhance(1.015)
    # ほのかな暖色（R持ち上げ／B抑え）
    r, g, b = im.split()
    r = r.point(lambda v: min(255, int(v*1.035)))
    b = b.point(lambda v: int(v*0.972))
    im = Image.merge("RGB", (r, g, b))
    # ブルーム：明部だけ抽出→大きくぼかして screen 合成（しっとりした光）
    hl = im.point(lambda v: 0 if v < 188 else min(255, int((v-188)*3.2)))
    hl = hl.filter(ImageFilter.GaussianBlur(20))
    hl = hl.point(lambda v: int(v*0.55))
    im = ImageChops.screen(im, hl)
    # ビネット：四隅をわずかに沈める（中央 255 / 周辺 ~180）
    gw, gh = 108, 192
    vg = Image.new("L", (gw, gh), 0)
    cx, cy = (gw-1)/2.0, (gh-1)/2.0
    maxd = math.hypot(cx, cy)
    px = vg.load()
    for yy in range(gh):
        for xx in range(gw):
            d = math.hypot(xx-cx, yy-cy)/maxd
            px[xx, yy] = max(0, min(255, int(255 - (d**1.7)*78)))
    vg = vg.resize((im.width, im.height), Image.BILINEAR).filter(ImageFilter.GaussianBlur(40))
    im = ImageChops.multiply(im, Image.merge("RGB", (vg, vg, vg)))
    # スポットライト：料理が来る中央下をほんのり持ち上げる
    sp = Image.new("L", (im.width, im.height), 0)
    sd = ImageDraw.Draw(sp)
    scx, scy, rad = int(im.width*0.5), int(im.height*0.60), int(im.width*0.52)
    sd.ellipse((scx-rad, scy-rad, scx+rad, scy+rad), fill=42)
    sp = sp.filter(ImageFilter.GaussianBlur(120))
    im = ImageChops.screen(im, Image.merge("RGB", (sp, sp, sp)))
    return im


def _text_layer_shadowed(draw_fn, shadow_blur=10, shadow_alpha=170, shadow_off=(3, 4)):
    """透明フル画面レイヤーに draw_fn(d) で文字を描き、下に柔らかい影を敷いたRGBAを返す。"""
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(fg))
    a = fg.split()[3]
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.putalpha(a.point(lambda v: int(v*shadow_alpha/255)))
    sh = sh.filter(ImageFilter.GaussianBlur(shadow_blur))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.alpha_composite(sh, shadow_off)
    out.alpha_composite(fg)
    return out


def _draw_tracked(d, xy, text, font, fill, tracking=0):
    """字間(tracking px)付きで文字列を描く。品質のための微調整。"""
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill)
        w = d.textlength(ch, font=font)
        x += w + tracking


def _fit_font(text, maxw, start, floor=52, step=4, tracking=2):
    """横幅 maxw に収まる最大サイズのフォントを返す（字間込み）。"""
    md = ImageDraw.Draw(Image.new("L", (10, 10)))
    sz = start
    while sz > floor:
        f = _font(sz)
        w = sum(md.textlength(c, font=f) + tracking for c in text)
        if w <= maxw:
            return f, sz
        sz -= step
    return _font(floor), floor


def _shift_alpha(layer, alpha=255, dy=0):
    """RGBAレイヤーを alpha 倍・dy だけ下げたコピー（文字のフェード＋スライド用）。"""
    if dy:
        base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        base.alpha_composite(layer, (0, int(dy)))
        layer = base
    if alpha < 255:
        r, g, b, a = layer.split()
        a = a.point(lambda v: v*alpha//255)
        layer = Image.merge("RGBA", (r, g, b, a))
    return layer


def render_reel(src, out_mp4, dish="", subline="", logo_path=None, store_name="", seed=7):
    """実写真1枚 → 縦1080x1920のシズルリールMP4＋poster.jpg。戻り値: (成否, posterパス)。
    映像的グレード＋ブルーム＋ビネット＋スポットライト、イージングKen Burns、キネティックな
    下部タイポ（金罫→料理名→サブを段階的にスライド＆フェード）、微粒子グレイン、冒頭/末尾の黒フェード。"""
    from PIL import ImageChops
    random.seed(seed)
    SCALE = 1.20
    base = _grade(_cover(Image.open(src).convert("RGB"), int(W*SCALE), int(H*SCALE)))
    bw, bh = base.size

    # ── 湯気（上品に抑制）：中央上に細かく少なめ
    blob = Image.new("L", (240, 240), 0)
    ImageDraw.Draw(blob).ellipse((48, 48, 192, 192), fill=255)
    blob = blob.filter(ImageFilter.GaussianBlur(52))
    puffs = []
    for _ in range(10):
        puffs.append(dict(x=random.randint(int(W*0.34), int(W*0.66)),
                          y0=random.randint(int(H*0.44), int(H*0.58)),
                          rise=random.randint(460, 760), amp=random.randint(22, 58),
                          ph=random.uniform(0, 6.28), sz=random.uniform(0.55, 1.1),
                          off=random.uniform(0, 1), spd=random.uniform(0.7, 1.05),
                          a=random.randint(20, 48)))

    # ── 下部シネマグラデ（滑らか・高め）
    GH = 760
    g1 = Image.new("L", (1, GH), 0)
    gp = g1.load()
    for i in range(GH):
        gp[0, i] = int(214 * (i/GH)**1.35)
    grad_layer = Image.new("RGBA", (W, GH), (0, 0, 0, 0))
    grad_layer.putalpha(g1.resize((W, GH)))

    # ── 文字レイヤー（1回だけ組む：金罫 / 料理名 / サブ）。IG安全マージンを確保（下は H-300 まで）
    MX = 76
    maxw = W - MX*2
    base_y = H - 318            # サブのベース
    rule_layer = dish_layer = sub_layer = None
    dish_h = 0
    if dish:
        dfont, dsz = _fit_font(dish, maxw, 104, floor=56, step=4, tracking=2)
        dish_h = dsz
        dish_y = base_y - dsz - 70
        rule_y = dish_y - 34
        rule_layer = _text_layer_shadowed(
            lambda d: d.rounded_rectangle((MX, rule_y, MX+104, rule_y+7), radius=3, fill=GOLD+(255,)),
            shadow_blur=6, shadow_alpha=120)
        dish_layer = _text_layer_shadowed(
            lambda d: _draw_tracked(d, (MX, dish_y), dish, dfont, (255, 255, 255, 255), tracking=2),
            shadow_blur=12, shadow_alpha=185, shadow_off=(3, 5))
    if subline:
        sfont, ssz = _fit_font(subline, maxw, 46, floor=30, step=3, tracking=1)
        sub_y = base_y - ssz
        sub_layer = _text_layer_shadowed(
            lambda d: _draw_tracked(d, (MX+2, sub_y), subline, sfont, GOLD+(255,), tracking=1),
            shadow_blur=8, shadow_alpha=150)

    # ── 左上ブランド（ロゴ or 屋号テキスト）を 1回だけレイヤー化（影付き）
    brand_layer = None
    if logo_path and os.path.exists(logo_path):
        try:
            lg = Image.open(logo_path).convert("RGBA")
            s = min(300.0/lg.width, 150.0/lg.height)
            lg = lg.resize((max(1, int(lg.width*s)), max(1, int(lg.height*s))), Image.LANCZOS)
            L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            L.alpha_composite(lg, (44, 50))
            a = L.split()[3]
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            sh.putalpha(a.point(lambda v: int(v*120/255)))
            sh = sh.filter(ImageFilter.GaussianBlur(10))
            brand_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            brand_layer.alpha_composite(sh, (2, 3)); brand_layer.alpha_composite(L)
        except Exception:
            brand_layer = None
    if brand_layer is None and store_name:
        bf = _font(52)
        brand_layer = _text_layer_shadowed(
            lambda d: _draw_tracked(d, (46, 52), store_name, bf, (255, 255, 255, 255), tracking=1),
            shadow_blur=8, shadow_alpha=150)

    # ── 微粒子グレイン（数枚を巡回・ごく薄く）
    grains = []
    try:
        for _g in range(4):
            n = Image.effect_noise((W, H), 16).convert("L")
            gl = Image.new("RGBA", (W, H), (255, 255, 255, 0))
            gl.putalpha(n.point(lambda v: 10 if v > 150 else 0))
            grains.append(gl)
    except Exception:
        grains = []

    frm = out_mp4 + "_frames"
    os.makedirs(frm, exist_ok=True)
    F = FPS * SECS
    black = Image.new("RGB", (W, H), (0, 0, 0))
    poster_path = (out_mp4[:-4] if out_mp4.lower().endswith(".mp4") else out_mp4) + ".jpg"
    poster_frame = int(F*0.72)

    for t in range(F):
        p = t/float(F-1)
        e = _smoother(p)
        # Ken Burns：イージング寄り(1.00→1.08)＋対角パン
        z = 1.00 + 0.08*e
        ww = bw/z; hh = bh/z
        panx = (1-e)*(bw-ww)*0.62 + e*(bw-ww)*0.38
        pany = (1-e)*(bh-hh)*0.30 + e*(bh-hh)*0.66
        fr = base.crop((int(panx), int(pany), int(panx+ww), int(pany+hh))).resize((W, H), Image.LANCZOS).convert("RGBA")

        # 湯気
        steam = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for pf in puffs:
            prog = (p*pf["spd"] + pf["off"]) % 1.0
            yy = pf["y0"] - prog*pf["rise"]
            xx = pf["x"] + math.sin(prog*6.28 + pf["ph"])*pf["amp"]
            a = int(pf["a"] * math.sin(min(max(prog, 0), 1)*math.pi))
            if a <= 2:
                continue
            sc = pf["sz"]*(0.8 + prog*0.9)
            bwp = int(240*sc); bhp = int(240*sc)
            b = blob.resize((bwp, bhp), Image.LANCZOS)
            tint = Image.new("RGBA", (bwp, bhp), (255, 251, 244, 0))
            tint.putalpha(b.point(lambda v: int(v*a/255)))
            steam.alpha_composite(tint, (int(xx-bwp/2), int(yy-bhp/2)))
        fr.alpha_composite(steam)
        fr.alpha_composite(grad_layer, (0, H-GH))

        # ブランド：フェードイン(8..28f)＋微スライド
        if brand_layer is not None:
            ba = _smoother((t-8)/20.0)
            if ba > 0:
                fr.alpha_composite(_shift_alpha(brand_layer, int(255*ba), dy=(1-ba)*(-10)))
        # 金罫(18..36)→料理名(26..50)→サブ(44..66) を段階的にスライド＆フェード
        if rule_layer is not None:
            ra = _smoother((t-18)/18.0)
            if ra > 0:
                fr.alpha_composite(_shift_alpha(rule_layer, int(255*ra), dy=(1-ra)*14))
        if dish_layer is not None:
            da = _smoother((t-26)/24.0)
            if da > 0:
                fr.alpha_composite(_shift_alpha(dish_layer, int(255*da), dy=(1-da)*40))
        if sub_layer is not None:
            sa = _smoother((t-44)/22.0)
            if sa > 0:
                fr.alpha_composite(_shift_alpha(sub_layer, int(255*sa), dy=(1-sa)*24))
        # グレイン
        if grains:
            fr.alpha_composite(grains[t % len(grains)])

        rgb = fr.convert("RGB")
        # 冒頭/末尾の黒フェード
        fin = _smoother(t/9.0)
        fout = _smoother((F-1-t)/9.0)
        f = min(fin, fout)
        if f < 1.0:
            rgb = Image.blend(black, rgb, f)
        rgb.save(os.path.join(frm, "f%04d.jpg" % t), quality=95)
        if t == poster_frame:
            rgb.save(poster_path, quality=95)

    # 高画質エンコード（30fps・crf18・slower・high profile・faststart）
    cmd = ('ffmpeg -y -r %d -i "%s/f%%04d.jpg" -c:v libx264 -preset slower -crf 18 '
           '-pix_fmt yuv420p -profile:v high -level 4.0 -movflags +faststart "%s"'
           % (FPS, frm, out_mp4))
    subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for fn in os.listdir(frm):
            os.remove(os.path.join(frm, fn))
        os.rmdir(frm)
    except Exception:
        pass
    return os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 0, poster_path


def _brand_lines(account):
    b = compose_feed._resolve_brand(account)
    store_name = (b.get("store_name") or account or "").strip()
    region = (b.get("region") or b.get("place") or "").strip()
    return store_name, region


def _reel_one(out_dir, account, media, ov):
    src = os.path.join(out_dir, media)
    if not os.path.exists(src):
        raise FileNotFoundError("元写真が無い: %s" % media)
    dish = (ov.get("name") or "").strip()
    sub = (ov.get("sub") or ov.get("desc") or "").strip()
    store_name, region = _brand_lines(account)
    subline = sub or region
    logo = None
    try:
        logo = compose_feed._build_logo(account)
    except Exception:
        logo = None
    reels_dir = os.path.join(out_dir, "reels")
    os.makedirs(reels_dir, exist_ok=True)
    h = hashlib.md5(("%s|%s|%s|%s" % (account, media, dish, time.time())).encode("utf-8")).hexdigest()[:10]
    mp4 = os.path.join(reels_dir, "rl_%s.mp4" % h)
    ok, poster_path = render_reel(src, mp4, dish=dish, subline=subline,
                                  logo_path=logo, store_name=(None if logo else store_name))
    if not ok:
        raise RuntimeError("ffmpeg 生成に失敗")
    # reels.json に先頭追加（画像フィードは触らない）
    rj = os.path.join(out_dir, "reels.json")
    data = {"store": account, "items": []}
    if os.path.exists(rj):
        try:
            data = json.load(open(rj, encoding="utf-8"))
        except Exception:
            data = {"store": account, "items": []}
    data.setdefault("items", [])
    item = {"video": "reels/rl_%s.mp4" % h, "poster": "reels/rl_%s.jpg" % h,
            "name": dish, "sub": subline, "v": int(time.time()),
            "ts": regen_feed._now().strftime("%Y-%m-%d %H:%M"), "reel": True}
    data["items"].insert(0, item)
    data["count"] = len(data["items"])
    json.dump(data, open(rj, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("[REEL] %s/reels/rl_%s.mp4 name=%r logo=%s" % (os.path.basename(out_dir), h, dish, bool(logo)))
    return "rl_%s.mp4" % h


def _looks_motion(kind, media, caption):
    """この行がリール(動画)生成依頼か。
    スケジュール種別トークンは 'motion'（post_reservations の投稿種別 'reel'=本物のIGリール投稿と
    衝突させないため）。GASが kind を保持しない場合に備え caption の style マーカーでも判定する。"""
    if (kind or "").strip().lower() == "motion":
        return True
    c = (caption or "").strip()
    if c.startswith("{") and c.endswith("}"):
        try:
            d = json.loads(c)
            if isinstance(d, dict) and str(d.get("style", "")).strip().lower() in ("motion", "sizzle", "reel"):
                return True
        except Exception:
            pass
    return False


def _parse_ov(caption):
    try:
        d = json.loads(caption or "{}")
    except Exception:
        return None
    return d if isinstance(d, dict) else None


def process(live=True):
    poster.SHEET_ID = os.environ.get("SHEET_ID") or poster.SHEET_ID
    if not poster.SHEET_ID:
        print("NG: SHEET_ID 未設定"); return 1
    sh = poster._sheets()
    if not sh:
        print("NG: creds/Sheets が使えません"); return 1
    rows = regen_feed._read_rows(sh)
    done_rows, fail_rows = [], []
    n = 0
    for i, row in enumerate(rows):
        row = (list(row) + [""] * 12)[:12]
        token, when_s, kind, media, caption, tags, status, created, note, account = row[:10]
        if not _looks_motion(kind, media, caption):
            continue
        if ((status or "scheduled").strip()) not in ("scheduled", "motion"):
            continue
        n += 1
        d = (account or "").strip()
        ov = _parse_ov(caption)
        if not d or not media or ov is None:
            fail_rows.append((i, "不正な依頼(account/media/caption)")); continue
        out_dir = os.path.abspath(os.path.join(HERE, "..", "pwa", d))
        try:
            if live:
                _reel_one(out_dir, (regen_feed._naga_account_for(d) or d), media, ov)
            done_rows.append(i)
        except Exception as e:
            print("[REEL] 失敗 dir=%s: %s" % (d, e))
            fail_rows.append((i, "生成失敗: %s" % str(e)[:60]))
    print("[REEL] 対象 %d 件 / done=%d fail=%d" % (n, len(done_rows), len(fail_rows)))
    if live:
        ts = regen_feed._now().strftime("%Y-%m-%d %H:%M")
        for i in done_rows:
            regen_feed._set(sh, i, "G", "done"); regen_feed._set(sh, i, "I", "リール生成 " + ts)
        for (i, reason) in fail_rows:
            regen_feed._set(sh, i, "G", "failed"); regen_feed._set(sh, i, "I", reason)
    return 0


def _test():
    """--test <dir> <media f_*.jpg> "<料理名>" ["<サブ>"]  （シート不要・1本試し焼き）"""
    a = [x for x in sys.argv[1:] if x != "--test"]
    d, media, name = a[0], a[1], a[2]
    sub = a[3] if len(a) > 3 else ""
    out_dir = os.path.abspath(os.path.join(HERE, "..", "pwa", d))
    ov = {"name": name, "sub": sub}
    vid = _reel_one(out_dir, (regen_feed._naga_account_for(d) or d), media, ov)
    print("[REEL][TEST]", os.path.join(out_dir, "reels", vid))
    return 0


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.exit(_test())
    compose_feed._creds()  # creds.json を用意（ロゴ焼き用）
    sys.exit(process(live=True))

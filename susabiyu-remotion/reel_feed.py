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
FPS, SECS = 24, 5
_FALLBACK_FONTS = (
    "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _font(sz):
    path = None
    try:
        from gifuya_design import _GOTHIC_PATH as p
        if os.path.exists(p):
            path = p
    except Exception:
        pass
    if not path:
        for q in _FALLBACK_FONTS:
            if os.path.exists(q):
                path = q
                break
    try:
        return ImageFont.truetype(path, sz)
    except Exception:
        return ImageFont.load_default()


def _cover(im, w, h):
    iw, ih = im.size
    s = max(w/iw, h/ih)
    im = im.resize((int(iw*s)+1, int(ih*s)+1), Image.LANCZOS)
    x = (im.width-w)//2
    y = (im.height-h)//2
    return im.crop((x, y, x+w, y+h))


def render_reel(src, out_mp4, dish="", subline="", logo_path=None, store_name="", seed=7):
    """実写真1枚 → 縦1080x1920のシズルリールMP4＋poster.jpg。戻り値: (成否, posterパス)。"""
    random.seed(seed)
    base = _cover(Image.open(src).convert("RGB"), int(W*1.14), int(H*1.14))

    # やわらかい湯気のにじみ
    blob = Image.new("L", (240, 240), 0)
    ImageDraw.Draw(blob).ellipse((40, 40, 200, 200), fill=255)
    blob = blob.filter(ImageFilter.GaussianBlur(46))
    puffs = []
    for _ in range(14):
        puffs.append(dict(x=random.randint(int(W*0.30), int(W*0.70)),
                          y0=random.randint(int(H*0.42), int(H*0.60)),
                          rise=random.randint(430, 720), amp=random.randint(26, 70),
                          ph=random.uniform(0, 6.28), sz=random.uniform(0.6, 1.25),
                          off=random.uniform(0, 1), spd=random.uniform(0.8, 1.25),
                          a=random.randint(42, 85)))

    logo_im = None
    if logo_path and os.path.exists(logo_path):
        try:
            lg = Image.open(logo_path).convert("RGBA")
            s = min(300.0/lg.width, 150.0/lg.height)
            logo_im = lg.resize((max(1, int(lg.width*s)), max(1, int(lg.height*s))), Image.LANCZOS)
        except Exception:
            logo_im = None

    frm = out_mp4 + "_frames"
    os.makedirs(frm, exist_ok=True)
    F = FPS * SECS
    poster_path = (out_mp4[:-4] if out_mp4.lower().endswith(".mp4") else out_mp4) + ".jpg"
    for t in range(F):
        p = t/float(F)
        z = 1.0 + 0.10*p                        # ゆっくり寄る
        ww = int(W*1.14/z); hh = int(H*1.14/z)
        x = (base.width-ww)//2; y = (base.height-hh)//2
        fr = base.crop((x, y, x+ww, y+hh)).resize((W, H), Image.LANCZOS).convert("RGBA")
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
            bw = int(240*sc); bh = int(240*sc)
            b = blob.resize((bw, bh), Image.LANCZOS)
            tint = Image.new("RGBA", (bw, bh), (255, 252, 245, 0))
            tint.putalpha(b.point(lambda v: int(v*a/255)))
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            layer.alpha_composite(tint, (int(xx-bw/2), int(yy-bh/2)))
            steam = Image.alpha_composite(steam, layer)
        fr = Image.alpha_composite(fr, steam)
        d = ImageDraw.Draw(fr)
        # 下部グラデ
        grad = Image.new("L", (1, 460), 0)
        for i in range(460):
            grad.putpixel((0, i), int(205*(i/460)))
        blk = Image.new("RGBA", (W, 460), (0, 0, 0, 0))
        blk.putalpha(grad.resize((W, 460)))
        fr.alpha_composite(blk, (0, H-460))
        if dish:
            d.text((60, H-250), dish, font=_font(74), fill=(255, 255, 255, 255))
        if subline:
            d.text((62, H-150), subline, font=_font(40), fill=(255, 232, 150, 255))
        # 左上ブランド：ロゴがあれば画像、無ければ屋号テキスト
        if logo_im is not None:
            fr.alpha_composite(logo_im, (40, 46))
        elif store_name:
            ds = ImageDraw.Draw(fr)
            ds.text((44, 50), store_name, font=_font(52), fill=(255, 255, 255, 255))
        rgb = fr.convert("RGB")
        rgb.save(os.path.join(frm, "f%04d.jpg" % t), quality=90)
        if t == int(F*0.5):
            rgb.save(poster_path, quality=90)

    cmd = ('ffmpeg -y -r %d -i "%s/f%%04d.jpg" -c:v libx264 -pix_fmt yuv420p '
           '-movflags +faststart -crf 20 "%s"' % (FPS, frm, out_mp4))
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

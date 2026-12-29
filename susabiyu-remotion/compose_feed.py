# -*- coding: utf-8 -*-
"""別業態の「本番デザイン型」を、対象店のブランド＋写真で焼く新規生成ワーカー（kind=compose）。

仕組み（regen 相乗り方式の拡張）：
  確認アプリの「つくる（業態デザインの型で本番生成）」で型を選び、対象店の既存フィードの生写真(f_*.jpg)と
  料理名などを指定して送信すると、アプリは“既存の予約送信口”(GAS api=schedule) に **kind=compose の行**を1本書く。
    列: A token / B when / C kind(=compose) / D media(=元写真 f_<slug>.jpg) / E caption(=JSON) / G status / J account(=配信dir)
    caption JSON: { "style": "tanzaku|photo|wamodan|obi", "name": 料理名,
                    "headline"?: 見出し, "desc"?: 説明, "sub"?: サブ, "ribbon"?: リボン,
                    "price"?: 価格札, "reco"?: true, "badge"?: バッジ, "cap"?: 本文 }
  post_reservations / post_approved は kind=compose を「絶対に投稿しない」でスキップ（ガード済み）。
  このワーカー（compose_feed.yml から実行）が kind=compose の scheduled 行を拾い、
  **対象店のブランド（屋号/ロゴ/ハンドル/エリア）を注入**して本物の生成器で1枚焼き、
  pwa/<dir>/ に **新規 fd_<hash>.jpg を追加**（既存は置換しない）＋feed.json に push＋webp。

対応する型（すべてPIL＝node不要）：
  tanzaku … gifuya_design.render_tanzaku（短冊型）
  photo   … gifuya_design.render_post（写真型）
  wamodan … karasuma_feed_design.render_tate_k（和モダン縦型）＋set_brand
  obi     … susabiyu_feed_design.render_feed（大衆A帯型）

使い方（CI）： SHEET_ID と creds.json（GOOGLE_CREDS_B64）があれば
  python compose_feed.py creds.json
試し焼き（1枚・シート不要）：
  python compose_feed.py --test <dir> <style> <元写真f_*.jpg> "<料理名>" ["<見出し/説明>"]
"""
import os
import sys
import json
import time
import base64
import hashlib

import poster
import stores
import regen_feed  # _read_rows/_set/_naga_account_for を再利用

HERE = os.path.dirname(os.path.abspath(__file__))
STYLES = ("tanzaku", "photo", "wamodan", "obi")
# 借り物の型に他店ロゴを出すとき、起点業態の既定(640x420≒横幅6割)は大きすぎるので控えめに。
_COMPOSE_LOGO_MAX = (380, 240)

# リポジトリにコミット済みの白ロゴ（Drive不要の確定フォールバック）。account→HERE相対パス。
#   CIの Drive ロゴ探索(folders.food 配下)は不確実で遅い＝ほぼ屋号テキストに落ちるため、
#   在庫がある店はこの確定ロゴを“最優先”で使い、無い店(こまつ原等)だけ屋号テキストに落とす。
#   すさび湯姉妹店(天満橋/歌舞伎町/新宿)は三条と同一ブランド＝すさび湯ロゴを共用。
_LOGO_ASSETS = {
    "":             "assets_susabiyu_logo_white.png",   # 三条（すさび湯）
    "temmabashi":   "assets_susabiyu_logo_white.png",
    "kabukicho":    "assets_susabiyu_logo_white.png",
    "shinjuku":     "assets_susabiyu_logo_white.png",
    "gifuyatenjin": "assets_gifuya_logo_white.png",
    "goldporta":    "assets_goldporta_logo_white.png",
    "nagagutsu":    "public/nagagutsu_logo.png",
    "karasuma":     "../pwa/karasuma/_logo_0.png",       # 横長ロゴ（左上向き）
}


def _asset_logo(account):
    """account にコミット済み白ロゴがあれば絶対パスを返す（無ければ None）。"""
    rel = _LOGO_ASSETS.get((account or "").strip())
    if not rel:
        return None
    p = os.path.abspath(os.path.join(HERE, rel))
    return p if os.path.exists(p) else None


def _short_city(region):
    """'梅田・堂山町' → '梅田'（リボン短縮用）。"""
    r = (region or "").strip()
    return r.split("・")[0] if r else ""


def _place_of(region):
    """'京都・四条烏丸' → '四条烏丸'（和モダンの右端 地名 / バッジ用）。"""
    r = (region or "").strip()
    return r.split("・")[-1] if r else ""


def _resolve_brand(account):
    """対象店のブランド要素を返す。生成器に“起点業態の既定”でなく対象店の値を注入するため。"""
    try:
        st = stores.get_store(account) or {}
    except Exception:
        st = {}
    store_name = (st.get("store_name") or account or "").strip()
    handle = (st.get("handle") or "").strip()
    region = (st.get("region") or st.get("area") or "").strip()
    return {
        "store_name": store_name,
        "handle": handle,
        "region": region,
        "place": (st.get("feed_place") or _place_of(region) or store_name).strip(),
        "ribbon": (st.get("feed_ribbon") or _short_city(region) or store_name).strip(),
    }


def _build_logo(account):
    """対象店のブランドロゴのパスを返す。優先順位：
      ① コミット済み白ロゴ(_LOGO_ASSETS)＝Drive不要の確定フォールバック
      ② 既に焼いた在庫 public/<acct>_brandlogo.png（regen生成分）
      ③ Drive から own_logo_id / folders.food を元に生成（public/logo.png を一時使用＝退避→復元）
    いずれも無ければ None（＝屋号テキスト・フォールバック）。"""
    # ① コミット済み白ロゴが在れば最優先（Drive不要・CIで確実にブランドロゴが出る）
    asset = _asset_logo(account)
    if asset:
        return asset
    try:
        st = stores.get_store(account) or {}
    except Exception:
        st = {}
    logo_src = st.get("own_logo_id") or (st.get("folders") or {}).get("food") or ""
    if not logo_src:
        return None
    local = os.path.join("public", "%s_brandlogo.png" % account)
    if os.path.exists(local):
        return local  # regen が既に焼いた在庫があれば再利用
    creds = _creds()
    if not creds:
        return None
    try:
        import shutil
        import brand_logo
        from nagagutsu_feed import _drive as _mk_drive
        drive = _mk_drive(creds)
        bak = {}
        for p in ("logo.png", "storelogo_white.png"):
            pp = os.path.join("public", p)
            if os.path.exists(pp):
                bak[pp] = pp + ".composebak"
                shutil.copyfile(pp, bak[pp])
        try:
            if brand_logo._build_store_logo(drive, logo_src, account):
                out = os.path.join("public", "%s_compose_logo.png" % account)
                shutil.copyfile(os.path.join("public", "logo.png"), out)
                print("[COMPOSE] brandLogo 生成: %s" % out)
                return out
        finally:
            for pp, bk in bak.items():
                shutil.copyfile(bk, pp)
                os.remove(bk)
    except Exception as e:
        print("[COMPOSE] brandLogo スキップ（屋号テキストにフォールバック）: %s" % e)
    return None


def _webp(jpg):
    """合成JPGから .thumb.webp / .card.webp を作る（既存ビルダと同じ軽量版）。"""
    try:
        from PIL import Image
    except Exception:
        return
    base = jpg[:-4] if jpg.lower().endswith(".jpg") else jpg
    try:
        im = Image.open(jpg).convert("RGB")
    except Exception:
        return
    for suf, longedge, q in (("thumb.webp", 360, 72), ("card.webp", 960, 85)):
        w, h = im.size
        s = min(1.0, longedge / float(max(w, h)))
        rim = im.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS) if s < 1.0 else im
        try:
            rim.save(base + "." + suf, "WEBP", quality=q, method=6)
        except Exception:
            pass


def _render(style, src, out, ov, brand, logo_path):
    """style に応じて本物の生成器を対象店ブランド注入で呼ぶ。"""
    name = (ov.get("name") or "").strip()
    headline = (ov.get("headline") or "").strip()
    desc = (ov.get("desc") or "").strip()
    sub = (ov.get("sub") or "").strip()
    ribbon = (ov.get("ribbon") or brand["ribbon"] or "").strip()
    store_name = brand["store_name"]
    if style == "tanzaku":
        import gifuya_design as gd
        gd.render_tanzaku(src, out, name, headline=(headline or name), ribbon=ribbon,
                          store_name=(None if logo_path else store_name), logo_path=logo_path,
                          ribbon_size=50, quality=92, logo_max=_COMPOSE_LOGO_MAX)
    elif style == "photo":
        import gifuya_design as gd
        gd.render_post(src, out, name, subcopy=(sub or desc or None), ribbon=ribbon,
                       store_name=(None if logo_path else store_name), logo_path=logo_path,
                       quality=92, logo_max=_COMPOSE_LOGO_MAX)
    elif style == "wamodan":
        import karasuma_feed_design as km
        km.set_brand(brand=store_name, handle=brand["handle"], place=brand["place"])
        if logo_path:
            os.environ["KARASUMA_FEED_LOGO"] = os.path.abspath(logo_path)
        else:
            os.environ.pop("KARASUMA_FEED_LOGO", None)
        badge = (ov.get("badge") or brand["region"] or brand["place"]).strip()
        km.render_tate_k(src, out, name, desc or "", badge=badge, quality=92)
    elif style == "obi":
        import susabiyu_feed_design as sd
        price = ov.get("price") if ("price" in ov) else ""
        # 左上ロゴは対象店のロゴ画像があればそれ、無ければ無し（右リボンの店名で識別）。
        #   susabiyu 固定ロゴを他店に出さないため、既定(_LOGO_DEFAULT)は使わず明示的に渡す。
        sd.render_feed(src, out, (headline or name), name, reco=bool(ov.get("reco")),
                       store_label=store_name, price_label=(price or ""), quality=92,
                       logo_path=(logo_path or None), fit_oneline=True)
    else:
        raise ValueError("未知のstyle: %r" % style)
    return out


def _compose_one(out_dir, account, media, ov):
    """1件を焼いて feed.json に新規 item を追加。成功で追加した design ファイル名を返す。"""
    style = str(ov.get("style", "")).strip().lower()
    if style not in STYLES:
        raise ValueError("style 未指定/不正: %r" % style)
    name = (ov.get("name") or "").strip()
    if not name:
        raise ValueError("料理名(name)が空")
    src = os.path.join(out_dir, os.path.basename(media))
    if not os.path.exists(src):
        raise FileNotFoundError("元写真が見つからない: %s" % media)
    brand = _resolve_brand(account)
    logo_path = _build_logo(account)
    h = hashlib.md5(("%s|%s|%s|%s|%s" % (account, media, style, name, time.time())).encode("utf-8")).hexdigest()[:10]
    design = "fd_%s.jpg" % h
    out = os.path.join(out_dir, design)
    _render(style, src, out, ov, brand, logo_path)
    _webp(out)
    # feed.json に新規追加（既存は触らない）
    fp = os.path.join(out_dir, "feed.json")
    try:
        feed = json.load(open(fp, encoding="utf-8"))
    except Exception:
        feed = {"items": [], "count": 0}
    item = {
        "design": design, "img": os.path.basename(media),
        "name": name, "title": (ov.get("headline") or name),
        "cap": (ov.get("cap") or ""), "tags": (ov.get("tags") or ""),
        "v": int(time.time()), "compose": True, "style": style,
    }
    feed.setdefault("items", []).insert(0, item)   # 新しいものを先頭に
    feed["count"] = len(feed["items"])
    os.makedirs(out_dir, exist_ok=True)
    json.dump(feed, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[COMPOSE] %s/%s style=%s name=%r logo=%s" % (os.path.basename(out_dir), design, style, name, bool(logo_path)))
    return design


def _creds():
    for a in sys.argv[1:]:
        if a.lower().endswith(".json") and os.path.exists(a):
            return a
    if os.path.exists("creds.json"):
        return "creds.json"
    if os.environ.get("GOOGLE_CREDS_B64"):
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
        return "creds.json"
    return ""


def _looks_compose(kind, media, caption):
    if (kind or "").strip().lower() == "compose":
        return True
    c = (caption or "").strip()
    if c.startswith("{") and c.endswith("}"):
        try:
            d = json.loads(c)
            if isinstance(d, dict) and str(d.get("style", "")).strip().lower() in STYLES:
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
        if not _looks_compose(kind, media, caption):
            continue
        if ((status or "scheduled").strip()) not in ("scheduled", "compose"):
            continue
        n += 1
        d = (account or "").strip()
        ov = _parse_ov(caption)
        if not d or not media or ov is None:
            fail_rows.append((i, "不正な依頼(account/media/caption)")); continue
        out_dir = os.path.abspath(os.path.join(HERE, "..", "pwa", d))
        try:
            if live:
                _compose_one(out_dir, (regen_feed._naga_account_for(d) or d), media, ov)
            done_rows.append(i)
        except Exception as e:
            print("[COMPOSE] 失敗 dir=%s: %s" % (d, e))
            fail_rows.append((i, "生成失敗: %s" % str(e)[:60]))
    print("[COMPOSE] 対象 %d 件 / done=%d fail=%d" % (n, len(done_rows), len(fail_rows)))
    if live:
        ts = regen_feed._now().strftime("%Y-%m-%d %H:%M")
        for i in done_rows:
            regen_feed._set(sh, i, "G", "done"); regen_feed._set(sh, i, "I", "別業態型で生成 " + ts)
        for (i, reason) in fail_rows:
            regen_feed._set(sh, i, "G", "failed"); regen_feed._set(sh, i, "I", reason)
    return 0


def _test():
    """--test <dir> <style> <media f_*.jpg> "<name>" ["<headline/desc>"]  （シート不要・1枚試し焼き）"""
    a = [x for x in sys.argv[1:] if x != "--test"]
    d, style, media, name = a[0], a[1], a[2], a[3]
    extra = a[4] if len(a) > 4 else ""
    out_dir = os.path.abspath(os.path.join(HERE, "..", "pwa", d))
    ov = {"style": style, "name": name}
    if extra:
        ov["headline"] = extra; ov["desc"] = extra; ov["sub"] = extra
    design = _compose_one(out_dir, (regen_feed._naga_account_for(d) or d), media, ov)
    print("[COMPOSE][TEST] ->", os.path.join(out_dir, design))


if __name__ == "__main__":
    if "--test" in sys.argv[1:]:
        _test(); sys.exit(0)
    creds = _creds()
    if not creds:
        raise SystemExit("認証JSONが見つかりません（creds.json か GOOGLE_CREDS_B64）")
    live = os.environ.get("COMPOSE_LIVE", "1").strip().lower() not in ("", "0", "false", "off", "no")
    sys.exit(process(live=live))

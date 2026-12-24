# -*- coding: utf-8 -*-
"""すさび湯 三条：メニュー(susabiyu_menu.MENU)の各品を、実際の料理写真(review_photos/)へ
見本feed1の体裁で焼き込み、pwa/susabiyu/ に一括出力する。

  python susabiyu_build_feed.py

生成物:
  ../pwa/susabiyu/feed_01.jpg .. feed_30.jpg     （投稿用 1080x1350・写真＋大衆デザイン）
  ../pwa/susabiyu/feed_01.thumb.webp / .card.webp（グリッド/カード表示用の軽量版）
  ../pwa/susabiyu/feed.json                       （確認アプリ reels.html が読む候補一覧）

写真は三条の実データ review_photos/ から料理名で特定（ぎふや天神フォルダ 1HUtrz… は除外）。
"""
import os
import re
import glob
import json

from PIL import Image

from susabiyu_menu import MENU, keys, headline_for
from susabiyu_feed_design import render_feed

HERE = os.path.dirname(os.path.abspath(__file__))
# 店別のフィード：三条と同一メニュー・同一写真(review_photos)で、右上リボンの
#   「店名」「価格キャッチ」だけ店ごとに差し替える。STORE_ACCOUNT で切替（空＝三条）。
#   価格キャッチはスプレッドシート各店キャッチに準拠（店別に指定）。
_ACCT = os.environ.get("STORE_ACCOUNT", "").strip()
STORE_RIBBONS = {
    "":           ("河原町三条店", "ドリンク全品170円!!"),
    "temmabashi": ("天満橋店",     "ドリンク全品170円!!"),   # シートW「…ドリンク170円均一の寿司酒場」
    "kabukicho":  ("歌舞伎町店",   "寿司一貫150円〜"),        # シート「回らない寿司 一貫150円〜」
    "shinjuku":   ("新宿東口店",   "ドリンク170円〜"),        # シート紹介文「一貫150円〜、ドリンク170円〜」
}
STORE_LABEL, PRICE_LABEL = STORE_RIBBONS.get(_ACCT, STORE_RIBBONS[""])
OUT_DIR = os.path.abspath(os.path.join(HERE, "..", "pwa", (_ACCT or "susabiyu")))
PHOTO_DIR = os.path.join(HERE, "review_photos")
GIFUYA_FOLDER = "1HUtrzFFJiCuazZOhHBW88RVVdrvyh1Ox"   # ぎふや天神フォルダ＝三条では使わない
WEBP = [("thumb.webp", 360, 72), ("card.webp", 960, 85)]


def _clean(b):
    return b.split("__")[-1].rsplit(".", 1)[0]


def _index_photos():
    idx = {}
    for p in sorted(glob.glob(os.path.join(PHOTO_DIR, "*.jpg"))):
        b = os.path.basename(p)
        if GIFUYA_FOLDER in b:
            continue
        idx.setdefault(_clean(b), p)
    return idx


def _webp(src_jpg):
    base = os.path.splitext(src_jpg)[0]
    im = Image.open(src_jpg).convert("RGB")
    for suffix, w, q in WEBP:
        out = base + "." + suffix
        im2 = im
        if im.width > w:
            im2 = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
        im2.save(out, "WEBP", quality=q, method=6)


# 宴会カード：料理ではなく「客席(内観)・コース写真」＋季節の見出し。②提案の宴会テーマに割り当てる。
#   月→見出しは store_voice の季節カレンダーに合わせる（12ヶ月ぶん焼いておき、提案側で当月を選ぶ）。
_ENKAI_SEASON = {1: "新年会", 2: "鍋の宴", 3: "歓送迎会", 4: "歓迎会", 5: "初夏の宴", 6: "気軽に一杯",
                 7: "暑気払い", 8: "夏の宴", 9: "実りの秋", 10: "秋の宴", 11: "忘年会", 12: "忘年会"}


def _enkai_photos():
    """宴会カード用の客席(内観)＋コース写真（三条の実データ）。ぎふや混入フォルダは除外。"""
    inter = sorted(glob.glob(os.path.join(PHOTO_DIR, "*内観*.jpg")))
    course = sorted(glob.glob(os.path.join(PHOTO_DIR, "event_コース*.jpg")))
    return [p for p in (inter + course) if GIFUYA_FOLDER not in os.path.basename(p)]


def _build_enkai(items):
    """12ヶ月ぶんの宴会カードを焼いて items に追加（theme=宴会・month=各月）。写真が無ければ何もしない。"""
    pool = _enkai_photos()
    if not pool:
        print("[SUSABIYU] 宴会カード用の客席/コース写真なし→スキップ")
        return
    for m in range(1, 13):
        lab = _ENKAI_SEASON[m]
        src = pool[(m - 1) % len(pool)]
        key = "feed_enkai_%02d" % m
        jpg = os.path.join(OUT_DIR, key + ".jpg")
        render_feed(src, jpg, lab, "ご宴会のご予約承ります", reco=False,
                    store_label=STORE_LABEL, price_label="少人数〜団体様OK")
        _webp(jpg)
        items.append({"img": key + ".jpg", "name": "ご宴会・" + lab, "cap": "", "tags": "",
                      "reco": False, "theme": "宴会", "month": m})
        print("[SUSABIYU] built 宴会 %s (%s) <- %s" % (key, lab, os.path.basename(src)))


def _build_seki(items):
    """席・個室カード：内観(客席)写真＋「席・個室のご案内」。②提案の席個室テーマに割り当てる（theme=席）。
    内観写真が無ければ何もしない（＝席個室は写真なしになる＝料理を出さない）。"""
    pool = [p for p in sorted(glob.glob(os.path.join(PHOTO_DIR, "*内観*.jpg")))
            if GIFUYA_FOLDER not in os.path.basename(p)]
    if not pool:
        print("[SUSABIYU] 席カード用の内観写真なし→スキップ")
        return
    for k in range(min(6, len(pool))):
        src = pool[k % len(pool)]
        key = "feed_seki_%02d" % k
        jpg = os.path.join(OUT_DIR, key + ".jpg")
        render_feed(src, jpg, "席・個室", "ゆったり寛げるお席をご用意", reco=False,
                    store_label=STORE_LABEL, price_label="カウンター・個室OK")
        _webp(jpg)
        items.append({"img": key + ".jpg", "name": "席・個室のご案内", "cap": "", "tags": "",
                      "reco": False, "theme": "席", "seki": "seki_%02d" % k})
        print("[SUSABIYU] built 席 %s <- %s" % (key, os.path.basename(src)))


def _ph_thumb(src, outbase):
    """投稿用フル(<=1080長辺jpg)と軽量サムネ(360webp)を ph/ に作る。返り値=(full相対, thumb相対)。"""
    im = Image.open(src).convert("RGB")
    f = im.copy()
    if max(f.size) > 1080:
        f.thumbnail((1080, 1350), Image.LANCZOS)
    f.save(outbase + ".jpg", "JPEG", quality=88)
    t = im.copy(); t.thumbnail((360, 450), Image.LANCZOS)
    t.save(outbase + ".webp", "WEBP", quality=72, method=6)
    return outbase + ".jpg", outbase + ".webp"


def _build_photos_json():
    """確認アプリの写真ピッカー用。review_photos をカテゴリ別に軽量サムネ化し photos.json を書く。"""
    import glob as _g
    os.makedirs(os.path.join(OUT_DIR, "ph"), exist_ok=True)

    def _files(pats):
        out = []
        for p in pats:
            out += _g.glob(os.path.join(PHOTO_DIR, p))
        return [x for x in sorted(set(out)) if GIFUYA_FOLDER not in os.path.basename(x)]
    cats = {"料理": _files(["food_*.jpg", "*料理*.jpg"]),
            "内観外観": _files(["*内観*.jpg", "*外観*.jpg"]),
            "コース": _files(["event_コース*.jpg", "*コース*.jpg"]),
            "ドリンク": _files(["*ドリンク*.jpg", "*drink*.jpg"])}
    pre = {"料理": "food", "内観外観": "int", "コース": "course", "ドリンク": "drink"}
    out = {}
    for cat, files in cats.items():
        # 以前は各カテゴリ先頭12枚に絞っていたが、三条はドライブに実写真が多数あるのに
        # ピッカーに35枚しか出ない原因だった。他店(こまつ原等)の photos.json は上限無しなので
        # 三条/サブ店も全数出す（ぎふや借用1HUtrzは _files 側で除外済み＝混入なし）。
        for i, src in enumerate(files):
            base = os.path.join(OUT_DIR, "ph", "%s_%02d" % (pre[cat], i))
            full, th = _ph_thumb(src, base)
            out.setdefault(cat, []).append({"name": os.path.basename(src),
                "thumb": os.path.relpath(th, OUT_DIR), "full": os.path.relpath(full, OUT_DIR), "cat": cat})
    with open(os.path.join(OUT_DIR, "photos.json"), "w", encoding="utf-8") as f:
        json.dump({"store": _ACCT or "susabiyu", "cats": out}, f, ensure_ascii=False, indent=1)
    print("[SUSABIYU] photos.json: " + " / ".join("%s=%d" % (k, len(v)) for k, v in out.items()))


def _load_overrides():
    """文字差し替え（アプリ/シートで直した見出し等）を OUT_DIR/overrides.json から読む。
    形: { "feed_01": {"headline":"…","name":"…","store":"…","price":"…","reco":true}, … }
    無ければ {}。full build でも regen でも必ず参照＝打ち替えが毎回保たれる（恒久）。"""
    p = os.path.join(OUT_DIR, "overrides.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _item_fields(i, it, ov):
    """この品の最終文字（上書き優先）。headline は未指定なら固定3種(headline_for)。"""
    headline = (ov.get("headline") or "").strip() or headline_for(i)
    name = (ov.get("name") or "").strip() or it["name"]
    store = (ov.get("store") or "").strip() or STORE_LABEL
    price = ov.get("price") if ("price" in ov) else PRICE_LABEL   # 空文字=価格札なし を許容
    reco = bool(ov.get("reco")) if ("reco" in ov) else bool(it.get("reco"))
    return headline, name, store, price, reco


def _render_one(i, it, src, key, ov):
    """1品を overrides 反映で焼いて feed.json 用の item dict を返す。"""
    import time
    headline, name, store, price, reco = _item_fields(i, it, ov)
    jpg = os.path.join(OUT_DIR, key + ".jpg")
    render_feed(src, jpg, headline, name, reco=reco, store_label=store, price_label=price)
    _webp(jpg)
    return {"img": key + ".jpg", "name": name, "title": headline,
            "cap": it.get("cap", ""), "tags": it.get("tags", ""), "reco": reco,
            "v": int(time.time())}


def regen(only_keys):
    """指定キー(例 ['feed_01'])だけ overrides 反映で作り直し、既存 feed.json にマージ上書き。
    enkai/seki/photos.json は触らない＝速い・安全（アプリからの『作り直す』用）。"""
    os.makedirs(OUT_DIR, exist_ok=True)
    overrides = _load_overrides()
    photos = _index_photos()
    ks = keys()
    key2i = {k: i for i, k in enumerate(ks)}
    # 既存 feed.json を読む
    fp = os.path.join(OUT_DIR, "feed.json")
    try:
        feed = json.load(open(fp, encoding="utf-8"))
    except Exception:
        feed = {"items": [], "count": 0}
    by_img = {it.get("img"): it for it in feed.get("items", [])}
    done = []
    for key in only_keys:
        i = key2i.get(key)
        if i is None:
            print("[SUSABIYU][regen] 未知のキー:", key); continue
        it = MENU[i]
        src = photos.get(it["photo"])
        if not src:
            print("[SUSABIYU][regen] 写真なし:", it["photo"]); continue
        newit = _render_one(i, it, src, key, overrides.get(key, {}))
        old = by_img.get(key + ".jpg")
        if old:   # 既存の位置・付加情報を保って文字だけ差し替え（v=キャッシュ更新印も必ず更新）
            old.update({k: newit[k] for k in ("name", "title", "reco", "v")})
        else:
            feed.setdefault("items", []).append(newit)
        done.append(key)
        print("[SUSABIYU][regen] rebuilt", key, "head=%r name=%r" % (newit["title"].replace("\n", "\\n"), newit["name"]))
    feed["count"] = len(feed.get("items", []))
    json.dump(feed, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[SUSABIYU][regen] %d枚 作り直し -> %s" % (len(done), OUT_DIR))
    return done


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    overrides = _load_overrides()
    photos = _index_photos()
    ks = keys()
    items, missing = [], []
    for i, it in enumerate(MENU):
        src = photos.get(it["photo"])
        if not src:
            missing.append(it["photo"])
            print("[SUSABIYU] !! 写真が見つかりません:", it["photo"])
            continue
        key = ks[i]
        items.append(_render_one(i, it, src, key, overrides.get(key, {})))
        print("[SUSABIYU] built", key, items[-1]["name"], "<-", os.path.basename(src))
    _build_enkai(items)   # 宴会カード（客席/コース写真・季節見出し）を末尾に追加
    _build_seki(items)    # 席・個室カード（内観写真）を末尾に追加
    try:
        _build_photos_json()   # 写真ピッカー用（料理/内観外観/コース/ドリンク）
    except Exception as _e:
        print("[SUSABIYU] photos.json スキップ:", _e)
    feed = {"items": items, "count": len(items)}
    with open(os.path.join(OUT_DIR, "feed.json"), "w", encoding="utf-8") as f:
        json.dump(feed, f, ensure_ascii=False, indent=1)
    print("[SUSABIYU] %d products -> %s" % (len(items), OUT_DIR))
    if missing:
        print("[SUSABIYU] 見つからなかった料理(%d): %s" % (len(missing), ", ".join(missing)))


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args and args[0] == "--regen":
        keys_arg = [k.strip() for k in (args[1] if len(args) > 1 else "").replace(",", " ").split() if k.strip()]
        if not keys_arg:
            raise SystemExit("使い方: python susabiyu_build_feed.py --regen feed_01,feed_03")
        regen(keys_arg)
    else:
        main()

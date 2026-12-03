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


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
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
        jpg = os.path.join(OUT_DIR, key + ".jpg")
        render_feed(src, jpg, headline_for(i), it["name"], reco=bool(it.get("reco")),
                    store_label=STORE_LABEL, price_label=PRICE_LABEL)
        _webp(jpg)
        items.append({
            "img": key + ".jpg",
            "name": it["name"],
            "cap": it.get("cap", ""),
            "tags": it.get("tags", ""),
            "reco": bool(it.get("reco")),
        })
        print("[SUSABIYU] built", key, it["name"], "<-", os.path.basename(src))
    _build_enkai(items)   # 宴会カード（客席/コース写真・季節見出し）を末尾に追加
    feed = {"items": items, "count": len(items)}
    with open(os.path.join(OUT_DIR, "feed.json"), "w", encoding="utf-8") as f:
        json.dump(feed, f, ensure_ascii=False, indent=1)
    print("[SUSABIYU] %d products -> %s" % (len(items), OUT_DIR))
    if missing:
        print("[SUSABIYU] 見つからなかった料理(%d): %s" % (len(missing), ", ".join(missing)))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""pwa/<店>/ に溜まった残骸画像を削除する掃除ツール。
feed.json / photos.json が参照していない fd_<slug>/f_<slug>（＝過去メニューの加工画像・生写真）とその
webp(.thumb/.card)だけを消す。席/宴会カード(fd_enkai_*/fd_seki_*)や f_int_* 等のカテゴリ画像、ロゴ、
参照中の現行画像は一切触らない。各フィード生成の最後に呼べば、古い料理の画像が溜まらない。

  python prune_feed.py pwa/komatsubara          # 実削除
  python prune_feed.py pwa/komatsubara --dry     # 削除せず対象だけ表示
読み取りは feed.json / photos.json のみ。投稿・ネットワークはしない。
"""
import os
import re
import sys
import json
import glob


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


HEX = re.compile(r"^(fd|f)_([0-9a-f]+)(\.jpg|\.thumb\.webp|\.card\.webp)$")


def prune(d, dry=False):
    feed = _load(os.path.join(d, "feed.json"))
    photos = _load(os.path.join(d, "photos.json"))
    items = feed.get("items") or []
    # 安全ガード：feed.json が空/壊れ(items=0)の時は全消しの危険があるので何もしない。
    if not items:
        print("[PRUNE] %s: feed.json に items が無いためスキップ（安全）" % d)
        return 0
    ref = set()   # 参照されているファイル名(basename)
    for it in items:
        for k in ("img", "design"):
            v = it.get(k)
            if v:
                ref.add(os.path.basename(str(v)))
    for cat in (photos.get("cats") or {}).values():
        for p in (cat or []):
            for k in ("thumb", "full"):
                v = p.get(k)
                if v:
                    ref.add(os.path.basename(str(v)))
    # 参照中の fd_<slug>.jpg から slug を取り、対応する f_<slug>/各webp は現行として残す
    slugs = set()
    for name in ref:
        m = re.match(r"^fd_([0-9a-f]+)\.jpg$", name)
        if m:
            slugs.add(m.group(1))

    def keep(name):
        if name in ref:
            return True
        m = HEX.match(name)
        if m:
            return m.group(2) in slugs   # hex-slug 画像は参照 slug のものだけ残す
        return True                      # fd_enkai_*/fd_seki_*/f_int_* 等 hex以外は触らない

    removed = 0
    for p in sorted(glob.glob(os.path.join(d, "fd_*")) + glob.glob(os.path.join(d, "f_*"))):
        if not os.path.isfile(p):
            continue
        name = os.path.basename(p)
        if not keep(name):
            if dry:
                print("  would remove:", name)
            else:
                try:
                    os.remove(p)
                except Exception:
                    continue
            removed += 1
    print("[PRUNE] %s: %s %d 件" % (d, ("対象" if dry else "削除"), removed))
    return removed


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    dry = "--dry" in sys.argv
    d = args[0] if args else "."
    prune(d, dry=dry)


if __name__ == "__main__":
    main()

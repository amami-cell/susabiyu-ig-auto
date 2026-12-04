# -*- coding: utf-8 -*-
"""全イニシエート店の bot 食材フォルダ(folders.food)配下を、フィードと同じ bot 権限・同じ
分類ロジックで走査し、カテゴリ別の枚数（料理/内観外観/コース/ドリンク）を一覧する読み取り専用監査。
『どの店がもう映るか／写真コピーが要るか』を実測で確定するために使う。投稿・書き込みはしない。

  GOOGLE_CREDS_B64=... python feed_audit.py creds.json
"""
import os
import sys
import json

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

import stores
import nagagutsu_feed as nf   # 走査・分類ロジックを流用（import だけなら主処理は走らない）

STORE_MAP = ["sanjo", "karasuma", "goldporta", "nagagutsu", "komatsubara", "gifuyatenjin",
             "arata", "kadoma", "chachan", "tanukiya", "shinjuku", "temmabashi", "gifuya",
             "goldohatsu", "sannomiya", "gold", "lucua", "kumatori", "taishusushi", "hiyoko",
             "umami", "taidai", "kabukicho", "ndanda", "goldyokohama"]


def main():
    cp = sys.argv[1] if len(sys.argv) > 1 and os.path.exists(sys.argv[1]) else "creds.json"
    if not os.path.exists(cp) and os.environ.get("GOOGLE_CREDS_B64"):
        import base64
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
        cp = "creds.json"
    cr = Credentials.from_service_account_file(
        cp, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    drive = build("drive", "v3", credentials=cr)

    print("%-14s %6s %6s %6s %6s   %s" % ("store", "料理", "内観", "コース", "ドリンク", "food_folder"))
    print("-" * 78)
    seen_food = {}
    for acct in STORE_MAP:
        try:
            s = stores.get_store("" if acct == "sanjo" else acct)
        except Exception as e:
            print("%-14s  ERR get_store: %s" % (acct, str(e)[:40])); continue
        food = (s.get("folders") or {}).get("food") or ""
        if not food:
            print("%-14s  (food未設定)" % acct); continue
        excl = list(s.get("exclude_cats") or [])
        try:
            dishes = [x for (x, _fo) in nf._walk(drive, food, excl)]
            nd = len(dishes)
            bycat = nf._walk_bycat(drive, food)
        except Exception as e:
            print("%-14s  ERR walk: %s   food=%s" % (acct, str(e)[:40], food)); continue
        ni = len(bycat.get("内観外観", []))
        nc = len(bycat.get("コース", []))
        nk = len(bycat.get("ドリンク", []))
        shared = ""
        if food in seen_food:
            shared = "  ← %s と同一フォルダ" % seen_food[food]
        else:
            seen_food[food] = acct
        total = nd + ni + nc + nk
        mark = "" if total else "   ◀ 空（写真コピー要）"
        print("%-14s %6d %6d %6d %6d   %s%s%s" % (acct, nd, ni, nc, nk, food[:20], shared, mark))


if __name__ == "__main__":
    main()

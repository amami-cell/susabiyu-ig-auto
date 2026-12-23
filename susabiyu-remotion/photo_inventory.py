# -*- coding: utf-8 -*-
"""写真在庫の診断（読み取り専用）：どの店が写真不足で“週内の被り”を起こしているかを特定する。

各店の Drive 料理フォルダから写真プールを数え、共有「使用写真」ログ（usage.py が記録）と突合して、
  ・pool        … その店が使える写真の総数（料理写真。ロゴ/外観/音楽等は除外）
  ・used21d     … 直近21日に実際に使った枚数（プール内）
  ・fresh       … 直近21日に使っていない残り枚数（＝pool - used21d）。少ないほど枯渇＝被りやすい
  ・need/week   … 1週間に消費する写真のおおよその本数（枠数/日 × 1枠の写真枚数 × 7）
  ・reuse7d     … 直近28日で「同じ写真を7日以内にまた使った」回数（＝ユーザーが感じる“週内の被り”の実測）
を出し、不足している店を小さい順に並べる。Instagram には一切触れない・投稿しない。
"""
import os, sys, json, datetime, collections

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stores as STORES_MOD

USED_TAB = "使用写真"
DEFAULT_FOOD = "14oKNgdXee2NrI7Dkmbrlbid4f0_VZ5Cv"   # 三条の既定フード（fetch_typo の FOOD_FOLDER 既定）
IMG_MIME = ("image/jpeg", "image/png", "image/webp", "image/jpg")
PER_STORY = 7   # 1ストーリーが使う写真枚数の上限（fetch_typo N_PHOTOS）。need/week の概算用。


def _creds_path():
    if os.path.exists("creds.json"):
        return "creds.json"
    if os.environ.get("GOOGLE_CREDS_B64"):
        import base64
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
        return "creds.json"
    raise SystemExit("creds.json が無い（GOOGLE_CREDS_B64 も未設定）")


def _clients(creds_path):
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    sc = ["https://www.googleapis.com/auth/drive.readonly",
          "https://www.googleapis.com/auth/spreadsheets.readonly"]
    c = service_account.Credentials.from_service_account_file(creds_path, scopes=sc)
    return build("drive", "v3", credentials=c), build("sheets", "v4", credentials=c).spreadsheets()


def _children(drive, fid):
    out = []
    tok = None
    while True:
        r = drive.files().list(q="'%s' in parents and trashed=false" % fid,
                               fields="nextPageToken,files(id,name,mimeType)",
                               pageSize=1000, pageToken=tok,
                               supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        out += r.get("files", [])
        tok = r.get("nextPageToken")
        if not tok:
            break
    return out


def _pool_ids(drive, root, exclude_cats, depth=0, _seen=None):
    """root 配下の料理写真IDを集める。exclude_cats に一致する名前のフォルダ/ロゴ等は除外。"""
    if _seen is None:
        _seen = set()
    if depth > 4 or not root:
        return _seen
    try:
        kids = _children(drive, root)
    except Exception as e:
        print("  [WARN] フォルダ列挙失敗 %s: %s" % (root, str(e)[:80]))
        return _seen
    exl = [x for x in (exclude_cats or []) if x]
    for f in kids:
        nm = f.get("name", "")
        if f.get("mimeType") == "application/vnd.google-apps.folder":
            if any(x in nm for x in exl) or ("ロゴ" in nm) or ("音楽" in nm) or ("music" in nm.lower()):
                continue
            _pool_ids(drive, f["id"], exclude_cats, depth + 1, _seen)
        else:
            if f.get("mimeType") in IMG_MIME and "ロゴ" not in nm:
                _seen.add(f["id"])
    return _seen


def _folder_loc(drive, fid):
    """フォルダが共有ドライブ上か個人(マイ)ドライブ上かを返す。"""
    try:
        f = drive.files().get(fileId=fid, fields="driveId,name", supportsAllDrives=True).execute()
        did = f.get("driveId")
        if did:
            try:
                dn = drive.drives().get(driveId=did).execute().get("name", "")
            except Exception:
                dn = ""
            return "共有ドライブ" + ("[" + dn + "]" if dn else "[" + did + "]")
        return "マイドライブ(個人)"
    except Exception as e:
        return "判定不可(" + str(e)[:40] + ")"


def _used_rows(sh, sid):
    try:
        r = sh.values().get(spreadsheetId=sid, range=USED_TAB + "!A2:B").execute()
        return r.get("values", [])
    except Exception as e:
        print("[WARN] 使用写真タブ読取失敗:", str(e)[:100])
        return []


def main():
    creds_path = _creds_path()
    drive, sh = _clients(creds_path)
    sid = os.environ.get("SHEET_ID") or getattr(STORES_MOD, "SANJO_SHEET_ID", "")
    today = datetime.date.today()
    cut21 = today - datetime.timedelta(days=21)
    cut28 = today - datetime.timedelta(days=28)

    # 使用写真ログ（全店共有）：id -> 使用日(date) のリスト
    uses = collections.defaultdict(list)
    for row in _used_rows(sh, sid):
        if len(row) < 2:
            continue
        try:
            d = datetime.datetime.strptime(str(row[0])[:10], "%Y-%m-%d").date()
        except Exception:
            continue
        uses[str(row[1])].append(d)
    for k in uses:
        uses[k].sort()
    print("[INV] 使用写真ログ：%d枚ぶんの使用履歴" % len(uses))

    results = []
    _loc_cache = {}
    for account, store in STORES_MOD.STORES.items():
        name = store.get("name") or (account or "三条")
        folders = store.get("folders") or {}
        food = folders.get("food") or (DEFAULT_FOOD if account == "" else None)
        if not food:
            # food フォルダ未設定の店（準備中等）はスキップ対象として記録
            results.append({"acc": account, "name": name, "pool": 0, "note": "料理フォルダ未設定（準備中）"})
            continue
        if food not in _loc_cache:
            _loc_cache[food] = _folder_loc(drive, food)
        loc = _loc_cache[food]
        pool = _pool_ids(drive, food, store.get("exclude_cats"))
        pooln = len(pool)
        used21 = sum(1 for pid in pool if any(d >= cut21 for d in uses.get(pid, [])))
        fresh = pooln - used21
        # 週内再利用（直近28日で、同一写真を7日以内に再使用した回数）
        reuse7 = 0
        reuse_ex = []
        for pid in pool:
            ds = [d for d in uses.get(pid, []) if d >= cut28]
            for a, b in zip(ds, ds[1:]):
                if (b - a).days <= 7:
                    reuse7 += 1
                    if len(reuse_ex) < 3:
                        reuse_ex.append("%s→%s(%d日)" % (a.isoformat()[5:], b.isoformat()[5:], (b - a).days))
        slots = store.get("slots_weekday") or []
        need_week = len(slots) * PER_STORY * 7
        results.append({"acc": account, "name": name, "pool": pooln, "used21": used21,
                        "fresh": fresh, "need": need_week, "slots": len(slots),
                        "reuse7": reuse7, "ex": reuse_ex, "food": food})
        print("[INV] %-14s pool=%4d used21=%4d fresh=%4d %-22s %s" % (
            (account or "三条"), pooln, used21, fresh, loc,
            ("reuse7d=%d" % reuse7)))

    # まとめ：fresh が少ない／reuse7d が多い店を上に
    scored = [r for r in results if r.get("pool", 0) > 0]
    scored.sort(key=lambda r: (r["fresh"], -r["reuse7"]))
    print("\n==== 写真不足ランキング（fresh=直近21日の未使用残り が少ない順）====")
    for r in scored:
        flag = "⚠不足" if (r["fresh"] < r["slots"] * PER_STORY or r["reuse7"] > 0) else "ok"
        print("  %-14s %-4s pool=%4d / 未使用残=%4d / 週内被り=%2d回  %s" % (
            (r["acc"] or "三条"), flag, r["pool"], r["fresh"], r["reuse7"],
            ("例:" + " ".join(r["ex"])) if r.get("ex") else ""))
    skipped = [r for r in results if r.get("pool", 0) == 0]
    if skipped:
        print("\n（料理フォルダ未設定＝準備中でスキップ: %s）" % ", ".join((r["acc"] or "三条") for r in skipped))

    # ── アプリ（総合ページ）用 JSON を書き出す。共有フォルダは1プールに集約する ──
    groups = collections.OrderedDict()
    for r in scored:
        key = r["food"]
        g = groups.setdefault(key, {"members": [], "names": [], "pool": r["pool"],
                                    "used21": r["used21"], "fresh": r["fresh"],
                                    "folder": key})   # key=Drive料理フォルダID（アプリの「📁写真を足す」リンク用）
        g["members"].append(r["acc"] or "sanjo")
        g["names"].append(r["name"])
    pools = []
    for g in groups.values():
        used21 = g["used21"]
        pool = g["pool"]
        fresh = g["fresh"]
        weekly = round(used21 / 3.0, 1)                 # 直近21日の使用数→1週間あたり
        weeks = round(fresh / weekly, 1) if weekly > 0 else None   # 未使用残りで何週もつか
        if used21 == 0:
            status = "prep"                             # まだ投稿していない（準備中）
        elif weekly <= 0 or fresh < weekly:
            status = "short"                            # 1週間分の余裕なし＝週内に被る
        elif fresh < weekly * 2:
            status = "watch"                            # 2週間分未満＝そろそろ追加を
        else:
            status = "ok"
        pools.append({"members": g["members"], "names": g["names"], "pool": pool,
                      "used21": used21, "fresh": fresh, "weekly": weekly,
                      "weeks": weeks, "status": status, "folder": g.get("food") or g.get("folder") or ""})
    # 緊急度順：short → watch → prep(写真少) → ok。同status内は未使用残りの少ない順。
    order = {"short": 0, "watch": 1, "prep": 2, "ok": 3}
    pools.sort(key=lambda p: (order.get(p["status"], 9), p["fresh"]))
    out = {"generatedAt": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
           "pools": pools,
           "skipped": [{"name": r["name"], "note": r.get("note", "")} for r in skipped]}
    outp = os.path.abspath(os.path.join(HERE, "..", "pwa", "photo_inventory.json"))
    os.makedirs(os.path.dirname(outp), exist_ok=True)
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("\n[INV] アプリ用 JSON を書き出し: %s（%dプール）" % (outp, len(pools)))


if __name__ == "__main__":
    main()

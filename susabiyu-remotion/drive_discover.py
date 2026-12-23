# -*- coding: utf-8 -*-
"""共有ドライブ探索（読み取り専用）：サービスアカウントから見える共有ドライブと、その中の
フォルダ構成・画像枚数を一覧する。個人ドライブ＋共有ドライブ両方から写真を取り込むための
“どのフォルダをどの店に紐づけるか”を決める材料にする。Instagram には一切触れない。"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

IMG_MIME = ("image/jpeg", "image/png", "image/webp", "image/jpg")
FOLDER = "application/vnd.google-apps.folder"
MAX_DEPTH = 2


def _creds_path():
    if os.path.exists("creds.json"):
        return "creds.json"
    if os.environ.get("GOOGLE_CREDS_B64"):
        import base64
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
        return "creds.json"
    raise SystemExit("creds.json が無い")


def _drive(creds_path):
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    c = service_account.Credentials.from_service_account_file(
        creds_path, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive", "v3", credentials=c)


def _children(drive, fid):
    out, tok = [], None
    while True:
        r = drive.files().list(q="'%s' in parents and trashed=false" % fid,
                               fields="nextPageToken,files(id,name,mimeType)",
                               pageSize=1000, pageToken=tok, supportsAllDrives=True,
                               includeItemsFromAllDrives=True).execute()
        out += r.get("files", [])
        tok = r.get("nextPageToken")
        if not tok:
            break
    return out


def _count_images(drive, fid, depth=0):
    """fid 配下（再帰）の画像総数。"""
    n = 0
    try:
        kids = _children(drive, fid)
    except Exception:
        return 0
    for f in kids:
        if f.get("mimeType") == FOLDER:
            if depth < 6:
                n += _count_images(drive, f["id"], depth + 1)
        elif f.get("mimeType") in IMG_MIME:
            n += 1
    return n


def _walk(drive, fid, depth, prefix=""):
    try:
        kids = _children(drive, fid)
    except Exception as e:
        print("%s  [列挙失敗] %s" % (prefix, str(e)[:60]))
        return
    folders = [f for f in kids if f.get("mimeType") == FOLDER]
    imgs = [f for f in kids if f.get("mimeType") in IMG_MIME]
    if imgs:
        print("%s  └ 画像 直下%d枚" % (prefix, len(imgs)))
    for f in sorted(folders, key=lambda x: x.get("name", "")):
        tot = _count_images(drive, f["id"])
        print("%s  📁 %-28s id=%s  画像計%d枚" % (prefix, f.get("name", "")[:28], f["id"], tot))
        if depth < MAX_DEPTH:
            _walk(drive, f["id"], depth + 1, prefix + "    ")


def main():
    cp = _creds_path()
    try:
        import json as _json
        with open(cp, encoding="utf-8") as f:
            _ce = _json.load(f).get("client_email", "")
        print("==== サービスアカウント（このメールを共有ドライブ/フォルダに“閲覧者”で追加）====")
        print("[SA] client_email = %s" % _ce)
    except Exception as e:
        print("[SA] client_email 取得失敗:", str(e)[:60])
    drive = _drive(cp)
    print("\n==== サービスアカウントから見える共有ドライブ ====")
    drives = []
    tok = None
    while True:
        r = drive.drives().list(pageSize=100, pageToken=tok,
                                fields="nextPageToken,drives(id,name)").execute()
        drives += r.get("drives", [])
        tok = r.get("nextPageToken")
        if not tok:
            break
    if not drives:
        print("（共有ドライブは0件＝サービスアカウントはどの共有ドライブにも参加していない）")
    for d in drives:
        print("\n■ 共有ドライブ: %s  (driveId=%s)" % (d.get("name"), d.get("id")))
        # 共有ドライブ直下は driveId をフォルダIDとして扱える
        _walk(drive, d["id"], 0, prefix="")
    print("\n[DISCOVER] 完了")


if __name__ == "__main__":
    main()

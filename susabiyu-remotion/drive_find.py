# -*- coding: utf-8 -*-
"""取得bot（サービスアカウント）の権限で、共有ドライブ含む全ドライブを横断検索する診断ツール。
MCP連携が共有ドライブを列挙できない時に、botがどのドライブ/フォルダを見られるか確認する。
  FIND_Q="name contains '内観外観'" python drive_find.py creds.json
投稿はしない・読み取りのみ。"""
import os
import sys
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build


def main():
    creds_path = sys.argv[1] if len(sys.argv) > 1 and os.path.exists(sys.argv[1]) else "creds.json"
    q = os.environ.get("FIND_Q", "").strip()
    cr = Credentials.from_service_account_file(
        creds_path, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    drive = build("drive", "v3", credentials=cr)

    print("=== bot が参加している共有ドライブ ===")
    tok = None
    while True:
        r = drive.drives().list(pageSize=100, pageToken=tok).execute()
        for d in r.get("drives", []):
            print("DRIVE\t%s\t%s" % (d["id"], d["name"]))
        tok = r.get("nextPageToken")
        if not tok:
            break

    if not q:
        print("(FIND_Q 未指定のため検索なし)")
        return
    print("=== 検索: %s ===" % q)
    tok = None
    n = 0
    while True:
        res = drive.files().list(
            q=q, corpora="allDrives", includeItemsFromAllDrives=True, supportsAllDrives=True,
            fields="nextPageToken,files(id,name,mimeType,parents,modifiedTime,owners(emailAddress))",
            pageSize=100, pageToken=tok).execute()
        for f in res.get("files", []):
            n += 1
            kind = "DIR" if f.get("mimeType", "").endswith("folder") else "IMG" if f.get("mimeType", "").startswith("image/") else "FILE"
            own = (f.get("owners") or [{}])[0].get("emailAddress", "")
            print("%s\t%s\t%s\tparents=%s\t%s\t%s" % (
                kind, f["id"], f["name"], ",".join(f.get("parents", [])), f.get("modifiedTime", ""), own))
        tok = res.get("nextPageToken")
        if not tok:
            break
    print("=== 件数: %d ===" % n)


if __name__ == "__main__":
    main()

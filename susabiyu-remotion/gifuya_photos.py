# -*- coding: utf-8 -*-
"""ぎふや福岡天神の料理写真をGoogleドライブから拾い直す（自動）。

使い方（GitHub Actions / ローカル）:
  python gifuya_photos.py discover [キーワード]      # ぎふや/天神のフォルダとファイル名を一覧（folderID把握用・読取専用）
  python gifuya_photos.py listfolder <FOLDER_ID>     # 指定フォルダ配下の画像を一覧（サブフォルダ含む）
  python gifuya_photos.py fetch <FOLDER_ID> <MAP_JSON>
        # MAP_JSON 例: {"feed_05":["刺身","盛り"],"feed_03":["どて焼き","どて"]}
        # 料理名にマッチする最新写真をDL→4:5にトリミング→ ../pwa/gifuya/feed_XX.jpg を更新

認証は creds.json（無ければ環境変数 GOOGLE_CREDS_B64 を復号）。読み書きは Drive のみ。
"""
import os
import io
import re
import sys
import json
import base64
import hashlib
import sync_name

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from PIL import Image, ImageOps, ImageFilter

SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/spreadsheets.readonly"]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "..", "pwa", "gifuya")
TARGET_W, TARGET_H = 1080, 1350   # Instagram フィード 4:5

# ぎふや福岡天神「画像」フォルダ（この配下の料理写真をフィード候補に全同期）。
IMG_ROOT_DEFAULT = "1HUtrzFFJiCuazZOhHBW88RVVdrvyh1Ox"
# ぎふや福岡天神「音楽」フォルダ（管理シート 入力用 R29C10）。ストーリー動画のBGM素材。
MUSIC_FOLDER_DEFAULT = "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"
# 料理以外のサブフォルダは同期対象から除外（名前に含めば除外）。
FOLDER_EXCLUDE = ["ロゴ", "外観", "内観", "ドリンク", "飲み", "音楽", "集合", "ランチ"]
# 料理写真ではないファイル（寄せ集め/ロゴ等）を除外。
FILE_EXCLUDE = ["料理集合", "集合写真", "GFY", "logo", "ロゴ"]
# 「おすすめ」の目印（専用フォルダ名 or ファイル名の接頭辞）。
RECO_HINT = ["おすすめ", "オススメ", "お勧め", "★"]
# 写真を固定する料理（Drive側に別カット/新しい重複があっても既存の1枚を差し替えない）。
# 現状は空＝全料理をDrive同期どおりに更新（必要になったら料理名を追加）。
PHOTO_LOCK = set()


def _creds():
    path = "creds.json"
    if not os.path.exists(path) and os.environ.get("GOOGLE_CREDS_B64"):
        open(path, "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
    return Credentials.from_service_account_file(path, scopes=SCOPES)


def _drive():
    return build("drive", "v3", credentials=_creds())


def _sheets():
    return build("sheets", "v4", credentials=_creds()).spreadsheets()


def readsheet(sid):
    """管理スプレッドシートの全タブ・全セルを出力（DriveフォルダID/音楽の在り処を特定するため）。"""
    sh = _sheets()
    try:
        meta = sh.get(spreadsheetId=sid).execute()
    except Exception as e:
        print("NG: スプレッドシートを開けません（サービスアカウントに共有されていない可能性）:", str(e)[:200])
        raise SystemExit(1)
    print("[SHEET] %s / タブ: %s" % (meta.get("properties", {}).get("title", ""),
                                    ", ".join(s["properties"]["title"] for s in meta.get("sheets", []))))
    import re as _re
    for s in meta.get("sheets", []):
        title = s["properties"]["title"]
        try:
            vals = sh.values().get(spreadsheetId=sid, range=title).execute().get("values", [])
        except Exception as e:
            print("  (読取失敗 %s: %s)" % (title, str(e)[:80])); continue
        print("=== TAB: %s (%d行) ===" % (title, len(vals)))
        for ri, row in enumerate(vals):
            for ci, cell in enumerate(row):
                v = str(cell).strip()
                if not v:
                    continue
                mark = ""
                if _re.search(r"[A-Za-z0-9_-]{25,}", v):
                    mark = "  <<ID/URLらしき値"
                if any(h in v for h in MUSIC_HINT):
                    mark += "  <<音楽"
                print("  [%s R%dC%d] %s%s" % (title, ri + 1, ci + 1, v[:150], mark))


def _children(drive, fid):
    out, page = [], None
    while True:
        r = drive.files().list(
            q="'%s' in parents and trashed=false" % fid,
            fields="nextPageToken,files(id,name,mimeType,modifiedTime,imageMediaMetadata(width,height))",
            pageSize=300, pageToken=page, supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        out += r.get("files", [])
        page = r.get("nextPageToken")
        if not page:
            break
    return out


def _walk_images(drive, fid, depth=0):
    """サブフォルダ(深さ2まで)も含めて画像だけ集める。"""
    imgs = []
    for f in _children(drive, fid):
        if f["mimeType"] == "application/vnd.google-apps.folder":
            if depth < 2:
                imgs += _walk_images(drive, f["id"], depth + 1)
        elif f["mimeType"].startswith("image/"):
            imgs.append(f)
    return imgs


def discover(keyword=None):
    kw = (keyword or "ぎふや").strip().replace("'", "")
    drive = _drive()
    q = ("name contains '%s' and mimeType='application/vnd.google-apps.folder' "
         "and trashed=false" % kw)
    fol, page = [], None
    while True:
        r = drive.files().list(q=q, fields="nextPageToken,files(id,name,parents)", pageSize=100,
                               pageToken=page, supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        fol += r.get("files", [])
        page = r.get("nextPageToken")
        if not page:
            break
    print("[DISCOVER] 「%s」で %d フォルダ" % (kw, len(fol)))
    for f in fol:
        print("DIR|%s|id=%s" % (f.get("name"), f.get("id")))
        for c in _children(drive, f["id"]):
            tag = "SUB" if c["mimeType"] == "application/vnd.google-apps.folder" else (
                "IMG" if c["mimeType"].startswith("image/") else "OTH")
            print("   %s|%s|id=%s" % (tag, c.get("name"), c.get("id")))
    print("[DISCOVER] 完了")


def listfolder(folder_id):
    drive = _drive()
    imgs = _walk_images(drive, folder_id)
    imgs.sort(key=lambda f: f.get("modifiedTime", ""), reverse=True)
    print("[LIST] %s 配下 画像 %d枚（新しい順）" % (folder_id, len(imgs)))
    for f in imgs:
        m = f.get("imageMediaMetadata") or {}
        print("IMG|%s|%sx%s|%s|id=%s" % (f.get("name"), m.get("width", "?"), m.get("height", "?"),
                                         f.get("modifiedTime", "")[:10], f.get("id")))
    print("[LIST] 完了")


def _download(drive, file_id):
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, drive.files().get_media(fileId=file_id, supportsAllDrives=True))
    done = False
    while not done:
        _, done = dl.next_chunk()
    buf.seek(0)
    return buf


# 長い串など「全体を写したい」品は中央クロップだと上下が切れるので、
# 全体を収める（contain）＋ぼかしたカバーを背景に敷く保存にする。
FIT_CONTAIN = ["ジャンボ海老", "生アスパラ"]


def _save_45(buf, out_path, contain=False):
    im = Image.open(buf)
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB",):
        im = im.convert("RGB")
    if contain:
        # 背景＝全面カバー(クロップ)を強めにぼかして暗くし、その上に全体を収めた写真を中央配置
        bg = ImageOps.fit(im, (TARGET_W, TARGET_H), method=Image.LANCZOS, centering=(0.5, 0.5))
        bg = bg.filter(ImageFilter.GaussianBlur(34))
        bg = Image.blend(bg, Image.new("RGB", (TARGET_W, TARGET_H), (0, 0, 0)), 0.06)   # 背景は明るめ（暗い帯を出さない）
        fg = im.copy()
        fg.thumbnail((TARGET_W, TARGET_H), Image.LANCZOS)   # アスペクト維持で全体を収める
        bg.paste(fg, ((TARGET_W - fg.width) // 2, (TARGET_H - fg.height) // 2))
        im = bg
    else:
        im = ImageOps.fit(im, (TARGET_W, TARGET_H), method=Image.LANCZOS, centering=(0.5, 0.5))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    im.save(out_path, "JPEG", quality=93, subsampling=0, optimize=True, progressive=True)


def _norm(s):
    return "".join((s or "").split()).lower()


def fetch(folder_id, map_json):
    mapping = json.loads(map_json)
    drive = _drive()
    imgs = _walk_images(drive, folder_id)
    imgs.sort(key=lambda f: f.get("modifiedTime", ""), reverse=True)  # 最新を優先
    if not imgs:
        print("NG: フォルダに画像がありません:", folder_id)
        raise SystemExit(1)
    changed = []
    for target, patterns in mapping.items():
        pats = [_norm(p) for p in (patterns if isinstance(patterns, list) else [patterns])]
        hit = None
        for f in imgs:  # 新しい順に走査＝最初に当たったものが最新
            nm = _norm(f.get("name"))
            if any(p in nm for p in pats):
                hit = f
                break
        if not hit:
            print("WARN: マッチ無し target=%s patterns=%s（スキップ）" % (target, patterns))
            continue
        out_path = os.path.join(OUT_DIR, target + ".jpg")
        print("FETCH %s <- %s (%s)" % (target + ".jpg", hit.get("name"), hit.get("modifiedTime", "")[:10]))
        _save_45(_download(drive, hit["id"]), out_path)
        changed.append((target, hit.get("name")))
    print("[FETCH] 更新 %d件" % len(changed))
    for t, n in changed:
        print("UPDATED|%s|%s" % (t, n))
    if not changed:
        raise SystemExit("更新対象が見つかりませんでした（パターン要調整）")


def _walk_ctx(drive, fid, folder_name="", depth=0):
    """(画像ファイル, 直上フォルダ名) を返す。料理以外のサブフォルダは辿らない。"""
    out = []
    for f in _children(drive, fid):
        nm = f.get("name", "")
        if f["mimeType"] == "application/vnd.google-apps.folder":
            if any(x in nm for x in FOLDER_EXCLUDE):
                continue
            if depth < 3:
                out += _walk_ctx(drive, f["id"], nm, depth + 1)
        elif f["mimeType"].startswith("image/"):
            out.append((f, folder_name))
    return out


def _dish_name(fname):
    n = os.path.splitext(fname)[0]
    for h in RECO_HINT:
        n = n.replace(h, "")
    n = n.strip(" _-★[]（）()　")
    # 末尾 strip が括弧付き料理名（「◯◯（大）」等）の閉じ括弧だけ削って開き括弧が残る事故を防ぐ。
    for _op, _cl in (("（", "）"), ("(", ")")):
        _d = n.count(_op) - n.count(_cl)
        if _d > 0:
            n = n + (_cl * _d)
    return n


def _is_reco(fname, folder_name):
    return any(h in folder_name for h in RECO_HINT) or any(h in fname for h in RECO_HINT)


def _slug(name):
    return "f_" + hashlib.md5(name.encode("utf-8")).hexdigest()[:10] + ".jpg"


def _select(drive, root):
    """画像フォルダ配下から料理写真を選定。おすすめ優先・同名は新しい方。"""
    items = _walk_ctx(drive, root or IMG_ROOT_DEFAULT)
    seen = {}
    for f, folder in items:
        fn = f.get("name", "")
        if any(x in fn for x in FILE_EXCLUDE):
            continue
        # drive-sync 生写真(sd_<key>_連番)は料理名が無い＝除外（恒久ガード）。
        # 先頭 sd_<key>_ を剥がし、実料理名なら復元、連番/型番だけなら捨てる。
        _core = sync_name.sync_dish_name(fn)
        if not _core:
            continue
        name = _dish_name(_core)
        if not name:
            continue
        reco = _is_reco(fn, folder)
        mt = f.get("modifiedTime", "")
        prev = seen.get(name)
        if prev is None or (reco and not prev["reco"]) or (mt > prev["mt"]):
            seen[name] = {"name": name, "reco": reco, "id": f["id"], "src": fn, "folder": folder, "mt": mt}
    return sorted(seen.values(), key=lambda d: (not d["reco"], d["name"]))


MUSIC_HINT = ["音楽", "BGM", "bgm", "music", "ミュージック", "サウンド"]


def _is_audio(f):
    nm = f.get("name", "")
    return f.get("mimeType", "").startswith("audio/") or nm.lower().endswith((".mp3", ".m4a", ".wav", ".aac"))


def _folder_has_audio(drive, fid):
    return any(_is_audio(f) for f in _children(drive, fid))


def _parent_of(drive, fid):
    try:
        ps = drive.files().get(fileId=fid, fields="parents", supportsAllDrives=True).execute().get("parents", [])
        return ps[0] if ps else None
    except Exception:
        return None


def _search_music(drive, fid, depth=0):
    """名前が音楽っぽい or mp3を含むフォルダを探す（深さ3まで）。"""
    subs = [f for f in _children(drive, fid) if f["mimeType"] == "application/vnd.google-apps.folder"]
    for f in subs:                                   # 名前一致を最優先
        if any(h in f["name"] for h in MUSIC_HINT):
            return f["id"]
    for f in subs:                                   # 直下にmp3を持つフォルダ
        if _folder_has_audio(drive, f["id"]):
            return f["id"]
    if depth < 3:
        for f in subs:
            r = _search_music(drive, f["id"], depth + 1)
            if r:
                return r
    return None


def _find_music_folder(drive, root):
    """GIFUYA_MUSIC_FOLDER_ID > root自身がmp3を持つ > ぎふやルート（画像の親）から広く探索。"""
    env = os.environ.get("GIFUYA_MUSIC_FOLDER_ID", "").strip() or MUSIC_FOLDER_DEFAULT
    if env:
        return env
    if _folder_has_audio(drive, root):
        return root
    start = _parent_of(drive, root) or root          # 画像の親＝ぎふや直下から探す（音楽フォルダは画像の外にある想定）
    return _search_music(drive, start)


def music(root=None):
    """Driveの音楽フォルダのmp3を susabiyu-remotion/public/music/uptempo/ へ取得（三条と同じくランダム選曲の素材）。"""
    drive = _drive()
    fid = _find_music_folder(drive, root or IMG_ROOT_DEFAULT)
    out_dir = os.path.join(HERE, "public", "music", "uptempo")
    os.makedirs(out_dir, exist_ok=True)
    if not fid:
        print("[MUSIC] 音楽フォルダが見つかりません（bgm.mp3 の1曲で続行）。")
        return
    def _walk_audio(f_id, depth=0):
        out = []
        for f in _children(drive, f_id):
            if f["mimeType"] == "application/vnd.google-apps.folder":
                if depth < 3:
                    out += _walk_audio(f["id"], depth + 1)
            elif f["mimeType"].startswith("audio/") or f.get("name", "").lower().endswith((".mp3", ".m4a", ".wav")):
                out.append(f)
        return out
    n = 0
    for f in _walk_audio(fid):          # サブフォルダに曲があっても拾えるよう再帰
        nm = f.get("name", "")
        base = os.path.splitext(nm)[0]
        safe = "".join(c for c in base if c.isalnum() or c in "-_") or ("bgm%d" % n)
        with open(os.path.join(out_dir, safe + ".mp3"), "wb") as fp:
            fp.write(_download(drive, f["id"]).read())
        n += 1
        print("MUSIC|%s" % nm)
    print("[MUSIC] %d曲を取得しました。" % n)


def plan(root=None):
    """同期対象を一覧表示（DLもコミットもしない・確認用）。"""
    ordered = _select(_drive(), root)
    print("[PLAN] %d品（おすすめ %d）" % (len(ordered), sum(1 for d in ordered if d["reco"])))
    for d in ordered:
        print("ITEM|%s|reco=%d|folder=%s|%s" % (d["name"], 1 if d["reco"] else 0, d["folder"] or "(直下)", d["src"]))
    print("[PLAN] 完了")
    return ordered


def cinemaprev(name_kw, root=None):
    """指定名にマッチする画像の"横長オリジナル"を取得し、シネマ様式のプレビューを生成。
    - 元写真(無加工) → pwa/gifuya/orig_preview.jpg（ローカル微調整用に残す）
    - シネマ加工      → pwa/gifuya/prev_cinema.jpg（確認用）
    どちらもコミット対象。確定後は削除してよい作業ファイル。"""
    import gifuya_design as gd
    drive = _drive()
    imgs = _walk_images(drive, root or IMG_ROOT_DEFAULT)
    hit = next((f for f in imgs if name_kw in f["name"]), None)
    if not hit:
        print("NG: 元写真が見つかりません:", name_kw)
        raise SystemExit(1)
    buf = _download(drive, hit["id"])
    im = ImageOps.exif_transpose(Image.open(buf)).convert("RGB")
    orig = os.path.join(OUT_DIR, "orig_preview.jpg")
    im.save(orig, "JPEG", quality=92)
    prev = os.path.join(OUT_DIR, "prev_cinema.jpg")
    gd.render_cinema(orig, prev)
    print("CINEMAPREV|%s|%dx%d|orig=%s|cinema=%s" % (hit["name"], im.width, im.height, orig, prev))


def tanzakuprev(name_kw, root=None):
    """短冊様式を"最大画質"で生成：Drive原本をメモリ上で直接レンダリング（中間JPEGを挟まない）。
    - pullback=1120（皿が収まる若干引き）／ quality=100・subsampling=0 で保存。
    - 出力 pwa/gifuya/prev_tanzaku.jpg（確認用・確定後は削除可）。"""
    import gifuya_design as gd
    drive = _drive()
    imgs = _walk_images(drive, root or IMG_ROOT_DEFAULT)
    hit = next((f for f in imgs if name_kw in f["name"]), None)
    if not hit:
        print("NG: 元写真が見つかりません:", name_kw)
        raise SystemExit(1)
    buf = _download(drive, hit["id"])
    im = ImageOps.exif_transpose(Image.open(buf)).convert("RGB")   # Drive原本を1回だけデコード
    prev = os.path.join(OUT_DIR, "prev_tanzaku.jpg")
    gd.render_tanzaku(im, prev, "刺身盛り合わせ",
                      headline="福岡の鮮度、\nそのままに。", pullback=1120, quality=100)
    print("TANZAKUPREV|%s|%dx%d|%s" % (hit["name"], im.width, im.height, prev))


def sync(root=None):
    """料理写真を全同期：4:5トリミングした生写真(f_*.jpg)に加え、ロゴ＋見出し等を焼き込んだ
    「加工済み投稿画像(fd_*.jpg)」も生成。キャプション/タグ/サブコピーを付けて feed.json を書き出す。
    ＝全料理が一発で"加工済み＋文面付き"になる（確認アプリ表示・実投稿の両方でこれを使う）。"""
    import gifuya_captions as gc
    try:
        import gifuya_design as gd
        _design_ok = True
    except Exception as e:                       # Pillow等が無い環境でも生写真同期は継続
        print("[SYNC] 加工レンダラー無効（生写真のみ）:", e)
        _design_ok = False
    drive = _drive()
    ordered = _select(drive, root)
    if not ordered:
        print("NG: 同期対象の料理写真が見つかりません。")
        raise SystemExit(1)
    manifest = []
    for d in ordered:
        img = _slug(d["name"])                   # 生写真 f_<hash>.jpg
        raw_path = os.path.join(OUT_DIR, img)
        _contain = any(k in d["name"] for k in FIT_CONTAIN)   # 長い串は全体を収める
        design_src = raw_path                     # 加工元（既定＝生写真）。原本があれば差し替える。
        if d["name"] in PHOTO_LOCK and os.path.exists(raw_path):
            # 写真固定：Drive側に別カット/新しい重複があっても既存の1枚を維持（差し替えない）
            print("  LOCK 写真固定（Drive無視）:", d["name"])
        else:
            buf = _download(drive, d["id"])
            _save_45(buf, raw_path, contain=_contain)
            if not _contain:                      # 加工は"原本から直接"＝中間JPEGを挟まず最高画質
                buf.seek(0)
                design_src = ImageOps.exif_transpose(Image.open(buf)).convert("RGB")
        c = gc.caption_for(d["name"])            # 文面・タグ・サブコピー
        item = {"img": img, "name": d["name"], "title": c["title"],
                "cap": c["cap"], "tags": c["tags"], "reco": bool(d["reco"])}
        if _design_ok:                           # 加工済み fd_<hash>.jpg を焼く
            design = re.sub(r"^f_", "fd_", img) if img.startswith("f_") else ("d_" + img)
            try:
                if c.get("style") == "tanzaku":  # 料理ごとの様式上書き（壁の短冊）
                    gd.render_tanzaku(design_src, os.path.join(OUT_DIR, design),
                                      c["title"], headline=c.get("headline"),
                                      ribbon=(c.get("ribbon") or "福岡天神店"),
                                      pullback=c.get("pullback"), quality=c.get("quality", 95))
                    item["style"] = "tanzaku"
                else:
                    gd.render_post(design_src, os.path.join(OUT_DIR, design),
                                   c["title"], subcopy=c["sub"], ribbon="福岡天神店",
                                   quality=c.get("quality", 95))
                item["design"] = design
            except Exception as e:
                print("  WARN 加工失敗 %s: %s" % (d["name"], e))
        manifest.append(item)
    feed = {"store": "gifuyatenjin", "count": len(manifest), "items": manifest}
    with open(os.path.join(OUT_DIR, "feed.json"), "w", encoding="utf-8") as fp:
        json.dump(feed, fp, ensure_ascii=False, indent=1)
    nd = sum(1 for m in manifest if m.get("design"))
    print("[SYNC] %d品を同期（加工済み %d／おすすめ %d）→ feed.json"
          % (len(manifest), nd, sum(1 for m in manifest if m["reco"])))
    for m in manifest:
        print("SYNCED|%s|reco=%d|%s|%s" % (m["name"], 1 if m["reco"] else 0, m["img"], m.get("design", "-")))


def _regen_overrides():
    """確認アプリ『文字を直す』の上書き（pwa/gifuya/overrides.json）。{key or design: {name,...}}。"""
    p = os.path.join(OUT_DIR, "overrides.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def _webp_one(jpg):
    """アプリ用の軽量サムネ(.thumb.webp/.card.webp)。sync は作らないが、
    既に webp が在る画像だけ更新して表示を即リフレッシュする（無ければ何もしない）。"""
    try:
        base = jpg[:-4] if jpg.lower().endswith(".jpg") else jpg
        im = Image.open(jpg).convert("RGB")
        for suf, box, q in ((".thumb.webp", 360, 72), (".card.webp", 960, 85)):
            dst = base + suf
            if not os.path.exists(dst):
                continue
            w, h = im.size
            sc = box / float(min(w, h))
            r = im.resize((max(1, int(w * sc)), max(1, int(h * sc)))) if sc < 1 else im.copy()
            r.save(dst, "WEBP", quality=q, method=6)
    except Exception as e:
        print("  WARN webp更新失敗 %s: %s" % (jpg, e))


def regen(only_keys):
    """確認アプリの『文字を直す（作り直す）』＝福岡天神(gifuya_photos系)の一枚だけ作り直し。
    意匠は不変・文字(料理名)だけ差し替え。元写真は配信済み f_<hash>.jpg（Drive不要）。
    本番 sync() と同じ gifuya_captions.caption_for → render_tanzaku/render_post で焼く。"""
    import time
    global OUT_DIR
    _ov = (os.environ.get("REGEN_OUT_DIR") or "").strip()
    if _ov:
        OUT_DIR = _ov
    import gifuya_captions as gc
    import gifuya_design as gd
    ov_all = _regen_overrides()
    fp = os.path.join(OUT_DIR, "feed.json")
    try:
        feed = json.load(open(fp, encoding="utf-8"))
    except Exception:
        feed = {"items": [], "count": 0}
    by_design = {it.get("design"): it for it in feed.get("items", [])}
    done = []
    for key in only_keys:
        key = key.strip()
        design = key + ".jpg"
        it = by_design.get(design)
        if not it:
            print("[gifuyatenjin][regen] feed.jsonに無い: %s" % design); continue
        ov = ov_all.get(key) or ov_all.get(design) or {}
        name = (ov.get("name") or it.get("name") or "").strip()
        src = os.path.join(OUT_DIR, it.get("img") or design.replace("fd_", "f_", 1))
        if not os.path.exists(src):
            print("[gifuyatenjin][regen] 元写真なし: %s" % src); continue
        c = gc.caption_for(name)
        out = os.path.join(OUT_DIR, design)
        try:
            if c.get("style") == "tanzaku":
                gd.render_tanzaku(src, out, c["title"], headline=c.get("headline"),
                                  ribbon=(c.get("ribbon") or "福岡天神店"),
                                  pullback=c.get("pullback"), quality=c.get("quality", 95))
                it["style"] = "tanzaku"
            else:
                gd.render_post(src, out, c["title"], subcopy=c.get("sub"), ribbon="福岡天神店",
                               quality=c.get("quality", 95))
                it.pop("style", None)
        except Exception as e:
            print("[gifuyatenjin][regen] 失敗 %s: %s" % (key, e)); continue
        _webp_one(out)
        it.update({"name": name, "title": c["title"], "cap": c.get("cap", it.get("cap", "")),
                   "tags": c.get("tags", it.get("tags", "")), "v": int(time.time())})
        done.append(key)
        print("[gifuyatenjin][regen] rebuilt %s (style=%s) name=%r" % (key, c.get("style") or "post", name))
    feed["count"] = len(feed.get("items", []))
    with open(fp, "w", encoding="utf-8") as fh:
        json.dump(feed, fh, ensure_ascii=False, indent=1)
    print("[gifuyatenjin][regen] %d枚 作り直し -> %s" % (len(done), OUT_DIR))
    return done


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].strip() == "--regen":
        _keys = [k for a in sys.argv[2:] for k in a.split(",") if k.strip()]
        regen(_keys)
        raise SystemExit(0)
    mode = (sys.argv[1] if len(sys.argv) > 1 else "discover").strip().lower()
    if mode == "discover":
        discover(sys.argv[2] if len(sys.argv) > 2 else None)
    elif mode == "listfolder":
        listfolder(sys.argv[2])
    elif mode == "fetch":
        fetch(sys.argv[2], sys.argv[3])
    elif mode == "plan":
        plan(sys.argv[2] if len(sys.argv) > 2 else None)
    elif mode == "sync":
        sync(sys.argv[2] if len(sys.argv) > 2 else None)
    elif mode == "music":
        music(sys.argv[2] if len(sys.argv) > 2 else None)
    elif mode == "readsheet":
        readsheet(sys.argv[2])
    elif mode == "cinemaprev":
        cinemaprev(sys.argv[2] if len(sys.argv) > 2 else "刺身盛り合わせ")
    elif mode == "tanzakuprev":
        tanzakuprev(sys.argv[2] if len(sys.argv) > 2 else "刺身盛り合わせ")
    else:
        print("unknown mode:", mode)
        raise SystemExit(2)

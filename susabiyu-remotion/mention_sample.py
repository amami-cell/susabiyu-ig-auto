# -*- coding: utf-8 -*-
"""リポスト見本レンダラ（確認用）。

実運用の mention_repost と同じロジック（brand_logo で店のDriveロゴ own_logo_id を白抜き → render_story）
で、指定店舗のリポスト見本画像を 1080x1920 で焼くだけのスクリプト。投稿はしない・シートも触らない。
背景は店の own_logo_id フォルダ直下の店舗写真（無ければ food フォルダ）を1枚流用する。

使い方: python mention_sample.py arata,umami,lucua,kadoma
出力:   sample_out/<account>.png
"""
import os
import sys

import mention_repost as M
import brand_logo
import stores as _st

OUT_DIR = os.environ.get("SAMPLE_OUT", "sample_out")


def _collect_images(drive, fid, depth=0, acc=None):
    """fid 以下（サブフォルダ depth<=2）の画像ファイルを集める。ロゴ系フォルダは除外。"""
    if acc is None:
        acc = []
    try:
        children = brand_logo._list_children(drive, fid)
    except Exception as e:
        print("[BG] 一覧失敗 %s: %s" % (fid, e)); return acc
    for f in children:
        mt = str(f.get("mimeType", ""))
        if mt.startswith("image/"):
            acc.append(f)
        elif mt == "application/vnd.google-apps.folder" and depth < 2:
            nm = str(f.get("name", ""))
            if ("ロゴ" in nm) or ("logo" in nm.lower()):
                continue   # ロゴフォルダは背景に使わない
            _collect_images(drive, f["id"], depth + 1, acc)
    return acc


def _pick_bg(drive, store_cfg):
    """背景にする画像を1枚選んでローカルに落とす。own_logo_id → food の順にサブフォルダも探索。"""
    own = (store_cfg.get("own_logo_id") or "").strip()
    food = ((store_cfg.get("folders") or {}).get("food") or "").strip()
    cand_folders = [x for x in (own, food) if x]
    seen = set(); cand_folders = [x for x in cand_folders if not (x in seen or seen.add(x))]

    def _area(f):
        m = f.get("imageMediaMetadata") or {}
        return int(m.get("width", 0)) * int(m.get("height", 0))

    for fid in cand_folders:
        imgs = _collect_images(drive, fid)
        imgs.sort(key=_area, reverse=True)   # 大きめ＝料理/店舗写真を優先
        for f in imgs:
            try:
                data = drive.files().get_media(fileId=f["id"]).execute()
                p = os.path.join(OUT_DIR, "_bg_%s" % f["name"].replace("/", "_"))
                open(p, "wb").write(data)
                if M._is_image(p):
                    print("[BG] 採用:", f["name"], "(area=%d)" % _area(f))
                    return p
            except Exception as e:
                print("[BG] DL失敗 %s: %s" % (f.get("name"), e))
    return ""


def main():
    accts = (sys.argv[1] if len(sys.argv) > 1 else "arata,umami,lucua,kadoma").split(",")
    accts = [a.strip() for a in accts if a.strip()]
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs("public", exist_ok=True)
    drive = M._drive()
    by_acct = {s["account"]: s for s in M.STORES}
    made = []
    for a in accts:
        store = by_acct.get(a)
        if not store:
            print("[%s][SKIP] STORES に無い" % a); continue
        name = store["name"]
        # ① 実運用と同じロゴ解決（own_logo_id → brand_logo 白抜き → public/storelogo_white.png）
        logo = M._ensure_logo(store)
        logo_tag = os.path.basename(logo) if logo else "(ロゴなし)"
        # storelogo_white.png は店ごとに上書きされるので、この店用に退避してから背景を取りに行く
        logo_use = ""
        if logo and os.path.exists(logo):
            logo_use = os.path.join(OUT_DIR, "_logo_%s.png" % a)
            import shutil
            shutil.copyfile(logo, logo_use)
        # ② 背景写真を1枚
        cfg = _st.get_store(a) or {}
        bg = _pick_bg(drive, cfg) if drive is not None else ""
        if not bg:
            print("[%s][SKIP] 背景画像が取れない" % name); continue
        # ③ 既定のお礼コメントで焼く
        comment = M._default_comment(a)
        out = os.path.join(OUT_DIR, "%s.png" % a)
        M.render_story(bg, comment, out, logo_use)
        print("[%s] 見本: %s  logo=%s" % (name, out, logo_tag))
        made.append(out)
    print("=== 生成 %d 枚 ===" % len(made))
    for m in made:
        print(" -", m)


if __name__ == "__main__":
    main()

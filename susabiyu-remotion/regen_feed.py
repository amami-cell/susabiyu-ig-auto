# -*- coding: utf-8 -*-
"""文字差し替え（アプリ内編集）の再生成ワーカー。

仕組み（方式B）：
  確認アプリで既存の生成投稿を選び、焼き込み文字（見出し/料理名/店名/価格）を打ち替えて「作り直す」と、
  アプリは“既存の予約送信口”(GAS api=schedule) に **kind=regen の行**を1本書く（GAS本体は無改造・相乗り）。
    列: A token / B when / C kind(=regen) / D media(=feed_01 等のキー) / E caption(=JSON overrides)
        / G status(scheduled→done) / J account(=配信ディレクトリ 例 susabiyu/gifuya/nagagutsu…)
  post_reservations.py は kind=regen を「絶対に投稿しない」でスキップ（ガード済み）。
  このワーカー（regen_feed.yml から実行）が kind=regen の scheduled 行を拾い、
  本物の生成器に overrides を渡して **その1枚だけ作り直し**、pwa/<dir>/ を更新する。
  ワークフローが pwa 変更を main に commit → deploy_pwa が susabiyu-media へ配信 → アプリに反映。

対応状況：まず A系（susabiyu_feed_design＝大衆寿司：susabiyu/temmabashi/kabukicho/shinjuku）。
  他系統（ぎふや/ナガグツ/GOLD/和モダン）は順次 FAMILY に追加する。未対応店は failed にして理由を残す。

使い方（CI）： SHEET_ID と creds.json（GOOGLE_CREDS_B64）があれば
  python regen_feed.py creds.json
"""
import os
import sys
import json
import base64
import subprocess

import poster
import stores

RESV_TAB = "予約投稿"
HERE = os.path.dirname(os.path.abspath(__file__))

# 配信ディレクトリ → (生成器モジュール, STORE_ACCOUNT)。
#   A系は susabiyu_build_feed を STORE_ACCOUNT 切替で共用（OUT_DIR=pwa/(acct or 'susabiyu')）。
A_DIRS = {"susabiyu": "", "temmabashi": "temmabashi", "kabukicho": "kabukicho", "shinjuku": "shinjuku"}
# B系：鮨処すさび湯（和モダン・PIL）。karasuma_build_feed.py --regen で ph/food_NNN.jpg から作り直す。
KARASUMA_DIRS = {"karasuma"}


def _dir_to_account():
    """配信ディレクトリ → STORE_ACCOUNT の逆引き（nagagutsu_feed 系＝Remotion/ぎふや短冊）。
    stores.py の feed_dir（無ければ account 名）がアプリの account として届く。A系/karasuma は別経路。"""
    m = {}
    try:
        for acct, st in stores.STORES.items():
            fd = (st.get("feed_dir") or acct)
            m.setdefault(fd, acct)
    except Exception:
        pass
    return m


# C系：ナガグツ/GOLD/ぎふや天神/arata/umami/こまつ原… = nagagutsu_feed.py が焼く店。
#   item.design_id があれば Remotion 一枚焼き（本番と同一意匠）、無ければ PIL(ぎふや短冊)。
#   dir→account を stores.py から自動生成（A系/karasuma は別扱いなので process 側で先に分岐）。
NAGA_DIR2ACCT = _dir_to_account()


def _creds():
    args = [a for a in sys.argv[1:] if a.strip()]
    creds = args[0] if args and args[0].lower().endswith(".json") else ""
    if not creds and os.environ.get("GOOGLE_CREDS_B64"):
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
        creds = "creds.json"
    return creds if creds and os.path.exists(creds) else ""


def _read_rows(sh):
    r = sh.values().get(spreadsheetId=poster.SHEET_ID, range=RESV_TAB + "!A2:L").execute()
    return r.get("values", [])


def _set(sh, row_idx0, col, value):
    """row_idx0=0-based データ行（ヘッダー=1行目なので実シート行= idx0+2）。"""
    rng = "%s!%s%d" % (RESV_TAB, col, row_idx0 + 2)
    sh.values().update(spreadsheetId=poster.SHEET_ID, range=rng,
                       valueInputOption="RAW", body={"values": [[value]]}).execute()


def _looks_regen(kind, media, caption):
    """文字差し替え(作り直し)依頼の行か。kind=regen が正だが、GAS が kind を保持しない場合に備え
    「media がURLでない feed_NN.jpg で、caption が見出し等のJSON」でも regen と判定（post_reservations と同一ロジック）。"""
    if (kind or "").strip().lower() == "regen":
        return True
    m = (media or "").strip()
    base = m.split("/")[-1].lower()
    if m and not m.lower().startswith("http") and base.startswith(("feed_", "fd_")) and base.endswith(".jpg"):
        c = (caption or "").strip()
        if c.startswith("{") and c.endswith("}"):
            try:
                d = json.loads(c)
                if isinstance(d, dict) and any(k in d for k in ("headline", "name", "store", "price", "reco", "cap", "disp", "sub", "desc")):
                    return True
            except Exception:
                pass
    return False


def _parse_overrides(caption):
    """caption 列の JSON を overrides dict に。{headline,name,store,price,reco} のうち来たものだけ。"""
    try:
        d = json.loads(caption or "{}")
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    out = {}
    for k in ("headline", "name", "store", "price", "cap", "disp", "sub", "desc"):
        if k in d and d[k] is not None:
            out[k] = str(d[k])
    if "reco" in d:
        out["reco"] = bool(d["reco"])
    return out


def _merge_overrides(out_dir, key, ov):
    """pwa/<dir>/overrides.json に key→ov をマージ保存（恒久：次の full build でも保たれる）。"""
    p = os.path.join(out_dir, "overrides.json")
    try:
        cur = json.load(open(p, encoding="utf-8"))
        if not isinstance(cur, dict):
            cur = {}
    except Exception:
        cur = {}
    cur[key] = {**cur.get(key, {}), **ov}
    os.makedirs(out_dir, exist_ok=True)
    json.dump(cur, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _run_a_family(acct, keys):
    """A系：STORE_ACCOUNT=acct で susabiyu_build_feed.py --regen keys を実行。"""
    env = dict(os.environ)
    env["STORE_ACCOUNT"] = acct
    cmd = [sys.executable, os.path.join(HERE, "susabiyu_build_feed.py"), "--regen", ",".join(keys)]
    print("[REGEN] run:", "STORE_ACCOUNT=%r" % acct, " ".join(cmd[-2:]))
    subprocess.check_call(cmd, cwd=HERE, env=env)


def _run_karasuma(keys):
    """B系：karasuma_build_feed.py --regen keys（Drive不要・ph/food_NNN.jpg から作り直す）。"""
    cmd = [sys.executable, os.path.join(HERE, "karasuma_build_feed.py"), "--regen", ",".join(keys)]
    print("[REGEN] run: karasuma", ",".join(keys))
    subprocess.check_call(cmd, cwd=HERE, env=dict(os.environ))


def _naga_account_for(d):
    """配信dir d の“生成アカウント”を返す。pwa/d/feed.json の store を最優先（実配信の正）、
    無ければ stores.py の feed_dir 逆引き。例：pwa/gifuya は store=gifuyatenjin（福岡天神）。"""
    fp = os.path.join(HERE, "..", "pwa", d, "feed.json")
    try:
        st = json.load(open(fp, encoding="utf-8")).get("store")
        if st and st in stores.STORES:
            return st
    except Exception:
        pass
    return NAGA_DIR2ACCT.get(d)


def _run_naga(acct, out_dir, keys):
    """C系：STORE_ACCOUNT=acct・REGEN_OUT_DIR=out_dir で nagagutsu_feed.py --regen keys。
    item.design_id 有=Remotion一枚焼き（node必須）／無=PIL(ぎふや短冊)。元写真は配信済み f_<slug>.jpg。
    out_dir を明示するのは、account と配信dir が食い違う店（福岡天神＝account gifuyatenjin / dir gifuya）対策。"""
    env = dict(os.environ)
    env["STORE_ACCOUNT"] = acct
    env["REGEN_OUT_DIR"] = out_dir
    cmd = [sys.executable, os.path.join(HERE, "nagagutsu_feed.py"), "--regen", ",".join(keys)]
    print("[REGEN] run: naga", "STORE_ACCOUNT=%r" % acct, "OUT=%s" % out_dir, ",".join(keys))
    subprocess.check_call(cmd, cwd=HERE, env=env)


# 福岡天神(pwa/gifuya)は別ビルダ gifuya_photos.py で焼く（nagagutsu_feed ではない）。
#   account=gifuyatenjin に解決されるが、Remotion/短冊ではなく caption_for→render_tanzaku/render_post。
GIFUYA_PHOTO_ACCTS = {"gifuyatenjin"}


def _run_gifuya(out_dir, keys):
    """福岡天神：REGEN_OUT_DIR=out_dir で gifuya_photos.py --regen keys（PIL・node不要）。"""
    env = dict(os.environ)
    env["REGEN_OUT_DIR"] = out_dir
    cmd = [sys.executable, os.path.join(HERE, "gifuya_photos.py"), "--regen", ",".join(keys)]
    print("[REGEN] run: gifuya_photos", "OUT=%s" % out_dir, ",".join(keys))
    subprocess.check_call(cmd, cwd=HERE, env=env)


def _iter_pending(rows):
    """(row_idx0, dir, key, ov) を yield：regen 依頼 & status=scheduled/regen の行。"""
    for i, row in enumerate(rows):
        row = (list(row) + [""] * 12)[:12]
        token, when_s, kind, media, caption, tags, status, created, note, account = row[:10]
        if not _looks_regen(kind, media, caption):
            continue
        if ((status or "scheduled").strip()) not in ("scheduled", "regen"):
            continue
        d = (account or "").strip()
        key = (media or "").strip().replace(".jpg", "")
        ov = _parse_overrides(caption)
        yield (i, d, key, ov)


def scan_needs_node():
    """node(Remotion)が要るregen依頼が溜まっているか。CIで node/npm ci を“必要な時だけ”走らせる判定用。"""
    poster.SHEET_ID = os.environ.get("SHEET_ID") or poster.SHEET_ID
    if not poster.SHEET_ID:
        return False
    sh = poster._sheets()
    if not sh:
        return False
    for (_i, d, key, ov) in _iter_pending(_read_rows(sh)):
        if not d or ov is None:
            continue
        if d in A_DIRS or d in KARASUMA_DIRS:
            continue
        _acct = _naga_account_for(d)
        if _acct and _acct not in GIFUYA_PHOTO_ACCTS:   # nagagutsu_feed 系＝Remotionの可能性あり→node準備
            return True                                 # 福岡天神(gifuya_photos)はPIL＝node不要
    return False


def process(live=True):
    poster.SHEET_ID = os.environ.get("SHEET_ID") or poster.SHEET_ID
    if not poster.SHEET_ID:
        print("NG: SHEET_ID 未設定"); return 1
    sh = poster._sheets()
    if not sh:
        print("NG: creds/Sheets が使えません"); return 1
    rows = _read_rows(sh)
    # 対象（kind=regen & status=scheduled）を dir ごとにまとめる
    jobs = {}   # dir -> list of (row_idx0, key)
    bad = []    # (row_idx0, reason)
    for i, row in enumerate(rows):
        row = (list(row) + [""] * 12)[:12]
        token, when_s, kind, media, caption, tags, status, created, note, account = row[:10]
        if not _looks_regen(kind, media, caption):
            continue
        if ((status or "scheduled").strip()) not in ("scheduled", "regen"):
            continue
        d = (account or "").strip()
        key = (media or "").strip().replace(".jpg", "")
        ov = _parse_overrides(caption)
        if not d or not key or ov is None:
            bad.append((i, "不正な依頼(account/media/caption)")); continue
        jobs.setdefault(d, []).append((i, key, ov))

    print("[REGEN] 対象 dir=%d 件 / 不正 %d 件" % (len(jobs), len(bad)))
    if not jobs and not bad:
        # 診断：直近の scheduled 行の主要列を出す（GAS が kind/列をどう書いたか確認用）
        tail = rows[-8:]
        for j, row in enumerate(tail):
            row = (list(row) + [""] * 12)[:12]
            print("  [DIAG] row=%d kind=%r media=%r status=%r account=%r cap=%r" % (
                len(rows) - len(tail) + j, row[2], row[3], row[6], row[9], (row[4] or "")[:40]))
    done_rows, fail_rows = [], list(bad)

    for d, items in jobs.items():
        out_dir = os.path.abspath(os.path.join(HERE, "..", "pwa", d))
        if d in A_DIRS:
            # overrides を全キーぶん書いてから1回で再生成
            for (_i, key, ov) in items:
                _merge_overrides(out_dir, key, ov)
            keys = sorted({key for (_i, key, _ov) in items})
            try:
                if live:
                    _run_a_family(A_DIRS[d], keys)
                for (i, key, _ov) in items:
                    done_rows.append(i)
            except Exception as e:
                print("[REGEN] 失敗 dir=%s: %s" % (d, e))
                for (i, key, _ov) in items:
                    fail_rows.append((i, "再生成失敗: %s" % str(e)[:60]))
        elif d in KARASUMA_DIRS:
            for (_i, key, ov) in items:
                _merge_overrides(out_dir, key, ov)
            keys = sorted({key for (_i, key, _ov) in items})
            try:
                if live:
                    _run_karasuma(keys)
                for (i, key, _ov) in items:
                    done_rows.append(i)
            except Exception as e:
                print("[REGEN] 失敗 dir=%s: %s" % (d, e))
                for (i, key, _ov) in items:
                    fail_rows.append((i, "再生成失敗: %s" % str(e)[:60]))
        elif _naga_account_for(d) in GIFUYA_PHOTO_ACCTS:
            # 福岡天神(pwa/gifuya)＝gifuya_photos.py で作り直し（別ビルダ・node不要）
            for (_i, key, ov) in items:
                _merge_overrides(out_dir, key, ov)
            keys = sorted({key for (_i, key, _ov) in items})
            try:
                if live:
                    _run_gifuya(out_dir, keys)
                for (i, key, _ov) in items:
                    done_rows.append(i)
            except Exception as e:
                print("[REGEN] 失敗 dir=%s: %s" % (d, e))
                for (i, key, _ov) in items:
                    fail_rows.append((i, "再生成失敗: %s" % str(e)[:60]))
        elif _naga_account_for(d):
            acct = _naga_account_for(d)
            for (_i, key, ov) in items:
                _merge_overrides(out_dir, key, ov)
            keys = sorted({key for (_i, key, _ov) in items})
            try:
                if live:
                    _run_naga(acct, out_dir, keys)
                for (i, key, _ov) in items:
                    done_rows.append(i)
            except Exception as e:
                print("[REGEN] 失敗 dir=%s: %s" % (d, e))
                for (i, key, _ov) in items:
                    fail_rows.append((i, "再生成失敗: %s" % str(e)[:60]))
        else:
            for (i, key, _ov) in items:
                fail_rows.append((i, "未対応の店(%s)＝順次対応予定" % d))

    if live:
        ts = _now().strftime("%Y-%m-%d %H:%M")
        for i in done_rows:
            _set(sh, i, "G", "done"); _set(sh, i, "I", "文字差し替え反映 " + ts)
        for (i, reason) in fail_rows:
            _set(sh, i, "G", "failed"); _set(sh, i, "I", reason)
    print("[REGEN] done=%d fail=%d" % (len(done_rows), len(fail_rows)))
    return 0


def _now():
    import datetime
    return datetime.datetime.now(poster.JST)


if __name__ == "__main__":
    creds = _creds()
    if not creds:
        raise SystemExit("認証JSONが見つかりません（creds.json か GOOGLE_CREDS_B64）")
    if "--scan" in sys.argv[1:]:
        # CI用：Remotion(node)が要るregen依頼があるか → GITHUB_OUTPUT に needs_node を出す。
        need = scan_needs_node()
        line = "needs_node=%s" % ("true" if need else "false")
        print("[REGEN][SCAN] " + line)
        gho = os.environ.get("GITHUB_OUTPUT")
        if gho:
            open(gho, "a", encoding="utf-8").write(line + "\n")
        sys.exit(0)
    live = os.environ.get("REGEN_LIVE", "1").strip().lower() not in ("", "0", "false", "off", "no")
    sys.exit(process(live=live))

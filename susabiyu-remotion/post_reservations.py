# -*- coding: utf-8 -*-
"""予約投稿の自動実行エンジン。

確認画面(PWA)で「日時を決めて予約」した投稿を、その時刻になったら自動でInstagramに
本投稿する。既存の自動スロット投稿(post_approved.py / 承認待ちタブ)には一切触れず、
専用タブ「予約投稿」だけを見る＝本番の投稿パイプラインへの影響ゼロ。

安全設計：
- 既定は DRY-RUN（実際には投稿しない。何を投稿するかログするだけ）。
  実投稿は env RESV_LIVE=1 か 引数 live のときだけ。
- 二重投稿防止：投稿直前に status を "posting" に更新して確保→成功で "posted"。
- 取りこぼし救済：when<=now かつ GRACE_H 時間以内のみ投稿。それより古い予約は
  "expired" にして無言の遅延投稿を防ぐ。

予約投稿タブ（列 A〜I）:
  A token / B when("%Y-%m-%d %H:%M" JST) / C kind(feed|reel) / D media_url(公開URL or ローカルパス)
  E caption / F hashtags(スペース区切り "#a #b") / G status(scheduled|posting|posted|failed|canceled|expired)
  H created_at / I note(posted_at や失敗理由) / J account(投稿先アカウント。空=既定/三条。例:gifuyatenjin)
"""
import os, sys, datetime
import poster  # 既存の _sheets/_ensure_tab/fresh_token/up/ig_post_media/line_notify を再利用

RESV_TAB = "予約投稿"
GRACE_H = 24            # when がこの時間より過去なら投稿せず expired
STUCK_MIN = 20         # "posting" のままこの分数を超えたら停止とみなし failed へ自動復旧
JST = poster.JST

# ---- 夜間ガード（CLAUDE.md の鉄則：自動投稿は 10:00-22:00 JST のみ）----
#   予約投稿エンジンは classify() の due/expired だけで判定しており、窓ガードが無かった。
#   GitHubのschedule遅延で本来昼の予約が深夜に初回発火すると、GRACE_H(24h)内なら深夜でも
#   投稿してしまう（夜間投稿事故）。post_approved.py と同じ 10-22 窓で守る。
#   窓外は「今回スキップ＝status=scheduledのまま温存」→次の窓内実行で投稿（未投稿ゼロと両立）。
_WIN_FROM = int(os.environ.get("POST_WINDOW_FROM", "10") or "10")
_WIN_TO = int(os.environ.get("POST_WINDOW_TO", "22") or "22")
_WINDOW_GUARD = (os.environ.get("POST_WINDOW_GUARD", "1") or "1").strip().lower() not in ("", "0", "false", "off", "no")

def in_window(now, frm=None, to=None):
    """now(JST)が許容投稿窓 [frm,to) の中か。frm/to 未指定は環境変数既定(10-22)。"""
    frm = _WIN_FROM if frm is None else frm
    to = _WIN_TO if to is None else to
    return frm <= now.hour < to

# ---- 純粋ロジック（ネット/シート不要・selftest対象） ----
def _norm_kind(kind):
    """kind を feed/reel/story/carousel のいずれかに正規化（未知や空は feed）。"""
    k = (kind or "").strip().lower()
    return k if k in ("reel", "story", "carousel") else "feed"


def _looks_regen(kind, media, caption):
    """文字差し替え(作り直し)依頼の行かどうか。投稿エンジンは絶対に投稿してはいけない行。
    kind=regen が正だが、GASが kind を保持しない場合に備えて
    「media がURLでない feed_NN.jpg で、caption が見出し等のJSON」でも regen と判定する（堅牢化）。"""
    if (kind or "").strip().lower() == "regen":
        return True
    m = (media or "").strip()
    base = m.split("/")[-1].lower()
    if m and not m.lower().startswith("http") and base.startswith(("feed_", "fd_")) and base.endswith(".jpg"):
        c = (caption or "").strip()
        if c.startswith("{") and c.endswith("}"):
            try:
                import json as _json
                d = _json.loads(c)
                if isinstance(d, dict) and any(k in d for k in ("headline", "name", "store", "price", "reco", "cap", "disp", "sub", "desc")):
                    return True
            except Exception:
                pass
    return False

def _looks_compose(kind, media, caption):
    """別業態デザイン型の新規生成(作る)依頼の行かどうか。投稿エンジンは絶対に投稿してはいけない行。
    kind=compose が正だが、GASが kind を保持しない場合に備えて
    「caption が JSON で style=tanzaku/photo/wamodan/obi を含む」でも compose と判定する（堅牢化）。
    compose の media は合成前の生写真 f_*.jpg なので regen 判定（feed_/fd_）には掛からない。"""
    if (kind or "").strip().lower() == "compose":
        return True
    c = (caption or "").strip()
    if c.startswith("{") and c.endswith("}"):
        try:
            import json as _json
            d = _json.loads(c)
            if isinstance(d, dict) and str(d.get("style", "")).strip().lower() in ("tanzaku", "photo", "wamodan", "obi"):
                return True
        except Exception:
            pass
    return False


def _looks_motion(kind, media, caption):
    """リール(動画)生成依頼の行かどうか。投稿エンジンは絶対に投稿してはいけない行。
    種別トークンは kind=motion（投稿種別 reel=本物のIGリール投稿 と衝突させないため）。
    GASが kind を保持しない場合に備え caption の style=motion/sizzle/reel でも判定する（堅牢化）。
    motion の media は生写真 f_*.jpg で reel_feed.py が動画を作る。投稿はしない。"""
    if (kind or "").strip().lower() == "motion":
        return True
    c = (caption or "").strip()
    if c.startswith("{") and c.endswith("}"):
        try:
            import json as _json
            d = _json.loads(c)
            if isinstance(d, dict) and str(d.get("style", "")).strip().lower() in ("motion", "sizzle", "reel"):
                return True
        except Exception:
            pass
    return False


def _kind_label(kind):
    return {"reel": "リール", "story": "ストーリー", "carousel": "カルーセル"}.get(kind, "フィード")

def parse_when(s):
    """'YYYY-MM-DD HH:MM'(JST) を aware datetime に。失敗で None。"""
    s = (s or "").strip()[:16]
    for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M"):
        try:
            return datetime.datetime.strptime(s, fmt).replace(tzinfo=JST)
        except Exception:
            pass
    return None

def classify(when_dt, now, grace_h=GRACE_H):
    """予約時刻と現在から状態を判定: 'due'（投稿すべき）/ 'future'（まだ）/ 'expired'（古すぎ）/ 'bad'。"""
    if when_dt is None:
        return "bad"
    if when_dt > now:
        return "future"
    if when_dt < now - datetime.timedelta(hours=grace_h):
        return "expired"
    return "due"

def _parse_note_time(note):
    """I列(note)の末尾等に含まれる '%Y-%m-%d %H:%M'(JST) を datetime に。無ければ None。
       "投稿中 2026-07-25 18:00" のような文字列から時刻を拾う（自己復旧の経過時間判定用）。"""
    import re
    m = re.search(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2})', note or "")
    if not m:
        return None
    try:
        return datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=JST)
    except Exception:
        return None

def collapse_dup_hashtags(text):
    """キャプション全体で同じハッシュタグの2回目以降を除去（“上にも下にも”を根絶）。
    ・大文字小文字は同一視。最初の出現だけ残す。
    ・重複タグだけで空になった行は丸ごと削除（過去の予約=旧アプリ由来の二重付与も投稿時に自動で1つにまとめる）。
    ・本文中に1回だけ出るタグ（例：店舗テンプレの #すさび湯）は消さない。"""
    import re
    seen = set()
    def repl(m):
        t = m.group(0); k = t.lower()
        if k in seen:
            return "\x00"          # 重複＝後で除去するマーク
        seen.add(k); return t
    marked = re.sub(r'#[^\s#　]+', repl, text or "")
    out_lines = []
    for ln in marked.split("\n"):
        cleaned = ln.replace("\x00", "")
        if "\x00" in ln and cleaned.strip() == "":
            continue               # 重複タグだけの行は捨てる
        out_lines.append(re.sub(r'[ \t]{2,}', ' ', cleaned).rstrip())
    out = re.sub(r'\n{3,}', '\n\n', "\n".join(out_lines))
    return out.strip()

def build_caption(caption, hashtags):
    """本文＋ハッシュタグを1つのキャプションに。最後に重複ハッシュタグを畳んで“1か所だけ”にする。"""
    cap = (caption or "").rstrip()
    tags = (hashtags or "").strip()
    # 既にキャプション内にそのタグ群が含まれていれば二重付与しない（“上にも下にも”重複を防ぐ）。
    if tags and tags not in cap:
        cap = (cap + "\n\n" + tags).strip() if cap else tags
    # 旧い予約（＝アプリ修正前に保存された本文）にも効くよう、最終キャプションで重複タグを畳む。
    return collapse_dup_hashtags(cap)

def _on_cdn(url):
    low = (url or "").lower()
    return ("jsdelivr.net" in low) or (".r2.dev" in low) or ("cloudflarestorage" in low) or ("r2.cloudflarestorage" in low)

def resolve_media(media, kind):
    """IGが確実に取得できる公開URLに解決する。
       画像(feed/story)で非CDNのhttp(例:github.io)は、DL→jsDelivr/R2へ再ホスト（IG取得失敗を防ぐ）。
       カルーセルは '|' 区切りの各URLを画像として個別に解決して再結合。
       ローカルパスも再ホスト。動画(reel)は既にCDN配信なのでそのまま。失敗時は元URL。"""
    if not media:
        return ""
    if kind == "carousel":
        parts = [p.strip() for p in str(media).split("|") if p.strip()]
        return "|".join(resolve_media(p, "feed") for p in parts)
    if media.startswith("http"):
        if kind in ("feed", "story") and not _on_cdn(media):
            try:
                import tempfile
                r = poster.req.get(media, timeout=30)
                if r.status_code == 200 and r.content:
                    ext = os.path.splitext(media.split("?")[0])[1] or ".jpg"
                    tf = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
                    tf.write(r.content); tf.close()
                    return poster.up(tf.name, cdn=True) or media
            except Exception as e:
                print("  [WARN] 再ホスト失敗→元URL使用:", e)
            return media
        return media
    if os.path.exists(media):
        return poster.up(media, cdn=True) or poster.up(media)
    # 相対パス（例 "komatsubara/fd_xxx.jpg"）＝確認アプリの配信ディレクトリ基準のパス。
    # 投稿ジョブのcwd(susabiyu-remotion)には実体が無い（画像は pwa/ 配下）ので、
    # アプリ配信のベースURLを前置して公開URL化→httpブランチでCDN再ホストし、IGが確実に取得できる形にする。
    # これをしないと相対パスのまま ig_post_media に渡りIG側で取得失敗＝予約が投稿されない。
    if (not media.startswith("http")) and ("/" in media) and os.path.splitext(media.split("?")[0])[1]:
        base = (os.environ.get("APP_MEDIA_BASE") or "https://amami-cell.github.io/susabiyu-media/app/").rstrip("/")
        return resolve_media(base + "/" + media.lstrip("/"), kind)
    return media

# ---- シート入出力 ----
def _read_rows(sh):
    r = sh.values().get(spreadsheetId=poster.SHEET_ID, range=RESV_TAB + "!A2:L").execute()
    return r.get("values", [])


def trim_reel(url, start, end):
    """リール動画を [start,end] 秒で切り出してCDNへ再アップロードし、新URLを返す。
       ffmpeg 不在・失敗時は元URLをそのまま返す（切らずに投稿）。"""
    try:
        s = float(start); e = float(end)
    except Exception:
        return url
    if not (e - s >= 1):
        return url
    try:
        import tempfile, subprocess
        src = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        r = poster.req.get(url, timeout=90)
        if r.status_code != 200 or not r.content:
            print("  [TRIM] 元動画DL失敗→切らずに投稿"); return url
        src.write(r.content); src.close()
        out = src.name[:-4] + "_cut.mp4"
        # 再エンコード（-ss/-to）で正確に切り出し。ストリームコピーだとキーフレームずれで頭が乱れるため。
        cmd = ["ffmpeg", "-y", "-ss", "%.2f" % s, "-to", "%.2f" % e, "-i", src.name,
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-movflags", "+faststart", out]
        rc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if rc != 0 or not os.path.exists(out) or os.path.getsize(out) == 0:
            print("  [TRIM] ffmpeg失敗(rc=%s)→切らずに投稿" % rc); return url
        newu = poster.up(out, cdn=True) or poster.up(out)
        if newu:
            print("  [TRIM] 切り出しOK %.1f〜%.1f秒 → %s" % (s, e, newu[:60])); return newu
        print("  [TRIM] 再アップロード失敗→元動画で投稿"); return url
    except Exception as ex:
        print("  [TRIM] 例外→切らずに投稿:", ex); return url

def _set(sh, row_idx, col, value):
    """1-based row_idx（データ行、ヘッダー=1なので実シート行= idx+1）。col='G'等。"""
    rng = "%s!%s%d" % (RESV_TAB, col, row_idx + 1)
    sh.values().update(spreadsheetId=poster.SHEET_ID, range=rng,
                       valueInputOption="RAW", body={"values": [[value]]}).execute()

def _now_str(now):
    return now.strftime("%Y-%m-%d %H:%M")

def clean_captions(live):
    """今シートに残っている予約(scheduled/posting)の本文を、投稿と同じ“1か所だけ”に整える。
    E列(caption)を build_caption で畳んだ結果に置き換え、F列(hashtags)は本文へ内包済みなので空にする。
    live=False は変更内容の表示のみ（DRY）、live=True で実際に書き換える。"""
    sh = poster._sheets()
    if not sh:
        print("NG: creds/Sheets が使えません"); return 1
    import re as _re
    rows = _read_rows(sh)
    print("[CLEAN] シート総行数(データ):", len(rows))
    def _dup_count(text):
        seen = set(); dup = 0
        for m in _re.findall(r'#[^\s#　]+', text or ""):
            k = m.lower()
            if k in seen: dup += 1
            else: seen.add(k)
        return dup
    fixed_n = 0
    for i, row in enumerate(rows):
        row = list(row) + [""] * (12 - len(row))
        token, when_s, kind, media, caption, tags, status = row[:7]
        st = (status or "").strip() or "scheduled"
        merged = ((caption or "") + " " + (tags or ""))
        dups = _dup_count(merged)
        # 全行の状態を可視化（何が入っているか目で確認できるように）
        print("  row%d [%s] %s when=%s 重複タグ=%d capF=%d字 tagsF=%d字" % (
            i + 2, st, (token or "")[:14], when_s, dups, len(caption or ""), len(tags or "")))
        if st not in ("scheduled", "posting"):
            continue                              # 未投稿の分だけ整える（投稿済/失敗/取消は触らない）
        fixed = build_caption(caption, tags)      # 実投稿と同じ組み立て＝重複タグを畳んだ正
        if fixed == (caption or "").rstrip() and not (tags or "").strip():
            continue                              # 既にキレイ＝変更不要
        print("    -> 直す: E %d→%d字, F=%r→''" % (len(caption or ""), len(fixed), tags))
        fixed_n += 1
        if live:
            _set(sh, i + 1, "E", fixed)           # 畳んだ本文をE列へ
            if (tags or "").strip():
                _set(sh, i + 1, "F", "")          # タグは本文に内包済み→別枠は空に
    print("[CLEAN] %s: 対象 %d 件" % ("書き換え" if live else "DRY(表示のみ)", fixed_n))
    return 0

def repost(token_arg, live):
    """指定tokenの予約行を、キャプションをキレイに畳んで“もう一度投稿”する（画像・本文はそのまま）。
    既に投稿済みの分をIGで削除→クリーン版を再投稿する用途。シートは書き換えない。"""
    token_arg = (token_arg or "").strip()
    if not token_arg:
        print("[REPOST] token を指定してください（REPOST_TOKEN か 引数）"); return 1
    sh = poster._sheets()
    if not sh:
        print("NG: creds/Sheets が使えません"); return 1
    all_rows = [(list(r) + [""] * 12)[:12] for r in _read_rows(sh)]
    # 完全一致 or 前方一致（tokenが長くて途中までしか分からない場合も拾う）で1件に特定
    matches = [r for r in all_rows if (r[0] or "").strip() == token_arg]
    if not matches:
        matches = [r for r in all_rows if (r[0] or "").strip().startswith(token_arg)]
    if len(matches) != 1:
        print("[REPOST] token=%r は %d 件ヒット（全token: %s）" % (
            token_arg, len(matches), ", ".join((r[0] or "") for r in all_rows)))
        return 1
    for row in matches:
        token_id, when_s, kind, media, caption, tags, status, created, note, account, trim_s, trim_e = row
        kind = _norm_kind(kind)
        cap = build_caption(caption, tags)         # 重複タグを畳んだキレイ版
        acc = (account or "").strip(); acc_label = acc or "既定(三条)"
        print("[REPOST] token=%s account=%s kind=%s media=%s" % (token_id, acc_label, kind, (media or "")[:70]))
        print("---- caption ----\n%s\n----" % cap)
        if not live:
            print("[REPOST] DRY: 実投稿しません（mode=live で投稿）"); return 0
        atoken = poster.fresh_token_for(acc)
        if not atoken:
            print("[REPOST] トークン無効/未設定 account=%s" % acc_label); return 1
        url = resolve_media(media, kind)
        if not url:
            print("[REPOST] メディアURL取得失敗"); return 1
        try:
            pid = poster.ig_post_media(atoken, url, kind, cap)
        except Exception as e:
            print("[REPOST] 例外:", e); return 1
        if pid:
            print("[REPOST] 投稿しました id=%s" % pid); return 0
        print("[REPOST] 投稿失敗"); return 1
    print("[REPOST] token が見つかりません:", token_arg); return 1

def run(live):
    sh = poster._sheets()
    if not sh:
        print("NG: creds/Sheets が使えません（GOOGLE_CREDS_B64 か creds.json を確認）"); return 1
    created = poster._ensure_tab(sh, RESV_TAB)
    if created:
        sh.values().update(spreadsheetId=poster.SHEET_ID, range=RESV_TAB + "!A1:I1",
            valueInputOption="RAW", body={"values": [[
                "token", "when", "kind", "media_url", "caption", "hashtags",
                "status", "created_at", "note"]]}).execute()
        print("[RESV] 予約投稿タブを作成しました（まだ予約はありません）"); return 0

    rows = _read_rows(sh)
    now = datetime.datetime.now(JST)
    print("[RESV] now=%s / rows=%d / mode=%s" % (_now_str(now), len(rows), "LIVE" if live else "DRY-RUN"))
    tok_cache = {}   # account -> token（アカウント別に一度だけ解決してキャッシュ）
    def token_of(account):
        acc = (account or "").strip()
        if acc not in tok_cache:
            tok_cache[acc] = poster.fresh_token_for(acc) if live else ""
        return tok_cache[acc]

    fails = []          # (token, 理由) 失敗/期限切れ/停止をまとめて最後に1通通知（A-1）
    dead_accts = set()  # トークン失効アカウント（重複通知抑止, A-3）

    # --- 自己復旧: "posting" のまま停止した行を failed へ戻す（永久スタック防止, A-2）。
    #     再投稿はしない（failed 止まり）＝二重投稿を避ける。実投稿有無は人が確認して再予約。
    for i, row in enumerate(rows):
        row0 = (row + [""] * 12)[:12]
        if (row0[6] or "").strip() != "posting":
            continue
        t0 = _parse_note_time(row0[8])
        age_min = (now - t0).total_seconds() / 60.0 if t0 else None
        if age_min is None or age_min > STUCK_MIN:
            info = ("%.0f分間停止" % age_min) if age_min is not None else "時刻不明"
            print("  [RECOVER] posting のまま%s→failed token=%s" % (info, (row0[0] or "")[:14]))
            if live:
                _set(sh, i + 1, "G", "failed")
                _set(sh, i + 1, "I", "posting停止→failed(投稿有無を要確認) " + _now_str(now))
            fails.append(((row0[0] or "")[:14], "posting停止(投稿有無を要確認)"))

    posted = 0
    for i, row in enumerate(rows):   # i は0-based（データ行）
        try:
            row = (row + [""] * 12)[:12]
            token_id, when_s, kind, media, caption, tags, status, created, note, account, trim_s, trim_e = row
            status = (status or "scheduled").strip()
            # ★文字差し替え依頼は「投稿」ではない。投稿エンジンでは絶対に投稿せずスキップ。
            #   kind=regen に加え、GASが kind を保持しない場合に備えて「media=feed_NN.jpg(URLでない) かつ
            #   caption=JSON(見出し等)」でも regen 依頼と判定（堅牢化）。regen_feed.py が画像だけ作り直す。
            if _looks_regen(kind, media, caption):
                print("  [REGEN-SKIP] 文字差し替え依頼は投稿しない token=%s media=%s" % (token_id, media))
                continue
            if _looks_compose(kind, media, caption):
                print("  [COMPOSE-SKIP] 別業態デザイン型の生成依頼は投稿しない token=%s media=%s" % (token_id, media))
                continue
            if _looks_motion(kind, media, caption):
                print("  [MOTION-SKIP] リール(動画)生成依頼は投稿しない token=%s media=%s" % (token_id, media))
                continue
            if status != "scheduled":
                continue
            state = classify(parse_when(when_s), now)
            if state == "future":
                continue
            if state == "bad":
                # 日時不正を放置すると永久に scheduled で残る→failed にして可視化（A-5）
                print("  [BAD] 日時が不正 token=%s when=%r → failed" % (token_id, when_s))
                if live:
                    _set(sh, i + 1, "G", "failed"); _set(sh, i + 1, "I", "日時が不正: %r" % (when_s,))
                fails.append((str(token_id)[:14], "日時が不正(%r)" % (when_s,)))
                continue
            if state == "expired":
                print("  [EXPIRED] %s (%s) 予定を%dh超過→投稿せず" % (token_id, when_s, GRACE_H))
                if live:
                    _set(sh, i + 1, "G", "expired"); _set(sh, i + 1, "I", "期限切れ " + _now_str(now))
                fails.append((str(token_id)[:14], "期限切れ(%dh超過・未投稿)" % GRACE_H))
                continue

            # due
            # ★夜間ガード：許容窓(10-22時JST)の外では投稿しない。status=scheduledのまま温存し、
            #   次に窓内で回った実行が投稿する（二重投稿・未投稿ゼロ・夜間厳禁を同時に満たす）。
            if _WINDOW_GUARD and not in_window(now):
                print("  [WINDOW] 窓外(%02d時JST／許容%d-%d)→今回スキップ・予約は温存 token=%s when=%s" % (
                    now.hour, _WIN_FROM, _WIN_TO, token_id, when_s))
                continue
            kind = _norm_kind(kind)
            cap = build_caption(caption, tags)
            acc = (account or "").strip()
            acc_label = acc or "既定(三条)"
            if not live:
                print("  [DRY] 投稿する→ token=%s account=%s kind=%s when=%s media=%s" % (token_id, acc_label, kind, when_s, media))
                print("        caption=%r" % cap[:80]); posted += 1; continue

            # 投稿先アカウントのトークンを解決（アカウント別）
            atoken = token_of(acc)
            if not atoken:
                _set(sh, i + 1, "G", "failed"); _set(sh, i + 1, "I", "アカウント %s のトークン無効/未設定" % acc_label)
                print("  [FAIL] トークン無効/未設定 account=%s token=%s" % (acc_label, token_id))
                dead_accts.add(acc_label)
                fails.append((str(token_id)[:14], "トークン無効(%s)" % acc_label))
                continue

            # 二重投稿防止：先に posting で確保
            _set(sh, i + 1, "G", "posting"); _set(sh, i + 1, "I", "投稿中 " + _now_str(now))
            try:
                url = resolve_media(media, kind)
            except BaseException as e:   # poster.up は全ホスト失敗で SystemExit を投げる（Exception外）
                url = ""; print("  [FAIL] メディア解決で例外:", e)
            if not url:
                _set(sh, i + 1, "G", "failed"); _set(sh, i + 1, "I", "メディアURL取得失敗 " + _now_str(now))
                print("  [FAIL] media URL なし token=%s" % token_id)
                fails.append((str(token_id)[:14], "メディアURL取得失敗"))
                continue
            # リールで切取位置(K/L列)があれば ffmpeg で切り出してから投稿。
            if kind == "reel" and str(trim_s).strip() != "" and str(trim_e).strip() != "":
                url = trim_reel(url, trim_s, trim_e)
            try:
                pid = poster.ig_post_media(atoken, url, kind, cap)
            except Exception as e:
                pid = ""; print("  [FAIL] 例外:", e)
            if pid:
                _set(sh, i + 1, "G", "posted"); _set(sh, i + 1, "I", "投稿済 %s id=%s" % (_now_str(now), pid))
                poster.line_notify("[予約投稿] %s を投稿しました\n%s" % (_kind_label(kind), caption or ""))
                print("  [POSTED] token=%s id=%s" % (token_id, pid)); posted += 1
            else:
                _set(sh, i + 1, "G", "failed"); _set(sh, i + 1, "I", "投稿失敗 " + _now_str(now))
                print("  [FAIL] 投稿失敗 token=%s" % token_id)
                fails.append((str(token_id)[:14], "IG投稿失敗"))
        except BaseException as e:   # 1行の異常で他店舗/他予約を巻き込まない（A-4）
            print("  [ERROR] 行%d 予期せぬ例外→スキップ:" % (i + 2), e)
            fails.append(("row%d" % (i + 2), "予期せぬ例外: %s" % e))
            continue

    # --- 失敗はまとめて1通だけ通知（無音の投稿事故を可視化, A-1）---
    if live:
        if dead_accts:
            try:
                poster.alert_token_dead("予約投稿: " + ", ".join(sorted(dead_accts)))
            except Exception as _e:
                print("  [WARN] alert_token_dead 失敗:", _e)
        if fails:
            body = "\n".join("・%s … %s" % (t, r) for t, r in fails[:20])
            more = "" if len(fails) <= 20 else "\n他%d件" % (len(fails) - 20)
            try:
                poster.line_notify("[予約投稿] 未投稿/失敗 %d件（要確認）\n%s%s" % (len(fails), body, more))
            except Exception as _e:
                print("  [WARN] 失敗通知に失敗:", _e)

    print("[RESV] 完了：%s %d 件 / 未投稿・失敗 %d 件" % ("投稿" if live else "対象(DRY)", posted, len(fails)))
    return 0

# ---- selftest（ネット/シート不要でロジック検証） ----
def selftest():
    now = datetime.datetime(2026, 7, 25, 18, 0, tzinfo=JST)
    assert parse_when("2026-07-25 18:00") == now
    assert parse_when("2026/07/25 18:00") == now
    assert parse_when("bad") is None
    assert classify(parse_when("2026-07-25 17:30"), now) == "due"
    assert classify(parse_when("2026-07-25 18:00"), now) == "due"
    assert classify(parse_when("2026-07-25 18:30"), now) == "future"
    assert classify(parse_when("2026-07-24 10:00"), now) == "expired"  # 32h前
    assert classify(parse_when("x"), now) == "bad"
    assert _norm_kind("reel") == "reel"
    assert _norm_kind("STORY") == "story"
    assert _norm_kind("story") == "story"
    assert _norm_kind("") == "feed"
    assert _norm_kind("feed") == "feed"
    assert _norm_kind("xxx") == "feed"
    assert _norm_kind("carousel") == "carousel"
    assert _kind_label("story") == "ストーリー" and _kind_label("reel") == "リール" and _kind_label("feed") == "フィード"
    assert _kind_label("carousel") == "カルーセル"
    assert build_caption("本文", "#a #b") == "本文\n\n#a #b"
    # 夜間ガード窓（10-22時JST）：窓内=True / 深夜・早朝=False
    assert in_window(datetime.datetime(2026, 7, 25, 10, 0, tzinfo=JST), 10, 22) is True
    assert in_window(datetime.datetime(2026, 7, 25, 21, 59, tzinfo=JST), 10, 22) is True
    assert in_window(datetime.datetime(2026, 7, 25, 22, 0, tzinfo=JST), 10, 22) is False
    assert in_window(datetime.datetime(2026, 7, 25, 2, 0, tzinfo=JST), 10, 22) is False
    assert in_window(datetime.datetime(2026, 7, 25, 9, 59, tzinfo=JST), 10, 22) is False
    assert build_caption("", "#a") == "#a"
    assert build_caption("本文", "") == "本文"
    assert _on_cdn("https://cdn.jsdelivr.net/gh/x/y@z/a.jpg") is True
    assert _on_cdn("https://amami-cell.github.io/susabiyu-media/app/sample/feed1.jpg") is False
    assert _parse_note_time("投稿中 2026-07-25 18:00") == datetime.datetime(2026, 7, 25, 18, 0, tzinfo=JST)
    assert _parse_note_time("") is None
    assert _parse_note_time("時刻なしのメモ") is None
    assert resolve_media("", "feed") == ""
    assert resolve_media("https://cdn.jsdelivr.net/gh/x/y@z/a.mp4", "reel") == "https://cdn.jsdelivr.net/gh/x/y@z/a.mp4"
    print("selftest OK")

if __name__ == "__main__":
    arg = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if arg == "--selftest":
        selftest(); sys.exit(0)
    # 引数: [creds.json] [live|dry]。live判定は 引数live か env RESV_LIVE=1。
    mode = ""
    for a in sys.argv[1:]:
        if a in ("live", "dry"):
            mode = a
    live = (mode == "live") or (os.environ.get("RESV_LIVE", "").strip() in ("1", "true", "yes"))
    if "clean" in sys.argv[1:]:
        # 既存予約の本文を“1か所だけ”に整える一括処理。RESV_LIVE=1 か 引数live で実書き換え。
        sys.exit(clean_captions(live))
    if "repost" in sys.argv[1:]:
        # 指定tokenをキレイなキャプションで再投稿。token は REPOST_TOKEN か `repost <token>`。
        tok = os.environ.get("REPOST_TOKEN", "").strip()
        if not tok:
            idx = sys.argv.index("repost")
            if idx + 1 < len(sys.argv):
                tok = sys.argv[idx + 1].strip()
        sys.exit(repost(tok, live))
    sys.exit(run(live))

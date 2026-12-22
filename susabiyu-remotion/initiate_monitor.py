# -*- coding: utf-8 -*-
"""イニシエート総合ページ用 monitor JSON 生成（読み取り専用）。

既存の insights 収集シート（インサイト投稿_<account> / インサイト日次_<account>）を読み、
pwa/initiate.html が読む pwa/initiate_monitor.json を出力する。

・Instagram Graph API は叩かない＝レート制限に当たらない・サムネは収集時に恒久ホスト済み。
・1プロセスで全店をまとめて処理する1ループ（店舗が増えても実行回数は増えない＝無料枠方針）。
・本番Instagramへ出す処理は一切しない（完全な読み取り専用）。

出力:
  pwa/initiate_monitor.json  … {stores:{<id>:{at,err,posts,stories,stat}}, bench:[...]}
  pwa/initiate_version.json  … {latest:<ISO>} … 画面の「更新監視」ポーリング用
"""
import os, sys, json, base64, datetime, re
import poster

try:
    from zoneinfo import ZoneInfo
    JST = ZoneInfo("Asia/Tokyo")
except Exception:
    JST = datetime.timezone(datetime.timedelta(hours=9))

_HERE = os.path.dirname(os.path.abspath(__file__))
OUT_MON = os.environ.get("INITIATE_MONITOR_OUT", os.path.join(_HERE, "..", "pwa", "initiate_monitor.json"))
OUT_VER = os.path.join(_HERE, "..", "pwa", "initiate_version.json")

# UI店ID → insights タブの接尾辞（""=三条）。UI(initiate.html)の STORE_MASTER と一致させること。
STORE_MAP = [
    ("sanjo",        ""),
    ("karasuma",     "karasuma"),
    ("goldporta",    "goldporta"),
    ("nagagutsu",    "nagagutsu"),
    ("komatsubara",  "komatsubara"),
    ("gifuyatenjin", "gifuyatenjin"),
    ("arata",        "arata"),
    ("kadoma",       "kadoma"),
    ("chachan",      "chachan"),
    ("tanukiya",     "tanukiya"),
    ("shinjuku",     "shinjuku"),
    ("temmabashi",   "temmabashi"),
    ("gifuya",       "gifuya"),
    ("goldohatsu",   "goldohatsu"),
    ("sannomiya",    "sannomiya"),
    ("gold",         "gold"),
    ("lucua",        "lucua"),
    ("kumatori",     "kumatori"),
    ("taishusushi",  "taishusushi"),
    ("hiyoko",       "hiyoko"),
    ("umami",        "umami"),
    ("taidai",       "taidai"),
    ("kabukicho",    "kabukicho"),
    ("ndanda",       "ndanda"),
    ("goldyokohama", "goldyokohama"),
]

# インサイト投稿タブの列（insights.py POST_HEADER と一致）
# 0取得日 1media_id 2種別 3投稿日時 4キャプション 5リーチ 6閲覧/再生 7いいね 8保存
# 9シェア 10コメント 11返信 12raw 13サムネ 14本体 15媒体種別 16リンク
# インサイト日次タブの列（DAILY_HEADER）: 0日付 1フォロワー数 2リーチ 3閲覧数 ...


def _num(x):
    try:
        if x is None or x == "":
            return 0
        return int(float(str(x).replace(",", "")))
    except Exception:
        return 0


def _norm_ts(ts):
    """IGの timestamp（例 2026-11-20T17:03:00+0000）を JS が確実に解釈できる +09:00 ISO に。"""
    ts = (ts or "").strip()
    if not ts:
        return ""
    try:
        t = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return t.astimezone(JST).isoformat()
    except Exception:
        return ts


# ---- Sheets 読み取りを batchGet で一括化（店舗が増えても読み取り回数を増やさない＝429/未投稿を防ぐ） ----
_PREFETCH = {}   # {range文字列: rows} 事前一括取得の結果


def _sfx(suf):
    return ("_" + suf) if suf else ""


def _ranges_for(suf):
    s = _sfx(suf)
    return ["インサイト投稿%s!A:Q" % s, "インサイト日次%s!A:I" % s, "承認待ち%s!B2:H3000" % s]


def prefetch_all(sh):
    """全店の全タブ＋予約投稿を batchGet でまとめて取得し _PREFETCH に格納する。
    batchGet は多数レンジでも1リクエスト＝1読み取り。これまで店舗数ぶん個別get(本番で76回)していたのを
    数回に圧縮し、サービスアカウントの『1分あたり読み取り』上限を使い切って投稿側(post_approved)を
    429で巻き添え落ち(＝未投稿)させるのを防ぐ。未作成タブをbatchGetに入れると全体が400になるため、
    先に既存タブ一覧を1回だけ取り、存在するタブだけを一括取得する。"""
    try:
        meta = poster.exec_retry(sh.get(spreadsheetId=poster.SHEET_ID, fields="sheets.properties.title"))
        titles = set(s["properties"]["title"] for s in meta.get("sheets", []))
    except Exception as e:
        print("[PREFETCH] タブ一覧取得失敗（個別getにフォールバック）: %s" % str(e)[:120])
        titles = None
    wanted = []
    for _sid, suf in STORE_MAP:
        wanted += _ranges_for(suf)
    wanted.append("予約投稿!A2:M2000")
    exist = []
    for rng in wanted:
        tab = rng.split("!", 1)[0]
        if titles is None or tab in titles:
            exist.append(rng)
        else:
            _PREFETCH[rng] = []   # 未作成タブ＝空で確定（個別getもしない）
    got = 0
    for i in range(0, len(exist), 30):
        chunk = exist[i:i + 30]
        try:
            res = poster.exec_retry(sh.values().batchGet(
                spreadsheetId=poster.SHEET_ID, ranges=chunk, majorDimension="ROWS"))
            for rng, vr in zip(chunk, res.get("valueRanges", [])):
                _PREFETCH[rng] = vr.get("values", [])
                got += 1
        except Exception as e:
            print("[PREFETCH] batchGet失敗（該当は個別getにフォールバック）: %s" % str(e)[:120])
    print("[PREFETCH] 一括取得 %d レンジ / 未作成 %d タブ（読み取り約%d回に圧縮）"
          % (got, len(wanted) - len(exist), 1 + (len(exist) + 29) // 30))


def _grab(sh, rng):
    """事前一括取得(_PREFETCH)があればそれを使い、無ければバックオフ付きで個別取得する。"""
    if rng in _PREFETCH:
        return _PREFETCH[rng]
    return poster.exec_retry(sh.values().get(spreadsheetId=poster.SHEET_ID, range=rng)).get("values", [])


def read_posts(sh, suf):
    tab = "インサイト投稿" + (("_" + suf) if suf else "")
    try:
        rows = _grab(sh, tab + "!A:Q")
    except Exception as e:
        print("[MON] %s 読めず: %s" % (tab, str(e)[:100]))
        return [], []
    posts, stories, seen = [], [], set()
    for i, r in enumerate(rows):
        if i == 0 or len(r) < 5:
            continue
        g = lambda k: (r[k] if len(r) > k else "")
        mid = str(g(1)).strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        kind = str(g(2)).strip()
        ts = _norm_ts(str(g(3)).strip())
        if not ts:
            continue
        link = str(g(16)).strip()
        thumb = str(g(13)).strip()
        typ = "VIDEO" if str(g(15)).strip().lower() == "video" else "IMAGE"
        if kind == "story":
            stories.append({"at": ts, "id": mid, "url": link, "type": typ,
                            "views": _num(g(6)), "replies": _num(g(11)), "thumb": thumb})
        else:
            posts.append({"at": ts, "id": mid, "url": link, "type": typ,
                          "likes": _num(g(7)), "saved": _num(g(8)), "comments": _num(g(10)),
                          "reach": _num(g(5)), "views": _num(g(6)), "thumb": thumb,
                          "caption": str(g(4))})
    posts.sort(key=lambda p: p["at"], reverse=True)
    stories.sort(key=lambda p: p["at"], reverse=True)
    return posts[:200], stories[:105]


def read_daily(sh, suf):
    tab = "インサイト日次" + (("_" + suf) if suf else "")
    fol, mon = {}, {}
    try:
        rows = _grab(sh, tab + "!A:I")
    except Exception as e:
        print("[MON] %s 読めず: %s" % (tab, str(e)[:100]))
        return fol, mon
    for i, r in enumerate(rows):
        if i == 0 or len(r) < 2:
            continue
        d = str(r[0]).strip()[:10]
        if not d:
            continue
        f = _num(r[1]) if len(r) > 1 else 0
        v = _num(r[3]) if len(r) > 3 else 0   # 閲覧数
        if f:
            fol[d] = f
        if v:
            mk = d[:7]
            mon[mk] = mon.get(mk, 0) + v
    return fol, mon


# 「予定を過ぎたのに未投稿」を“未投稿(missed)”として出す猶予。これより新しい過去枠だけ見せ、
#   古い未投稿の山は溜めない。post_approved は窓外/大幅遅延時に枠を pending のまま残す＝
#   過去かつ pending＝その枠は結局出ていない、をオーナーが確認できるようにする。
_MISSED_GRACE = datetime.timedelta(hours=72)

# 投稿保留（公開前）の店＝reservations.yml の POST_HOLD_ACCOUNTS と一致させる（唯一の定義）。
#   これらは動画生成はするが自動投稿はしない（Instagram連携の確認後に開始）。過去枠が未投稿でも
#   “失敗(missed/未投稿・時間切れ)”ではなく“公開前(held)”として出す＝総合ページで失敗に混ぜない。
_POST_HOLD = {"temmabashi", "kabukicho", "shinjuku"}   # komatsubara は公開済み（2026-12 go-live）


def read_ops(sh, suf, held=False, live=True):
    """承認待ち_<店>（＝予約・投稿の実体）を読み、予約/投稿済み/未投稿/失敗の運用アイテムを返す。
    我々の系は pending＝これから自動投稿される枠 / posted＝投稿済み / error＝失敗。
    予定時刻を過ぎても pending のままの枠＝窓外/遅延でスキップ＝“未投稿(missed)”として直近分だけ出す。
    列: B予定日時 C スロット D パターン E プレビューURL F キャプション G 種別 H ステータス"""
    tab = "承認待ち" + (("_" + suf) if suf else "")
    try:
        rows = _grab(sh, tab + "!B2:H3000")
    except Exception as e:
        print("[OPS] %s 読めず: %s" % (tab, str(e)[:100]))
        return []
    now = datetime.datetime.now(JST)
    items = []
    for r in rows:
        g = lambda k: (r[k] if len(r) > k else "")
        dt = str(g(0)).strip()
        if not dt:
            continue
        try:
            t = datetime.datetime.strptime(dt[:16], "%Y-%m-%d %H:%M").replace(tzinfo=JST)
        except Exception:
            continue
        status = (str(g(6)).strip() or "pending")
        cap = str(g(4))
        prev = str(g(3)).strip()
        kind = "story" if (str(g(5)).strip().lower() in ("", "still", "image", "video", "story")) else "post"
        future = t > now
        if status == "posted":
            state = "posted"
        elif status == "error":
            state = "failed"
        elif status in ("rejected", "ng"):
            continue
        elif future:
            state = "reserved"            # pending/ok/approved の未来枠＝これから自動投稿
        elif (now - t) <= _MISSED_GRACE:
            # 保留店（公開前）は未投稿でも“失敗”扱いにしない＝held。
            # さらに「自動投稿していない店（準備中＝live でない店）」の過去枠も missed にしない。
            #   手動 prepare 等で承認待ち枠だけ出来た準備中店を“失敗”と誤表示しないため（held扱い＝非警告）。
            state = "missed" if (live and not held) else "held"
        else:
            continue                      # それより古い未投稿枠は出さない（過去の山を溜めない）
        items.append({"id": dt.replace(" ", "_"), "at": t.isoformat(), "caption": cap,
                      "thumb": prev, "kind": kind, "state": state})
    posted = sorted([x for x in items if x["state"] == "posted"], key=lambda x: x["at"], reverse=True)[:30]
    late = sorted([x for x in items if x["state"] in ("missed", "held")], key=lambda x: x["at"], reverse=True)[:40]
    other = [x for x in items if x["state"] not in ("posted", "missed", "held")]
    return other + late + posted


def read_resv(sh):
    """予約投稿タブ（②OK＝api=schedule で作成される分離エンジンの予約）を account 別に ops 形へ。"""
    try:
        rows = _grab(sh, "予約投稿!A2:M2000")
    except Exception as e:
        print("[RESV] 予約投稿 読めず: %s" % str(e)[:100])
        return {}
    now = datetime.datetime.now(JST)
    out = {}
    for r in rows:
        g = lambda k: (r[k] if len(r) > k else "")
        when = str(g(1)).strip()
        if not when:
            continue
        try:
            t = datetime.datetime.strptime(when[:16], "%Y-%m-%d %H:%M").replace(tzinfo=JST)
        except Exception:
            continue
        status = (str(g(6)).strip() or "scheduled")
        acct = str(g(9)).strip()
        if status == "posted":
            state = "posted"
        elif status == "failed":
            state = "failed"
        elif status in ("canceled", "expired") or status.endswith("_hidden"):
            continue
        elif t > now:
            state = "reserved"
        elif (now - t) <= _MISSED_GRACE:
            # 保留店（公開前）は未投稿でも“失敗”扱いにしない＝held。それ以外は従来どおり missed。
            state = "held" if acct in _POST_HOLD else "missed"
        else:
            continue
        out.setdefault(acct, []).append({"id": "resv_" + str(g(0)), "at": t.isoformat(),
                                         "caption": str(g(4)), "thumb": str(g(3)).strip(),
                                         "kind": "post", "state": state})
    return out


_THEME_JP = {"generic": "本日のおすすめ", "atmosphere": "店の雰囲気", "sushi": "握りたて",
             "food": "自慢の一皿", "drink": "今夜の一杯", "course": "宴会・コース",
             "lunch": "ランチ", "noren": "暖簾くぐり", "season": "季節の旬"}


# 新店（stores.py 未登録・phrases 未整備）の日本語表示名。提案キャプションで英字IDを出さないため。
STORE_NAME_JP = {
    "sannomiya": "すさび湯 三宮", "gold": "GOLD梅田", "goldohatsu": "GOLDお初天神",
    "gifuya": "ぎふや 天満橋", "shinjuku": "すさび湯 新宿東口", "chachan": "ちゃーちゃん",
    "tanukiya": "味のたぬきや", "kumatori": "熊の鳥焼", "lucua": "ルクアLargo",
    "taishusushi": "大衆寿司酒場すさび湯", "kadoma": "門真Largo", "hiyoko": "ひよこ飯店",
    "umami": "CRAFTMAN UMAMI", "taidai": "料理と酒 たいだい",
    "kabukicho": "すさび湯 歌舞伎町", "ndanda": "んだんだ", "goldyokohama": "GOLD横浜ジョイナス",
}


# 店ごとの定番ハッシュタグ（②提案キャプション末尾に付与）。店名・エリア・業態に沿った実用タグ。
STORE_TAGS = {
    # 既存店
    "sanjo": "#すさび湯 #すさび湯三条 #河原町グルメ #京都グルメ #大衆酒場 #寿司",
    "karasuma": "#鮨処すさび湯 #四条烏丸グルメ #京都グルメ #寿司 #和食",
    "goldporta": "#フレンチ酒場GOLD #京都駅グルメ #京都グルメ #フレンチ #ワイン",
    "nagagutsu": "#ナガグツ #梅田グルメ #イタリアン #ワイン #東通り",
    "komatsubara": "#大衆食堂こまつ原 #梅田グルメ #大衆酒場 #堂山グルメ #小松原グルメ #梅田ランチ",
    "gifuyatenjin": "#ぎふや #ぎふや福岡天神店 #大衆酒場 #天神グルメ #福岡グルメ #串かつ",
    # 新店
    "arata": "#ARATA #梅田グルメ #大阪グルメ #居酒屋",
    "chachan": "#ちゃーちゃん #梅田居酒屋 #大阪居酒屋 #東通りグルメ #梅田グルメ",
    "tanukiya": "#味のたぬきや #梅田グルメ #大阪居酒屋 #居酒屋",
    "kumatori": "#熊の鳥焼 #梅田グルメ #焼き鳥 #やきとり #大阪グルメ",
    "lucua": "#ルクアLargo #ルクア #梅田カフェ #スイーツ #パフェ",
    "gold": "#フレンチ酒場GOLD #GOLD梅田 #梅田グルメ #フレンチ #ワイン",
    "sannomiya": "#すさび湯三宮 #三宮グルメ #神戸グルメ #寿司 #大衆寿司",
    "kadoma": "#門真Largo #門真グルメ #大阪カフェ #スイーツ",
    "goldohatsu": "#GOLDお初天神 #お初天神グルメ #梅田グルメ #フレンチ #ワイン",
    "gifuya": "#ぎふや天満橋 #天満橋グルメ #大阪グルメ #串かつ #大衆酒場",
    "shinjuku": "#すさび湯新宿 #新宿グルメ #新宿東口 #寿司 #大衆寿司",
    "kabukicho": "#すさび湯歌舞伎町 #歌舞伎町グルメ #新宿グルメ #寿司 #大衆寿司",
    "ndanda": "#んだんだ #新宿グルメ #新宿居酒屋 #居酒屋",
    "goldyokohama": "#フレンチ酒場GOLD横浜ジョイナス #横浜グルメ #横浜駅グルメ #フレンチ #ワイン",
    "taishusushi": "#大衆寿司すさび湯 #梅田グルメ #東通りグルメ #寿司 #大衆寿司",
    "hiyoko": "#ひよこ飯店 #梅田グルメ #中華 #町中華 #大阪グルメ",
    "umami": "#CRAFTMANUMAMI #中崎町グルメ #クラフトビール #梅田グルメ #ビストロ",
    "taidai": "#料理と酒たいだい #梅田グルメ #大阪居酒屋 #居酒屋",
}


def _store_tags(sid_ui):
    t = STORE_TAGS.get(sid_ui)
    if t:
        return t
    nm = STORE_NAME_JP.get(sid_ui, sid_ui).replace(" ", "").replace("　", "")
    return "#%s #グルメ #今夜ごはん #おすすめ" % nm


# 店→業態。店別 phrases ファイルが無い店は、業態テンプレ（phrases_type_<業態>.json）を使う。
STORE_TYPE = {
    "taishusushi": "sushi", "sannomiya": "sushi", "shinjuku": "sushi", "kabukicho": "sushi",
    "gold": "french", "goldohatsu": "french", "goldyokohama": "french",
    "lucua": "cafe", "kadoma": "cafe",
    "hiyoko": "chinese", "kumatori": "yakitori", "gifuya": "kushikatsu", "umami": "craftbeer",
    "chachan": "izakaya", "tanukiya": "izakaya", "taidai": "izakaya", "ndanda": "izakaya",
}


def _phrases(suf):
    fn = "phrases.json" if not suf else ("phrases_" + suf + ".json")
    try:
        with open(fn, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        pass
    # 店別ファイルが無ければ 業態テンプレ → 汎用 の順でフォールバック
    t = STORE_TYPE.get(suf)
    if t:
        try:
            with open("phrases_type_%s.json" % t, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    try:
        with open("phrases_generic.json", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _store_meta(suf):
    # 新店（STORE_NAME_JP に有る）は正しい日本語名を最優先。
    # stores.get_store() は未登録sufに三条をフォールバック返しするため、それより先に当てる。
    jp = STORE_NAME_JP.get(suf)
    try:
        import stores as _s
        st = _s.get_store(suf)
        nm = jp or st.get("store_name") or suf or "三条"
        return nm, (st.get("slots_weekday") or [11, 18, 20])
    except Exception:
        return (jp or suf or "三条"), [11, 18, 20]


# ── 店別キャプション・モジュール（アプリ内フィードと同じ“しっかり書き込んだ本文”を使う）──
#   suf → その店の captions モジュール名。caption_for(料理名)["post"] がリッチな投稿本文。
_CAPMOD = {
    "karasuma": "karasuma_captions",
    "goldporta": "goldporta_captions",
    "nagagutsu": "nagagutsu_captions",
    "komatsubara": "komatsubara_captions",
    "gifuyatenjin": "gifuya_captions",
}
#   sid_ui → pwa/<dir>/feed.json（料理名の供給源。アプリ内フィードと同じ品揃え）。
_FEEDDIR = {
    "karasuma": "karasuma", "goldporta": "goldporta", "nagagutsu": "nagagutsu",
    "komatsubara": "komatsubara", "gifuyatenjin": "gifuya",
}
_CAP_CACHE = {}
_DISH_CACHE = {}


def _cap_module(suf):
    """店別 captions モジュールを import（無ければ None）。結果はキャッシュ。"""
    if suf not in _CAPMOD:
        return None
    if suf in _CAP_CACHE:
        return _CAP_CACHE[suf]
    mod = None
    try:
        import importlib
        mod = importlib.import_module(_CAPMOD[suf])
    except Exception:
        mod = None
    _CAP_CACHE[suf] = mod
    return mod


def _feed_dishes(sid_ui):
    """pwa/<dir>/feed.json から料理名リストを読む（アプリ内フィードと同じ順）。無ければ []。"""
    if sid_ui in _DISH_CACHE:
        return _DISH_CACHE[sid_ui]
    names = []
    d = _FEEDDIR.get(sid_ui)
    if d:
        try:
            p = os.path.join(_HERE, "..", "pwa", d, "feed.json")
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            items = data["items"] if isinstance(data, dict) else data
            # reco（おすすめ）を先頭に寄せつつ、重複料理名は1回だけ。
            seen = set()
            for it in sorted(items, key=lambda x: (0 if x.get("reco") else 1)):
                nm = (it.get("name") or it.get("title") or "").strip()
                if nm and nm not in seen:
                    seen.add(nm)
                    names.append(nm)
        except Exception:
            names = []
    _DISH_CACHE[sid_ui] = names
    return names


def _feed_designs(sid_ui):
    """既存のデザイン済みフィード画像(fd_*.jpg)の一覧を返す。②提案の写真自動選択＝imgId に使う。
    URL はアプリ内の相対パス（pwa/<店>/fd_*.jpg が app/<店>/fd_*.jpg として配信される）。無ければ []。"""
    d = _PROG_FEEDDIR.get(sid_ui)
    if not d:
        return []
    try:
        with open(os.path.join(_HERE, "..", "pwa", d, "feed.json"), encoding="utf-8") as f:
            data = json.load(f)
        items = data["items"] if isinstance(data, dict) else data
        out = []
        for it in items:
            fn = it.get("design") or it.get("img")
            if fn:
                out.append({"url": "%s/%s" % (d, fn), "name": fn, "dish": it.get("name") or "",
                            "theme": it.get("theme") or "", "month": it.get("month")})
        return out
    except Exception:
        return []


_USED_IMG_RE = re.compile(r'(fd_[0-9A-Za-z_\-]+\.(?:jpg|jpeg|png|webp))', re.I)


def _recent_used(ops, posts):
    """直近で“使った/予約した”ものを表す (画像名集合, キャプション本文リスト) を返す。
    ・画像名(fd_*.jpg)：予約(reserved)アイテムの thumb は相対パス（例 gold/fd_xxx.jpg）が
      残るのでここだけ fd 名が拾える。※投稿済み(posted)や実投稿posts の thumb は
      レンダ後の preview/<ts>.jpg や IG CDN URL になり fd 名を含まない＝画像名では拾えない。
    ・キャプション本文：予約・投稿済み・実投稿が持つ caption を集める。提案のリッチ本文は
      caption_for(料理名) 由来なので、“料理名が直近caption本文に出ているか”で
      「直近使った内容」を実効的に照合できる（画像名が消える投稿済み/実投稿もこれで効く）。
    この2軸を _design_used() で OR 判定し、直近使用デザインを後回しにする。"""
    imgs = set()
    caps = []
    for it in (ops or []):
        if not isinstance(it, dict):
            continue
        for m in _USED_IMG_RE.findall(str(it.get("thumb") or "")):
            imgs.add(m)
        c = (it.get("caption") or "").strip()
        if c:
            caps.append(c)
    for p in (posts or [])[:60]:
        if not isinstance(p, dict):
            continue
        c = (p.get("caption") or "").strip()
        if c:
            caps.append(c)
    return imgs, caps


def _design_used(d, imgs, caps_blob):
    """このデザインが直近使用済みか。画像名一致（予約分）か、料理名が直近caption本文に
    含まれる（投稿済み/実投稿の内容一致）なら True。"""
    nm = d.get("name") or ""
    if nm and nm in imgs:
        return True
    dish = (d.get("dish") or "").strip()
    if dish and len(dish) >= 2 and caps_blob and dish in caps_blob:
        return True
    return False


def _rotate_fresh(designs, imgs, caps_blob, offset):
    """designs を「直近未使用(fresh)→直近使用(stale)」の順に並べ替え、開始位置を
    offset（日替わり toordinal）でずらす。
    ・直近使用（画像名 or 料理名一致）は後回し＝使い切るまで出さない。
    ・同じ枠に毎回同じ画像が当たらない（翌週も同じを防ぐ）。
    ・全部 used でも stale 側を回転させる＝index0固定への退行を防ぐ（監査指摘の修正）。
    ・used が空でも offset 回転は効く（安全な既定動作）。"""
    if not designs:
        return designs
    fresh = [d for d in designs if not _design_used(d, imgs, caps_blob)]
    stale = [d for d in designs if _design_used(d, imgs, caps_blob)]
    base = fresh if fresh else stale      # 全部usedなら stale を回転対象に
    r = offset % len(base)
    base = base[r:] + base[:r]
    return base + stale if fresh else base


def _rich_caption(suf, dish, tag, footer=""):
    """店別モジュールの caption_for(料理名) から“アプリ内と同じしっかりした本文”を作り、
    締め（店の雰囲気＋予約導線）＋タグを添えて1本の投稿案にする。失敗したら None。
    footer を渡すと予約導線をそれに差し替え、宴会/席個室カードと同じくらいの長さ・トーンに揃える
    （料理主役は保ったまま、締めに店名や電話を入れて前の定型文と同程度のボリュームにする）。"""
    mod = _cap_module(suf)
    if not mod or not dish:
        return None
    try:
        c = mod.caption_for(dish)          # GOLDの lunch 引数は既定(昼でない)でOK
        body = (c.get("post") or c.get("cap") or "").strip()
        dtags = (c.get("tags") or "").strip()   # その料理に合ったタグ（写真と無関係な#生パスタ等を避ける）
    except Exception:
        body = ""; dtags = ""
    if not body:
        return None
    # モジュールの post が店情報(住所/営業/電話)やハッシュタグまで含んだ“完結キャプション”
    #   （例: こまつ原）の場合は、締めやタグを足すと予約導線・タグが二重になる。
    #   ハッシュタグを内包していれば完結型とみなし、そのまま使う。
    if "\n#" in body or body.lstrip().startswith("#"):
        return body
    close = (footer or "").strip() or "ご予約はプロフィールのリンクから。"
    # タグも“料理主役”に：料理別タグがあれば優先（店の定番タグは最後の保険）。
    return body + "\n\n" + close + "\n\n" + (dtags or tag)


def _jst_dow(ts):
    """ISO文字列の曜日を 0=日..6=土（アプリの getUTCDay 準拠）で返す。"""
    try:
        d = datetime.datetime.fromisoformat(ts)
    except Exception:
        return None
    return (d.weekday() + 1) % 7   # Python Mon=0..Sun=6 → 日=0..土=6


_DOW_JP = ["日", "月", "火", "水", "木", "金", "土"]
_HBANDS = [("朝", 6, 10), ("昼", 11, 14), ("夕", 15, 18), ("夜", 19, 23), ("深夜", 0, 5)]


def store_insight(posts, stories, days=56):
    """店別「勝ちパターン」をサーバ側でも算出（アプリの storeBestSlot と同じ考え方）。
    フィード(♥)が直近days日に6本以上ならフィード、少なければストーリーズ(👁 閲覧数)で、
    伸びる曜日・時間帯・型を出す。データ不足なら None。提案生成の“狙い目”タグに使う。"""
    try:
        now = datetime.datetime.now(JST)
        since = now - datetime.timedelta(days=days)

        def _recent(arr):
            out = []
            for p in (arr or []):
                try:
                    t = datetime.datetime.fromisoformat(p["at"])
                    if t.tzinfo is None:
                        t = t.replace(tzinfo=JST)
                    if t >= since:
                        out.append(p)
                except Exception:
                    pass
            return out

        fs, ss = _recent(posts), _recent(stories)
        if len(fs) >= 6:
            pick, arr, sym, src, metric, mname = "posts", fs, "♥", "フィード", (lambda p: p.get("likes", 0) or 0), "いいね"
        elif len(ss) >= 6:
            pick, arr, sym, src, metric, mname = "stories", ss, "👁", "ストーリーズ", (lambda p: p.get("views", 0) or 0), "閲覧数"
        else:
            return None
        avg_all = sum(metric(p) for p in arr) / len(arr) if arr else 0
        # 曜日別
        dw = [[0, 0.0] for _ in range(7)]
        for p in arr:
            d = _jst_dow(p["at"])
            if d is not None:
                dw[d][0] += 1
                dw[d][1] += metric(p)
        bd, bdv, bdn = -1, -1.0, 0
        for i, (n, s) in enumerate(dw):
            if n and s / n > bdv:
                bdv, bd, bdn = s / n, i, n
        # 時間帯別
        hb = [[0, 0.0] for _ in _HBANDS]
        for p in arr:
            try:
                h = datetime.datetime.fromisoformat(p["at"]).hour
            except Exception:
                continue
            for bi, (_l, lo, hi) in enumerate(_HBANDS):
                if lo <= h <= hi:
                    hb[bi][0] += 1
                    hb[bi][1] += metric(p)
                    break
        bh, bhv, bhn = -1, -1.0, 0
        for i, (n, s) in enumerate(hb):
            if n and s / n > bhv:
                bhv, bh, bhn = s / n, i, n
        if bd < 0 or bh < 0:
            return None
        # 効く型
        tm = {}
        for p in arr:
            if pick == "stories":
                lb = "動画" if p.get("type") == "VIDEO" else "画像"
            else:
                lb = "リール・動画" if p.get("type") == "VIDEO" else "単写真"
            e = tm.setdefault(lb, [0, 0.0])
            e[0] += 1
            e[1] += metric(p)
        best_type, bt_v = None, -1.0
        for lb, (n, s) in tm.items():
            if n >= 2 and s / n > bt_v:
                bt_v, best_type = s / n, lb
        weak = (bdn < 3 or bhn < 3)
        lift = int(round((max(bdv, bhv) - avg_all) / avg_all * 100)) if avg_all > 0 else 0
        return {"ok": True, "src": src, "metricName": mname, "sym": sym,
                "dow": bd, "dowLabel": _DOW_JP[bd] + "曜", "band": _HBANDS[bh][0],
                "bestType": best_type, "lift": lift, "weak": weak, "n": len(arr)}
    except Exception as _e:
        print("[MON] store_insight 失敗: %s" % str(_e)[:100])
        return None


def _season_label(now):
    """季節の“今やるべき訴求”ラベル（提案の質＝旬を外さない）。"""
    m = now.month
    return {12: "忘年会シーズン", 1: "新年会シーズン", 2: "歓送迎会の準備",
            3: "歓送迎会シーズン", 4: "歓迎会シーズン"}.get(m)


_SEASON_KW = ("宴会", "忘年", "新年", "歓送", "歓迎", "席", "個室", "予約", "コース", "貸切", "パーティ")


def _cap_hashtags(cap, limit=5):
    """キャプションのハッシュタグを先頭 limit 個に揃える（CLAUDE.md：1投稿5個まで）。
    本文はそのまま、6個目以降の #タグ だけ落とす。提案キャプションは承認後そのまま投稿本文に
    なるため、ここで担保すると実投稿のタグ過多も防げる。"""
    if not cap:
        return cap
    tags = re.findall(r"#\S+", cap)
    if len(tags) <= limit:
        return cap
    seen = [0]

    def _repl(m):
        seen[0] += 1
        return m.group(0) if seen[0] <= limit else ""
    out = re.sub(r"#\S+", _repl, cap)
    out = re.sub(r"[ \t]{2,}", " ", out)      # タグ削除後の連続スペースを詰める
    out = re.sub(r"[ \t]+\n", "\n", out)       # 行末スペース
    out = re.sub(r"\n{3,}", "\n\n", out).rstrip()
    return out


def _tag_reco(items, ins, now=None):
    """提案アイテムの質を高めるメタ情報を付与（追加フィールドのみ・既存caption/whyは壊さない）。
    ・reco/recoWhy：成果の良い曜日に当たる提案（曜日×時間帯）
    ・tipType：この店で伸びやすい“型”（例 リール・動画／単写真）
    ・season：旬の訴求ラベル（忘年会シーズン等）を、宴会・予約系テーマの提案に付与"""
    now = now or datetime.datetime.now(JST)
    season = _season_label(now)
    best_type = (ins or {}).get("bestType") if (ins and ins.get("ok")) else None
    for it in (items or []):
        try:
            if it.get("kind") != "post":
                continue
            # ⓪ ハッシュタグ5個ルールの担保（提案＝実投稿本文。過多を必ず5個に揃える）
            if it.get("caption"):
                it["caption"] = _cap_hashtags(it["caption"], 5)
            # ① 狙い目（曜日）＋時間帯
            if ins and ins.get("ok") and _jst_dow(it.get("at", "")) == ins["dow"]:
                it["reco"] = True
                band = ins.get("band")
                it["recoWhy"] = "伸びる%s%s" % (ins["dowLabel"], ("×" + band) if band else "")
            # ② 効く型（店全体の傾向。参考値のときは控えめに“参考”を付ける）
            if best_type:
                it["tipType"] = best_type + ("（参考）" if ins.get("weak") else "")
            # ③ 旬：宴会・予約系“テーマ”にだけ季節ラベル（caption末尾の定型「ご予約は…」で
            #    全件に誤爆しないよう、照合はテーマ名のみ。料理名テーマには付かない）。
            if season:
                th = it.get("theme", "") or ""
                if any(k in th for k in _SEASON_KW):
                    it["season"] = season
        except Exception:
            pass
    return items


def build_proposals(sid_ui, suf, stats, posts, ops=None, insight=None):
    """無料の文例エンジン：店別 phrases＋実数値から投稿の下書き案を作る（OKは確認のみ・予約しない）。
    店別 captions モジュール＋feed.json の料理がある店は、アプリ内フィードと同じ“しっかり書き込んだ
    本文”を日替わりの料理で巡回して出す（短い一言だけの薄い提案にしない）。"""
    import random
    ph = _phrases(suf)
    cats = [k for k, v in ph.items() if isinstance(v, list) and v]
    dishes = _feed_dishes(sid_ui)          # 店別モジュール＋feed.jsonがある店のみ非空
    has_rich = bool(dishes) and _cap_module(suf) is not None
    store_name, slots = _store_meta(suf)
    # ① まず“店の声”プロファイル（元ポータル完コピ仕様）があればそれで作る＝マーケ投稿。
    #    忘年会/看板/席個室/営業ランチ/口コミ を店の口調で回し、数字根拠の狙いを付ける。
    try:
        import store_voice
        if store_voice.has_voice(suf):
            _now = datetime.datetime.now(JST)
            _start = _now.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)
            vitems = store_voice.build(suf, store_name, stats, 30, _start, slots, "prop_%s" % sid_ui)
            if vitems:
                _thumbs = [p["thumb"] for p in posts if p.get("thumb")][:10]
                _alldes = _feed_designs(sid_ui)   # 既存のデザイン済みフィード画像(fd_*.jpg)＝完成画像
                # 宴会カード（theme=宴会）と通常（料理）を分離。宴会テーマの提案には“当月の宴会カード
                #   （客席/コース写真）”を割り当て、他テーマは従来どおり料理画像を巡回で割り当てる。
                # テーマ別に写真プールを分ける：宴会(内観/コース)・席個室(内観)・その他(料理)。
                #   これで「席・個室」に料理写真が当たる事故を無くす（内観写真を割り当てる）。
                _enkai = [x for x in _alldes if x.get("theme") == "宴会"]
                _seki = [x for x in _alldes if x.get("theme") == "席"]
                _designs = [x for x in _alldes if x.get("theme") not in ("宴会", "席")] or _alldes
                # ★重複回避：直近で使った/予約した画像(fd名)・内容(料理名)を後回しにし、開始位置を日替わりでずらす。
                #   「予約した分がまた翌週同じ画像・同じ内容で提案される」のを防ぐ（used空でもローテーションは効く）。
                _imgs, _caps = _recent_used(ops, posts)
                _capblob = "\n".join(_caps)
                _rot = _now.toordinal()
                _designs = _rotate_fresh(_designs, _imgs, _capblob, _rot)
                _seki = _rotate_fresh(_seki, _imgs, _capblob, _rot)
                # 調べやすさ：fresh/used が効いているかをログで確認できるようにする
                #   （「また同じ画像」調査時にコード再読せず判別可能）。
                _nfresh = sum(1 for d in _designs if not _design_used(d, _imgs, _capblob))
                print("[MON] %-12s 提案① rot=%d 料理%d(fresh%d) 席%d usedImg=%d usedCap=%d" % (
                    (suf or "三条"), _rot % max(1, len(_designs)), len(_designs), _nfresh,
                    len(_seki), len(_imgs), len(_caps)))
                _mon_now = store_voice._mon()
                _di = 0; _si = 0
                _seen_caps = set()   # 窓内dedup：料理別文が同一にならないよう重複を避ける
                for _k, _it in enumerate(vitems):
                    if _it.get("kind") != "post":
                        if not _it.get("thumb") and _thumbs:
                            _it["thumb"] = _thumbs[_k % len(_thumbs)]
                        continue
                    _th = _it.get("theme") or ""
                    _is_enkai = ("宴会" in _th) or ("忘年会" in _th)
                    _is_seki = ("席" in _th) or ("個室" in _th)
                    _rc = None   # design分岐で料理別文を先に確定（窓内dedup用）
                    if _is_enkai:
                        # 宴会テーマ→当月の宴会カード(内観/コース)。専用カードが無ければ“写真なし”にして
                        #   料理を出さない（宴会に料理が当たるミスマッチを防ぐ）。
                        _d = next((e for e in _enkai if e.get("month") == _mon_now), (_enkai[0] if _enkai else None))
                    elif _is_seki:
                        # 席・個室テーマ→内観(客席)写真の席カード。内観が無ければ“写真なし”にして
                        #   料理を出さない（席個室に料理が当たる事故を防ぐ＝ユーザー指摘の修正）。
                        _d = _seki[_si % len(_seki)] if _seki else None
                        if _seki:
                            _si += 1
                    elif _designs:
                        # 料理写真＋料理別文。この店の提案内で全く同じ本文が出ないよう、重複する
                        #   料理（同一品の再登場／既定カテゴリで文が被る小鉢）は次の料理へ送る。
                        _ft = store_voice.footer(suf, _k)
                        _cand = None; _cc = None
                        for _t in range(len(_designs)):
                            _cand = _designs[_di % len(_designs)]; _di += 1
                            _cc = _rich_caption(suf, _cand.get("dish"), _store_tags(sid_ui), _ft)
                            if _cc is None or _cc not in _seen_caps:
                                break   # 未出の料理別文を採用（全部既出なら最後の候補のまま）
                        _d = _cand; _rc = _cc
                    else:
                        _d = None
                    if _d:
                        _it["thumb"] = _d["url"]
                        _it["photoName"] = _d["name"]
                        _it["imgId"] = _d["name"]
                        # 料理写真を割り当てた投稿は“料理主役”に差し替える：写っている料理の
                        #   個別キャプション(caption_for)＋料理別タグを使う。定型の店紹介文
                        #   （看板＝生パスタ推し等）を料理写真に当てるミスマッチを無くす。
                        #   宴会/席個室カードは従来のテーマ文のまま（料理別にしない）。
                        if not (_is_enkai or _is_seki):
                            if _rc:   # design分岐で確定済みの料理別文
                                _it["caption"] = _rc
                                if _d.get("dish"):
                                    _it["theme"] = _d["dish"]
                    elif _is_seki or _is_enkai:
                        # 席個室/宴会は専用写真(内観/コース)が無ければ“写真なし”＝アプリ側で写真を選ぶ
                        #   導線にする。料理や直近投稿の無関係画像を当てない（ミスマッチ防止）。
                        _it["thumb"] = ""; _it["photoName"] = ""
                    elif not _it.get("thumb") and _thumbs:
                        _it["thumb"] = _thumbs[_k % len(_thumbs)]
                    _seen_caps.add(_it.get("caption") or "")   # 窓内dedup：この本文を既出に登録
                return _tag_reco(vitems, insight)
    except Exception as _e:
        # 声プロファイル経路が落ちたら②へフォールバックするが、無言だと気づけないのでログを残す。
        print("[MON] %-12s 提案①失敗→②へ: %s" % ((suf or "三条"), str(_e)[:120]))
    # ② 声プロファイルが無い店は従来の文例エンジン（phrases／店別caption）で薄くならない下書きを作る。
    if not cats and not has_rich:
        return []
    now = datetime.datetime.now(JST)
    why = []
    hl = stats.get("hLikes")
    if hl is not None and hl < 10:
        why.append("14日の平均♥%.1f。まず反応の取れる定番で底上げ" % hl)
    ds = stats.get("daysSince")
    if ds is not None and ds >= 2:
        why.append("最終フィードから%d日。来店理由を思い出してもらう" % ds)
    fi = stats.get("folInc")
    if fi is not None:
        why.append("フォロワー%+d/28日。認知を広げて新規を呼ぶ" % fi)
    why.append("定番の訴求で安定した反応を狙う")
    r = random.Random(hash(sid_ui) & 0xffffffff)
    thumbs = [p["thumb"] for p in posts if p.get("thumb")][:10]
    items = []
    # 毎日1フィードの下書き案を最大1ヶ月(30日)分。画面側で「1週間(7)」「1ヶ月(30)」を選べる。
    count = 30
    feed_hour = slots[len(slots) // 2] if slots else 18   # 日次フィードの投稿時刻（店の中央スロット＝概ね18時）
    tag = _store_tags(sid_ui)
    _rot = now.toordinal()                       # ★重複回避：開始位置を日替わりでずらし“翌週も同じ”を防ぐ（①と同じ _rot）
    print("[MON] %-12s 提案② rot=%d 料理%d cats%d" % (
        (suf or "三条"), _rot % max(1, len(dishes) or len(cats) or 1), len(dishes), len(cats)))
    for i in range(count):
        at = now.replace(hour=feed_hour, minute=0, second=0, microsecond=0) + datetime.timedelta(days=i + 1)
        cap = None
        theme = None
        if has_rich:
            dish = dishes[(i + _rot) % len(dishes)]   # 料理を日替わりで巡回（アプリ内と同じ品・開始位置は日替わり）
            cap = _rich_caption(suf, dish, tag)
            theme = dish
        if cap is None:                          # モジュール未整備の新店は従来の文例エンジン
            if not cats:
                continue
            cat = cats[(i + _rot) % len(cats)]
            p = r.choice(ph[cat])
            cap = p + "\n" + store_name + " でお待ちしています。\nご予約はプロフィールから。\n\n" + tag
            theme = _THEME_JP.get(cat, cat)
        items.append({"id": "prop_%s_%d" % (sid_ui, i), "at": at.isoformat(),
                      "kind": "post",
                      "theme": theme, "why": why[i % len(why)],
                      "caption": cap, "thumb": thumbs[i % len(thumbs)] if thumbs else ""})
    return _tag_reco(items, insight)


# ── 進捗（アカウントタブのチェック表用）：リポジトリの実ファイル/ワークフローから自動判定 ──
#   3軸：story（ストーリー動画の自動生成＋自動投稿）／feed（フィード画像）／lp（LPページ）。
#   店が増えて feed.json / *_prepare.yml / *_lp.html ができれば、次回生成で自動的に✓になる。
_PROG_FEEDDIR = {"sanjo": "susabiyu", "karasuma": "karasuma", "goldporta": "goldporta",
                 "nagagutsu": "nagagutsu", "komatsubara": "komatsubara", "gifuyatenjin": "gifuya",
                 "arata": "arata", "umami": "umami",
                 "temmabashi": "temmabashi", "kabukicho": "kabukicho", "shinjuku": "shinjuku"}
_PROG_STORYWF = {"sanjo": "prepare.yml", "karasuma": "karasuma_prepare.yml",
                 "goldporta": "goldporta_prepare.yml", "nagagutsu": "nagagutsu_prepare.yml",
                 "komatsubara": "komatsubara_prepare.yml", "gifuyatenjin": "gifuya_prepare.yml",
                 "arata": "arata_prepare.yml", "umami": "umami_prepare.yml"}
_PROG_LPFILE = {"sanjo": "sanjo.html", "nagagutsu": "nagagutsu_lp.html",
                "goldporta": "goldporta_lp.html", "komatsubara": "komatsubara_lp.html",
                "gold": "gold.html"}
# 自動投稿の状態（reservations.yml の実装に対応）：live=日次自動投稿が稼働中／hold=生成はできるが投稿保留。
_PROG_AUTOPOST_LIVE = {"sanjo", "karasuma", "gifuyatenjin", "nagagutsu", "goldporta", "komatsubara"}
_PROG_AUTOPOST_HOLD = _POST_HOLD   # ＝reservations.yml POST_HOLD_ACCOUNTS（temmabashi/kabukicho/shinjuku）


def _progress(sid_ui):
    root = os.path.join(_HERE, "..")

    def _ex(*parts):
        return os.path.exists(os.path.join(root, *parts))
    feeddir = _PROG_FEEDDIR.get(sid_ui)
    feed = bool(feeddir) and _ex("pwa", feeddir, "feed.json")
    storywf = _PROG_STORYWF.get(sid_ui)
    story_made = bool(storywf) and _ex(".github", "workflows", storywf)
    if sid_ui in _PROG_AUTOPOST_LIVE:
        autopost = "live"
    elif sid_ui in _PROG_AUTOPOST_HOLD:
        autopost = "hold"
    else:
        autopost = ""
    lpf = _PROG_LPFILE.get(sid_ui)
    lp = bool(lpf) and _ex("pwa", lpf)
    return {"storyMade": bool(story_made), "autopost": autopost,
            "feed": bool(feed), "lp": bool(lp)}


def _check_slot_drift():
    """投稿スロット時刻は gen_slots.py 経由で stores.py を唯一の正として生成する（単一ソース化済み）。
    ここでは退行監視だけ行う：①reservations.yml が再び slots を固定値で手書きしていないか
    （＝単一ソースが壊れていないか）、②gen_slots が stores.py 準拠の枠を正しく生成できるか。
    どちらも投稿経路には触れない読み取りだけの検査で、異常があれば monitor ログに警告する。"""
    import re
    try:
        wf = os.path.join(_HERE, "..", ".github", "workflows", "reservations.yml")
        txt = open(wf, encoding="utf-8").read()
        # ① 退行検知：昔の固定ENTRY列（"gifuyatenjin:11 17 20" …）が復活していたら単一ソースが壊れている。
        if re.search(r'for ENTRY in\s+"[a-z0-9_]+:[0-9 ]+"', txt):
            print("[SLOTS DRIFT] reservations.yml に slots の固定値手書きが復活＝単一ソース化が壊れています。gen_slots.py に戻してください")
        elif "gen_slots.py" not in txt:
            print("[SLOTS DRIFT] reservations.yml が gen_slots.py を参照していません＝slots の生成元が不明。要確認")
        # ② gen_slots が stores.py 準拠の枠を生成できるかの健全性チェック。
        import gen_slots
        lines = gen_slots.build_lines()
        if not lines:
            print("[SLOTS DRIFT] gen_slots.py が空を返しました＝本番ではフォールバック固定値に落ちます。要確認")
        else:
            print("[SLOTS] 単一ソース化OK（gen_slots.py×stores.py）：%d店 / 本日の枠 %s"
                  % (len(lines), ", ".join(lines)))
    except Exception as e:
        print("[SLOTS DRIFT] 検査スキップ: %s" % str(e)[:120])


def fleet_health(stores, now):
    """投稿システムの“サイレント障害”監視（テーマD）。全店の実投稿と枠から、以下を算出する：
      ・心拍：全店で最後に自動投稿できた枠の時刻（＝パイプラインが生きている証拠）
      ・今日の消化：既に予定時刻を過ぎた窓内の枠のうち、投稿済み/未消化の本数（全店同時多発＝cron遅延等の系障害の兆候）
      ・窓外投稿：直近14日で 10-22時JST の外に公開された投稿（自動なら要設定確認／手動なら問題なし）
      ・タグ超過：直近14日の実投稿キャプションでハッシュタグ5個超（CLAUDE.mdの1投稿5個ルール）
    いずれも既取得データのみで算出＝追加の読み取り無し。"""
    win_from, win_to = 10, 22
    # 「夜中（迷惑な時刻）」の監査は深夜帯 23:00〜7:00 に絞る。taidai など朝9時投稿の店や
    #   夜22時台の投稿を“窓外”と誤検知しないため（CLAUDE.mdの主旨＝深夜に出さない、を厳密に見る）。
    deep_lo, deep_hi = 7, 23   # hour < deep_lo または hour >= deep_hi を深夜とみなす
    today = now.date().isoformat()
    since14 = (now - datetime.timedelta(days=14)).isoformat()
    last_posted_at = ""; last_posted_store = ""
    missed_now = 0; missed_stores = 0
    due_today = 0; posted_today = 0; pending_due_today = 0
    night = []; tagover = []
    behind = {}        # sid → 本日・予定時刻を過ぎて未消化の枠数（＝その店が遅れている＝名指しで出す）
    live_set = set(_PROG_AUTOPOST_LIVE); live_n = 0
    for sid, s in stores.items():
        if sid in live_set:
            live_n += 1
        store_missed = 0
        for o in (s.get("ops") or []):
            st = o.get("state"); at = o.get("at") or ""
            if st == "posted" and at > last_posted_at:
                last_posted_at = at; last_posted_store = sid
            if st == "missed":
                missed_now += 1; store_missed += 1
            if at[:10] == today:
                try:
                    slot = datetime.datetime.fromisoformat(at)
                except Exception:
                    slot = None
                if slot is not None and slot <= now and (win_from <= slot.hour < win_to):
                    due_today += 1
                    if st == "posted":
                        posted_today += 1
                    elif st in ("missed", "reserved"):
                        pending_due_today += 1
                        behind[sid] = behind.get(sid, 0) + 1
        if store_missed:
            missed_stores += 1
        for p in (s.get("posts") or []):
            at = p.get("at") or ""
            if at < since14:
                continue
            try:
                h = datetime.datetime.fromisoformat(at).hour
            except Exception:
                continue
            if h < deep_lo or h >= deep_hi:
                night.append({"store": sid, "at": at, "kind": "post"})
            if len(re.findall(r"#\S+", p.get("caption") or "")) > 5:
                tagover.append({"store": sid, "at": at, "tags": len(re.findall(r"#\S+", p.get("caption") or ""))})
        for p in (s.get("stories") or []):
            at = p.get("at") or ""
            if at < since14:
                continue
            try:
                h = datetime.datetime.fromisoformat(at).hour
            except Exception:
                continue
            if h < deep_lo or h >= deep_hi:
                night.append({"store": sid, "at": at, "kind": "story"})
    night.sort(key=lambda x: x["at"], reverse=True)
    tagover.sort(key=lambda x: x["at"], reverse=True)
    ago = None
    if last_posted_at:
        try:
            ago = int((now - datetime.datetime.fromisoformat(last_posted_at)).total_seconds() // 60)
        except Exception:
            ago = None
    behind_list = sorted(({"store": k, "n": v} for k, v in behind.items()), key=lambda x: -x["n"])
    return {
        "window": [win_from, win_to], "deepNight": [deep_hi, deep_lo], "inWindow": (win_from <= now.hour < win_to),
        "lastPostAt": last_posted_at, "lastPostAgoMin": ago, "lastPostStore": last_posted_store,
        "missedNow": missed_now, "missedStores": missed_stores, "liveStores": live_n,
        "dueToday": due_today, "postedToday": posted_today, "pendingDueToday": pending_due_today,
        "behindStores": behind_list,
        # 窓外(深夜)投稿とタグ超過は“参考情報”。我々の枠投稿は 11-20時＋夜間ガードで深夜に出ないため、
        #   深夜の実投稿はほぼ手動。アラート色は上げず（狼少年化を防ぐ）、参考として件数と実例だけ出す。
        "nightPosts": {"n": len(night), "sample": night[:6]},
        "tagOver": {"n": len(tagover), "sample": tagover[:6]},
    }


def main():
    _check_slot_drift()
    if not os.path.exists("creds.json") and os.environ.get("GOOGLE_CREDS_B64"):
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
    sid = os.environ.get("SHEET_ID", "") or getattr(poster, "SHEET_ID", "")
    if sid:
        poster.SHEET_ID = sid
    sh = poster._sheets()
    if sh is None:
        raise SystemExit("シート接続に失敗（creds.json / SHEET_ID を確認）")

    prefetch_all(sh)       # 全店の全タブを batchGet で一括取得（読み取り回数を店数ぶん→数回に圧縮）
    RESV = read_resv(sh)   # 予約投稿（②OKで作成）を account 別に
    now = datetime.datetime.now(JST)
    nowiso = now.isoformat()
    tm = now.strftime("%Y-%m")
    stores = {}
    for sid_ui, suf in STORE_MAP:
        posts, stories = read_posts(sh, suf)
        fol, mon = read_daily(sh, suf)
        ops = read_ops(sh, suf, held=(sid_ui in _POST_HOLD),
                       live=(sid_ui in _PROG_AUTOPOST_LIVE)) + RESV.get(suf, [])
        mf = [p for p in posts if p["at"][:7] == tm]
        ms = [p for p in stories if p["at"][:7] == tm]
        hist = {tm: {"n": len(mf), "sn": len(ms),
                     "likes": sum(p["likes"] for p in mf), "reach": sum(p["reach"] for p in mf),
                     "saved": sum(p["saved"] for p in mf), "views": sum(p.get("views", 0) for p in mf),
                     "sviews": sum(p["views"] for p in ms), "comments": sum(p["comments"] for p in mf)}}
        # 提案（自動下書き・文例）用の簡易stats＋生成
        since14 = (now - datetime.timedelta(days=14)).isoformat()
        f14 = [p for p in posts if p["at"] >= since14]
        _hl = (sum(p["likes"] for p in f14) / len(f14)) if f14 else None
        try:
            _ds = (now - datetime.datetime.fromisoformat(posts[0]["at"])).days if posts else None
        except Exception:
            _ds = None
        _ks = sorted(fol.keys())
        _fi = (fol[_ks[-1]] - fol[_ks[0]]) if len(_ks) >= 2 else None
        # 勝ちパターン（サーバ算出）＝提案の“狙い目”タグに使い、アプリにも authoritative に渡す。
        _ins = store_insight(posts, stories)
        proposals = build_proposals(sid_ui, suf, {"hLikes": _hl, "daysSince": _ds, "folInc": _fi}, posts, ops, insight=_ins)
        if _ins:
            _nreco = sum(1 for it in proposals if it.get("reco"))
            print("[MON] %-12s 勝ちパターン %s×%s 型=%s lift+%d%%%s → 狙い目提案%d件" % (
                (suf or "三条"), _ins["dowLabel"], _ins["band"], _ins.get("bestType") or "—",
                _ins["lift"], "(参考値)" if _ins["weak"] else "", _nreco))
        stores[sid_ui] = {"at": nowiso, "err": "", "savedOk": True, "connected": True,
                          "posts": posts, "stories": stories, "ops": ops, "proposals": proposals,
                          "insight": _ins,
                          "progress": _progress(sid_ui),
                          "stat": {"fol": fol, "mon": mon, "hist": hist, "monErr": None}}
        _rsv = len([x for x in ops if x["state"] == "reserved"])
        print("[MON] %-12s(%-12s) posts=%3d stories=%3d fol=%3d mon=%d 予約%d%s" % (
            sid_ui, (suf or "三条"), len(posts), len(stories), len(fol), len(mon), _rsv,
            "" if (posts or stories or fol) else "  ← データ無し（insights未収集）"))

    # bench（直近28日の本数で3群・1店あたり平均）
    cut28 = (now - datetime.timedelta(days=28)).isoformat()
    groups = {"lo": [], "mid": [], "hi": []}
    for s in stores.values():
        pf = [p for p in s["posts"] if p["at"] >= cut28]
        pw = len(pf) / 4.0
        k = "lo" if pw < 1 else ("mid" if pw < 3 else "hi")
        likes = (sum(p["likes"] for p in pf) / len(pf)) if pf else 0
        reach = (sum(p["reach"] for p in pf) / len(pf)) if pf else 0
        ks = sorted(s["stat"]["fol"].keys())
        finc = (s["stat"]["fol"][ks[-1]] - s["stat"]["fol"][ks[0]]) if len(ks) >= 2 else 0
        groups[k].append((likes, reach, finc))
    bench = []
    for k in ("lo", "mid", "hi"):
        arr = groups[k]; n = len(arr)
        bench.append({"k": k, "stores": n,
                      "likes": round(sum(a[0] for a in arr) / n, 1) if n else 0,
                      "reach": round(sum(a[1] for a in arr) / n, 1) if n else 0,
                      "fol": round(sum(a[2] for a in arr) / n, 1) if n else 0})

    health = fleet_health(stores, now)
    print("[MON] 健全性 心拍=%s分前(%s) 今日消化 %d/%d 未投稿%d(店%d) 窓外%d タグ超過%d" % (
        health["lastPostAgoMin"], health["lastPostStore"] or "—",
        health["postedToday"], health["dueToday"], health["missedNow"], health["missedStores"],
        health["nightPosts"]["n"], health["tagOver"]["n"]))
    # 写真在庫（photo_inventory.yml が別途生成）を取り込む。無ければ null のまま。
    photo_stock = None
    try:
        pj = os.path.abspath(os.path.join(_HERE, "..", "pwa", "photo_inventory.json"))
        if os.path.exists(pj):
            with open(pj, encoding="utf-8") as f:
                photo_stock = json.load(f)
            print("[MON] 写真在庫 %dプールを取り込み" % len(photo_stock.get("pools", [])))
    except Exception as e:
        print("[MON] photo_inventory.json 読取失敗:", str(e)[:80])
    data = {"stores": stores, "bench": bench, "health": health,
            "photoStock": photo_stock, "generatedAt": nowiso}
    outp = os.path.abspath(OUT_MON)
    os.makedirs(os.path.dirname(outp), exist_ok=True)
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.abspath(OUT_VER), "w", encoding="utf-8") as f:
        json.dump({"latest": nowiso}, f, ensure_ascii=False)
    print("[MON] 書き出し: %s (%d KB)" % (outp, os.path.getsize(outp) // 1024))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""ナガグツのフィード投稿素材を作る（ぎふや方式のナガグツ版）。

確認アプリの「フィード」タブは pwa/<account>/feed.json を読む。ぎふやは 62品ぶん揃って
いるのに対し、ナガグツは feed.json もフォルダも無く、タブが空のままだった。ここで埋める。

  Drive の料理写真 → 4:5 トリミング → 承認済みフィードデザインを料理ごとに割り当てて焼く
  → pwa/nagagutsu/f_*.jpg（生写真）と fd_*.jpg（加工済み投稿画像）→ feed.json

■ デザインは1案に固定せず「ランダムでおすすめ」
指定は「ランダムでフィード投稿が変にならないようにランダムでおすすめ」。
そこで承認済み6案を料理ごとに散らす。ただし素のランダムだと事故るので3つ効かせる。

  ①同じ案が連続しない       … グリッドに並べた時に単調・不自然にならない
  ②6案が均等に散る           … 使用回数の少ない案から選ぶ（偏らせない）
  ③写真ごとに不向きな案を外す … 案A・案Cは暗幕なしで写真に直接字を置く型なので、
                                文字が載る帯が明るい写真だと読めない。その写真では選ばない。

並びは料理名のハッシュで決めるので、何度回しても同じ割り当てになる（＝毎回違う絵に
なって「昨日と違う」と混乱することがない）。写真が増減した時だけ変わる。

使い方:
    STORE_ACCOUNT=nagagutsu python nagagutsu_feed.py creds.json
    （--limit N で先頭N品だけ焼く＝動作確認用）
"""
import os, sys, io, json, re, base64, hashlib, subprocess

from PIL import Image, ImageOps

import stores
import sync_name

HERE = os.path.dirname(os.path.abspath(__file__))
ACCOUNT = os.environ.get("STORE_ACCOUNT", "nagagutsu").strip() or "nagagutsu"
# 配信ディレクトリ。既定は account と同名（従来どおり）。stores.py に feed_dir があれば
#   それを使う＝account名が別店と衝突する場合に出力先を分離できる
#   （例：ぎふや天満橋 account="gifuya" が福岡天神の pwa/gifuya を上書きしていた事故の恒久対策）。
_FEED_DIR = (stores.STORES.get(ACCOUNT, {}).get("feed_dir") or ACCOUNT)
OUT_DIR = os.path.join(HERE, "..", "pwa", _FEED_DIR)    # アプリが読む場所
PUB_DIR = os.path.join(HERE, "public", "nfeed")          # Remotion が staticFile で読む場所
TARGET_W, TARGET_H = 1080, 1350                          # 4:5
MIN_SIDE = 700                                           # これ未満の小さい画像は使わない

# デザイン案。店ごとに使う案を変える。
# ・ナガグツ … ユーザー指定で「サイドレール(左オビ)3色＝テラコッタ/オリーブ/ゴールド」に統一。
#   左上は店ロゴ画像(nagagutsu_logo.png)、左オビ＋料理名の体裁を全品で揃える（グリッドが1トーンに）。
# ・その他(GOLD等) … 従来の6案のまま。
if ACCOUNT in ("nagagutsu", "goldporta", "arata", "umami", "lucua", "kadoma", "kumatori", "gold", "goldohatsu", "goldyokohama"):
    # ナガグツ／GOLD京都ポルタ … サイドレール3種に統一（グリッドが1トーンで揃う・全部下地あり）。
    DESIGNS = ["YoshokuFeedE", "YoshokuFeedE2", "YoshokuFeedE3"]
    NO_SCRIM = set()   # サイドレール案は下地(左オビ+下グラデ)があるので明るさ制約は不要
else:
    DESIGNS = [
        "YoshokuFeedA", "YoshokuFeedB", "YoshokuFeedC",
        "YoshokuFeedE", "YoshokuFeedE2", "YoshokuFeedE3",
    ]
    # 暗幕・下地を敷かず写真に直接字を置く案。明るい写真だと文字が負ける。
    # 禁止ではなく「暗い写真から順に割り当てる」に変える。全案が必ず出番を持ち、かつ
    # 下地なしの案は一番読みやすい（暗い）写真に回る。
    NO_SCRIM = {"YoshokuFeedA", "YoshokuFeedC"}


def _creds_path():
    args = [a for a in sys.argv[1:] if a.strip() and a.lower().endswith(".json")]
    if args and os.path.exists(args[0]):
        return args[0]
    if os.environ.get("GOOGLE_CREDS_B64"):
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
        return "creds.json"
    raise SystemExit("認証JSONが見つかりません。")


def _drive(creds):
    from googleapiclient.discovery import build
    from google.oauth2.service_account import Credentials
    c = Credentials.from_service_account_file(
        creds, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive", "v3", credentials=c)


def _children(drive, fid):
    out, tok = [], None
    while True:
        r = drive.files().list(
            q="'%s' in parents and trashed=false" % fid,
            fields="nextPageToken,files(id,name,mimeType,imageMediaMetadata(width,height),createdTime)",
            pageSize=1000, pageToken=tok,
            includeItemsFromAllDrives=True, supportsAllDrives=True).execute()
        out += r.get("files", [])
        tok = r.get("nextPageToken")
        if not tok:
            break
    return out


def _short_side(f):
    m = f.get("imageMediaMetadata") or {}
    w, h = m.get("width") or 0, m.get("height") or 0
    return min(w, h) if (w and h) else 9999      # メタが無い時は弾かない


def _walk(drive, fid, excl, folder="", depth=0):
    """料理写真を再帰収集。除外フォルダ（ロゴ/外観/ドリンク等）は辿らない。"""
    out = []
    for f in _children(drive, fid):
        nm = f.get("name", "")
        if any(x in nm for x in excl):
            continue
        if f["mimeType"] == "application/vnd.google-apps.folder":
            if depth < 3:
                out += _walk(drive, f["id"], excl, nm, depth + 1)
        elif f["mimeType"].startswith("image/") and _short_side(f) >= MIN_SIDE:
            out.append((f, folder))
    return out


# 店の「画像」フォルダ直下サブフォルダ名→カテゴリの正規化。確認アプリのピッカー＆②提案の
#   テーマ別写真割当に使う。例:「230919 内観外観」→ 内観外観 /「231105 コース」→ コース。
_CAT_RULES = [("内観", "内観外観"), ("外観", "内観外観"), ("店内", "内観外観"), ("席", "内観外観"),
              ("個室", "内観外観"), ("コース", "コース"), ("ドリンク", "ドリンク"), ("飲み", "ドリンク"),
              ("ドリ", "ドリンク"), ("料理", "料理"), ("フード", "料理"), ("food", "料理"), ("メニュー", "料理")]
_CAT_SKIP = ["ロゴ", "logo", "音楽", "集合", "素材", "ランチメニュー"]   # ピッカーに出さない


def _cat_of(name):
    n = str(name or "")
    if any(s in n or s.lower() in n.lower() for s in _CAT_SKIP):
        return None
    for key, cat in _CAT_RULES:
        if key in n or key.lower() in n.lower():
            return cat
    return None


def _walk_bycat(drive, root, depth=0):
    """画像フォルダ配下を再帰的にカテゴリ別収集。{カテゴリ: [file,...]}。
    カテゴリ名のサブフォルダ（内観外観/コース/ドリンク）の画像を集める。料理フォルダや
    無名フォルダはカテゴリ分けがネストしている場合があるので depth<=2 まで降りて探す
    （例: 画像→小松原フード→ランチ・コース の2階層ネストを拾う）。"""
    bycat = {}
    for f in _children(drive, root):
        if f["mimeType"] != "application/vnd.google-apps.folder":
            continue
        cat = _cat_of(f.get("name", ""))
        if cat and cat != "料理":
            # 内観外観/コース/ドリンクのフォルダ＝その配下の画像を集める。
            imgs = [x for (x, _fo) in _walk(drive, f["id"], [], f.get("name", ""))]
            imgs = [x for x in imgs if _short_side(x) >= MIN_SIDE]
            imgs.sort(key=lambda x: x.get("createdTime", ""), reverse=True)
            if imgs:
                bycat.setdefault(cat, [])
                bycat[cat] += imgs
        elif depth < 2:
            # 料理フォルダ/無名フォルダはネストした内観・コース等を探しに1つ下へ。
            for c, lst in _walk_bycat(drive, f["id"], depth + 1).items():
                bycat.setdefault(c, [])
                bycat[c] += lst
    return bycat


def _download(drive, fid):
    from googleapiclient.http import MediaIoBaseDownload
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, drive.files().get_media(fileId=fid, supportsAllDrives=True))
    done = False
    while not done:
        _, done = dl.next_chunk()
    buf.seek(0)
    return buf


def _save_45(buf, path):
    """4:5 の中央クロップで保存し、そのPIL画像を返す（明るさ判定に使い回す）。"""
    im = ImageOps.exif_transpose(Image.open(buf))
    if im.mode != "RGB":
        im = im.convert("RGB")
    im = ImageOps.fit(im, (TARGET_W, TARGET_H), method=Image.LANCZOS, centering=(0.5, 0.5))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path, "JPEG", quality=90, optimize=True, progressive=True)
    return im


def _text_band_brightness(im):
    """文字が載る帯（下から40%）の平均輝度。明るいほど下地なしの案は不利。"""
    band = im.crop((0, int(TARGET_H * 0.60), TARGET_W, TARGET_H)).convert("L")
    px = list(band.getdata())
    return sum(px) / float(len(px))


def _stem(name):
    return re.sub(r"\.(jpg|jpeg|png|webp)$", "", name or "", flags=re.I).strip()


def _norm_dish(name):
    """料理名の末尾に付いた分量表記（例「ウフマヨ 1個」「牡蠣 2個」「串カツ 3本」）を落とす。
    メニュー名として不要な個数ラベルを表示・キャプションから除く（ユーザー要望）。
    さらに半角カナ（例 海老タコMIXｱﾋｰｼﾞｮ）は表示フォントに字形が無く□化するので全角へ正規化。
    （動画側は fetch_typo が正規化済み。フィードもここで揃える＝desc辞書の全角キーにも一致する）"""
    import unicodedata
    s = str(name or "").strip()
    if any(0xFF61 <= ord(c) <= 0xFF9F for c in s):
        s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"[ 　]*[×xX]?[ 　]*[0-9０-９]+[ 　]*(個|本|貫|枚|皿|人前|串|杯|切れ|尾|セット)[ 　]*$", "", s)
    return s.strip()


def _slug(name):
    return hashlib.md5(name.encode("utf-8")).hexdigest()[:10]


def _assign(dishes):
    """料理ごとにデザインを割り当てる。

      ②均等   … 6案を品数ぶんの枠に均等配分する（必ず全案に出番がある）
      ③適材適所 … 下地なしの案(A/C)の枠は、文字が載る帯が暗い＝いちばん読みやすい写真へ回す
      ①連続回避 … 表示順で同じ案が隣り合ったら、後ろの品と入れ替えて散らす

    dishes は表示順（料理名順）で渡す。割り当てはハッシュ順を使うので毎回同じ結果になる。
    """
    n = len(dishes)
    if not n:
        return {}
    # ②枠を均等に作る。余りは料理名ハッシュで決まる順に配って、偏り方も固定する。
    quota = []
    for i in range(n):
        quota.append(DESIGNS[i % len(DESIGNS)])
    # ③下地なしの案の枠を、暗い写真から順に配る
    dark_first = sorted(dishes, key=lambda it: (it["bright"], it["name"]))
    ac = [d for d in quota if d in NO_SCRIM]
    other = [d for d in quota if d not in NO_SCRIM]
    # 明るさ順の前半（暗い側）に A/C、残りにその他。どちらもハッシュ順で安定させる。
    ac.sort(key=lambda d: hashlib.md5(d.encode()).hexdigest())
    other.sort(key=lambda d: hashlib.md5(d.encode()).hexdigest())
    for i, it in enumerate(dark_first):
        it["design_id"] = ac[i] if i < len(ac) else other[i - len(ac)]
    # A/C を許す明るさの上限＝暗い側から数えて A/C 枠ぶんに入った写真の、いちばん明るい値。
    # 下の入れ替えでこの線を越えて A/C が移らないようにする（越えると③が崩れる）。
    ac_cut = dark_first[len(ac) - 1]["bright"] if ac else 0.0

    def _ok(design, it):
        return (design not in NO_SCRIM) or (it["bright"] <= ac_cut)

    # ①表示順で同じ案が続いたら、以降の品と交換して崩す（交換相手も連続にならない物を選ぶ）
    for i in range(1, n):
        if dishes[i]["design_id"] != dishes[i - 1]["design_id"]:
            continue
        for j in range(i + 1, n):
            a, b = dishes[i]["design_id"], dishes[j]["design_id"]
            if b == a:
                continue
            if b == dishes[i - 1]["design_id"]:
                continue
            if j + 1 < n and dishes[j + 1]["design_id"] == a:
                continue
            if a == dishes[j - 1]["design_id"] and j - 1 != i:
                continue
            if not (_ok(b, dishes[i]) and _ok(a, dishes[j])):
                continue                      # 下地なしの案を明るい写真へ移さない
            dishes[i]["design_id"], dishes[j]["design_id"] = b, a
            break
    used = {d: 0 for d in DESIGNS}
    for it in dishes:
        used[it["design_id"]] += 1
    runs = sum(1 for i in range(1, n) if dishes[i]["design_id"] == dishes[i - 1]["design_id"])
    print("[FEED] 連続して同じ案になった箇所: %d" % runs)
    acb = [it["bright"] for it in dishes if it["design_id"] in NO_SCRIM]
    if acb:
        print("[FEED] 下地なし案(A/C)を当てた写真の明るさ: 最小%.0f 最大%.0f 平均%.0f"
              % (min(acb), max(acb), sum(acb) / len(acb)))
    return used


def run(cmd):
    print("＄", cmd)
    subprocess.check_call(cmd, shell=True)


def main():
    creds = _creds_path()
    store = stores.get_store(ACCOUNT)
    # 店舗ごとのキャプション体系を使う（ナガグツ＝元気お姉さん／GOLD＝ソムリエお姉さん）。
    # 専用captionを持たない店は genre_captions（業態別の共通体系）に振り分ける。
    #   以前は nagagutsu_captions にフォールバックしていたため、寿司・中華・東北・カフェ・
    #   フレンチ・串かつ等に「ワイン/肉バル/MEAT BAR」や梅田の住所が混入していた（業態違いの漏れ）。
    #   genre_captions は store の業態(stores.py/店舗受付シート)に応じた文言・住所・タグを出す。
    import importlib
    _capmod = {"nagagutsu": "nagagutsu_captions", "goldporta": "goldporta_captions", "komatsubara": "komatsubara_captions", "kumatori": "kumatori_captions"}.get(ACCOUNT, "genre_captions")
    nc = importlib.import_module(_capmod)
    if _capmod == "genre_captions":
        try:
            nc.configure(store)
        except Exception as _e:
            print("  WARN genre_captions.configure 失敗: %s" % _e)

    limit = 0
    for i, a in enumerate(sys.argv):
        if a == "--limit" and i + 1 < len(sys.argv):
            limit = int(sys.argv[i + 1])

    # 料理写真の収集元。DISH_FOLDER_OVERRIDE があればそこから借りる（新店の写真投入前の作り込み用）。
    #   ・arata/umami のフィードのロゴは Drive 画像ではなく rail ラベル(テキスト)なので、借用してもロゴ事故なし。
    root = os.environ.get("DISH_FOLDER_OVERRIDE", "").strip() or (store.get("folders") or {}).get("food", "")
    if not root:
        raise SystemExit("この店舗の料理写真フォルダIDが stores.py にありません。")
    excl = list(store.get("exclude_cats") or [])

    drive = _drive(creds)

    # フィード左上に出す店ロゴ画像を用意する。借用店は料理フォルダが借用先なので、
    # ロゴは自店フォルダ(own_logo_id)から取る＝借用先ロゴの混入を防ぐ。
    # nagagutsu は従来どおり public/nagagutsu_logo.png を使うので対象外。
    brand_logo_file = None
    if ACCOUNT != "nagagutsu":
        _logo_src = store.get("own_logo_id") or root
        try:
            import brand_logo, shutil
            # brand_logo は追跡ファイル public/logo.png・storelogo_white.png を書き換える。
            # これを残すと作業ツリーが汚れ、push競合時の git rebase が "unstaged changes" で
            # 失敗する（実測）。前後で退避→復元し、未追跡の <店>_brandlogo.png だけを残す。
            _bak = {}
            for _p in ("logo.png", "storelogo_white.png"):
                _pp = os.path.join("public", _p)
                if os.path.exists(_pp):
                    _bak[_pp] = _pp + ".feedbak"
                    shutil.copyfile(_pp, _bak[_pp])
            try:
                if brand_logo._build_store_logo(drive, _logo_src, ACCOUNT):
                    _bl = "%s_brandlogo.png" % ACCOUNT
                    shutil.copyfile(os.path.join("public", "logo.png"), os.path.join("public", _bl))
                    brand_logo_file = _bl
                    print("[FEED] brandLogo: %s （自店ロゴ）" % _bl)
            finally:
                for _pp, _bk in _bak.items():
                    shutil.copyfile(_bk, _pp)
                    os.remove(_bk)
        except Exception as _e:
            print("[FEED] brandLogo生成スキップ:", _e)

    found = _walk(drive, root, excl)
    print("[FEED] Drive収集: %d枚" % len(found))

    # 同じ料理名は1枚に（新しい方を採用）。料理名＝ファイル名から拡張子を落としたもの。
    #   feed_names（stores.py）があれば最優先：キー=元ファイル名stem(例 hiyoko_01 / S__102326284_0)。
    #   値="料理名"→その名前で採用／値が空(None/"")→その写真はフィードから外す（集合写真・ドリンク等）。
    #   未登録stemは従来どおり（ファイル名→正規化）に落とす＝対応漏れでも消えない。
    _fname_map = store.get("feed_names") or {}
    # feed_names_keep_all=True の店は、同名でも写真ごとに別カードにする（例：熊の鳥焼の鶏もも焼3枚）。
    #   その場合キーは元ファイル名stem＝一意なので統合されず、slugもstemから一意生成し画像衝突しない。
    #   既定(False)は従来どおり「同名は1枚に統合」（たぬきや等の重複写真まとめはそのまま）。
    _keep_all = bool(store.get("feed_names_keep_all"))
    best = {}                                  # key -> (file, folder, 表示名)
    for f, folder in found:
        _orig = _stem(f.get("name", ""))
        if _fname_map and _orig in _fname_map:
            _ov = _fname_map[_orig]
            if not str(_ov or "").strip():
                continue                      # スキップ指定
            nm = str(_ov).strip()
            key = _orig if _keep_all else nm   # keep_all: 写真ごと／既定: 同名統合
        else:
            # drive-sync 生写真(sd_<key>_連番)は料理名が無い＝名前付きカードにしない（恒久ガード）。
            # 先頭の sd_<key>_ を剥がし、連番/型番だけなら除外、実料理名なら復元して使う。
            _core = sync_name.sync_dish_name(f.get("name", ""))
            if not _core:
                continue
            nm = _norm_dish(_core)
            nm = stores.strip_brand(nm, store)   # 借り物写真の他店名（ぎふや等）を料理名から除去
            key = nm
        if not nm:
            continue
        cur = best.get(key)
        if not cur or (f.get("createdTime", "") > cur[0].get("createdTime", "")):
            best[key] = (f, folder, nm)
    keys = sorted(best.keys())                # 並びを固定＝割り当ても固定
    if limit:
        keys = keys[:limit]
    print("[FEED] 料理: %d品" % len(keys))

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(PUB_DIR, exist_ok=True)

    dishes = []
    for key in keys:
        f, folder, nm = best[key]
        sl = _slug(key)
        raw_rel = "f_%s.jpg" % sl
        im = _save_45(_download(drive, f["id"]), os.path.join(OUT_DIR, raw_rel))
        im.save(os.path.join(PUB_DIR, sl + ".jpg"), "JPEG", quality=92)   # Remotion用
        # 「ランチ」フォルダの料理は昼メニュー扱い＝フィード文面を昼向けにする（夜/ワイン提案を外す）。
        is_lunch = ("ランチ" in str(folder or "")) or ("lunch" in str(folder or "").lower())
        try:
            c = nc.caption_for(nm, lunch=is_lunch)
        except TypeError:
            c = nc.caption_for(nm)   # lunch 引数に未対応の店（旧captions）でも動く
        dishes.append({
            "name": nm, "slug": sl, "img": raw_rel, "cat": folder or "料理", "lunch": is_lunch,
            # cap は確認アプリの予約作成が本文として使う。投稿本文(post)があればそれを優先
            # （ナガグツ＝元気お姉さん／GOLD＝ソムリエお姉さん）。無ければ従来の短いcap。
            "title": c.get("title") or nm, "cap": c.get("post") or c.get("cap") or "", "tags": c.get("tags") or "",
            "sub": ("" if store.get("feed_no_sub") else (nc.sub_for(nm) or "")), "disp": nc.name_broken(nm) or nm, "desc": nc.desc_for(nm) or "",
            "bright": _text_band_brightness(im),
        })
        print("  取得 %-28s 明るさ %.0f%s" % (nm[:28], dishes[-1]["bright"], "  [ランチ]" if is_lunch else ""))

    ok = 0
    if (store.get("feed_style") or "").strip().lower() == "gifuya":
        # ── ぎふや福岡型フィード＝「短冊(tanzaku)」デザイン（極太ゴシックのキャッチ見出し＋
        #    右上の赤い縦短冊リボン＋赤下線＋料理名）。ぎふや本家 feed と同じ render_tanzaku で焼く。
        #   屋号はロゴ画像を持たない店（こまつ原）なので明朝テキスト。リボンは store["feed_ribbon"]。
        #   見出し＝店のブランド一言(catch) + 料理名（ぎふやの「B級グルメ＼nぎふやのとん平焼き。」に相当）。
        import gifuya_design as _gd
        _ribbon = store.get("feed_ribbon") or ""
        _ribbon_size = int(store.get("feed_ribbon_size") or 50)   # 短い地名は大きめに
        _catch = getattr(nc, "catch", None)
        for d in dishes:
            _src = os.path.join(OUT_DIR, d["img"])          # f_<slug>.jpg（4:5生写真）
            _dr = "fd_%s.jpg" % d["slug"]
            _name = d.get("disp") or d["title"]
            # 見出し2行：1行目＝ブランド一言、2行目＝料理名。catch が無い店は料理名のみ。
            _lead = ("" if store.get("feed_no_catch") else (_catch(d["name"]).strip() if callable(_catch) else ""))
            _headline = ((_lead + "\n") if _lead else "") + _name
            try:
                # 左上ブランド：自店ロゴ画像があればそれ(logo_path)、無ければ屋号テキスト(store_name)。
                _lp = (os.path.join("public", brand_logo_file) if brand_logo_file else None)
                _gd.render_tanzaku(_src, os.path.join(OUT_DIR, _dr),
                                   _name, headline=_headline,
                                   ribbon=_ribbon, ribbon_size=_ribbon_size,
                                   store_name=store["store_name"], logo_path=_lp, quality=92)
                d["design"] = _dr; ok += 1
                print("  焼き(ぎふや短冊型) %-26s" % d["name"][:26])
            except Exception as e:
                print("  WARN ぎふや短冊型焼き失敗 %s: %s" % (d["name"], e))
        dishes2 = []   # ぎふや型は以降の Remotion 焼きをスキップ
    elif (store.get("feed_style") or "").strip().lower() in ("karasuma", "wamodan"):
        # ── 烏丸型フィード＝鮨処すさび湯(karasuma)と同じ和モダン意匠（墨地＋金罫＋右端に
        #    特大の縦書き地名＋左上に明朝屋号／料理名は下部横書き）。熊の鳥焼など。
        #   karasuma_feed_design の render_tate_k(10=地名特大・明朝／noto serif＝外部フォント不要で堅牢)で
        #   1枚ずつ焼く。屋号/ハンドル/地名は set_brand() で自店に差し替え＝既定の鮨処すさび湯を漏らさない。
        import karasuma_feed_design as _km
        _km.set_brand(brand=store["store_name"], handle=store["handle"],
                      place=(store.get("feed_place") or "四条烏丸"))
        for d in dishes:
            _src = os.path.join(OUT_DIR, d["img"])          # f_<slug>.jpg（4:5生写真）
            _dr = "fd_%s.jpg" % d["slug"]
            _name = d.get("disp") or d["title"]
            try:
                _km.render_tate_k(_src, os.path.join(OUT_DIR, _dr),
                                  _name, d.get("desc") or "", quality=92)
                d["design"] = _dr; ok += 1
                print("  焼き(烏丸型 和モダン) %-24s" % _name[:24])
            except Exception as e:
                print("  WARN 烏丸型焼き失敗 %s: %s" % (_name, e))
        dishes2 = []   # 烏丸型も以降の Remotion 焼きをスキップ
    else:
        used = _assign(dishes)   # 内訳（連続箇所・A/Cを当てた写真の明るさ）は _assign 側で出す
        print("[FEED] デザイン割り当て:", {k.replace("YoshokuFeed", ""): v for k, v in used.items()})

        # バンドルは1回だけ。あとは props を差し替えて全品を焼く（再バンドルしない）。
        entry = "src/index.ts"
        try:
            run("npx remotion bundle --out-dir=out/bundle")
            if os.path.isdir("out/bundle"):
                entry = "out/bundle"
                print("[FEED] バンドル再利用: out/bundle")
        except Exception as e:
            print("[FEED] bundle 失敗（毎回バンドルします）:", e)

        os.makedirs("out", exist_ok=True)
        dishes2 = dishes
    for d in dishes2:
        it = {"src": "nfeed/%s.jpg" % d["slug"], "caption": d["name"], "disp": d["disp"],
              "sub": d["sub"], "desc": d["desc"], "story": "", "cut": ""}
        props = {"storeName": store["store_name"], "handle": store["handle"],
                 "theme": store.get("theme") or "italian", "it": it}
        # ナガグツは左上を店ロゴ画像に（文字ロゴではなく丸ロゴ）。public/nagagutsu_logo.png を使う。
        if ACCOUNT == "nagagutsu":
            props["brandLogo"] = "nagagutsu_logo.png"
        elif brand_logo_file:
            # 借用店・自店ロゴ保有店は自店ロゴを左上に（rail の縦書き表記に加えて）。
            props["brandLogo"] = brand_logo_file
        # GOLD京都ポルタ … サイドレールの縦書きラベルを店名に（既定のNAGAGUTSU表記を上書き）。
        if ACCOUNT == "goldporta":
            props["railLabel"] = "GOLD · KYOTO PORTA"
        # 他店（こまつ原等）… stores.py の表記で上書き。これが無いと既定の
        #   "NAGAGUTSU · MEAT BAR"（サイドレール・E案）/ "MEAT BAR"（屋号下キッカー・A/B/C案）が
        #   そのまま焼かれ、他店ブランドがフィードに混入する。
        if store.get("rail_label"):
            props["railLabel"] = store["rail_label"]
        if store.get("feed_kicker"):
            props["kicker"] = store["feed_kicker"]
        open("out/_feed_props.json", "w", encoding="utf-8").write(
            json.dumps(props, ensure_ascii=False))
        png = "out/nfeed.png"
        if os.path.exists(png):
            os.remove(png)
        try:
            run("npx remotion still %s %s %s --frame 0 --scale 1.0 --timeout 120000 --props=out/_feed_props.json"
                % (entry, d["design_id"], png))
        except Exception as e:
            print("  WARN 焼き失敗 %s (%s): %s" % (d["name"], d["design_id"], e))
            continue
        design_rel = "fd_%s.jpg" % d["slug"]
        Image.open(png).convert("RGB").save(
            os.path.join(OUT_DIR, design_rel), "JPEG", quality=88, optimize=True, progressive=True)
        d["design"] = design_rel
        ok += 1
        print("  焼き %-28s %s" % (d["name"][:28], d["design_id"]))

    items = []
    for d in dishes:
        it = {"img": d["img"], "name": d["name"], "title": d["title"],
              "cap": d["cap"], "tags": d["tags"], "reco": False}
        if d.get("design"):
            it["design"] = d["design"]
            it["design_id"] = d.get("design_id", "")   # ぎふや型(PIL)は design_id を持たない
        items.append(it)
    # ── 店の全カテゴリ写真を収集：確認アプリの写真ピッカー用 photos.json ＋ ②提案のテーマ別
    #    写真（席・個室／宴会）に使う実写真(内観外観/コース)を用意する。─────────────────────────
    #    直下にカテゴリ分けが無い店（フード直置き）は bycat={} ＝従来どおり（席/宴会は作らない）。
    _bycat = {}
    try:
        _bycat = _walk_bycat(drive, root)
    except Exception as _e:
        print("[FEED] カテゴリ収集スキップ:", _e)
    os.makedirs(os.path.join(OUT_DIR, "ph"), exist_ok=True)
    # 「料理」ピッカーは本編の料理写真を使う（二重DLしない）。表示は軽量webp、投稿はフルjpg。
    _photos = {"料理": [{"name": d["name"], "thumb": d["img"].replace(".jpg", ".thumb.webp"),
                        "full": d["img"], "cat": "料理"} for d in dishes]}
    _CAT_PREFIX = {"内観外観": "int", "コース": "course", "ドリンク": "drink"}
    _raw = {}   # cat -> [相対 f_<prefix>_NN.jpg]（カード焼き用の4:5生写真）
    for _cat, _prefix in _CAT_PREFIX.items():
        # 内観外観/コース/ドリンクの写真ピッカー枚数。従来は各12枚上限で「写真が少ない」原因だった。
        # 三条と同様に上限を200へ拡張（実際はDriveにある枚数まで。%02dは最小桁2なので200でも命名破綻なし）。
        for _i, _f in enumerate((_bycat.get(_cat) or [])[:200]):
            try:
                _im = _save_45(_download(drive, _f["id"]), os.path.join(OUT_DIR, "f_%s_%02d.jpg" % (_prefix, _i)))
            except Exception:
                continue
            _th_rel = "ph/%s_%02d.webp" % (_prefix, _i)
            _tim = _im.copy(); _tim.thumbnail((360, 450), Image.LANCZOS)
            _tim.save(os.path.join(OUT_DIR, _th_rel), "WEBP", quality=72, method=6)
            _raw.setdefault(_cat, []).append("f_%s_%02d.jpg" % (_prefix, _i))
            _photos.setdefault(_cat, []).append({"name": _f.get("name", ""), "thumb": _th_rel,
                                                 "full": "f_%s_%02d.jpg" % (_prefix, _i), "cat": _cat})
    with open(os.path.join(OUT_DIR, "photos.json"), "w", encoding="utf-8") as _fp:
        json.dump({"store": ACCOUNT, "cats": _photos}, _fp, ensure_ascii=False, indent=1)
    print("[FEED] photos.json: " + " / ".join("%s=%d" % (k, len(v)) for k, v in _photos.items()))

    # ── ②提案のテーマ別カード：宴会（内観外観＋コース）／席・個室（内観外観）。実写真がある店だけ作る
    #    （フード直置きで内観が無い店は food をそのまま出さない＝席個室に料理が出る事故を防ぐ）。
    _ES = {1: "新年会", 2: "鍋の宴", 3: "歓送迎会", 4: "歓迎会", 5: "初夏の宴", 6: "気軽に一杯",
           7: "暑気払い", 8: "夏の宴", 9: "実りの秋", 10: "秋の宴", 11: "忘年会", 12: "忘年会"}
    _int = _raw.get("内観外観") or []
    _enkai_pool = _int + (_raw.get("コース") or [])
    if _enkai_pool:
        for _m in range(1, 13):
            items.append({"img": _enkai_pool[(_m - 1) % len(_enkai_pool)],
                          "name": "ご宴会・" + _ES[_m], "title": "ご宴会・" + _ES[_m],
                          "cap": "", "tags": "", "reco": False,
                          "theme": "宴会", "month": _m, "enkai": "enkai_%02d" % _m})
    if _int:
        for _k in range(min(6, len(_int))):
            items.append({"img": _int[_k], "name": "席・個室のご案内", "title": "席・個室のご案内",
                          "cap": "", "tags": "", "reco": False, "theme": "席", "seki": "seki_%02d" % _k})
    print("[FEED] テーマ別カード: 宴会%d / 席%d（内観%d・コース%d）" % (
        12 if _enkai_pool else 0, min(6, len(_int)), len(_int), len(_raw.get("コース") or [])))
    feed = {"store": ACCOUNT, "count": len(items), "items": items}
    with open(os.path.join(OUT_DIR, "feed.json"), "w", encoding="utf-8") as fp:
        json.dump(feed, fp, ensure_ascii=False, indent=1)
    print("[FEED] %d品を書き出し（加工済み %d）→ pwa/%s/feed.json" % (len(items), ok, ACCOUNT))

    # 軽量版WebP（thumb 360px / card 960px）。三条もぎふやも持っている。
    # これが無いとアプリのグリッドが原寸JPEGを何十枚も読むことになり、一覧が重くなる。
    # 投稿には原寸JPEGを使うので、投稿画質は落ちない。
    try:
        import make_thumbs
        make_thumbs.main(OUT_DIR)
    except Exception as e:
        print("[FEED] WebP生成スキップ（表示は原寸へフォールバック）:", e)

    # 掃除：feed.json に無い過去メニューの残骸画像(fd_/f_ とwebp)を削除（溜めない）。
    #   ※komatsubara は後段で render.js が fd_ を上書きするが、slug は同一なので現行は残る。
    try:
        import prune_feed
        prune_feed.prune(OUT_DIR)
    except Exception as e:
        print("[FEED] 掃除スキップ:", e)


def _load_overrides():
    """pwa/<dir>/overrides.json（key=fd_<slug> → {name,headline,disp,sub,desc}）。無ければ空。"""
    p = os.path.join(OUT_DIR, "overrides.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _webp_one(jpg):
    base = os.path.splitext(jpg)[0]
    im = Image.open(jpg).convert("RGB")
    for suf, w, q in (("thumb.webp", 360, 72), ("card.webp", 960, 85)):
        im2 = im if im.width <= w else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
        im2.save(base + "." + suf, "WEBP", quality=q, method=6)


def _ensure_nfeed_src(slug):
    """Remotion(staticFile)が読む public/nfeed/<slug>.jpg を、配信済み f_<slug>.jpg から用意。
    f_<slug>.jpg はビルド時に _save_45 で焼いた4:5＝当時の public/nfeed と同一バイトなので、
    再エンコードせず“そのままコピー”する（再圧縮で元写真が微妙に変わる＝全面ドリフトを防ぐ）。"""
    import shutil
    src = os.path.join(OUT_DIR, "f_%s.jpg" % slug)
    if not os.path.exists(src):
        return False
    os.makedirs(PUB_DIR, exist_ok=True)
    shutil.copyfile(src, os.path.join(PUB_DIR, "%s.jpg" % slug))
    return True


def _brandlogo_local():
    """regen 用：ローカルに在るブランドロゴだけ使う（Drive再取得しない）。無ければ None。"""
    if ACCOUNT == "nagagutsu":
        return "nagagutsu_logo.png" if os.path.exists(os.path.join("public", "nagagutsu_logo.png")) else None
    cand = "%s_brandlogo.png" % ACCOUNT
    return cand if os.path.exists(os.path.join("public", cand)) else None


def _regen_creds():
    """regen 時の creds.json を探す（--regen 引数/ cwd の creds.json / GOOGLE_CREDS_B64 の順）。無ければ ''。"""
    for a in sys.argv[1:]:
        if a.lower().endswith(".json") and os.path.exists(a):
            return a
    if os.path.exists("creds.json"):
        return "creds.json"
    if os.environ.get("GOOGLE_CREDS_B64"):
        open("creds.json", "wb").write(base64.b64decode(os.environ["GOOGLE_CREDS_B64"]))
        return "creds.json"
    return ""


def _build_brand_logo_drive():
    """own_logo_id を持つ店のブランドロゴを Drive から焼き直して public/<acct>_brandlogo.png を作る。
    build(main)と同一手順＝本番と同じ左上ロゴを再現（ドリフト防止）。creds/Drive が無ければ None。"""
    if ACCOUNT == "nagagutsu":
        return None   # committed の nagagutsu_logo.png を使う
    store = stores.get_store(ACCOUNT)
    logo_src = store.get("own_logo_id") or (store.get("folders") or {}).get("food") or ""
    if not logo_src:
        return None
    creds = _regen_creds()
    if not creds:
        return None
    try:
        import brand_logo
        import shutil
        drive = _drive(creds)
        _bak = {}
        for _p in ("logo.png", "storelogo_white.png"):
            _pp = os.path.join("public", _p)
            if os.path.exists(_pp):
                _bak[_pp] = _pp + ".feedbak"
                shutil.copyfile(_pp, _bak[_pp])
        try:
            if brand_logo._build_store_logo(drive, logo_src, ACCOUNT):
                _bl = "%s_brandlogo.png" % ACCOUNT
                shutil.copyfile(os.path.join("public", "logo.png"), os.path.join("public", _bl))
                print("[%s][regen] brandLogo 再生成: %s" % (ACCOUNT, _bl))
                return _bl
        finally:
            for _pp, _bk in _bak.items():
                shutil.copyfile(_bk, _pp)
                os.remove(_bk)
    except Exception as e:
        print("[%s][regen] brandLogo 再生成スキップ（ローカル在庫にフォールバック）: %s" % (ACCOUNT, e))
    return None


def regen(only_keys):
    """確認アプリの『文字を直す（作り直す）』。item.design_id があれば Remotion で一枚焼き（本番と同一意匠）、
    無ければ PIL(ぎふや短冊)で作り直す。元写真は配信済み f_<slug>.jpg（Drive不要）。意匠は不変・文字だけ差し替え。"""
    import time
    import importlib
    # 出力先を dir で固定上書き（例：福岡天神 account=gifuyatenjin だが配信は pwa/gifuya）。
    #   アプリの FEEDDIR と stores.py の feed_dir が食い違う店で“実配信dir”へ正しく書くため。
    global OUT_DIR
    _ov = (os.environ.get("REGEN_OUT_DIR") or "").strip()
    if _ov:
        OUT_DIR = _ov
    store = stores.get_store(ACCOUNT)
    _capmod = {"nagagutsu": "nagagutsu_captions", "goldporta": "goldporta_captions",
               "komatsubara": "komatsubara_captions", "kumatori": "kumatori_captions"}.get(ACCOUNT, "genre_captions")
    nc = importlib.import_module(_capmod)
    if _capmod == "genre_captions":
        try:
            nc.configure(store)
        except Exception:
            pass
    name_broken = getattr(nc, "name_broken", None)
    sub_for = getattr(nc, "sub_for", None)
    desc_for = getattr(nc, "desc_for", None)
    catch = getattr(nc, "catch", None)
    # own_logo_id 店は本番と同じ左上ロゴを Drive から焼き直す（無ければローカル在庫→None）。
    brand_logo_file = _build_brand_logo_drive() or _brandlogo_local()
    ov_all = _load_overrides()
    fp = os.path.join(OUT_DIR, "feed.json")
    try:
        feed = json.load(open(fp, encoding="utf-8"))
    except Exception:
        feed = {"items": [], "count": 0}
    by_design = {it.get("design"): it for it in feed.get("items", [])}
    bundle_entry = None
    done = []
    for key in only_keys:
        key = key.strip()
        design = key + ".jpg"
        it = by_design.get(design)
        if not it:
            print("[%s][regen] feed.jsonに無い: %s" % (ACCOUNT, design)); continue
        slug = key[3:] if key.startswith("fd_") else key
        ov = ov_all.get(key) or ov_all.get(design) or {}
        name = (ov.get("name") or it.get("name") or it.get("title") or "").strip()
        did = (it.get("design_id") or "").strip()
        out = os.path.join(OUT_DIR, design)
        try:
            if did:   # ── Remotion 一枚焼き（本番と同一コンポジション）────────────────
                if not _ensure_nfeed_src(slug):
                    print("[%s][regen] 元写真なし: f_%s.jpg" % (ACCOUNT, slug)); continue
                if bundle_entry is None:
                    try:
                        run("npx remotion bundle --out-dir=out/bundle")
                        bundle_entry = "out/bundle" if os.path.isdir("out/bundle") else "src/index.ts"
                    except Exception as e:
                        print("[%s][regen] bundle失敗（src/index.ts直指定）: %s" % (ACCOUNT, e))
                        bundle_entry = "src/index.ts"
                disp = ov.get("disp") or (name_broken(name) if callable(name_broken) else name) or name
                sub = ov.get("sub", ("" if store.get("feed_no_sub") else (sub_for(name) if callable(sub_for) else "")))
                desc = ov.get("desc", (desc_for(name) if callable(desc_for) else ""))
                itp = {"src": "nfeed/%s.jpg" % slug, "caption": name, "disp": disp,
                       "sub": sub, "desc": desc, "story": "", "cut": ""}
                props = {"storeName": store["store_name"], "handle": store["handle"],
                         "theme": store.get("theme") or "italian", "it": itp}
                if ACCOUNT == "nagagutsu" and brand_logo_file:
                    props["brandLogo"] = brand_logo_file
                elif brand_logo_file:
                    props["brandLogo"] = brand_logo_file
                if ACCOUNT == "goldporta":
                    props["railLabel"] = "GOLD · KYOTO PORTA"
                if store.get("rail_label"):
                    props["railLabel"] = store["rail_label"]
                if store.get("feed_kicker"):
                    props["kicker"] = store["feed_kicker"]
                os.makedirs("out", exist_ok=True)
                open("out/_feed_props.json", "w", encoding="utf-8").write(json.dumps(props, ensure_ascii=False))
                png = "out/nfeed_regen.png"
                if os.path.exists(png):
                    os.remove(png)
                run("npx remotion still %s %s %s --frame 0 --scale 1.0 --timeout 120000 --props=out/_feed_props.json"
                    % (bundle_entry, did, png))
                Image.open(png).convert("RGB").save(out, "JPEG", quality=88, optimize=True, progressive=True)
            else:     # ── PIL（ぎふや短冊型 / 烏丸・和モダン型）──────────────────
                src = os.path.join(OUT_DIR, it.get("img") or design.replace("fd_", "f_", 1))
                if not os.path.exists(src):
                    print("[%s][regen] 元写真なし: %s" % (ACCOUNT, src)); continue
                _style = (store.get("feed_style") or "").strip().lower()
                if _style in ("karasuma", "wamodan"):
                    # 烏丸型 和モダン（例：熊の鳥焼）。本番(nagagutsu_feed build)と同じ render_tate_k で焼く。
                    #   屋号/ハンドル/地名は set_brand で自店に差し替え（既定の鮨処すさび湯を漏らさない）。
                    import karasuma_feed_design as _km
                    _km.set_brand(brand=store["store_name"], handle=store["handle"],
                                  place=(store.get("feed_place") or "四条烏丸"))
                    # descはfeed.jsonに保存されない。本番(build)と同じく captions.desc_for(name) で
                    # 決定論的に再生成する（上書きがあればそれを優先）。
                    desc = ov.get("desc", (desc_for(name) if callable(desc_for) else ""))
                    _km.render_tate_k(src, out, name, desc or "", quality=92)
                else:
                    # ぎふや短冊型。左上ブランドは本番と同じ＝own_logo/料理フォルダから焼き直したロゴ画像、
                    #   無ければ屋号テキスト(store_name)。logo_path=None 固定だと本番のロゴが消えてドリフトする。
                    import gifuya_design as gd
                    no_catch = bool(store.get("feed_no_catch"))
                    lead = "" if no_catch else (catch(name).strip() if callable(catch) else "")
                    headline = ov.get("headline") or (((lead + "\n") if lead else "") + name)
                    _lp = (os.path.join("public", brand_logo_file) if brand_logo_file else None)
                    gd.render_tanzaku(src, out, name, headline=headline, ribbon=store.get("feed_ribbon") or "",
                                      ribbon_size=int(store.get("feed_ribbon_size") or 50),
                                      store_name=store["store_name"], logo_path=_lp, quality=92)
        except Exception as e:
            print("[%s][regen] 失敗 %s: %s" % (ACCOUNT, key, e)); continue
        _webp_one(out)
        it.update({"name": name, "title": name, "v": int(time.time())})
        done.append(key)
        print("[%s][regen] rebuilt %s (%s) name=%r" % (ACCOUNT, key, did or "PIL", name))
    feed["count"] = len(feed.get("items", []))
    with open(fp, "w", encoding="utf-8") as fh:
        json.dump(feed, fh, ensure_ascii=False, indent=1)
    print("[%s][regen] %d枚 作り直し -> %s" % (ACCOUNT, len(done), OUT_DIR))
    return done


if __name__ == "__main__":
    _a = [x for x in sys.argv[1:] if x.strip()]
    if _a and _a[0] == "--regen":
        keys = [k for a in _a[1:] for k in a.split(",") if k.strip()]
        regen(keys)
    else:
        main()

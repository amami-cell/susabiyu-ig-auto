# -*- coding: utf-8 -*-
"""業態別・共通キャプション体系（専用captionを持たない店の受け皿）。

背景：従来これらの店は nagagutsu_captions（イタリアン肉バル＝ワイン/肉/MEAT BAR/梅田住所）に
  フォールバックしており、寿司・中華・東北・カフェ・フレンチ・串かつ等に業態違いの文言が
  焼き込まれていた（例：寿司で「赤ワインと豪快に」、カフェで「MEAT BAR」、横浜店の投稿に梅田の住所）。
  本モジュールは店の業態(genre)に応じた一言(desc)・英語サブ(sub)・ブランド一言(catch)・
  投稿本文(post)・ハッシュタグ・店舗フッターを生成し、業態違いの漏れを無くす。

使い方：nagagutsu_feed.py が専用captionを持たない店で import し、configure(store) を1回呼ぶ。
  以後 desc_for/name_broken/sub_for/story_for/catch/caption_for/post_caption は
  その店の業態・実データ（店舗受付シート）で応答する。

店舗データ(STORE_INFO)は店舗受付シート「入力用」の実データ（住所・営業時間・電話・定休・タグ）。
  変更時はシートに合わせて更新する。
"""
import re

# ── 業態→トーン ───────────────────────────────────────────
# desc 既定（料理名がキーワード表に当たらない時）。業態の空気に合わせる。ワインはフレンチのみ。
_GENRE = {
    "sushi": {
        "sub": "SUSHI", "emoji": "🍣",
        "desc": ["握りたてを、ひと貫ずつ。", "旬のネタを、気軽に一貫。", "赤酢のシャリで、さっぱりと。", "今日のいいネタ、入ってます。"],
        "catch": ["回らないのに、この価格。", "気軽に、本格寿司を。", "毎日通える寿司酒場。"],
        "opener": ["こんばんは、{name}です。", "本日もいいネタ、揃っています。"],
        "closer": ["握りたてを、ぜひ店先で。", "ご予約はお早めに、お待ちしています。"],
    },
    "chinese": {
        "sub": "CHINESE", "emoji": "🥟",
        "desc": ["できたてアツアツ、ひと皿。", "町中華の、ほっとする旨さ。", "ビールが進む、本格中華。", "手づくりの点心、どうぞ。"],
        "catch": ["手包み点心、できたてを。", "気軽に、本格中華を。", "今日は中華で、一杯。"],
        "opener": ["こんばんは、{name}です。", "点心、できたてです。"],
        "closer": ["アツアツを、ぜひ店先で。", "ご予約はお早めに、お待ちしています。"],
    },
    "tohoku": {
        "sub": "TOHOKU", "emoji": "🍶",
        "desc": ["東北の味を、ひと皿で。", "お酒に合う、郷土の味。", "あつあつを、ふうふう。", "北国の恵み、召し上がれ。"],
        "catch": ["東北料理と、いい一杯を。", "今夜は、郷土の味で。", "完全個室で、ゆっくりと。"],
        "opener": ["こんばんは、{name}です。", "今夜は東北の味、いかがですか。"],
        "closer": ["郷土の味を、ぜひ店先で。", "ご予約はお早めに、お待ちしています。"],
    },
    "cafe": {
        "sub": "SWEETS", "emoji": "☕",
        "desc": ["ひと口で、しあわせ。", "甘いひととき、どうぞ。", "見た目も味も、ごほうびに。", "季節の味を、デザートで。"],
        "catch": ["季節のパフェと、自家製ジェラート。", "甘いひとときを、ごほうびに。", "見て、食べて、うれしい。"],
        "opener": ["こんにちは、{name}です。", "今日のごほうび、いかがですか。"],
        "closer": ["甘いひとときを、ぜひ店先で。", "お気軽にお立ち寄りください。"],
    },
    "french": {
        "sub": "BISTRO", "emoji": "🍷",
        "desc": ["ワインと一緒に、気軽に。", "酒場価格で、本格フレンチ。", "ひと皿ずつ、つまんで。", "今日の一皿、グラスを傾けて。"],
        "catch": ["本格フレンチを、酒場価格で。", "肉・魚・ワインを気軽に。", "今夜は、フレンチ酒場で。"],
        "opener": ["こんばんは、{name}です。", "本日のおすすめ、揃っています。"],
        "closer": ["グラス片手に、ぜひ店先で。", "ご予約はお早めに、お待ちしています。"],
    },
    "kushikatsu": {
        "sub": "KUSHIKATSU", "emoji": "🍢",
        "desc": ["揚げたてサクッと、ソースで。", "染みた出汁を、ふうふう。", "串でつまんで、もう一杯。", "下町の味、気軽に。"],
        "catch": ["串かつと煮込み、下町の酒場。", "安くて、旨い。まずは一杯。", "気軽に、もう一本。"],
        "opener": ["こんばんは、{name}です。", "揚げたて、いきます。"],
        "closer": ["揚げたてを、ぜひ店先で。", "ご予約はお早めに、お待ちしています。"],
    },
    "izakaya": {
        "sub": "IZAKAYA", "emoji": "🏮",
        "desc": ["つまんで、もう一杯。", "気軽に一杯、しっかり一膳。", "今日のあて、これ。", "肩肘張らず、うまいもんを。"],
        "catch": ["安い、旨い、気軽に一杯。", "今日のあては、これ。", "肩肘張らず、うまいもんを。"],
        "opener": ["こんばんは、{name}です。", "今日のあて、揃っています。"],
        "closer": ["うまいもん、ぜひ店先で。", "ご予約はお早めに、お待ちしています。"],
    },
}

# ── 料理名キーワード→一言（業態横断・ワインはフレンチ品のみ）──────────────
_DESC_TABLE = [
    # 「巻き」単体は だし巻き/出汁巻き(卵焼き)・春巻き まで誤判定するので使わない。寿司の巻物は具体語で。
    (("寿司", "握り", "鮨", "軍艦", "手毬", "手巻", "海苔巻", "細巻", "太巻", "鉄火巻", "巻き寿司"), "握りたてを、ひと貫ずつ。"),
    (("刺", "造り", "海鮮", "なめろう", "たたき", "お造り"), "鮮度で、勝負。"),
    (("唐揚", "から揚", "竜田", "揚げ", "フライ", "天ぷら", "天麩羅", "串かつ", "串カツ"), "揚げたてが、ごちそう。"),
    (("焼き鳥", "焼鳥", "串焼", "もも", "せせり", "ねぎま", "つくね焼"), "炭火で、香ばしく。"),
    (("鍋", "すき", "もつ鍋", "てっちり", "ちり", "きりたんぽ鍋"), "あつあつを、囲んで。"),
    (("煮込", "おでん", "どて", "どぶ漬", "もつ煮"), "じっくり煮込んだ、深い味。"),
    (("パフェ", "ジェラート", "ケーキ", "スイーツ", "ソフト", "フロート", "ショコラ", "プリン", "サンデー"), "甘いひととき、どうぞ。"),
    (("パスタ", "ピザ", "ピッツァ", "生ハム", "チーズ", "アヒージョ", "リゾット"), "ワインと一緒に、気軽に。"),
    (("定食", "ごはん", "丼", "飯", "麺", "うどん", "そば", "素麺", "雑炊", "〆", "締め"), "ごはんが進む、一膳。"),
    (("サラダ", "野菜", "小鉢", "おばんざい", "ポテサラ", "ポテトサラダ"), "箸休めに、ちょうどいい。"),
    (("餃子", "小籠包", "点心", "焼売", "シウマイ", "春巻", "麻婆", "炒"), "できたてアツアツ、ひと皿。"),
]

# ── 店舗データ（店舗受付シート「入力用」の実データ）──────────────────────
# account -> genre / area(見出し用) / address / hours / phone / closed / tags(シートX列)
STORE_INFO = {
    "sannomiya": dict(genre="sushi", area="兵庫・三宮",
        address="兵庫県神戸市中央区北長狭通2-2-1",
        hours="月〜木・日・祝 11:30〜23:00／金・土・祝前 11:30〜翌2:00",
        phone="078-325-1900", closed="無休",
        tags="#すさび湯 #すさび湯三宮店 #三宮グルメ #神戸グルメ #三宮寿司 #大衆寿司酒場 #三宮居酒屋"),
    "taishusushi": dict(genre="sushi", area="大阪・梅田（東通り）",
        address="大阪府大阪市北区小松原町5-5（梅田東通り商店街）",
        hours="11:30〜翌2:00（L.O.翌1:00）",
        phone="06-6131-2445", closed="無休",
        tags="#すさび湯 #すさび湯梅田 #梅田グルメ #梅田寿司 #大阪グルメ #寿司酒場 #梅田居酒屋"),
    "hiyoko": dict(genre="chinese", area="大阪・梅田（堂山町）",
        address="大阪府大阪市北区堂山町8-10",
        hours="月〜金・祝前 11:30〜23:00／土・日・祝 12:00〜23:00（L.O.22:30）",
        phone="06-6365-0840", closed="無休",
        tags="#ひよこ飯店 #梅田グルメ #堂山グルメ #大阪グルメ #中華 #小籠包 #梅田中華"),
    "ndanda": dict(genre="tohoku", area="東京・新宿三丁目",
        address="東京都新宿区新宿3-6-11 庄助ビル2F",
        hours="月〜木・日・祝 11:30〜23:30（L.O.22:30）／金・土・祝前 11:30〜翌5:00（L.O.4:00）",
        phone="03-5362-0840", closed="無休",
        tags="#んだんだ #新宿グルメ #新宿三丁目 #東京グルメ #東北料理 #新宿居酒屋 #完全個室"),
    "lucua": dict(genre="cafe", area="大阪・梅田（ルクアイーレ）",
        address="大阪府大阪市北区梅田3-1-3 PACEルクアイーレ4F",
        hours="10:30〜20:30（L.O.20:00）※施設に準ずる",
        phone="06-4796-7260", closed="不定休（施設に準ずる）",
        tags="#LARGO #ラルゴ #ルクアイーレ #梅田グルメ #大阪スイーツ #パフェ #ジェラート"),
    "kadoma": dict(genre="cafe", area="大阪・門真（ららぽーと門真）",
        address="大阪府門真市松生町1-11 三井ショッピングパーク ららぽーと門真 2F",
        hours="10:00〜21:00（L.O.20:00）※施設に準ずる",
        phone="06-6991-8333", closed="施設に準ずる",
        tags="#PARLOURラルゴ #ラルゴ #ららぽーと門真 #門真グルメ #大阪スイーツ #純喫茶 #パフェ"),
    "gold": dict(genre="french", area="大阪・梅田（堂山町）",
        address="大阪府大阪市北区堂山町4-16",
        hours="月〜木 16:00〜翌1:00／金・祝前 16:00〜翌4:00／土 12:00〜翌4:00／日・祝 12:00〜翌1:00",
        phone="06-6131-1607", closed="無休",
        tags="#フレンチ酒場GOLD #GOLD梅田店 #梅田グルメ #堂山グルメ #大阪グルメ #フレンチ #梅田ディナー"),
    "goldohatsu": dict(genre="french", area="大阪・梅田（お初天神）",
        address="大阪府大阪市北区曾根崎2-14-15",
        hours="12:00〜23:00（L.O.22:00）",
        phone="06-6809-7408", closed="無休",
        tags="#フレンチ酒場GOLD #GOLDお初天神店 #お初天神 #梅田グルメ #大阪グルメ #フレンチ #ビストロ"),
    "goldyokohama": dict(genre="french", area="神奈川・横浜（ジョイナス）",
        address="神奈川県横浜市西区南幸1-5-1 相鉄ジョイナス B1F",
        hours="月〜金 11:00〜15:00／15:00〜23:00（L.O.22:00）／土・日・祝 11:00〜14:00／14:00〜23:00（L.O.22:00）",
        phone="045-900-0271", closed="無休（施設に準ずる）",
        tags="#フレンチ酒場GOLD #GOLD横浜店 #横浜グルメ #横浜駅 #ジョイナス #フレンチ #横浜ディナー"),
    "tanukiya": dict(genre="kushikatsu", area="大阪・梅田（曾根崎）",
        address="大阪府大阪市北区曾根崎2-10-14",
        hours="月〜金・祝前 11:30〜翌2:00／土・日・祝 12:00〜翌2:00（L.O.1:00）",
        phone="06-6131-0666", closed="無休",
        tags="#味のたぬきや #梅田グルメ #曽根崎グルメ #大阪グルメ #串カツ #おでん #梅田居酒屋"),
    "gifuya": dict(genre="kushikatsu", area="大阪・天満橋",
        address="大阪府大阪市中央区天満橋京町1-1 パナンテ京阪天満橋",
        hours="月〜金 11:00〜23:30／土・日・祝 11:00〜23:00（L.O.22:30）",
        phone="06-6360-4284", closed="無休",
        tags="#ぎふや #ぎふや天満橋店 #天満橋グルメ #大阪グルメ #串かつ #大衆酒場 #天満橋居酒屋"),
    "taidai": dict(genre="izakaya", area="大阪・梅田（東通り）",
        address="大阪府大阪市北区小松原町4-5",
        hours="月〜金 11:30〜翌2:00／土・日・祝 12:00〜翌2:00（L.O.1:30）",
        phone="06-4400-5750", closed="無休",
        tags="#料理と酒たいだい #梅田グルメ #東通り商店街 #大阪グルメ #大衆酒場 #梅田居酒屋 #日本酒"),
    "chachan": dict(genre="izakaya", area="大阪・梅田（東通り）",
        address="大阪府大阪市北区小松原町1-16 新秀貨ビル",
        hours="12:00〜翌5:00（L.O.4:00）",
        phone="06-6131-3298", closed="無休",
        tags="#ちゃーちゃん #梅田グルメ #東通り商店街 #大阪グルメ #大衆居酒屋 #梅田居酒屋 #コスパ居酒屋"),
    # ── 追加（店舗受付シート実データでフルフッター化）──────────────
    "temmabashi": dict(genre="sushi", area="大阪・天満橋",
        address="大阪府大阪市中央区天満橋京町1-1 パナンテ京阪天満橋",
        hours="11:00〜23:30（L.O.22:30）／ランチ11:00〜15:00",
        phone="06-4397-4336", closed="無休",
        tags="#すさび湯 #すさび湯天満橋店 #天満橋グルメ #天満橋寿司 #大阪グルメ #寿司酒場 #天満橋居酒屋"),
    "kabukicho": dict(genre="sushi", area="東京・歌舞伎町",
        address="東京都新宿区歌舞伎町1-6-6 橋本ビル",
        hours="24時間営業",
        phone="03-6822-6100", closed="無休",
        tags="#すさび湯 #すさび湯歌舞伎町店 #歌舞伎町グルメ #新宿グルメ #新宿寿司 #寿司酒場 #歌舞伎町居酒屋"),
    "shinjuku": dict(genre="sushi", area="東京・新宿東口",
        address="東京都新宿区新宿3-24-8 モアセンタービル1F〜5F",
        hours="24時間営業",
        phone="03-5341-4574", closed="無休",
        tags="#すさび湯 #すさび湯新宿東口店 #新宿グルメ #新宿寿司 #新宿居酒屋 #寿司酒場 #東京グルメ"),
    "arata": dict(genre="izakaya", area="大阪・梅田（堂山町）",
        address="大阪府大阪市北区堂山町6-5 ペンギンスクエアビル1F",
        hours="月〜金 17:00〜翌5:00／土・日・祝 12:00〜翌5:00（L.O.4:00）",
        phone="06-6131-2111", closed="無休",
        tags="#ARATA #アラタ #梅田グルメ #堂山グルメ #大阪グルメ #ダイニングバー #梅田ディナー"),
    "umami": dict(genre="izakaya", area="大阪・中崎町",
        address="大阪府大阪市北区中崎西2-4-25",
        hours="11:30〜23:00（L.O.22:00）※ランチ12:00〜15:00/カフェ15:00〜17:00/ディナー17:00〜23:00",
        phone="06-4256-6982", closed="不定休（1/1休）",
        tags="#CRAFTMANUMAMI #クラフトマンウマミ #中崎町グルメ #梅田グルメ #大阪グルメ #クラフトビール #石窯ピザ"),
    "gifuyatenjin": dict(genre="kushikatsu", area="福岡・天神",
        address="福岡県福岡市中央区天神1-10-10 天神ビジネスセンターⅡ B2F「イナチカ」",
        hours="11:00〜23:00",
        phone="092-406-8613", closed="無休（施設に準ずる）",
        tags="#ぎふや #ぎふや福岡天神店 #大衆酒場 #天神グルメ #福岡グルメ #天神居酒屋 #串かつ"),
}

# 業態の明示マップ。STORE_INFO（住所まで確定）に無い非専用店でも、業態(sub/トーン)だけは
# ここで正しく解決する。住所データが未確定の店は軽フッター（店名＋エリア＋ハンドル）に落ちる。
GENRE_BY_ACCOUNT = {
    # 寿司・すさび湯系
    "sannomiya": "sushi", "taishusushi": "sushi", "karasuma": "sushi",
    "temmabashi": "sushi", "kabukicho": "sushi", "shinjuku": "sushi",
    # 中華 / 東北
    "hiyoko": "chinese", "ndanda": "tohoku",
    # カフェ・スイーツ
    "lucua": "cafe", "kadoma": "cafe",
    # フレンチ酒場GOLD
    "gold": "french", "goldohatsu": "french", "goldyokohama": "french",
    # 串かつ
    "tanukiya": "kushikatsu", "gifuya": "kushikatsu", "gifuyatenjin": "kushikatsu",
    # 大衆居酒屋・酒場
    "taidai": "izakaya", "chachan": "izakaya", "arata": "izakaya", "umami": "izakaya",
}

# 現在の店コンテキスト（configure で設定）。未設定時は居酒屋トーン・フッター無し。
_CUR = {"account": "", "genre": "izakaya", "store_name": "", "handle": "", "area": "", "info": None}


def configure(store):
    """店の業態・実データを設定。nagagutsu_feed が専用captionを持たない店で呼ぶ。"""
    acct = (store or {}).get("account", "")
    info = STORE_INFO.get(acct)
    genre = GENRE_BY_ACCOUNT.get(acct) or (info or {}).get("genre") or "izakaya"
    _CUR.update({
        "account": acct, "genre": genre,
        "store_name": (store or {}).get("store_name", ""),
        "handle": (store or {}).get("handle", ""),
        "area": (info or {}).get("area") or (store or {}).get("region", ""),
        "info": info,
    })


def _g():
    return _GENRE.get(_CUR["genre"], _GENRE["izakaya"])


def clean(name):
    return re.sub(r"\s+", " ", re.sub(r"[_＿]", " ", str(name or ""))).strip()


def _norm(name):
    s = clean(name)
    s = re.sub(r"[ 　\s]", "", s)
    s = re.sub(r"[【】〔〕\[\]（）()｜|・「」『』〈〉《》]", "", s)
    return s.strip()


def _seed(name):
    d = _norm(name)
    return sum(ord(c) for c in d) if d else 0


def _pick(pool, seed):
    return pool[seed % len(pool)] if pool else ""


def desc_for(name):
    d = _norm(name)
    for keys, txt in _DESC_TABLE:
        if any(_norm(k) in d for k in keys):
            # ワイン表現はフレンチ業態のみ。非フレンチ店が借用写真でパスタ/ピザ/生ハム等を
            # 含んでも「ワイン」を混入させない（寿司・中華・カフェ・居酒屋・串かつ等）。
            if "ワイン" in txt and _CUR.get("genre") != "french":
                return "できたて、ひと皿どうぞ。"
            return txt
    return _pick(_g()["desc"], _seed(name))


def name_broken(name):
    return clean(name)


def sub_for(name):
    return _g().get("sub", "")


def catch(name=""):
    return _pick(_g()["catch"], _seed(name))


def story_for(name):
    # ストーリーの短句は desc と同系統で十分（業態トーン）。
    return _pick(_g()["desc"], _seed(name) // 2 + 1)


def _area_clean(area):
    # エリア内の丸カッコは中点に畳んでフッターの入れ子カッコを防ぐ（例: 大阪・梅田（堂山町）→大阪・梅田・堂山町）。
    a = str(area or "")
    for ch in "（(":
        a = a.replace(ch, "・")
    for ch in "）)":
        a = a.replace(ch, "")
    return a.strip("・ ").strip()


def _footer():
    info = _CUR.get("info")
    name = _CUR.get("store_name") or ""
    area = _area_clean(_CUR.get("area") or "")
    handle = _CUR.get("handle") or ""
    emoji = _g().get("emoji", "🏮")
    if not info:
        # 実データ未登録＝エリア＋ハンドルの軽いフッター（誤記しない）。
        head = "%s %s（%s）" % (emoji, name, area) if area else "%s %s" % (emoji, name)
        return "\n".join([head, "📷 %s｜ご予約はプロフィールのリンクから" % handle])
    lines = ["%s %s（%s）" % (emoji, name, area)]
    if info.get("address"):
        lines.append("📍 " + info["address"])
    if info.get("hours"):
        lines.append("🕒 " + info["hours"])
    if info.get("phone"):
        tel = "☎ " + info["phone"]
        if info.get("closed"):
            tel += "（%s）" % _area_clean(info["closed"])
        lines.append(tel)
    lines.append("📷 %s｜ご予約はプロフィールのリンクから" % handle)
    return "\n".join(lines)


def _tags(names):
    out = []
    info = _CUR.get("info") or {}
    for s in (info.get("tags") or "").split():
        if s and s not in out:
            out.append(s)
    return out[:30]


def caption_for(name, lunch=False):
    g = _g()
    return {
        "title": name_broken(name) or clean(name),
        "story": story_for(name),
        "cap": desc_for(name),
        "post": post_caption([name]),
        "tags": " ".join(_tags([name])),
    }


def post_caption(names, handle=""):
    names = [str(n).strip() for n in (names or []) if str(n).strip()]
    if not names:
        return ""
    lead = names[0]
    s = _seed(lead)
    g = _g()
    nm = (name_broken(lead) or clean(lead)).rstrip("。、")
    opener = _pick(g["opener"], s).replace("{name}", _CUR.get("store_name") or "当店")
    dsc = desc_for(lead).strip()
    body = ("本日は、%s。\n%s" % (nm, dsc)) if dsc else ("本日は、%s。" % nm)
    closer = _pick(g["closer"], s // 2)
    head = "\n\n".join([p for p in (opener, body, closer) if p])
    tags = _tags(names)
    return "\n\n".join([head, _footer(), " ".join(tags)])


if __name__ == "__main__":
    import sys
    # 動作確認：各業態の代表店で desc/sub/catch/post を出す。
    class _S(dict):
        pass
    samples = [
        ({"account": "sannomiya", "store_name": "すさび湯 三宮店", "handle": "@susabiyu_sannomiya", "region": "兵庫・三宮"},
         ["肉寿司", "なめろう", "天ぷら盛り合わせ"]),
        ({"account": "hiyoko", "store_name": "ひよこ飯店", "handle": "@hiyoko", "region": "梅田・堂山町"},
         ["麻婆豆腐", "手包み小籠包", "蛋餅"]),
        ({"account": "lucua", "store_name": "LARGO ルクアイーレ店", "handle": "@largo_lucua", "region": "梅田・ルクア"},
         ["苺とピスタチオのパフェ", "ジェラートサンデー"]),
        ({"account": "goldyokohama", "store_name": "フレンチ酒場GOLD横浜ジョイナス", "handle": "@gold_yokohama", "region": "横浜"},
         ["極薄生ハム", "渡り蟹のビスクパスタ"]),
        ({"account": "ndanda", "store_name": "んだんだ", "handle": "@ndanda", "region": "東京・新宿"},
         ["きりたんぽ焼き", "厚切り牛タン"]),
    ]
    for st, dishes in samples:
        configure(st)
        print("="*10, st["store_name"], "(%s)" % _CUR["genre"], "="*10)
        for dsh in dishes:
            print("   %-16s desc=%-22s sub=%s" % (dsh, repr(desc_for(dsh)), repr(sub_for(dsh))))
        print("   catch:", repr(catch(dishes[0])))
        print(post_caption([dishes[0]]))
        print()

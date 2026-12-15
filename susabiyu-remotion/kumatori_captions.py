# -*- coding: utf-8 -*-
"""熊の鳥焼（大阪・梅田／堂山町・薪と炭の焼き鳥）：料理テキスト生成。

トーン：薪と炭の香ばしさ。元気すぎず、鶏と薪火の旨さを静かに推す。
  ・カードに焼く desc は“食欲をそそる短い一文”（絵文字・ハッシュタグ・予約導線は入れない）。
  ・post_caption は投稿本文（挨拶→料理の魅力→締め→店舗フッター→ハッシュタグ）。
  ・英語サブ(MEAT BAR等)は出さない＝和モダン意匠に合わせる。
  ・意匠は烏丸型(和モダン)を流用するが、店は実在の大阪・梅田(堂山町16-13)＝住所/地名は梅田で統一。

住所・営業時間は店舗受付シート（入力用「熊の鳥焼」行）の実データを FOOTER に記載。
nagagutsu_feed.py（STORE_ACCOUNT="kumatori"）が
  desc_for / name_broken / sub_for / story_for / catch / caption_for / post_caption を呼ぶ。
"""
import re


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


# ── 料理ごとの一言（カードに焼く desc・炭火焼鶏トーン）──────────────
_DISH_DESC = {
    "とろろ素麺": "つるりと喉ごし、箸休めの一品。",
    "鶏の照り焼き": "甘辛だれを炭火で、香ばしく。",
    "鶏の照り焼き定食": "照り焼きで、しっかり一膳。",
    "鶏すき焼き": "鶏の旨みを、割り下でじっくり。",
    "鶏すき小鉢": "溶き卵にくぐらせて、まろやかに。",
    "鶏つくねハンバーグ": "肉汁あふれる、自家製つくね。",
    "つくねハンバーグ定食": "つくねで、がっつり一膳。",
    "鶏南蛮（タルタル）": "揚げたてに、タルタルをたっぷり。",
    "鶏唐揚げ定食": "ジューシーな唐揚げを、定食で。",
    "鶏の生姜焼き": "生姜を効かせて、ごはんが進む。",
    "手羽先の唐揚げ": "手でつかんで、かぶりつく。",
    "自家製ポテトサラダ": "やさしい口どけ、箸休めに。",
    "ポテトサラダ盛り": "みんなで、取り分けて。",
    "鶏とアボカド": "まろやかアボカドで、もう一杯。",
    "鶏とニラ炒め": "香ばしさとスタミナを、一皿に。",
    "鶏もも焼": "炭火で、皮はぱりっと中はジューシー。",
    "鶏むね焼": "しっとり焼き上げた、やさしい旨み。",
    "鶏せせり焼": "弾む歯ごたえ、炭火のごちそう。",
}
# 集合写真（名前自体がキャッチコピー）は desc を空に＝二重コピーを避ける。
_CATCH_NAMES = {
    "炭火で、香ばしく。", "炭火の鶏を、心ゆくまで。", "鶏づくしの贅沢盛り。",
    "仲間と、鶏を囲んで。", "鶏づくし、勢ぞろい。", "今日は鶏で一献。",
}
# キーワード・フォールバック（手書きに無い品）。
_DESC_TABLE = [
    (("もも", "むね", "せせり", "ねぎま", "つくね焼", "串", "焼き鳥", "焼鳥", "炭火"), "炭火でじっくり、香ばしく焼き上げて。"),
    (("唐揚", "から揚", "竜田", "揚げ", "天ぷら", "フライ"), "揚げたてが、いちばんのごちそう。"),
    (("刺", "たたき", "造り"), "鶏の鮮度を、そのままひと皿。"),
    (("定食", "ごはん", "丼", "飯", "麺", "素麺"), "ごはんが進む、満足の一膳。"),
    (("サラダ", "野菜", "小鉢", "アボカド"), "箸休めに、ちょうどいい。"),
    (("鍋", "すき", "炒め"), "あつあつを、囲んで。"),
]
_DEFAULT_DESC = ["薪と炭の香り、梅田・堂山町で。", "鶏の旨みを、じっくりと。", "今日は鶏で、一献。"]

_DISH_DESC_N = None


def desc_for(name):
    global _DISH_DESC_N
    if _DISH_DESC_N is None:
        _DISH_DESC_N = {_norm(k): v for k, v in _DISH_DESC.items()}
    if clean(name) in _CATCH_NAMES:
        return ""   # 名前自体がキャッチ＝下の一言は出さない
    d = _norm(name)
    if d in _DISH_DESC_N:
        return _DISH_DESC_N[d]
    for keys, txt in _DESC_TABLE:
        if any(_norm(k) in d for k in keys):
            return txt
    return _pick(_DEFAULT_DESC, _seed(name))


def name_broken(name):
    """表示用の料理名。改行は描画側の自動フィットに任せる。"""
    return clean(name)


def sub_for(name):
    return ""   # 和モダン意匠＝英語サブ(MEAT BAR等)は出さない


def catch(name=""):
    """フィードに小さく添えるブランドの一言（料理名とは別軸の世界観コピー）。"""
    pool = ["薪と炭の、焼き鳥を。", "梅田・堂山町、鶏と薪火。", "香ばしさに、乾杯。"]
    return _pick(pool, _seed(name))


# ── 動画/ストーリーに焼く短句 ─────────────────────────────
_STORY_POOLS = [
    (("もも", "むね", "せせり", "焼き鳥", "焼鳥", "炭火", "ねぎま"),
     ["炭火で、香ばしく。", "今日は鶏で、一献。", "炭火の一本、どうぞ。"]),
    (("唐揚", "から揚", "揚げ", "天ぷら"),
     ["揚げたてを、さくっと。", "できたてが、ごちそう。"]),
    (("定食", "ごはん", "丼", "麺", "素麺"),
     ["しっかり一膳、どうぞ。", "ごはんが、進みます。"]),
]
_STORY_DEFAULT = ["炭火の鶏を、心ゆくまで。", "今日は鶏で、一杯。", "四条烏丸で、香ばしく。"]


def story_for(name):
    d = clean(name)
    pool = _STORY_DEFAULT
    for keys, p in _STORY_POOLS:
        if any(k in d for k in keys):
            pool = p
            break
    return _pick(pool, _seed(name))


# ── 投稿本文 ───────────────────────────────────────────
_OPENERS = [
    "こんばんは、熊の鳥焼です。",
    "薪と炭の鶏、焼き上がっています。",
    "梅田・堂山町、熊の鳥焼です。",
]
_CLOSERS = [
    "薪火の香りを、ぜひ店先で。",
    "ご予約はお早めに、お待ちしています。",
    "今日は鶏で、一献いかがですか。",
]
# 店舗受付シート（入力用「熊の鳥焼」行）の実データ。
FOOTER = "\n".join([
    "🐓 薪と炭の焼き鳥 熊の鳥焼（大阪・梅田／堂山町）",
    "📍 大阪府大阪市北区堂山町16-13 MDビルⅡ 1F",
    "🕒 月〜金・祝前 17:00〜23:00／土日祝 12:00〜23:00（L.O.22:00）",
    "☎ 06-6131-1786（無休）",
    "📷 @kuma_toriyaki｜ご予約はプロフィールのリンクから",
])
BASE_TAGS = "#熊の鳥焼 #焼き鳥"
POI_TAGS = ("#梅田グルメ #堂山グルメ #中崎町グルメ #大阪グルメ #梅田ディナー #焼き鳥 "
            "#炭火焼き #薪火 #鶏料理 #梅田焼き鳥 #梅田居酒屋 #梅田飲み")


def _dish_tags(name):
    d = clean(name)
    out = []
    rules = [
        (("もも", "むね", "せせり", "ねぎま", "焼き鳥", "焼鳥", "串"), "#焼き鳥 #炭火焼き"),
        (("唐揚", "から揚", "竜田", "揚げ"), "#唐揚げ #鶏唐揚げ"),
        (("つくね", "ハンバーグ"), "#つくね"),
        (("定食", "ごはん", "丼"), "#定食 #ランチ"),
        (("すき", "鍋"), "#鶏すき #鍋"),
    ]
    for keys, tags in rules:
        if any(k in d for k in keys):
            for t in tags.split():
                if t not in out:
                    out.append(t)
    return out


def caption_for(name, lunch=False):
    """フィード生成(nagagutsu_feed.py)が料理ごとに呼ぶ統合ヘルパー。"""
    d = clean(name)
    tags = []
    for t in _dish_tags(name):
        if t not in tags:
            tags.append(t)
    for t in ("#居酒屋 " + BASE_TAGS + " " + POI_TAGS).split():
        if t and t not in tags:
            tags.append(t)
    return {
        "title": name_broken(name) or d,
        "story": story_for(name),
        "cap": desc_for(name),
        "post": post_caption([name]),
        "tags": " ".join(tags[:30]),
    }


def post_caption(names, handle=""):
    names = [str(n).strip() for n in (names or []) if str(n).strip()]
    if not names:
        return ""
    lead = names[0]
    s = _seed(lead)
    nm = (name_broken(lead) or clean(lead)).rstrip("。、")   # 名前自体がキャッチ(末尾。)の時の二重句点を防ぐ
    opener = _pick(_OPENERS, s)
    dsc = desc_for(lead).strip()
    body = ("本日は、%s。\n%s" % (nm, dsc)) if dsc else ("本日は、%s。" % nm)
    closer = _pick(_CLOSERS, s // 2)
    head = "\n\n".join([p for p in (opener, body, closer) if p])
    tags = []
    for n in names:
        for t in _dish_tags(n):
            if t not in tags:
                tags.append(t)
    for t in ("#居酒屋 " + BASE_TAGS + " " + POI_TAGS).split():
        if t and t not in tags:
            tags.append(t)
    return "\n\n".join([head, FOOTER, " ".join(tags[:30])])


if __name__ == "__main__":
    import sys
    ns = sys.argv[1:] or ["とろろ素麺", "鶏もも焼", "手羽先の唐揚げ", "炭火で、香ばしく。", "鶏唐揚げ定食"]
    for n in ns:
        print("=" * 8, n, "=" * 8)
        print("story:", story_for(n), "| sub:", repr(sub_for(n)), "| desc:", repr(desc_for(n)))
        print(post_caption([n]))
        print()

# -*- coding: utf-8 -*-
"""drive-sync で取り込んだ生写真のファイル名を、料理名として使えるよう正規化する共通ヘルパー。

背景（恒久バグの根治）:
  drive-sync は共有ドライブの新着写真を各店フォルダへ `sd_<key>_<元ファイル名>` という
  名前でコピーする（例: sd_komatsu2_021 / sd_nagagutsu_DSC_0055 / sd_gold_104）。
  一方、各店の feed/おすすめ/お品書き生成は「ファイル名＝料理名」として扱う運用のため、
  この sd_ 連番名がそのまま料理名・キャプション（「本日は、sd komatsu2 021。」）・
  ストーリーの札ラベルに露出してしまっていた（全店規模の事故）。

方針:
  1) 先頭の `sd_<key>_`（sync マーカー＋店キー）を剥がして元の名前を復元する。
  2) 復元後が「連番 / DSC_1234 / 261020_096」等の“料理名でないトークン”なら、
     これは料理名の無い生写真＝名前付きカードにしてはいけないので空文字を返す
     （呼び出し側で continue=除外する）。
  3) 復元後が実際の料理名（例: 牛ハラミステーキ）ならその名前を返す＝将来オーナーが
     料理名でアップした写真は sync 経由でも正しく料理名で出る。

  非 sync のファイル名はほぼ素通し（プレフィックスが無ければ元のまま）。ただし元から
  連番だけのファイル（001.jpg 等）も“料理名なし”として除外対象になる＝従来も
  「本日は、001。」のような無意味カードを防げる。
"""
import os
import re

# 先頭の sync マーカー + 店キー: "sd_<英数キー>_"  （区切りは _ か 空白）
_PREFIX = re.compile(r'^sd[_ ][0-9A-Za-z]+[_ ]+', re.I)

# 料理名でない“連番・カメラ型番”トークン（全体一致なら料理名なしとみなす）
#   例: 021 / 0055 / DSC_0055 / IMG-1234 / 261020_096 / P1000123 / 2024-01-02_01
_NONDISH = re.compile(
    r'^(?:dsc|dscn|img|imgp|image|photo|pic|p|pxl|mov|vid|movie|dji|gopro)?'
    r'[ _\-]?\d{2,}(?:[ _\-]\d+)*$',
    re.I,
)


def strip_sync_prefix(name):
    """ファイル名(拡張子/パス可)から拡張子・パス・先頭の sd_<key>_ を落とした芯を返す。"""
    b = os.path.basename(str(name or ""))
    b = os.path.splitext(b)[0]
    b = _PREFIX.sub("", b)
    return b.strip(" _-　\t")


def is_nondish(core):
    """芯が『料理名でない連番/型番/バッチ名』なら True。空も True。
    料理名は日本語(かな/カナ/漢字)を含むのが前提。ASCII のみで数字を含むトークン
    (例: gold_01 / DSC_0055 / batch2) はカメラ/バッチ名＝料理名でないとみなす。"""
    c = (core or "").strip().replace("　", "")
    if not c:
        return True
    if _NONDISH.fullmatch(c):
        return True
    # ASCII のみ(日本語なし)で数字を含む＝型番/連番/バッチ名
    if re.fullmatch(r"[0-9A-Za-z _\-]+", c) and re.search(r"\d", c):
        return True
    return False


def sync_dish_name(name):
    """表示に使える料理名を返す。sync 生写真/連番で料理名が無いものは '' を返す
    （呼び出し側はこれを continue=フィード/おすすめ/お品書きから除外に使う）。"""
    core = strip_sync_prefix(name)
    return "" if is_nondish(core) else core


def is_sync_file(name):
    """drive-sync が付けた `sd_<key>_` 由来の名前か（feed.json 掃除・保守用の判定）。
    name は元ファイル名でも、feed の name('sd_komatsu2_021')でも、title('sd komatsu2 021')でも可。"""
    b = os.path.basename(str(name or "")).strip().lower()
    return b.startswith("sd_") or b.startswith("sd ")

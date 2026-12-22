#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自動スロット投稿(other_slots)の“本日のスロット”を stores.py を唯一の正として生成する。
従来は reservations.yml に各店 slots を固定値で二重管理しており、stores.py と食い違う恐れがあった。
これを単一ソース化する。祝日/平日は自動判定（slots_holiday / slots_weekday）。

出力: 1行1店 "<account>:<HH> <HH> ..."（例 "gifuyatenjin:11 17 20"）
対象店は LIVE_ACCOUNTS（自動投稿中＋HOLD中の店。HOLDは呼び出し側(reservations.yml)でスキップ判定するので
ここには含めてよい＝枠だけは stores.py 準拠で出す）。トークン未設定/準備中の店は呼び出し側のガードで弾かれる。

生成に失敗/空のときは何も出力しない（終了コード0）。呼び出し側はその場合に従来の固定値へフォールバックする。
"""
import datetime
import sys

# other_slots ループが面倒を見る店（karasuma は別ジョブなので含めない）。
LIVE_ACCOUNTS = ["gifuyatenjin", "nagagutsu", "goldporta", "komatsubara",
                 "temmabashi", "kabukicho", "shinjuku"]


def _is_holiday(d):
    try:
        import jpholiday
        return (d.weekday() >= 5) or bool(jpholiday.is_holiday(d))
    except Exception:
        # jpholiday が無い環境でも土日判定だけは効かせる。
        return d.weekday() >= 5


def build_lines(today=None):
    import stores
    if today is None:
        today = datetime.datetime.now(
            datetime.timezone(datetime.timedelta(hours=9))).date()
    hol = _is_holiday(today)
    by = {v.get("account"): v for v in stores.STORES.values()
          if isinstance(v, dict) and v.get("account")}
    lines = []
    for a in LIVE_ACCOUNTS:
        s = by.get(a)
        if not s:
            continue
        sl = (s.get("slots_holiday") if hol else s.get("slots_weekday")) \
            or s.get("slots_weekday")
        if sl:
            lines.append("%s:%s" % (a, " ".join(str(x) for x in sl)))
    return lines


def hours_for(account, today=None):
    """単一アカウントの“本日のスロット時刻”を [11,18,20] のように返す（karasuma など別ジョブ用）。"""
    import stores
    if today is None:
        today = datetime.datetime.now(
            datetime.timezone(datetime.timedelta(hours=9))).date()
    hol = _is_holiday(today)
    by = {v.get("account"): v for v in stores.STORES.values()
          if isinstance(v, dict) and v.get("account")}
    s = by.get(account)
    if not s:
        return []
    sl = (s.get("slots_holiday") if hol else s.get("slots_weekday")) \
        or s.get("slots_weekday")
    return list(sl) if sl else []


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # 使い方: 引数なし → LIVE各店を1行ずつ "acct:HH HH"／`--hours <account>` → その店の "HH HH HH" のみ。
    if len(argv) >= 2 and argv[0] == "--hours":
        try:
            hrs = hours_for(argv[1])
        except Exception as e:
            sys.stderr.write("gen_slots --hours failed: %r\n" % (e,))
            return 0  # 空出力＝呼び出し側がフォールバック
        sys.stdout.write(" ".join(str(x) for x in hrs))
        if hrs:
            sys.stdout.write("\n")
        return 0
    try:
        lines = build_lines()
    except Exception as e:
        sys.stderr.write("gen_slots failed: %r\n" % (e,))
        return 0  # 空出力＝呼び出し側がフォールバック
    sys.stdout.write("\n".join(lines))
    if lines:
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""店舗レジストリ（単一の設定ソース）。

新しい店舗は、このファイルの STORES に1エントリ追加するだけで、三条と同じ
ストーリー生成パイプライン（prepare → 承認待ち → 承認 → post_approved 投稿）に
"一発で" 載る。三条は account="" のデフォルトエントリで、従来の挙動を一切変えない。

設計の肝：
  - 地域名（例「京都・河原町三条」）をJSXにベタ書きしている comp は店舗を差し替えられない。
    そこで新店は "region-free"（店名/地域を prop で受け取れる）comp 群だけを使い、
    レンダリング時に --props で storeName/handle/region を注入する（ぎふやで実証済みの方式）。
  - Drive のフォルダIDは fetch_*.py が読む GENRE_*_ID 環境変数で渡す（未指定なら各スクリプトの
    既定＝三条のまま）。だから account="" では環境を一切書き換えず、三条は完全に従来動作。
  - 承認待ち等のシートタブは tab_suffix（例 "_gifuyatenjin"）で店舗別に分離。三条は接尾辞なし。
"""
import os

SANJO_SHEET_ID = "13zKaUblOwmgZ-lgCfxylCLlW2Fqutqct5h5TvMRWv30"

# 地域名を焼き込まない（=店名/地域を prop で差し替えできる）comp に対応する pattern キー。
# 新店はこの集合から選べば、--props だけで安全に自店ブランドの動画になる。
# （prepare.REG のうち、地域ベタ書きが無い／region prop 対応済みの comp のみ）
REGION_FREE_PATTERNS = [
    "photo", "simple", "caption", "osusume", "gridzoom", "noren", "season",
    "taishufuda", "taishukaiten", "taishuzen", "taishugrid", "taishunoren",
    "taishutempo", "taishushun", "taishuhito", "taishugaku", "taishucap",
    "taishuimga", "taishuimga2", "taishuimgb", "taishuimgd", "taishuimgf",
    "oshinatate", "taishutanzaku",   # この2つは region prop 対応済み
    # 洋食おしゃれ10種（region非依存・theme配色・fetch_typoの食材写真のみで完結）
    "yoshokudish", "yoshokuchalk", "yoshokusizzle", "yoshokumag", "yoshokucine",
    "yoshokuwine", "yoshokutrio", "yoshokupola", "yoshokutype", "yoshokuopen",
]

# 【重要】region-free でも fetch_tempo/photostory/simple を使う comp は SAKE/内観/イベントの
# Drive フォルダも読む。新店がそれらのフォルダIDを登録していないと、その分だけ三条フォルダに
# フォールバックして写真が混入する。そこで「fetch_typo（食材フォルダのみ）＋実写真が食材だけ」で
# 完結し、かつ地域prop対応 or 地域無し、の安全な集合を用意（他店フォルダ混入ゼロ）。
# さらに安全側：ぎふや既存ストーリー動画(gifuya_render_stories.py)で --props レンダリングが
# 実証済み＝ロゴ/レイアウトもぎふやで破綻しない、と分かっている comp のみ。
# （osusume/season 等は fetch_typo で食材のみだが、ロゴ表示を実機確認してから追加する）
FOOD_ONLY_PATTERNS = [
    "taishuhito",    # TaishuHitosara（本日の一皿）
    "taishushun",    # TaishuShun（季節の旬）
    "taishunoren",   # TaishuAkanoren（暖簾）
    "taishutanzaku", # TaishuTanzaku（壁の短冊・region prop対応）
    "oshinatate",    # OshinaTate（お品書き縦・region prop対応）
    "noren",         # NorenStory（暖簾くぐり）
]

# 洋食（イタリアン/フレンチ）向けの"おしゃれ"テンプレ集合。和の暖簾/短冊は使わず、
# 上品なセリフ×余白×金or生成りの縁取りで料理写真を主役にする（theme で配色切替）。
# food-only（食材フォルダのみ）で完結＝他店フォルダ混入ゼロ。
YOSHOKU_PATTERNS = [
    "yoshokudish",    # ①本日の一皿（主役写真＋上品セリフ）
    "yoshokuchalk",   # ②黒板トラットリア（黒板×チョーク）
    "yoshokusizzle",  # ③鉄板ジュ〜っと（肉・湯気パーティクル）
    "yoshokumag",     # ④雑誌エディトリアル（縦組み見出し）
    "yoshokucine",    # ⑤シネマ・フルスクリーン（レターボックス）
    "yoshokuwine",    # ⑥ワインと共に（2枚ペアリング）
    "yoshokutrio",    # ⑦おすすめ3品スライド（01/02/03）
    "yoshokupola",    # ⑧ポラロイド重ね（4枚シェア感）
    "yoshokutype",    # ⑨大見出しタイポ（超特大の一言）
    "yoshokuopen",    # ⑩本日OPEN案内（集客・予約導線）
    "yoshokumagazine",# ⑪雑誌ストーリー（表紙〜裏表紙まで紙の誌面で統一）
]

STORES = {
    # ── 三条（リファレンス）。account 未指定＝このエントリ＝従来どおり全パターン＋既定Drive ──
    "": {
        "account": "",
        "store_name": "すさび湯三条",
        "handle": "@susabiyu_sanjyo",
        "region": "京都・河原町三条",
        "sheet_id": SANJO_SHEET_ID,
        "tab_suffix": "",
        "folders": {},          # 空＝fetch_*.py の既定（三条）をそのまま使う（環境を書き換えない）
        "patterns": None,       # None＝全パターン＋decide をそのまま（三条は制限しない）
        "phrases_file": "phrases.json",
        "fallback_phrase": "京都の夜は、すさびで。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [16, 18, 20],
    },
    # ── ぎふや 福岡天神店 ──
    "gifuyatenjin": {
        "account": "gifuyatenjin",
        "store_name": "ぎふや 福岡天神店",
        "handle": "@gifuya_fukuokatenjin",
        "region": "福岡・天神",
        "sheet_id": SANJO_SHEET_ID,       # 同一スプレッドシートを接尾辞タブで共用
        "tab_suffix": "_gifuyatenjin",
        "folders": {
            "food": "1HUtrzFFJiCuazZOhHBW88RVVdrvyh1Ox",          # ぎふや天神「画像」フォルダ
            "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_",  # ぎふや BGM
            "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_",
        },
        "patterns": FOOD_ONLY_PATTERNS,   # 食材フォルダのみで完結＝三条フォルダ混入ゼロ
        # 「画像」フォルダ配下の非料理サブフォルダは料理として使わない（ロゴ/ランチ/外観など）。
        # ランチは未営業のため除外。ドリンクは fetch 側が自動除外。
        "exclude_cats": ["ロゴ", "ランチ", "外観", "内観", "音楽", "集合", "ドリンク", "飲み"],
        # ぎふやの「画像」は写真が直下バラ置き＋一部サブフォルダ。fetch_typo を再帰収集モードに。
        "food_flat": True,
        "phrases_file": "phrases_gifuyatenjin.json",
        "fallback_phrase": "福岡・天神の夜は、ぎふやで。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/gifuyatenjin.html",
        "slots_holiday": [11, 17, 20],
        "slots_weekday": [11, 17, 20],
    },
    # ── ナガグツ（イタリアン・肉バル）。ぎふや天神と同じ food-only 方式 ──
    "nagagutsu": {
        "account": "nagagutsu",
        "store_name": "ナガグツ",
        "handle": "@nagagutsu0427",
        # 営業時間。入力用スプレッドシートから読めなかった時のフォールバック（店舗受付シート ナガグツ行より）。
        # シート側に記載があればそちらが優先される。
        "hours": "11:30〜24:00",
        "region": "梅田・堂山町",          # 店舗受付（記入用）シートのエリア＝梅田・堂山町（大阪）
        "theme": "italian",              # 洋食おしゃれテンプレの配色（イタリアン＝温かみ生成り）
        "sheet_id": SANJO_SHEET_ID,       # 同一スプレッドシートを接尾辞タブで共用
        "tab_suffix": "_nagagutsu",
        "folders": {
            "food": "198v4GTeAMNbQJrSikPpQtFe314eUjBJU",          # ナガグツ「画像」フォルダ
            "music_uptempo": "1t0WsEon0ZGzB1q_C_U7CtVF_0303G2l0",  # ナガグツ 音楽
            "music_normal": "1t0WsEon0ZGzB1q_C_U7CtVF_0303G2l0",
        },
        "patterns": YOSHOKU_PATTERNS,     # 洋食おしゃれテンプレのみ（和の大衆テンプレは使わない）
        # 「画像」配下の非料理サブフォルダは料理として使わない（ロゴ/外観内観/コース集合/ドリンク）。
        "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        # 「画像」直下は フード/ドリンク… のサブフォルダ構成。fetch_typo を再帰収集モードに。
        "food_flat": True,
        "phrases_file": "phrases_nagagutsu.json",
        "fallback_phrase": "今宵は、ナガグツで乾杯を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/nagagutsu.html",
        "slots_holiday": [12, 18, 20],
        "slots_weekday": [12, 18, 20],
    },
    # ── ARATA（大阪・梅田）。ナガグツ方式の洋食おしゃれテンプレ。※料理写真の投入待ち（ロゴは有り）──
    "arata": {
        "account": "arata",
        "store_name": "ARATA",
        "handle": "@arata_umeda",
        "rail_label": "ARATA · ITALIAN BAR",   # フィード左帯（既定のNAGAGUTSU表記を上書き）
        "own_logo_id": "1pW7KYmF2GCp7gp_lfubuFU_NcUwdXlvx",   # 自店フォルダ（ロゴはここから。料理は借用でもロゴは自店）
        "story_logo_scale": 1.45,              # ストーリーのロゴを大きく（横ロゴが小さく見えるため）
        "region": "大阪・梅田",
        "theme": "italianbar",            # italianと同色・ラテンのキッカーは ITALIAN BAR（MEAT BAR流用を回避）
        "sheet_id": SANJO_SHEET_ID,
        "tab_suffix": "_arata",
        "folders": {
            "food": "198v4GTeAMNbQJrSikPpQtFe314eUjBJU",         # 料理写真投入までナガグツ画像を借用（railラベルはARATA表記なのでロゴ事故なし）。実写真が入ったら「ARATA 画像」1pW7KYmF2GCp7gp_lfubuFU_NcUwdXlvx へ戻す
            "music_uptempo": "1PCxLK3DJfpm7UV-S_YqFRGxlXgS141Ff",  # ARATA 音楽（ナガグツからコピー済み。親直下にアップテンポ/ノーマル）
            "music_normal": "1PCxLK3DJfpm7UV-S_YqFRGxlXgS141Ff",
        },
        "patterns": YOSHOKU_PATTERNS,
        "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True,
        "phrases_file": "phrases_arata.json",
        "fallback_phrase": "今宵は、ARATAで一杯を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/arata.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },
    # ── CRAFTMAN UMAMI（中崎町／クラフトビール・ビストロ）。ナガグツ方式。※料理写真の投入待ち（ロゴは有り）──
    "umami": {
        "account": "umami",
        "store_name": "CRAFTMAN UMAMI",
        "handle": "@craftman_umami",
        "rail_label": "UMAMI · CRAFT BEER",   # フィード左帯（既定のNAGAGUTSU表記を上書き）
        "own_logo_id": "1-y6UxIoQ0qO2u5udvq5rr8J-NmNFBzOb",   # 自店フォルダ（ロゴはここから）
        "story_logo_scale": 1.45,              # ストーリーのロゴを大きく
        "region": "大阪・中崎町",
        "theme": "craftbeer",             # italianと同色・ラテンのキッカーは CRAFT BEER（MEAT BAR流用を回避）
        "sheet_id": SANJO_SHEET_ID,
        "tab_suffix": "_umami",
        "folders": {
            "food": "198v4GTeAMNbQJrSikPpQtFe314eUjBJU",         # 料理写真投入までナガグツ画像を借用（railラベルはUMAMI表記なのでロゴ事故なし）。実写真が入ったら「CRAFTMAN UMAMI 画像」1-y6UxIoQ0qO2u5udvq5rr8J-NmNFBzOb へ戻す
            "music_uptempo": "1iFJWLVAR75zzYNPKIYwmlrvaBySsDnRQ",  # UMAMI 音楽（ナガグツからコピー済み。親直下にアップテンポ/ノーマル）
            "music_normal": "1iFJWLVAR75zzYNPKIYwmlrvaBySsDnRQ",
        },
        "patterns": YOSHOKU_PATTERNS,
        "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True,
        "phrases_file": "phrases_umami.json",
        "fallback_phrase": "今宵は、UMAMIでクラフトビールを。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/umami.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },
    # ── GOLD京都ポルタ（フレンチ酒場）。ぎふや天神と同じ food-only 方式 ──
    "goldporta": {
        "account": "goldporta",
        "store_name": "GOLD京都ポルタ",
        "handle": "@gold_kyotoporta",
        "region": "京都・ポルタ",           # 京都駅前ポルタ
        "theme": "french",               # 洋食おしゃれテンプレの配色（フレンチ＝黒×金＝GOLD）
        "logo_color": True,               # ロゴは白黒化せず「色付きのまま」使用（ユーザー要望）
        # 丸ロゴのファイル名ヒント（ユーザー明示：GOLDの gold_ロゴ2 / gold_ロゴ4 が丸ロゴ）。
        # これで OP/CLOSE のエンブレムが横ワードマーク（文字ロゴ）に化けるのを防ぐ。
        "round_logo_names": ["ロゴ2", "ロゴ4", "ロゴ２", "ロゴ４"],
        "sheet_id": SANJO_SHEET_ID,       # 同一スプレッドシートを接尾辞タブで共用
        "tab_suffix": "_goldporta",
        "folders": {
            "food": "1cN2-XeB3cah8Em96yTFwaDFh3zFLGqVZ",          # GOLD京都ポルタ「画像」フォルダ
            # GOLD専用の音楽フォルダ「GOLD京都ポルタ 音楽」（サービスアカウント所有＝CIが読める）。
            # 配下は アップテンポ/ノーマル のサブフォルダ構成。親を指定して再帰収集で全曲を拾う
            # （曲はナガグツと同一なので、この切替で動画の再レンダは不要）。
            "music_uptempo": "1FgAPshzvZgtB4vMLrJfMOh2YGCWgEQuH",  # GOLD京都ポルタ 音楽（親）
            "music_normal": "1FgAPshzvZgtB4vMLrJfMOh2YGCWgEQuH",
        },
        "patterns": YOSHOKU_PATTERNS,     # 洋食おしゃれテンプレのみ（和の大衆テンプレは使わない）
        # 「画像」配下の非料理サブフォルダは料理として使わない（ロゴ/外観内観/コース集合/ドリンク）。
        "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        # 「画像」直下は フード/ドリンク… のサブフォルダ構成。fetch_typo を再帰収集モードに。
        "food_flat": True,
        "phrases_file": "phrases_goldporta.json",
        "fallback_phrase": "今宵は、GOLDでフレンチと一杯を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/goldporta.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },
    # ── 鮨処すさび湯（京都・四条烏丸／寿司・日本料理）。GOLDと同じ food-only 方式・和モダン意匠 ──
    "karasuma": {
        "account": "karasuma",
        "store_name": "鮨処すさび湯",
        "handle": "@susabiyu_kyoto",
        "region": "京都・四条烏丸",
        "theme": "wamodan",              # 和モダン配色（墨×生成り×漆金／差し色=弁柄）
        # ロゴは生成り化した白ワードマークを暗い和モダン地に載せる＝logo_colorは付けない。
        "sheet_id": SANJO_SHEET_ID,       # 同一スプレッドシートを接尾辞タブで共用
        "tab_suffix": "_karasuma",
        "folders": {
            "food": "1EuoC6HqqJS12cKXOsS-W8K5mzcU4lLR6",          # 鮨処すさび湯「画像」フォルダ
            # 音楽フォルダ（アップテンポ/ノーマルのサブ構成。親を指定して再帰収集）。
            "music_uptempo": "158tb3KZE8bjtBGz-8Y8RzbAWPt-daIY7",
            "music_normal": "158tb3KZE8bjtBGz-8Y8RzbAWPt-daIY7",
        },
        # 和モダン専用テンプレ（tatewa=縦書き大明朝／magwa=和スタイリッシュ雑誌）を先頭に、
        # 相性の良い色替えテンプレを続ける。黒板(chalk)と洋食の雑誌2種(mag/magazine)は不使用。
        # 文字中心(type=大見出しタイポ／open=OPEN案内)は不要＝写真主役のみ（ユーザー指定）。
        "patterns": ["yoshokutatewa", "yoshokumagwa", "yoshokuhitowa", "yoshokudish",
                     "yoshokusizzle", "yoshokucine", "yoshokuwine", "yoshokutrio",
                     "yoshokupola"],
        # 「画像」配下の非料理サブフォルダは料理として使わない。
        "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True,                # 「画像」直下は フード/ドリンク… のサブ構成＝再帰収集
        "phrases_file": "phrases_karasuma.json",
        "fallback_phrase": "今宵は、鮨処すさび湯で旬を一献。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/karasuma.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },
    # ── 大衆食堂 こまつ原（大阪・梅田小松原／居酒屋・食堂・大衆酒場）。ぎふや天神と同じ和の大衆 food-only 方式 ──
    "komatsubara": {
        "account": "komatsubara",
        "store_name": "大衆食堂 こまつ原",
        "handle": "@taisyuusyokudo.komatsubara",
        # フィード焼き込みのラテン表記（既定はナガグツの "MEAT BAR"／"NAGAGUTSU · MEAT BAR"）。
        #   他店表記がこまつ原のフィードに出ないよう、必ず自店の表記で上書きする。
        # フィードは「ぎふや型」に寄せる（全面写真＋縦大料理名＋赤下線＋赤リボン・gifuya_design）。
        #   ストーリーは元からぎふやと同一コンポーネント＝これでフィードも体裁が揃う。
        "feed_style": "gifuya",
        "feed_ribbon": "梅田",                     # 右上の赤短冊リボン（ぎふやの「福岡天神店」に相当）
        "feed_ribbon_size": 84,                    # 「梅田」2文字は既定50だと小さいので大きめに
        # ↓ YoshokuFeed(ナガグツ型)用の表記。feed_style=gifuya では未使用だが、
        #   将来ナガグツ型へ戻す場合に備えて残置（他店名の既定焼き込みを防ぐ値）。
        "feed_kicker": "TAISHU SHOKUDO",          # 屋号下の小さなキッカー（ヘッダー型A/B/C案）
        "rail_label": "KOMATSUBARA · UMEDA",      # 左サイドレールの縦書きラベル（E案）
        # 本番画像（こまつ原のファイル名）が Drive に投入済み（2026-11）。料理名はファイル名そのまま
        #   クリーン（他店名を含まない）ため、name_strip は不要＝削除済み。
        # 営業時間。入力用スプレッドシートから読めなかった時のフォールバック（店舗受付シート こまつ原行より）。
        "hours": "11:30〜23:00",
        "region": "梅田・小松原",          # 店舗受付（記入用）シートのエリア＝梅田・小松原（大阪）
        "region_scale": 1.6,               # ストーリーの地名「梅田・小松原」を大きく（ユーザー要望）
        "dish_name_size": 30,              # 縦書き料理名を縮小（短冊/お品書きで大きすぎ・はみ出し対策）
        "dish_name_wrap": 5,               # 5文字超の料理名は縦2列へ折り返し（下まで伸びて切れるのを防ぐ）
        "sheet_id": SANJO_SHEET_ID,       # 同一スプレッドシートを接尾辞タブで共用
        "tab_suffix": "_komatsubara",
        "folders": {
            # 画像＝こまつ原 本番フォルダ「画像データ（大衆食堂 こまつ原）」。配下は
            #   小松原フード → カテゴリ（ランチ・コース/名物/麺/焼鳥・串…）→ 料理写真 の2階層ネスト。
            #   food_flat=True の再帰収集でカテゴリ名＝直上フォルダ名として拾える。
            "food": "1HyHZs6VWjBoyFQWlJhxu1_l6P4OATOWn",          # こまつ原 本番「画像」フォルダ
            # 音楽＝こまつ原 本番フォルダ「音楽データ（大衆食堂 こまつ原）」= 1iVeGiJQmGf0oQBYJPq_AktvpZ98ib_cl
            #   だが現在オーナー未投入で空のため、BGMだけ暫定でぎふやを間借り（無音ストーリー回避）。
            #   こまつ原の曲が入ったら上記IDへ差し替える。
            "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_",  # 暫定：ぎふや BGM（こまつ原音楽が空のため）
            "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_",
        },
        # こまつ原は「1品だけ」の回を出さない（オーナー要望）。1品フィーチャー型
        #   (taishuhito/taishushun/taishunoren) は使わず、複数品が同時に見える型だけに限定する。
        #   oshinatate/taishutanzaku＝お品書き/短冊（複数品を一覧表示・地名対応・レンダ確認済み）。
        #   ※taishukaiten(回転レーン)は tempo フェッチで画像デコード不良を起こし不採用。
        #   三条の FOOD_ONLY_PATTERNS は不変＝無影響。
        "patterns": ["oshinatate", "taishutanzaku"],
        # お品書き(oshinatate)は写真7枚＝2×4の最後の1枠が余る。そこに「昼飲み、夜サケ」を
        #   筆文字の“木目抜き”で入れる（札/枠/周辺文字なし＝フォントだけ）。木目素材=public/komatsu_wood.jpg。
        "oshina_tail": "text",
        "oshina_tail_text": "昼飲み、夜サケ",
        "oshina_tail_wood": "komatsu_wood.jpg",
        # 「画像」配下の非料理サブフォルダは料理として使わない（ロゴ/外観内観/音楽/集合/ドリンク）。
        #   ※「コース」は除外に入れない：こまつ原の料理カテゴリ「ランチ・コース」が部分一致で
        #     丸ごと消える（_excluded は部分一致判定）のを防ぐため。コース集合写真の単独フォルダは無い。
        # ★ぎふや由来の混入写真を除外（オーナーがこまつ原フォルダに誤投入した「どぶ漬け串カツ/
        #   チョリカツ/どぶ漬けチーズチキンカツ」等＝ぎふや天神の看板メニュー。こまつ原には無い）。
        #   _walk はファイル名にも部分一致で効くため、料理名の一部でピンポイント除外できる。
        #   （全料理名を確認し誤爆ゼロ：これら3語は該当5点＝どぶ漬け串カツ牛/豚・どぶ漬けチーズ
        #    チキンカツ・小鉢定食どぶ漬けチーズチキンカツ・チョリカツ のみに一致）。
        "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "ドリンク", "飲み",
                         "どぶ漬け", "チョリカツ", "串カツ"],
        # 「ランチ・コース」フォルダ＝昼メニュー（うどん/定食/カレー等）。ここに混在するコース写真
        #   （てっちりコース/スタンダードコース/豚鍋コース/牛タン鍋コース/名物料理コース）を
        #   ファイル名だけで外し、昼枠ストーリーを“全てランチ”にする（フォルダ名は "ランチ・コース" の
        #   ため exclude_cats に「コース」を入れると丸ごと消える＝ファイル名専用の exclude_files を使う）。
        "exclude_files": ["コース"],
        "food_flat": True,                # 「画像」直下は 小松原フード→カテゴリ のネスト＝再帰収集
        "phrases_file": "phrases_komatsubara.json",
        "fallback_phrase": "昼サケ、夜メシ。梅田・こまつ原で。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/komatsubara.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },
    # ── すさび湯 天満橋店 / 歌舞伎町店 / 新宿東口店（寿司・大衆酒場）───────────────────────────
    #   いずれも三条と同じメニュー・ドリンクのため、写真・音楽は三条のフォルダを“参照”して共用する
    #   （実体コピーで容量を倍増させない＝無料枠方針。三条に写真/曲が増えれば自動で反映）。
    #     三条フード = 14oKNgdXee2NrI7Dkmbrlbid4f0_VZ5Cv（fetch_*.py の既定FOOD_FOLDERと同一）
    #     三条音楽   = 14cZhbA6wkI2nI1kxT6-hp338L5hxJM05（「三条 音楽」。アップ/ノーマルを再帰収集）
    #   地名だけ各店の region を prop 注入（region-free パターンのみ使用＝三条の地名は焼き込まれない）。
    #   投稿は reservations の READY（トークン未設定店はスキップ）/HOLD ガードで安全。
    #   天満橋＝@susabiyu_tenmabashi（IG_ACCESS_TOKEN_TEMMABASHI 登録済み）。
    #   歌舞伎町/新宿東口＝IGトークン未登録のため当面は承認待ち生成のみ（READYガードで投稿スキップ）。
    "temmabashi": {
        "account": "temmabashi",
        "store_name": "すさび湯 天満橋店",
        "handle": "@susabiyu_tenmabashi",
        "region": "大阪・天満橋",
        "sheet_id": SANJO_SHEET_ID,       # 同一スプレッドシートを接尾辞タブで共用
        "tab_suffix": "_temmabashi",
        "folders": {
            "food": "14oKNgdXee2NrI7Dkmbrlbid4f0_VZ5Cv",          # ＝三条フード（同一メニュー）
            "music_uptempo": "14cZhbA6wkI2nI1kxT6-hp338L5hxJM05",  # ＝三条音楽（親を再帰収集）
            "music_normal": "14cZhbA6wkI2nI1kxT6-hp338L5hxJM05",
        },
        # region prop 対応／地名非依存の和の大衆 food-only パターンのみ（三条の地名は出ない）。
        "patterns": ["oshinatate", "taishutanzaku", "taishuhito", "taishushun", "taishunoren", "noren"],
        "phrases_file": "phrases_type_sushi.json",   # 専用文言が無いので寿司業態テンプレを使用
        "fallback_phrase": "天満橋の夜は、すさび湯で一貫。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/temmabashi.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },
    "kabukicho": {
        "account": "kabukicho",
        "store_name": "すさび湯 歌舞伎町店",
        "handle": "@susabiyu_kabukicho",  # tokencheck で確認（IG_ACCESS_TOKEN_KABUKICHO 登録済み）
        "region": "東京・歌舞伎町",
        "sheet_id": SANJO_SHEET_ID,
        "tab_suffix": "_kabukicho",
        "folders": {
            "food": "14oKNgdXee2NrI7Dkmbrlbid4f0_VZ5Cv",          # ＝三条フード（同一メニュー）
            "music_uptempo": "14cZhbA6wkI2nI1kxT6-hp338L5hxJM05",  # ＝三条音楽
            "music_normal": "14cZhbA6wkI2nI1kxT6-hp338L5hxJM05",
        },
        "patterns": ["oshinatate", "taishutanzaku", "taishuhito", "taishushun", "taishunoren", "noren"],
        "phrases_file": "phrases_type_sushi.json",
        "fallback_phrase": "歌舞伎町の夜は、すさび湯で一貫。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/kabukicho.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },
    "shinjuku": {
        "account": "shinjuku",
        "store_name": "すさび湯 新宿東口店",
        "handle": "@susabiyu.shinjyuku",  # tokencheck で確認（IG_ACCESS_TOKEN_SHINJUKU 登録済み）
        "region": "東京・新宿東口",
        "sheet_id": SANJO_SHEET_ID,
        "tab_suffix": "_shinjuku",
        "folders": {
            "food": "14oKNgdXee2NrI7Dkmbrlbid4f0_VZ5Cv",          # ＝三条フード（同一メニュー）
            "music_uptempo": "14cZhbA6wkI2nI1kxT6-hp338L5hxJM05",  # ＝三条音楽
            "music_normal": "14cZhbA6wkI2nI1kxT6-hp338L5hxJM05",
        },
        "patterns": ["oshinatate", "taishutanzaku", "taishuhito", "taishushun", "taishunoren", "noren"],
        "phrases_file": "phrases_type_sushi.json",
        "fallback_phrase": "新宿の夜は、すさび湯で一貫。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/shinjuku.html",
        "slots_holiday": [11, 18, 20],
        "slots_weekday": [11, 18, 20],
    },

    # ══ イニシエート全店の画像連携（他店と同一方式）══════════════════════════════
    #   各店の「<店> 画像」フォルダ（CI取得bot所有）を folders.food に。料理はフード配下、
    #   非料理サブフォルダ（ロゴ/外観内観/コース集合/ドリンク）は exclude_cats で除外。
    #   music は暫定でぎふや BGM を共用（各店の音楽フォルダが揃ったら差し替え）。
    #   名称/ハンドル/エリアは確認アプリ STORE_MASTER（pwa/initiate.html）に準拠。
    "taishusushi": {
        "account": "taishusushi", "store_name": "大衆寿司酒場すさび湯", "handle": "@susabiyu",
        "rail_label": "すさび湯 · 梅田東通り", "feed_kicker": "大衆寿司酒場", "feed_no_sub": True,   # NAGAGUTSU/MEAT BAR漏れを上書き
        "region": "梅田・東通り", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_taishusushi",
        "folders": {"food": "1U3Kjd2cqO3zr18zpQHyiJSKeoEKkI4Z0",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み", "仮料理"],
        "food_flat": True, "phrases_file": "phrases_type_sushi.json", "fallback_phrase": "梅田・東通りの夜は、すさび湯で一貫。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/taishusushi.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "sannomiya": {
        "account": "sannomiya", "store_name": "すさび湯 三宮", "handle": "@susabiyu.sannomiya",
        "rail_label": "すさび湯 · 三宮", "feed_kicker": "すさび湯", "feed_no_sub": True,   # NAGAGUTSU/MEAT BAR漏れを上書き
        "region": "神戸・三宮", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_sannomiya",
        "folders": {"food": "19nrpcnBXTjg2jKm8ZqtfLiJr1G81QZ1p",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み", "仮料理"],
        "food_flat": True, "phrases_file": "phrases_type_sushi.json", "fallback_phrase": "三宮の夜は、すさび湯で一貫。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/sannomiya.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "gifuya": {
        "account": "gifuya", "store_name": "ぎふや 天満橋", "handle": "@gihuya_tenmabashi",
        # account名が "gifuya" で福岡天神の配信先 pwa/gifuya と衝突していたため、天満橋の
        #   フィード出力先を pwa/gifuyatemma に分離（福岡天神=gifuya_photos.py が pwa/gifuya を正に保持）。
        #   アプリ側 initiate.html の FEEDDIR も gifuya→gifuyatemma に対応済み。
        "feed_dir": "gifuyatemma",
        # 見た目を福岡天神と同じ短冊型（赤リボン）に揃える。右上リボンは地名「天満橋」。
        "feed_style": "gifuya", "feed_ribbon": "天満橋", "feed_ribbon_size": 84,
        "feed_no_catch": True,   # 専用captionsが無く他店の肉系キャッチが流用されるため、見出しキャッチは出さず料理名のみ
        # 料理名の差し替え（ファイル名stem→表示名。空=スキップ）。写真照合のドラフト（オーナー確認済み）。
        "feed_names": {
            "gifuya_food_01": "味噌カツ定食",
            "gifuya_food_02": "味噌ロースカツ",
            "gifuya_food_03": "とろろ（自然薯）",
            "gifuya_food_04": "串カツ（海老・豚）",
            "gifuya_food_05": "おでん盛り合わせ",
            "gifuya_food_06": "大海老フライ定食",
            "gifuya_food_07": "海老フライ",
            "gifuya_food_08": "炙り鶏そば",
            "gifuya_food_09": "炙り鶏そば",
            "gifuya_food_10": "ミックスフライ定食",
            "gifuya_food_11": "味噌カツ",
        },
        "region": "大阪・天満橋", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_gifuya",
        "folders": {"food": "1mRV1BakKkchOBjtUD81VxmVd9Zf5tDd6",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "ランチ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_kushikatsu.json", "fallback_phrase": "天満橋の夜は、ぎふやで串を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/gifuya.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "gold": {
        "account": "gold", "store_name": "GOLD梅田", "handle": "@furenchisakaba_gold",
        "rail_label": "GOLD · UMEDA",   # フィード左帯（既定のNAGAGUTSU表記を上書き＝ブランド漏れ防止）
        "own_logo_id": "1gQ3DIeR-ZvC6B4GJzJvxj3jyyxD_G6ld",   # 自店フォルダ（ロゴはここから。料理はポルタ借用でもロゴは自店）
        "region": "大阪・梅田", "theme": "italianbar", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_gold",
        # 料理写真投入までGOLD京都ポルタ(goldporta)の画像を借用。実写真が入ったら 1gQ3DIeR-ZvC6B4GJzJvxj3jyyxD_G6ld へ戻す
        "folders": {"food": "1cN2-XeB3cah8Em96yTFwaDFh3zFLGqVZ",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": YOSHOKU_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_french.json", "fallback_phrase": "梅田の夜は、GOLDで乾杯を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/gold.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "goldohatsu": {
        "account": "goldohatsu", "store_name": "GOLDお初天神", "handle": "@gold.ohatsutenjin",
        "rail_label": "GOLD · OHATSU",   # フィード左帯（既定のNAGAGUTSU表記を上書き＝ブランド漏れ防止）
        "own_logo_id": "1nNbKdzPWmCj9MvknC2rLezfQe8a3pvex",   # 自店フォルダ（ロゴはここから）
        "region": "梅田・お初天神", "theme": "italianbar", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_goldohatsu",
        # 料理写真投入までGOLD京都ポルタ(goldporta)の画像を借用。実写真が入ったら 1nNbKdzPWmCj9MvknC2rLezfQe8a3pvex へ戻す
        "folders": {"food": "1cN2-XeB3cah8Em96yTFwaDFh3zFLGqVZ",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": YOSHOKU_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_french.json", "fallback_phrase": "お初天神の夜は、GOLDで乾杯を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/goldohatsu.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "hiyoko": {
        "account": "hiyoko", "store_name": "ひよこ飯店", "handle": "@hiyokohanten",
        # ぎふや福岡天神の見た目（短冊型）に揃える。料理・ロゴは自前のまま。
        "feed_style": "gifuya", "feed_ribbon": "梅田", "feed_ribbon_size": 84,
        "feed_no_catch": True,   # 専用captionsが無く他店(ナガグツ)の肉系キャッチが流用されるため、見出しキャッチは出さず料理名のみ
        # 料理名の差し替え（ファイル名stem→表示名。空=その写真をフィードから外す）。
        #   同名は1枚にまとまる（near-duplicate写真のため）。オーナー確認済みドラフト。
        "feed_names": {
            "hiyoko_01": "",            # 集合写真→スキップ
            "hiyoko_02": "蒸し餃子",
            "hiyoko_03": "キャラ肉まん（トラ）",
            "hiyoko_04": "キャラまん（ペンギン＆ひよこ）",
            "hiyoko_05": "キャラまん",
            "hiyoko_06": "ペンギンまん",
            "hiyoko_07": "",            # 集合写真→スキップ
            "hiyoko_08": "ひよこまん",
            "hiyoko_09": "キャラまん盛り",
            "hiyoko_10": "点心（蒸し物）",
            "hiyoko_11": "麻辣料理",
            "hiyoko_12": "",            # ドリンク→スキップ
        },
        "region": "梅田・堂山町", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_hiyoko",
        "folders": {"food": "1asJ1yiWl-dQO0vLWwve3yE7i3-iZQ0yh",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "ランチ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_chinese.json", "fallback_phrase": "梅田の町中華、ひよこ飯店。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/hiyoko.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "chachan": {
        "account": "chachan", "store_name": "ちゃーちゃん", "handle": "@chachan_umeda",
        "rail_label": "ちゃ〜ちゃん · 梅田", "feed_kicker": "大衆居酒屋", "feed_no_sub": True,   # 既定のNAGAGUTSU/MEAT BAR漏れを上書き（英語サブも非表示）
        # 料理名の差し替え（ファイル名stem→表示名）。集合写真は商品名でなく一言キャッチを入れる（オーナー方針）。
        "feed_names": {
            "chachan_01": "みんなで、わいわい。",   # 集合写真→一言キャッチ
            "chachan_02": "チーズボール",
            "chachan_03": "チーズボール盛り",
            "chachan_04": "おでん大根",
            "chachan_05": "餅巾着",
            "chachan_06": "揚げたて、盛りだくさん。",  # 集合写真→一言キャッチ
            "chachan_07": "つみれ",
            "chachan_08": "玉子豆腐",
            "chachan_09": "宴会はおまかせ。",       # 集合写真→一言キャッチ
            "chachan_10": "今夜は贅沢に乾杯。",      # 集合写真→一言キャッチ
            "chachan_11": "餃子",
            "chachan_12": "味しみ大根",
        },
        "region": "大阪・梅田", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_chachan",
        "folders": {"food": "1FPENMfmZZWuGIObTPutiyPdtfnYC9Bd4",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_izakaya.json", "fallback_phrase": "東通りの夜は、ちゃーちゃんで。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/chachan.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "taidai": {
        "account": "taidai", "store_name": "料理と酒 たいだい", "handle": "@ryorito_sake_taidai",
        # ぎふや福岡天神の見た目（短冊型）に揃える。料理・ロゴは自前のまま。
        "feed_style": "gifuya", "feed_ribbon": "梅田", "feed_ribbon_size": 84,
        "feed_no_catch": True,   # 専用captionsが無く他店(ナガグツ)の肉系キャッチが流用されるため、見出しキャッチは出さず料理名のみ
        # 料理名の差し替え（ファイル名stem→表示名。空=その写真をフィードから外す）。同名は1枚にまとまる。
        "feed_names": {
            "S__102326284_0": "だし巻き卵",
            "S__102326285_0": "チーズ焼き",
            "S__102326286_0": "鶏の照り焼き",
            "S__102326287_0": "鶏のゆず香味焼き",
            "S__102326288_0": "天ぷら盛り合わせ",
            "S__102326289_0": "鶏むね刺し",
            "S__102326290_0": "つくね",
            "S__102326292_0": "山芋鉄板焼き",
            "S__102326293_0": "山芋鉄板焼き",
            "S__102326295_0": "",         # 盛り合わせ＋日本酒→スキップ
            "S__102326297_0": "鶏のゆず焼き",
            "S__102326298_0": "梅水晶",
            "S__102326299_0": "だし巻き卵",
            "S__102326300_0": "つくね",
            "S__102326301_0": "たたききゅうり",
            "S__102326302_0": "鶏のゆず焼き",
            "S__102326303_0": "鶏刺し",
        },
        "region": "大阪・梅田", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_taidai",
        "folders": {"food": "15aGYVoYZN_o0y47F8po4L6Wshgkh4BiU",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_izakaya.json", "fallback_phrase": "梅田の夜は、たいだいで一献。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/taidai.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "kumatori": {
        "account": "kumatori", "store_name": "熊の鳥焼", "handle": "@kuma_toriyaki",
        # フィード意匠＝「烏丸型(和モダン)」。鮨処すさび湯(karasuma)と同じ墨地＋金罫＋縦書き地名＋明朝屋号。
        #   ※意匠だけ烏丸型を流用。店は実在の大阪・梅田(堂山町16-13)＝地名/住所は梅田で統一（店舗受付シート）。
        #   karasuma_feed_design.render_tate_k(10=地名特大・明朝)で1枚ずつ焼く。
        "feed_style": "wamodan", "feed_place": "梅田",
        "feed_names_keep_all": True,   # 同名（焼き鶏の部位違い等）でも写真ごと別カード
        # 料理名の差し替え。集合写真は一言キャッチ。※鶏刺し/たたきの部位は推定（オーナー確認推奨）。
        "feed_names": {
            "kumatori_food_01": "とろろ素麺",
            "kumatori_food_02": "鶏の照り焼き",
            "kumatori_food_03": "鶏の照り焼き定食",
            "kumatori_food_04": "鶏すき焼き",
            "kumatori_food_05": "鶏すき小鉢",
            "kumatori_food_06": "鶏つくねハンバーグ",
            "kumatori_food_07": "つくねハンバーグ定食",
            "kumatori_food_08": "鶏南蛮（タルタル）",
            "kumatori_food_09": "鶏唐揚げ定食",
            "kumatori_food_10": "鶏の生姜焼き",
            "kumatori_food_11": "手羽先の唐揚げ",
            "kumatori_food_12": "炭火で、香ばしく。",   # 集合写真→キャッチ
            "kumatori_food_13": "炭火の鶏を、心ゆくまで。",  # 集合写真→一言キャッチ
            "kumatori_food_14": "鶏づくしの贅沢盛り。",  # 集合写真→キャッチ
            "kumatori_food_15": "仲間と、鶏を囲んで。",   # 集合写真→キャッチ
            "kumatori_food_16": "鶏づくし、勢ぞろい。",      # 集合写真→一言キャッチ
            "kumatori_food_17": "今日は鶏で一献。",          # 集合写真→一言キャッチ
            "kumatori_food_18": "自家製ポテトサラダ",
            "kumatori_food_19": "ポテトサラダ盛り",
            "kumatori_food_20": "鶏とアボカド",
            "kumatori_food_21": "鶏とニラ炒め",
            "kumatori_food_22": "鶏もも焼",
            "kumatori_food_23": "鶏むね焼",
            "kumatori_food_24": "鶏せせり焼",
        },
        "region": "大阪・梅田", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_kumatori",
        # 自前の実焼き鳥写真24枚＋ロゴを保有（借用はやめ自店フォルダを使用）。
        "folders": {"food": "1DeKJUdLtdo7o25N7GVA_yUcVnYVxvrYN",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_yakitori.json", "fallback_phrase": "薪と炭で焼き上げる、究極の焼き鳥。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/kumatori.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "tanukiya": {
        "account": "tanukiya", "store_name": "味のたぬきや", "handle": "@ajino_tanukiya",
        # ぎふや福岡天神の見た目（短冊型）に揃える。料理・ロゴは自前のまま（borrowではない）。
        "feed_style": "gifuya", "feed_ribbon": "梅田", "feed_ribbon_size": 84,
        "feed_no_catch": True,   # 専用captionsが無く他店(ナガグツ)の肉系キャッチが流用されるため、見出しキャッチは出さず料理名のみ
        # 料理名の差し替え（ファイル名stem→表示名。空=その写真をフィードから外す）。同名は1枚にまとまる。
        "feed_names": {
            "tanukiya_01": "おでん盛り合わせ",
            "tanukiya_02": "おでん盛り合わせ",
            "tanukiya_03": "おでん盛り合わせ",
            "tanukiya_04": "牛すじ煮込み",
            "tanukiya_05": "鍋（豚しゃぶ）",
            "tanukiya_06": "串かつ盛り合わせ",
            "tanukiya_07": "",            # 集合写真→スキップ
            "tanukiya_08": "焼きとん",
            "tanukiya_09": "串かつ盛り合わせ",
            "tanukiya_10": "串かつ盛り合わせ",
            "tanukiya_11": "鍋",
            "tanukiya_12": "鍋",
        },
        "region": "大阪・梅田", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_tanukiya",
        "folders": {"food": "1YgG7KOOppZ7krwUVqo3mISwG6k0-nSqF",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_izakaya.json", "fallback_phrase": "梅田の夜は、たぬきやで一杯。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/tanukiya.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "lucua": {
        "account": "lucua", "store_name": "ルクアLargo", "handle": "@largo_lucua",
        "rail_label": "LARGO · LUCUA",   # フィード左帯（既定のNAGAGUTSU表記を上書き＝ブランド漏れ防止）
        "own_logo_id": "1VzYOytBs29lUUjTaGEUe4JzOpofQyfen",   # 自店フォルダ（ロゴはここから）
        "region": "梅田・ルクア", "theme": "italian", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_lucua",
        # 料理写真投入までナガグツ画像を借用（railラベルがLARGO表記なのでロゴ事故なし）。実写真が入ったら 1VzYOytBs29lUUjTaGEUe4JzOpofQyfen へ戻す
        "folders": {"food": "198v4GTeAMNbQJrSikPpQtFe314eUjBJU",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": YOSHOKU_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_cafe.json", "fallback_phrase": "ルクアで、ワインと一皿を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/lucua.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "kadoma": {
        "account": "kadoma", "store_name": "門真Largo", "handle": "@kadoma_largo",
        "rail_label": "LARGO · KADOMA",   # フィード左帯（既定のNAGAGUTSU表記を上書き＝ブランド漏れ防止）
        "own_logo_id": "1y0Jsr56FstTXasbyva8MBleWwPCfEsul",   # 自店フォルダ（ロゴはここから）
        "region": "大阪・門真", "theme": "italian", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_kadoma",
        # 料理写真投入までナガグツ画像を借用（railラベルがLARGO表記なのでロゴ事故なし）。実写真が入ったら 1y0Jsr56FstTXasbyva8MBleWwPCfEsul へ戻す
        "folders": {"food": "198v4GTeAMNbQJrSikPpQtFe314eUjBJU",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": YOSHOKU_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_cafe.json", "fallback_phrase": "門真で、ワインと一皿を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/kadoma.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    "ndanda": {
        "account": "ndanda", "store_name": "んだんだ", "handle": "",
        "rail_label": "んだんだ · 新宿", "feed_kicker": "北国酒場", "feed_no_sub": True,   # 既定のNAGAGUTSU/MEAT BAR漏れを上書き（英語サブも非表示）
        # 料理名の差し替え。集合写真は商品名でなく一言キャッチ（オーナー方針）。
        "feed_names": {
            "ndanda_food_01": "肴いろいろ、ちょい飲みに。",  # 集合写真→一言キャッチ
            "ndanda_food_02": "かま塩焼き",
            "ndanda_food_03": "かけそば",
            "ndanda_food_04": "海鮮刺し盛り",
            "ndanda_food_05": "本日の鮮魚盛り",
            "ndanda_food_06": "今日のおすすめ、勢ぞろい。",  # 集合写真→一言キャッチ
            "ndanda_food_07": "海鮮ユッケ",
            "ndanda_food_08": "あれこれ少しずつ。",          # 集合写真→一言キャッチ
            "ndanda_food_09": "だし巻き玉子",
            "ndanda_food_10": "ざるそば",
            "ndanda_food_11": "海鮮漬け（卵黄）",
            "ndanda_food_12": "ざるうどん",
            "ndanda_food_13": "つくね串",
            "ndanda_food_14": "鶏の照り焼き串",
            "ndanda_food_15": "豚バラ串",
            "ndanda_food_16": "肉豆腐",
            "ndanda_food_17": "肉豆腐小鉢",
            "ndanda_food_18": "玉子豆腐",
            "ndanda_food_19": "玉子豆腐盛り",
            "ndanda_food_20": "玉子豆腐（冷）",
            "ndanda_food_21": "焼きおにぎり",
            "ndanda_food_22": "いか造り",
            "ndanda_food_23": "海鮮丼（卵黄）",
            "ndanda_food_24": "焼き筍",
        },
        "region": "東京・新宿", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_ndanda",
        "folders": {"food": "1f5_K8i-O-8LxVAAFIIhH8PGrZOmztTwA",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": FOOD_ONLY_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_izakaya.json", "fallback_phrase": "新宿で、東北の酒肴を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/ndanda.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
    # GOLD横浜ジョイナス：画像フォルダ（amami所有／botサービスアカウントに共有済み）。
    #   「外観・内観」サブフォルダに撮影データの実内観を配置＝宴会/席ベースを生成（料理写真が入れば最終化）。
    "goldyokohama": {
        "account": "goldyokohama", "store_name": "GOLD横浜ジョイナス", "handle": "",
        "rail_label": "GOLD · YOKOHAMA",   # サイドレール縦書き（既定NAGAGUTSU表記＝ブランド漏れ防止）
        # GOLD系列はロゴ共通。自店フォルダにロゴが無いので GOLD梅田フォルダのGOLDロゴを使う。
        "own_logo_id": "1gQ3DIeR-ZvC6B4GJzJvxj3jyyxD_G6ld",
        "region": "横浜・ジョイナス", "theme": "italianbar", "sheet_id": SANJO_SHEET_ID, "tab_suffix": "_goldyokohama",
        "folders": {"food": "19WnVQZO-ZrQBm20Hb4VeJagpOwQXq5Yg",
                    "music_uptempo": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_", "music_normal": "1pk6Lq_TKK4MRWLYRowOjjRRFUfBbyYh_"},
        "patterns": YOSHOKU_PATTERNS, "exclude_cats": ["ロゴ", "外観", "内観", "音楽", "集合", "コース", "ドリンク", "飲み"],
        "food_flat": True, "phrases_file": "phrases_type_french.json", "fallback_phrase": "横浜の夜は、GOLDで乾杯を。",
        "pwa_url": "https://amami-cell.github.io/susabiyu-media/app/goldyokohama.html",
        "slots_holiday": [11, 18, 20], "slots_weekday": [11, 18, 20],
    },
}

# fetch_*.py が読む Drive フォルダ環境変数（未設定なら各スクリプトの既定＝三条）。
_FOLDER_ENV = {
    "food": "GENRE_FOOD_ID",
    "logo": "GENRE_LOGO_ID",
    "sake": "GENRE_SAKE_ID",
    "interior": "GENRE_INTERIOR_ID",
    "event": "GENRE_EVENT_ID",
    "music_normal": "GENRE_MUSIC_NORMAL_ID",
    "music_uptempo": "GENRE_MUSIC_UPTEMPO_ID",
}


def get_store(account=""):
    """account に対応する店舗設定を返す。未登録の非空 account は三条ベース＋接尾辞で最低限動く。"""
    account = (account or "").strip()
    base = dict(STORES[""])
    if not account:
        return base
    st = STORES.get(account)
    if st is None:
        st = dict(base)
        st.update({"account": account, "tab_suffix": "_" + account})
    return dict(st)


def apply_fetch_env(store):
    """店舗の Drive フォルダ＋文言ファイルを fetch_*.py / captions.py 用の環境変数に反映。
    account="" の三条では何も書き換えない＝従来動作を保証。"""
    folders = store.get("folders") or {}
    for key, env_name in _FOLDER_ENV.items():
        val = folders.get(key)
        if val:
            os.environ[env_name] = val
    # 店舗（非空account）だけキャプション文言・非料理カテゴリ除外を設定。三条は従来のまま。
    if store.get("account"):
        pf = store.get("phrases_file")
        if pf and os.path.exists(pf):
            os.environ["PHRASES_FILE"] = pf
        if store.get("fallback_phrase"):
            os.environ["STORE_FALLBACK_PHRASE"] = store["fallback_phrase"]
        excl = store.get("exclude_cats")
        if excl:
            os.environ["GENRE_EXCLUDE_CATS"] = ",".join(excl)
        # ファイル名だけで外す除外（フォルダ名には効かせない）。こまつ原の「ランチ・コース」フォルダ
        #   （＝昼メニュー）に混在するコース写真(○○コース.jpg)を、フォルダを残したまま外す用。
        exf = store.get("exclude_files")
        if exf:
            os.environ["GENRE_EXCLUDE_FILES"] = ",".join(exf)
        if store.get("food_flat"):
            os.environ["GENRE_FOOD_FLAT"] = "1"
        if store.get("story_logo_scale"):
            os.environ["STORY_LOGO_SCALE"] = str(store["story_logo_scale"])
        rln = store.get("round_logo_names")
        if rln:
            os.environ["GENRE_LOGO_ROUND_NAMES"] = ",".join(rln)


def strip_brand(name, store):
    """借り物写真の料理名から他店ブランド語を除去する（store["name_strip"] の各パターン）。
    例：こまつ原がぎふや写真を間借り中、「ぎふやの明太出汁巻き」→「明太出汁巻き」。
    name_strip 未設定の店は一切変えない（＝既存店に無影響）。除去で空になったら元名を返す。"""
    pats = store.get("name_strip") or []
    if not pats:
        return name
    import re as _re
    s = str(name or "")
    for p in pats:
        s = _re.sub(p, "", s)
    s = _re.sub(r"[ 　]{2,}", "　", s).strip(" 　・-")
    return s or str(name or "")


def render_props(store):
    """Remotion レンダリングに渡す店舗ブランド props（storeName/handle/region/theme）。
    theme は洋食おしゃれテンプレ(YoshokuDish等)の配色切替に使う（italian/french 等・空=既定）。"""
    return {
        "storeName": store["store_name"],
        "handle": store["handle"],
        "region": store["region"],
        "theme": store.get("theme", ""),
        # 左サイドレール（雑誌テンプレPageE）の縦書きラベル。空=既定「NAGAGUTSU · MEAT BAR」に
        # フォールバック（ナガグツ本体は従来どおり）。他店は自店名で店舗横断の NAGAGUTSU 表記を防ぐ。
        "railLabel": store.get("rail_label", ""),
        # 地名(region)のフォント倍率。既定1＝他店は従来どおり。長い/小さい地名の店だけ大きくする。
        "regionScale": store.get("region_scale", 1),
        # 縦書き料理名（短冊/お品書き）のフォントpxと、2列折り返しの閾値（文字数）。
        #   既定 40 / 0（=折り返さない）＝他店は従来どおり。長い料理名の店だけ縮小＋折返しする。
        "nameSize": store.get("dish_name_size", 40),
        "nameWrap": store.get("dish_name_wrap", 0),
        # お品書き(OshinaTate)で写真が奇数＝最後の1枠が余る時に差し込む内容。
        #   tail="text"=筆文字キャッチを木目抜きで（札/枠/周辺文字なし）／"logo"=店舗ロゴ／""=空きのまま。
        #   既定 "" ＝他店(三条等)は従来どおり空き＝無影響。tailWood は木目抜きに使うpublic画像。
        "tail": store.get("oshina_tail", ""),
        "tailText": store.get("oshina_tail_text", ""),
        "tailLogo": store.get("oshina_tail_logo", ""),
        "tailWood": store.get("oshina_tail_wood", ""),
    }


def app_tab(store, base="承認待ち"):
    """店舗別の承認待ちタブ名（三条＝無印）。"""
    return base + (store.get("tab_suffix") or "")

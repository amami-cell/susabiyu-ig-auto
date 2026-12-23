# 共有ドライブ【撮影データ】→各店取得フォルダ の新着自動コピー

## これは何か
共有ドライブ `【撮影データ】`(id `0AIg4iI2aCDfIUk9PVA`) に新しく追加された**料理・ドリンク写真**を、
各店の取得フォルダ(= bot `infomart-bot@…` 所有。インスタ自動投稿のfetch元)へ**新着分だけ**コピーする仕組み。
これで各店の写真プールが自動で増え続け、「先週と同じ写真が今週also出る(プール枯渇)」の再発を防ぐ。

## なぜ GitHub Actions ではなく Claude の定時タスクなのか（重要な制約）
- インスタ投稿系の GitHub Actions は Secret `GOOGLE_CREDS_B64` = サービスアカウント `infomart-bot@infomart-automation-498709.iam.gserviceaccount.com` で動く。
- **この bot は共有ドライブ【撮影データ】のメンバーではない＝共有ドライブを読めない。** 管理者追加(方法A)はオーナーが閲覧者権限のため不可だった。
- 共有ドライブを読めるのは **Claude セッションの Google ドライブ連携(= オーナー amami のアカウント)** だけ。連携は共有ドライブを閲覧でき、かつ各取得フォルダ(bot所有)に `canAddChildren=true`(追加権限)を持つ。
- よって「共有ドライブ→取得フォルダへコピー」は **Claude セッションの連携でのみ実行可能**。
  → 毎日の定時タスク(スケジュール)が Claude セッションに発火し、連携経由でコピーする。

## 状態ファイル
`susabiyu-remotion/drive_sync_state.json`
- `excludeFolderNameContains`: この語を名前に含むサブフォルダ配下は**コピーしない**(内観/外観/スタッフ/ロゴ/メニュー等)。
- `perRunPerStore`(=`perRunCapPerStore`): 1回の実行で1店あたり最大コピー枚数。
- 各店 `stores.<key>`:
  - `dest`: コピー先フォルダID(bot所有)。`destTitle`: 取り違え防止の確認用タイトル。
  - `walk`: 共有ドライブ内で再帰的に走査するフォルダID群(その店の撮影データ親フォルダ)。
  - `nameDiscover`: 設定時は、共有ドライブ内で名前にこの語を含むフォルダを毎回探して走査対象に加える(例: ナガグツは年度フォルダ下に散在するため名前探索)。
  - `includeNameContains`: 設定時は、画像の直上フォルダ名にこの語を含むものだけ採用(例: 烏丸=すさび湯の複合フォルダから烏丸分だけ)。
  - `excludeFolderNameContainsExtra`(任意): その店だけの追加除外語。グローバル `excludeFolderNameContains` と**和集合**で判定する(例: goldyokohama は stores.py の exclude_cats に合わせ コース/ドリンク/集合/飲み を追加除外)。
  - `since`: 前回同期の基準時刻(ISO8601 UTC)。これより `createdTime` が新しい画像だけが対象。**過去日(例 2000-01-01)にすると既存分も対象＝初期流し込み**になる。新店追加や、ソースにまだ料理が無く後日アップされる店(例 goldyokohama)は過去日にしておくと、料理がアップされ次第 自動で取り込まれる。
  - `copiedSrcIds`: 直近コピー済みの元ファイルID(境界重複の二重コピー防止。`copiedSrcIdsCap` 件で打ち切り)。

## 1回の実行手順(定時タスク発火時)
GitHub操作は `gh api` REST。ドライブ操作は Google ドライブ連携(`mcp__Google_Drive__*`)。重い列挙/コピーは general-purpose サブエージェントに委譲してよい。

1. `gh api repos/amami-cell/susabiyu-ig-auto/contents/susabiyu-remotion/drive_sync_state.json` で `content`(base64)と `sha` を取得→デコードしてJSON化。
2. 各店 `<key>` について:
   a. 走査対象フォルダ集合を作る: `walk` の各ID + (`nameDiscover` があれば) `search_files(name contains '<語>' and mimeType='application/vnd.google-apps.folder')` で見つかったフォルダID。
   b. 除外サブフォルダID集合を作る: 各走査フォルダ配下の `mimeType='application/vnd.google-apps.folder'` を列挙し、名前が `excludeFolderNameContains`(＋その店に `excludeFolderNameContainsExtra` があれば和集合) のどれかを含むものを除外集合に入れる。
   c. 新着画像を列挙: 各走査フォルダについて
      `search_files("'<folderId>' in ancestors and mimeType contains 'image/' and createdTime > '<since>'", excludeContentSnippets=true, pageSize=100)`(大きければ保存ファイルを `python3 -I`/`jq` で parse、nextPageTokenでページング)。
   d. フィルタ: 画像の `parentId` が除外集合にあるものを捨てる。`includeNameContains` があれば、親フォルダ名にその語を含むものだけ残す。`copiedSrcIds` に既にあるIDは捨てる。`createdTime` 昇順で先頭から `perRunPerStore` 枚に制限。
   e. コピー: 各画像 `copy_file(fileId=<id>, parentId=<dest>, title="sd_"+<key>+"_"+<元title>)`。タイトル衝突は `_2` 等で区別。一時エラーは2〜3回再試行、恒久失敗はスキップ。
   f. 状態更新: `since` = コピーした画像の最大 `createdTime`(無ければ据え置き)。`copiedSrcIds` に今回の元IDを追加し、末尾 `copiedSrcIdsCap` 件に切り詰め。
3. いずれかの店で `copied>0` の場合のみ:
   - 更新後JSONを `gh api -X PUT …/contents/susabiyu-remotion/drive_sync_state.json` に `message`/`content`(base64)/`sha`/`branch=main` でコミット。
   - `gh api repos/amami-cell/susabiyu-ig-auto/actions/workflows/photo_inventory.yml/dispatches -X POST -f ref=main`(在庫パネル更新)。
   - ユーザーへ1行/店の要約(例「ぎふや +12、こまつ +8」)を報告。
4. 全店 `copied=0`(新着なし)なら: コミットも報告もせず静かに終了。

## 安全策・運用メモ
- コピー先は `dest` フォルダのみ。それ以外への書き込み/変更は一切しない。共有ドライブは読み取りのみ。
- 料理判定はフォルダ名ガード(除外/包含)で担保。1枚ずつの目視はしない。万一料理以外が混じったら確認アプリのグリッドで差し替え可能。
- 新店/横浜GOLD等を増やすときは `stores` に `dest`/`walk`(または`nameDiscover`)/`since=今`/`copiedSrcIds:[]` を追記するだけ。
- `since` を過去にすると過去分を取りに行く(初期流し込みに使える)。通常はいじらない。
- この同期は Claude のドライブ連携が要るため、Actionsのcronには移せない(botが共有ドライブを読めないため)。

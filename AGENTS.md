# 開発ルール（エージェント共通）

このリポジトリは、複数のAIエージェント（Claude Code／マル）と所有者（マサト）が触る。作業前に必ずこのファイルを読むこと。

## 同時作業の禁止
- 同じリポジトリを複数のエージェントが同時に編集しない。作業を始める前に、作業中ブランチや未マージのPRがないか確認する。
- 作業前に必ず最新の main を取り込む。

## ブランチとマージ
- 作業は必ずブランチで行う。main へ直接 push しない。
- マージとデプロイは所有者（マサト）の確認後。勝手にマージしない。
- 作業が終わったら、変更内容・検証結果・見送ったことを PR の説明かレポートファイル（Markdown）に残す。

## 変更の作法
- 依頼された範囲だけを変更する。ついでのリファクタリングや無関係な整形をしない。
- URL・canonical・広告まわり・外部APIの契約や課金まわりは、明示の依頼がない限り変更しない。
- 既存ページ・既存機能の挙動を変える変更は、変更前後で差分を確認して報告する。

## 報告
- 完了報告には「何を変えたか」「どう検証したか」「やらなかったこと・未確認のこと」を含める。
- 事実と推測を分けて書く。確認できていないことは未確認と明記する。

## このリポジトリ固有の注意
対象サイト：https://tenrankai.netaful.jp/（展覧会ポチ。首都圏の主要館と国立館の展覧会を、会期・館・都道府県でまとめる非公式サイト）。設計と運用は `README.md`。

- 記録・表示するのは**事実だけ**（展覧会名・館名・区分・会期と前期／後期・会場・休館日・開館時間・観覧料（公式の文章のまま、要点のみ）・公式ページへのリンク）。**公式の説明文と画像は、保存も表示もしない**（全館のサイトポリシーが無断複製を禁止）。`data/exhibitions/` にも本文を入れない。og:image も使わない。
- 非公式である旨はフッターと about に出している。消さない。フッター開示文はポチ共通の統一文（`generate_site.disclosure_text`）。
- 公式の曖昧な終了表現（「2027年1月中旬予定」など）は `end_note` に原文のまま残し、日付を作らない。仮称のタイトルは仮称のまま出す。
- **対象から外している館**（2026-12-24 オーナー承認の依頼文）: 京都国立博物館（リンクは営利目的でなければ自由）、上野の森美術館（非商用のみ・トップページへのリンク）、府中市美術館（情報の利用は市への連絡が必要。2026-12-27 オーナー判断）、大阪中之島美術館（REST が403）、東京都現代美術館（一覧がJS必須）。足すときは所有者の判断を取ってから。横浜美術館は「別の媒体に転載不可」と文言が最も強いため、2026-12-24 にオーナーが外すと決めた（巡回・データとも削除済み）。
- 公式サイトへのアクセスは、館ごとの `max_requests_per_run`（日次の上限）と同じホストへの間隔8秒以上（`config.json` の `crawl.request_interval_seconds`、下限はコードで8秒）を守る。UA は `TenrankaiPochi/1.0 (+https://tenrankai.netaful.jp/)` だけを使い、**偽装UAは使わない**。robots.txt はホストごとに確認する。401・403・429・チャレンジ画面が出たら**その館は即停止**し、回避せず報告する（他館は続けてよい）。robots.txt 自体が401・403のときも「全許可」とはみなさず止める。ブロックが出たホストには、その回は同じホストのほかの館からもアクセスしない（`crawl.Getter.blocked_hosts`）。
- 開発中も公式を叩くのは必要最小限にする。パーサーは `tests/fixtures/` の保存ページで直す（`python3 scripts/crawl.py --offline tests/fixtures`）。
- 東京国立近代美術館（momat）は 2026-12-24 の初期取り込み中に個別ページで403が出て止めた（データなし）。同じホスト（www.momat.go.jp）の国立工芸館（craft）も `paused` で巡回を止めている（取り込み済みの197件は残す。残すかどうかは所有者の判断待ち）。再開するかは所有者の判断。回避策（UA変更・間隔の短縮・別経路）は試さない。同じホストの館を足すときは、片方を止めたらもう片方も止める（`tests/test_museums.py` の `test_same_host_museums_paused_together`）。
- マルのVM（プロキシ経由）では、Python の urllib が WordPress REST の chunked 応答を途中で切られる（IncompleteRead。curl では切れない）。初期取り込みの REST 3館は HTTP クライアントだけ curl に替えて取った（取得の決まりは同じ）。GitHub Actions 上で urllib が切れないかは未確認なので、初回の update 実行で REST 型のうち停止中でない teien が ok になるかを見る（momat・craft は停止中）。
- 過去分の取り込み（`--backfill`）は初期データ作成用で、個別ページを館ごとに数十〜百件以上取る。再実行するときは所有者の確認を取り、`--only` で館を絞る。
- 歯止め（一覧0件・IDの形が不正／重複・`min_entries` 未満・前回から `drop_ratio` 未満に減少・会期が読めない割合が `max_unreadable_ratio` 超）に当たった館は、データを1件も書き換えずに失敗として止まる。しきい値を変えるときは README の表とテストを一緒に直す。一覧から消えた展覧会は消さない（アーカイブとして残す）。
- 会期パーサー（`scripts/periods.py`）や館のパーサーを直したら、`python3 -m unittest discover -s tests` を通し、README の「パーサーの対応範囲」を更新する。
- 生成物（`docs/`）は直接直さない。`python3 scripts/generate_site.py` で作り直す。
- 広告（AdSense）・GA4の値は `config.json`。変更は明示の依頼があるときだけ（空の間はタグも開示文も出ない）。
- Cloud Scheduler・DNS・GA4・GSC・GitHub Pages・ポチフル連携の設定は、所有者の確認なしにしない。GitHub Actions を勝手に実行しない。
- 綴りに注意：ドメインは **netaful.jp**（l は1つ）、GitHub は **netafull**（l は2つ）。

### 館の追加手順
1. 下調べ：robots.txt・サイトポリシー（自動取得の禁止条項、リンク条件）・一覧の取り方（サイトマップ／REST／RSS／静的一覧の順に優先）を確認する。リンク条件が「営利目的でなければ」「トップページのみ」の館は所有者の判断を取る。
2. 一覧と個別ページを1〜2件だけ取得して `tests/fixtures/<館>-*.html` に保存する（取得は間隔を空けて最小限に）。
3. `scripts/museums/<slug>.py` を作る。`MUSEUM`（slug・name・pref・city・official_url・base_url・kind・order・max_requests_per_run・detail_per_run・min_entries・source_note）と `list_entries(get, today[, known, backfill])`、必要なら `parse_detail(html, entry, today)` と `FIXTURE_MAP`。slug はファイル名と同じ英小文字。都道府県が新しければ `crawl.PREFS` と `generate_site.PREF_SLUGS` に足す。
4. `tests/test_museums.py` に代表的な1件のテストを足し、`python3 scripts/crawl.py --offline tests/fixtures --only <slug> --data-dir /tmp/x` で確認する。
5. 初回は `--only <slug> --backfill --initial` で取り込み、README の館の表（取得方法・件数・取り込んだ期間）を更新する。

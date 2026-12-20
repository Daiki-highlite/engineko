# ENGINEKO 投稿室 / on-demand Worker

対象: Slack の int-engineko-コミュニテイ。公開先は指定した1つの Instagram プロアカウント。早川・玉田のみ操作可能。外部用・広告・DMの権限不要。定時レポート、ポーリング、Cron、常駐サーバーは使わない。Cloudflare Queue は明示的な依頼とその結果処理のためだけに起動する。

## 使い方（接続・検証後）

| Slack 操作 | 処理 |
|---|---|
| `@ENGINEKO Post Desk 投稿` + 改行 + 完成文 + JPEG | そのまま公開。成功リンク・過去3投稿の実測値・次回改善案をスレッドで返信 |
| `@ENGINEKO Post Desk 文案` + 改行 + 確認済みの特徴 + JPEG | 英語主軸＋日本語の未公開文案3案。写真・事実・ブランドの研究知識を根拠に提案 |
| `@ENGINEKO Post Desk 分析` | 直近3投稿の実測値、保存率・シェア率・フォロー率、次回検証仮説 |
| `@ENGINEKO Post Desk 週次` | 現フォロワー数、2027-02-28の1万人目標に必要な純増ペース、実測期間が十分なら週換算成長、3投稿分析 |
| グローバルショートカット Instagram文案相談 | 写真1〜3枚・特徴フォームから対象チャンネルに文案 |
| メッセージショートカット Instagramに投稿 | 対象チャンネルの許可ユーザーによる完成文・添付写真を公開 |

JPEGのみ、3MiB/枚まで、1〜5枚、4:5〜1.91:1。カルーセルは同じアスペクト比。横縦は事前に正規化。動画・PNG・リールは本版では未対応。1200文字以内の特徴、2200文字以内の完成文を入力。本システムは投稿を勝手に編集しない。

## 導入順序
1. Nodeの模擬テスト: `node --test test_worker.mjs`
2. CloudflareのアカウントがFreeプランであることを確認し、Workers / D1 / Queues / private KV / Workers AIを用意。R2、OpenAI API、有料AI Gatewayクレジットは不要。無料枠が尽きれば停止し、上位プランへ移行しない。
3. ダッシュボードからコードを配置する場合は生成済み `worker.bundle.js` を単一ESモジュールとして使用する。CLIの場合は `wrangler.example.toml` を `wrangler.toml` にコピーし、D1のIDを設定。 `npx wrangler d1 execute engineko-post-room --remote --file=schema.sql`。 `npx wrangler deploy`。
4. Workerの秘密変数として Slack署名シークレット、Bot Token、Instagram Token、メディア署名用ランダム文字列を設定する。秘密はコミットしない。
5. 一般変数を設定。Slackのworkspace/channel/user IDsとアプリIDは管理画面で確認。対象InstagramのIDとusernameの両方を照合。APIバージョンとモードをトークンの発行経路と一致させる。
6. Slackのアプリ設定をHTTP版manifestに変更する。Worker URLを2箇所に代入。Socket Mode・旧message購読を停止、`app_mention`に変更。ワークスペースへ再インストールして投稿チャンネルだけに招待。
7. Metaは所有するInstagramプロアカウントのみを認証。Facebook loginの場合は同じアカウントをFacebookページに連携、適切な権限を付与する。Unified loginを使う場合もAPI・権限・IDを検証する。テスト権限と公開状態はMeta要件次第。
8. `BRIDGE_MODE=dry_run` のまま実チャンネルで投稿、文案、分析、週次をテスト。実Instagramデータが読めない場合は承認・権限・トークンを確認。テスト中はインスタに投稿しない。
9. ユーザー確認の上 `BRIDGE_MODE=live` に変更し、承認済み素材で1回のみ投稿しリンクと数値を確認。エラー・結果不明はInstagramを直接確認し、安易に再投稿しない。

### 秘密変数
`SLACK_SIGNING_SECRET`, `SLACK_BOT_TOKEN`, `IG_TOKEN`, `MEDIA_SIGNING_SECRET`

### 一般変数
`SLACK_APP_ID`, `SLACK_TEAM_ID`, `SLACK_CHANNEL_ID`, `SLACK_BOT_USER_ID`, `SLACK_ALLOWED_USERS` (カンマ区切り), `IG_USER_ID`, `IG_EXPECTED_USERNAME`, `IG_VERSION`, `IG_AUTH_MODE` (facebook または instagram), `FREE_PLAN_CONFIRMED` (アカウントがWorkers Freeの場合だけtrue), `MEDIA_ORIGIN` (WorkerのHTTPSオリジン), `BRIDGE_MODE`

Slackの署名検証、時刻・対象ユーザー・チャネル確認、D1による重複防止、公開直前の対象アカウント再照合、結果不明時に再試行しない設計。Slackの添付はプライベートWorkers KVに15分間だけ置き、D1の有効期限・HMAC署名付きHTTPS URLを介してMeta/AIに渡す。処理終了後にD1リースを破棄し、KVを削除する。KV反映に65秒待つ。閲覧できるURL・認証情報をGitHubに置かない。観測できない指標は未取得と表示。データは呼び出した時点の累積値であり、日次の自動観測ではない。

## PDCA
毎週の定例で `週次` を実行。玉田が候補・素材の制作と投稿・数値検証を担当、早川が編集方針・優先順位・ブランド表現を判断。原則1回の実験で1要素だけ変更。比較には同形式・同観測窓・広告有無を確認する。D1の snapshots には投稿文を含む観測データを蓄積。24/72/168時間近辺で手動分析された場合のみ、比較用の observations に記録。データ不足の時点でAIの学習に基づく因果を断定しない。ファインチューニングは実績と人の評価が十分集まるまでは行わず、検索・プロンプトの改善で運用。

## 追加費用0円の運用ガード
- Workers Free の実際のアカウントプランを確認してから `FREE_PLAN_CONFIRMED=true`。契約を変更した場合は直ちにfalseに戻す。アカウント全体の無料枠停止を利用し、アプリ側の上限だけで請求0円を保証しない。
- Workers AIを利用。画像は Llama 3.2 11B Vision で観察し、Qwen3.8 27Bで英日文案・分析を生成。Llama利用前にモデルライセンスとAcceptable Use Policyに同意する必要がある。セットアップ担当者が確認して手動で有効化する。
- AIはアプリ全体でUTC日付ごとに最大20回まで。プロバイダの10,000 Neurons/日の無料割当が先に尽きた場合は失敗し、有料モデル・OpenAI APIへフォールバックしない。無料枠の残量は他Workersの利用状況にも左右される。
- KVは無料枠（1GB、1,000書き込み/日）を共有する。写真サイズ3MiB、最大5枚、AIは最大3枚で小規模運用。KV読み書き/Worker CPU/Queue上限エラーでは公開を保留する。
- 無料プランではWorker CPUが厳しいため、最初に実画像・連続呼び出しで検証する。画像のサイズ・枚数の制約を超える場合は手動運用に戻す。
- 参考: https://developers.cloudflare.com/workers-ai/platform/pricing/ ; https://developers.cloudflare.com/kv/platform/pricing/ ; https://developers.cloudflare.com/workers/platform/limits/

## 未公開状態
本番クラウド環境と各アカウントの権限が結び付くまでは模擬テストのみ。稼働確認は別途行い、実投稿成功を意味しない。

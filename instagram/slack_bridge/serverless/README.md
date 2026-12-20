# ENGINEKO 投稿室 / on-demand Worker（thread-v2）
対象は Slack `#int-engineko-コミュニテイ` のみ。公開先は指定された1つの Instagram プロアカウント。チャンネル内の全員が依頼・投稿案レビューを利用でき、公開承認は投稿案を送った本人だけ。常駐サーバー・定時処理・有料APIなし。

## 使い方は2通りのみ

| 契機 | 行われること |
|---|---|
| Botをメンション（コマンド不要） | 直近3投稿・フォロワー数・公開ニュースを取得 → 相関仮説と次の検証、判定指標をSlackスレッドに返信 |
| チャンネルに本文＋JPEG写真の新規メッセージ | AIがレビューし、原文または改善案の公開予定全文を提示 → 本人が同じスレッドに `OK` とだけ返信 → 承認内容を公開・InstagramのURLを返信 |

投稿前レビューでは写真と本文を確認したうえで、公開予定文を提示。重大な懸念や添付不備では公開保留となり、修正した案を新規投稿。写真だけのメッセージや明示的な「投稿」のみの場合は素材を揃える案内のみ。普通の会話、ファイル以外の資料、スタンプ、別チャンネル、別の人のOKは公開しない。承認は24時間以内、確認メッセージより後の本人の返信だけ有効。既存のショートカット・旧直接公開経路は無効。実公開モードへ切り替える前にdry_runでテスト。

JPEGのみ、3MiB/枚まで、1〜5枚、4:5〜1.91:1、カルーセルは同じアスペクト比。EXIFの向きは事前に正規化。動画・PNG・リールの**投稿**は未対応（既存リールの分析は可）。2200文字以内。AI画像解析は先頭最大3枚、残りは人が確認。無料枠等で画像AIに失敗した場合は文章だけのレビューであることを明示する。

## セットアップ
1. Node 24以上で `node --test test_worker.mjs`（SQLiteによる模擬承認→投稿→URL返却を含む）。
2. Cloudflare Workers Free / D1 / Queues / private KV / Workers AIを用意。`wrangler.example.toml` と `schema.sql` を利用。ダッシュボードでは `worker.bundle.js` を単一ESモジュールとしてデプロイ。
3. 秘密変数 `SLACK_SIGNING_SECRET`, `SLACK_BOT_TOKEN`, `IG_TOKEN`, `MEDIA_SIGNING_SECRET` を登録。認証情報はコミットしない。
4. 一般変数 `SLACK_APP_ID`, `SLACK_TEAM_ID`, `SLACK_CHANNEL_ID`, `SLACK_BOT_USER_ID`, `IG_USER_ID`, `IG_EXPECTED_USERNAME`, `IG_VERSION`, `IG_AUTH_MODE`, `FREE_PLAN_CONFIRMED`, `MEDIA_ORIGIN`, `BRIDGE_MODE` を照合。旧 `SLACK_ALLOWED_USERS` は参照しない。
5. Slack Events APIを `app_mention` と `message.groups` に設定。既存の `groups:history` スコープを使用。Botは指定プライベートチャンネルだけに招待。Webhook `https://<worker>/slack/events`。Interactivity・ショートカット・Socket Mode無効。
6. Metaで対象Instagramアカウントのみにプロフィール、投稿、インサイトの権限を付与。IDとusernameを公開直前にも照合する。
7. `BRIDGE_MODE=dry_run` でメンション、本文と写真、本人のOKを試す。既存の投稿が増えていないことを確認。公開予定文を確認したユーザーの了承後に `live` に切り替え、実際に許可された写真・本文で1回だけ本番検証。

## 安全・運用
署名とタイムスタンプ、チーム・チャンネル、本人、承認メッセージ時刻を照合。D1のジョブに公開予定文・写真IDとSHA256を記録。承認後に写真変更があれば公開しない。公開処理はD1のCASで1回のみ。旧直接投稿ジョブは拒否。公開結果不明時は自動再投稿せずInstagramを直接確認。写真はAIレビュー時にメタデータを削除し直接AIに送る。公開時だけプライベートKVの期限15分の署名URLを使い、処理後削除する。KV反映に65秒待つ。Cloudflare Freeに限定、AI呼び出し20回/UTC日、プロバイダ無料枠が尽きれば停止。有料フォールバックなし。

## PDCA
Slackの分析は「次の投稿でやること・相関仮説・実測根拠・次回判定基準」を最初に表示し、3投稿のリーチ/表示、保存・シェア・フォロー増・各率を改行して表示。観測不能は未取得。24/72/168時間に近い手動計測だけを同観測窓の比较データに蓄積する。少数・広告条件不明のときは相関を因果と断定しない。公開ニュースは固定のInstagram・日本工芸/収集/アートの Google News RSS を呼び出し時に取得、直近30日・出典・日付・リンク付き。競合Instagramの非公開Insightsや網羅的投稿データは取得しない。ニュース取得失敗は明示。目標は2027-02-28までの10,000人（達成保証ではない）。玉田が投稿検証責任者、早川が編集方針を判断。最初は各回1要素のみ変更し、データが蓄積されたらプロンプトとナレッジを改善する。モデルのファインチューニングは未実装。

## 技術参考
- https://docs.slack.dev/reference/events/message.groups/ （プライベートチャンネルの新規投稿・返信）
- https://developers.cloudflare.com/workers-ai/platform/pricing/ （無料枠）

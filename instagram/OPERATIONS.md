# 実測から次の撮影を決める

このフォルダは公開用。外部投稿は企画の参考に使い、成績判定と編集判断には運営するアカウントの記録だけを使う。loop.py はInstagramの投稿作成・公開をしない。計測・通知は設定後に実行する。初期状態ではスケジュールもDM送信も無効。

## 1　事前に決める

既存の11シリーズと別に、毎回ひとつの問いを設定する。たとえばB02なら、個体の寄りと群像のどちらから入ると接触が広がるか。主要指標は reach。B01は目の違いを比較したくなるか。主要指標は save。贈り物や帰宅の話題は share。目的を結果が出る前に選ぶ。

- 同一アカウント内で A→B、別の正当な運営アカウントでは B→A。各回の出す順をくじで決め、同じ曜日と投稿時刻も反転させる。片方に広告、片方にコラボが付いた組は分ける。複製の一斉投稿や自作の反応は母数に加えない。
- 映像テストは文章・音・尺・被写体を揃える。文章テストは一行目だけを変更。briefs.jsonl で A と B が同文なら撮影側を変える。素材を完全に揃えられなかった回は別の test ID にする。前後の投稿で干渉があるため、自然投稿の比較だけで因果を確定しない。
- 24時間で速報、72時間で持続、168時間で週末の見直し。累計値なので窓同士は合算しない。週次に反響上位と不発を各2件保存し、似たパターンで別の1本を作る。1月3〜5日の来場や受注は別台帳で確認し、投稿のリーチで代替しない。

## 2　数値を入れる

Python 3.10以上。コマンドはこのフォルダで実行。保存先はリポジトリの外の ~/.engineko-ig/。権限を絞り、同じ保存先で同時に複数の処理を走らせない。--dir で外部の別ディレクトリにも変更できる。以下はすべて架空の入力例。

```sh
mkdir -p -m 700 "$HOME/.engineko-ig"
python3 loop.py demo
```

**手動入力で始める場合**　observations.jsonl に1行1観測を追加して report を実行する。実際に表示された投稿別インサイトの累計を使う。未取得は null。observed は実際の取得日時。過去投稿の現在値を24時間値に置き換えない。

```json
{"account":"example","post":"900001","published":"2026-12-22T18:00:00+09:00","observed":"2026-12-23T18:15:00+09:00","format":"reel","mode":"organic","test":"B02_round1","variant":"A","hook":"group","kpi":"reach","reach":500,"saved":18,"shares":4,"likes":30,"views":720,"comments":1}
```

```sh
python3 loop.py report
```

- account は小文字のユーザー名、post はアカウント内で一意の投稿ID。任意の url は追跡パラメータを除いたInstagramのパーマリンク。時刻はタイムゾーン必須。
- format は reel、carousel、image。mode は organic、trial、paid、collab。hook は group、eye、process、gift、scene、question など一定の辞書に統一。test は比較する組で統一し、variant は A または B。単独の基準投稿は両方に - を入れる。kpi は reach、save、share。
- reach はリーチ数、save は saved÷reach、share は shares÷reach。JSONの率は小数。リーチ0や欠測は評価対象外。対象窓は投稿後 [24,26)、[72,75)、[168,174) 時間。各窓の最初の記録を採用する。窓外の手入力はエラー。投稿キーが同じでタグが矛盾する場合も止める。
- report の comparisons に同じアカウント・形式・配信区分・経過窓・test・主要指標ごとのA/B中央値、件数と B−A が出る。by_hook は入口別の分布の要約。各案4件未満は比較保留。それ以上も記述値。別アカウントで同方向か、単発の急増に依存していないかを確かめる。

**通知判定の仮設定**　同一アカウント・形式・配信区分・時間窓で、過去の観測を直近20投稿まで参照する。公開・取得とも対象より前で、主要指標を計算できる投稿に限る。8件以上、中央値が正、対象のリーチ100以上、対象の主要な反応5件以上、中央値の1.5倍以上で「反響候補」。reach 自体が主要指標なら100以上の条件が優先。初期は通常の集計だけを見て、4週間後に数値のばらつきと通知の頻度を確認する。小規模アカウントで基準に満たない場合も、日次の件数と保留理由を report で確認できる。1.5倍は運用上の仮置きで統計的有意差ではない。

## 3　編集の判断傾向

採用した文章だけを記録すると、採用率は常に100%になる。ボツ案も含め、レビューした時点で reviews.jsonl に1行ずつ残す。個人名やコメント全文は不要。編集した案は新しい draft ID にする。同じ案を同じ担当が再採点したら最新だけを集計する。

```json
{"time":"2026-12-21T13:00:00+09:00","account":"example","format":"carousel","draft":"B01_A_01","reviewer":"editor1","hook":"question","decision":"revise","reason":"too_abstract","brand":4,"specific":2,"send":3}
```

```sh
python3 loop.py judgments
```

| 項目 | 1点 | 3点 | 5点 |
|---|---|---|---|
| brand | 強い売り文句や誇張 | 語調は合うが他社でも言える | この猫の目線、瀬戸の土、人との縁が自然に伝わる |
| specific | 抽象語だけ | 被写体が分かる | どの細部を見ればよいか分かる |
| send | 誰に送りたいか浮かばない | 場面か受け手の片方が分かる | 具体的な相手と送る理由が両方浮かぶ |

decision は adopt／revise／reject。reason の候補は clear_detail、too_abstract、too_salesy、weak_open、unverified、tone、wrong_scene。担当・アカウント・形式・hook 別に採用率、修正率、見送り率、平均点、理由件数が出る。AI予測は reviewer を ai_v1 などに分け、人の判断前に非表示で残す。採否の正解率は行動指標と別管理。公開した案の draft と post の対応は非公開台帳で保持する。

**次の学習**　週ごとに「採用されたが反応が弱い」「修正後に反応が強い」例を読み、翌週の生成指示に具体例を一つ入れ替える。モデルの追加学習は未実施。検討する場合は自社権利のある元案と修正後の対だけを使い、同一キャンペーンが訓練と評価をまたがないようにし、直近期間は評価専用に残す。採否予測は現行の指示文と比較し、実測の改善は新しい公開テストで確かめる。外部の人気投稿を正解ラベルにしない。

## 4　自動取得とSlackのDM

実運用には管理するプロアカウントごとのInstagram Loginトークン、アプリに対応したAPIバージョン、投稿のメディアIDが必要。投稿後に plan.jsonl に登録する。短縮URLの末尾はAPIのメディアIDと異なる。ログイン、トークン更新、投稿IDの自動発見は実装範囲外。

```json
{"account":"example","post":"900001","published":"2026-12-22T18:00:00+09:00","format":"reel","mode":"organic","test":"B02_round1","variant":"A","hook":"group","kpi":"reach","token_env":"IG_TOKEN_PRIMARY"}
```

1. 非公開の環境変数で IG_VERSION と IG_TOKEN_PRIMARY を渡す。追加アカウントには IG_TOKEN_SECONDARY など別名を登録する。必要な権限の候補は instagram_business_basic と instagram_business_manage_insights。利用するアプリの構成で実機確認する。
2. python3 loop.py poll を実行。公開アカウント名と公開日時が一致する登録投稿のみを観測窓で取得し、observations.jsonl に追記する。Instagram APIの応答で欠測した指標は補完しない。APIで拒否されたら取得保留を確認し、手動入力でつなげる。未登録や窓外の投稿は取得しない。
3. 通知先のSlackメンバーIDを SLACK_RECIPIENT に、Botの認証を SLACK_BOT_TOKEN に設定する。必要な権限は im:write と chat:write。DMは指定された1人宛て。たまちゃんの宛先は公開ファイルに保存しない。権限付与や実送信は未実施。
4. 実送信するときだけ python3 loop.py poll --send を実行する。反響候補かつ直近2時間内の観測だけが対象。手入力の記録もこの条件に含む。delivery/ に宛先・投稿・観測窓別の記録を作る。タイムアウト時は pending で自動再送を止める。実際の受信を確認し、未送信が確実な場合に限り該当マーカーを外す。
5. 接続確認後の運用案は、非公開の実行環境で毎時15分に poll --send、翌朝に report、週1回 judgments。実データと認証情報、送信状態を公開Gitや公開CIログに置かない。スケジュール登録はこのコードに含まれない。

**通知例（合成値）**

> ENGINEKO ｜ 反響候補 ｜ 24時間時点<br>
> リーチ 500 ／ 保存 18 ／ シェア 4 ／ 閲覧 720<br>
> 保存率 3.60%　同じ条件の過去8件の中央値 1.60%（2.25倍）<br>
> 届いたアカウント数に対する保存数。見返す意向の手がかり。<br>
> 次は比較写真の並びだけを替え、見返したい構成を確認。

[Meta Insights API](https://developers.facebook.com/docs/insights/references/) ・ [MetaのInstagram APIコレクション](https://www.postman.com/meta/instagram/collection/6yqw8pt/instagram-api) ・ [指標と権限の補足資料](https://swastik.codes/marketplace/facebook/instagram-api/docs/) ・ [Slack conversations.open](https://docs.slack.dev/reference/methods/conversations.open/) ・ [Slack chat.postMessage](https://docs.slack.dev/reference/methods/chat.postMessage/)

オフラインの模擬応答で動作を確認した。実際のアプリの権限、APIバージョンとメディア形式ごとの対応指標、Slackワークスペースでの受信は未確認。

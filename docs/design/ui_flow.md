# 段階1の画面と操作フロー

本人がブラウザからJPY割引債を登録し、元のマーケットデータで **980,000.00 JPY**、訂正したマーケットデータで **979,020.49 JPY** を確認できるようにする。結果の償還CFからマーケットデータの採用CSV行に戻り、元ジョブを開き直して同じ98万円を再現するところまでを段階1の操作範囲とする。[UI方針](../plan_UI.md)・[ジョブ実行とAPI](execution_api.md)・[受入条件](acceptance.md)

## 画面遷移

```mermaid
flowchart LR
    TL["取引一覧"] --> TF["割引債の登録・確認"] --> TV["取引版詳細"]
    I["CSV取込・取込履歴"] --> Q["原行・入力QA・採否"]
    Q --> M["マーケットデータの下書き"] --> B["構築履歴"] --> QA["構築QA・ロック"]
    QA --> ML["マーケットデータ一覧・詳細"]
    TV --> P["PV条件"]
    ML --> P
    P --> C["解決済み条件の確認"] --> J["評価ジョブ詳細"]
    R["ジョブ一覧"] --> J
    R --> I
    R --> B
    J --> PV["通貨別PV・償還CF"]
    PV --> TV
    PV --> ML
    ML --> Q
    ML -->|複製・訂正| M
    J -->|同一条件で再実行| J3["新ジョブ詳細"]
```

PC向けのReact・TypeScript画面とし、Tailwind CSSで固定メニュー、一覧、詳細パネルを構成する。段階1の入口は取引管理・マーケットデータ・計算とジョブ・PV結果・参照データと設定。結果一覧の入口は完了した評価ジョブの一覧に進み、ジョブからPVを開く。各詳細のURLにIDを持たせる。下表のコロン付き部分はルートパラメータである。

| ブラウザの経路 | 主な操作と遷移先 | APIのoperationId |
|---|---|---|
| `/trades`、`/trades/new` | 一覧を検索、新規登録。下書き保存後は版ID付きURLへ移る | `listTrades`、`listRefSets`、`getRefSet`、`createTrade` |
| `/trades/:tradeId/versions/:versionId` | 下書き編集・日程プレビュー・コミット・破棄。確定後は同じURLに契約日程・参照版・履歴・利用ジョブを表示し「この取引を評価」へ進む | `getTradeVersion`、`updateTradeDraft`、`previewTrade`、`commitTrade`、`discardTrade` |
| `/markets/imports`、`/markets/imports/:importId` | CSVを送信、取込履歴から原行・採否へ。採用版の選択を下書きへ渡す。クォートからのリンクは該当する行番号を開く | `createImport`、`listRuns`（IMPORT）、`getImport`、`decideQuote` |
| `/markets`、`/markets/new`、`/markets/:marketId` | 一覧・下書き作成・詳細。下書きの新規作成と入力差替えでデータ基準日・クォートキーから取込横断の採用版を選ぶ。詳細は「入力」「構築」「品質確認（QA）」「履歴・利用」のタブ | `listMarkets`、`listSettings`、`listRefSets`、`getRefSet`、`listQuotes`、`createMarket`、`getMarket`、`replaceMarketQuotes`、マーケットデータ操作表の各操作 |
| `/markets/:marketId/builds/:attemptId` | 構築の状態・試行ログを表示。終了後に元のマーケットデータのQA又は残作業へ進む | `getBuild`、`getMarket` |
| `/calculations/pv`、`/calculations/pv/contexts/:contextId` | 条件入力→解決済み条件の確認→起動。入力を変更する時は元の入力欄へ戻る | `listSettings`、`listRefSets`、`getRefSet`、`listMarkets`、`confirmPv`、`getContext`、`startPv` |
| `/jobs`、`/jobs/:jobId`、`/jobs/:jobId/pv` | 一覧から種別に対応する詳細へ。評価ジョブでは条件・進捗・試行・結果を表示。取消と同一条件再実行を確認ダイアログから行う | `listRuns`、`getJob`、`getAttemptDiagnostics`、`cancelJob`、`replayJob`、`getPvResults` |
| `/references`、`/settings` | 「参照データと設定」から各版の一覧を開き、ID付きの詳細へ進む | `listRefSets`、`listSettings` |
| `/references/:refId`、`/settings/:settingId` | 指定版の規約・単位を表示。ジョブやマーケットデータの詳細から構築版・評価版・確定レート（Fixing）の集合のパネルを開く | `getRefSet`、`getSetting`、`getLogicVersion`、`getFixingSet` |

## 取引と一覧

```text
取引一覧   [割引債を登録]   取引ブック [すべてのブック ▾]   [表示列]
取引ID（固定）  取引ブック    額面金額（JPY）↑   償還日       登録状態
T1              SYN-BOOK-1   1,000,000.00       2026-04-15   確定済み

割引債の登録   取引ブック [SYN-BOOK-1]   売買 [買い]   契約に使う参照データ版 [R1]
発行体 [SYN-ISSUER]   受払通貨 [JPY]   担保通貨 [JPY]
額面金額（JPY）[1000000]   償還金額（JPY）[1000000]   売買代金（JPY）[975000]
約定日 [2025-04-10]   受渡日 [2025-04-14]   償還日 [2026-04-15]
取引条件の適用開始日時 [2025-04-10 … +09:00]   支払日の休日調整 [翌営業日（月をまたぐ場合は前営業日）]
[下書き保存]   [受払日程を確認]   取引確定のメモ（任意） [          ]   [取引を確定]
```

金額は桁区切りや符号を付ける前の十進文字列で送り、売買方向を選ぶ。償還額が空でも下書きは保存できる。「受払日程を確認」で必須検証を行い、422は該当欄の直下に理由を出して下書きを保持する。入力後のプレビューで購入代金「支払 −975,000 JPY」と償還「受取 +1,000,000 JPY」を分ける。コミット確認にT1・V1、規約、発効時点、理由、契約日程を表示し、応答後は再読込してもV1を開く。先行編集による409は `conflict.current_state,current_draft_token` を受けて版を再取得し、手元の入力との差を確認してからプレビューを取り直す。

確定済み・破棄済みの詳細は保存した取引版の契約条件を読み取り専用で表示する。参照データへのリンクは契約が保持する版IDを使う。下書きでのみ選択欄・日付入力を表示する。任意の初回確定メモと必須の下書き破棄理由はそれぞれ専用の欄から記録する。

### 共通テーブルの選定

段階1の実装候補は標準HTMLの `table` を包むReact共通部品とする。取引・マーケットデータとも列定義にAPI項目、表示単位、並べ替えに使う列名、固定・表示可否を持たせる。サーバーにページング・フィルタ・ソートを任せ、ブラウザは列の表示切替と先頭ID列の横スクロール固定を担当する。ヘッダーは並べ替え方向を読み上げ可能にし、行のIDはキーボードで開けるリンクにする。

| A12で試す操作 | 取引一覧の期待 | マーケットデータ一覧の期待 |
|---|---|---|
| 並べ替え | `sort=notional` でT2（500,000）→T1（1,000,000） | `sort=-locked_at` でM2（16:20）→M1（15:45） |
| 絞り込み | `book_key=SYN-BOOK-2` でT2だけ | `market_id=M1` に実UUIDを渡し、停止済みM1を1行表示 |
| 列切替と固定列 | 日付列を隠して戻し、横スクロール後もT2のリンクからT2の取引版を開く | 観測時刻列を切り替え、横スクロール後もM1からM1のロック日時・停止理由を開く |

検索・ソート・ページはURLのクエリに反映し、条件変更時は先頭ページに戻る。表示列は一覧別に保持する。0件なら適用中のフィルタと「条件を解除」を示す。設計時にPostgreSQLの合成行で上表の並べ替えと絞り込みを照合し、いずれも期待するID順・件数になった。実装初期に同じ部品を両一覧へ組み込み、列切替・横スクロール時の固定列・フォーカス・行リンクを含む全操作を実ブラウザで確認して採用を確定する。[受入ケースA12](acceptance.md#段階1の受入ケース)

## マーケットデータの取込・構築・訂正

```text
取込 I1    データ基準日 2025-04-15    成功 2行 / エラー 0行
行  クォートID    原表記                正規化値（小数）       観測時点       判断
2   JPY-OIS-SYN   1.000000 %            0.01                   15:00 JST      採用
3   ISSUER-Z-SYN  102.522412817563 bp   0.0102522412817563     15:00 JST      採用
行3の採否理由（初回採用は任意） [          ]   [採用] [除外]

マーケットデータ M1    QA待ち    構築設定 B1    参照版 R1    構築ロジック [版詳細]
構成                  入力          構築物    再評価残差 / 許容値（bp）    必須QA
割引（JPY, JPY）       QO1           D1        実測値 / 0.000001            合格
発行体Z（JPY, JPY）    QZ1、D1       Z1        実測値 / 0.000001            合格
[入力] [構築] [品質確認（QA）] [履歴・利用]     [下書きに戻す]   [評価用にロック]
```

| 操作 | 画面で確認する入力・根拠 | APIと次の画面 |
|---|---|---|
| 取込・入力QA | UTF-8 CSVの5列と記入例、観測時点のオフセット、対象データ基準日、B1。行ごとに値・単位の原表記と正規化値、出所、採否理由。読込中と該当行0件を分ける | `createImport → getImport → decideQuote`。未知の `xyz` は行3・unitに理由を表示し、該当行の採用を無効にする。直したCSVは別の取込IDで開く |
| 下書き作成・構築 | B1・R1、構築時の観測／Fixing締切、R1のマーケットデータの対象範囲・データ基準日・採用判断・任意の作成目的メモ。採用候補にはCSV記載値・単位・観測時刻・取込ID・行番号を表示し、キーごとに判断IDを選ぶ | `listQuotes → createMarket → startBuild → getBuild`。部分成功では「今回の構築は完了」とマーケットデータの「下書き／不足構成」を併記。失効・失敗時は試行の原因、差戻し先を表示 |
| QA・警告・ロック | ノード、適用区間、入力とモデル値、符号付き残差・単位・閾値・試行を展開。警告は対象ごとに理由を入力。ロック確認に採用版・構築用Fixing件数・ロジック版・QA IDを表示 | `runMarketQa → ackWarning → lockMarket`（警告0件なら確認操作を省く）。必須不合格はQA_FAILEDと対象行。警告を許容しないときは `returnMarketDraft`。対象状態で破棄を選ぶと `discardMarket` |
| 訂正・停止 | M1の「複製」で新規DRAFT M2を開き、スプレッド候補からI2/2のQZ2を選ぶ。D1の流用元、Z2の再構築と再QAを確認。停止前に対象M1、理由、後継M2、既存ジョブを示す | `cloneMarket → listQuotes → replaceMarketQuotes → startBuild → runMarketQa → lockMarket`。M1詳細から `stopMarket`。M1にはLOCKEDと「利用停止」を併記し、J1からの原行リンクを保持 |

マーケットデータの詳細は取得した `actions` と理由で操作を表示する。ロック済み版では入力変更・再構築・QA変更の操作を出さない。未構築、要再構築、未確認警告は該当タブに件数と理由を出す。別タブの更新で409になったら `conflict.current_state,current_revision` を表示し、`getMarket` で最新の詳細を取得する。未送信の理由・選択を保持し、利用者が差分を確認してから再送する。

ロック画面の補足メモは任意とする。品質確認で許容する警告がある場合は、その項目に理由を記録する。

## 条件確認・ジョブ・結果

```text
PV条件の確認  C1                         評価日 2025-04-15 決済後
対象 T1 → 取引集合 TS1 / T1・V1           取引基準・記録締切 各16:00 JST
マーケットデータ 最新（JPY_SYN） → M1                 マーケットデータの情報締切 16:00 JST
確定レート（Fixing）の集合 F0 / 0件                       利用可能時点 16:00 JST
参照版 R1 / 基準 16:00 JST                価格 P1 / 実行 E1 / 評価ロジック L1
CF通貨 JPY    担保通貨 JPY                 報告通貨 未指定（通貨別集計）
[条件に戻る]   [この条件で起動]

評価ジョブ J1   完了   成功 1 / 対象 1 取引   失敗 0   [使用条件] [試行] [同一条件再実行]
原通貨PV      980,000.00 JPY        T1・V1    マーケットデータ M1    評価日 2025-04-15
価格用受渡日  2025-04-15            額面100当たり  Clean 98.000000  Dirty 98.000000  経過利息 0.000000
受払日        種別   原通貨CF           割引係数     割引額           根拠
2026-04-15    償還   +1,000,000.00 JPY  0.98         +980,000.00 JPY   Z1 → D1・QZ1
```

**条件入力と受付**　評価日、取引基準時点・記録締切、マーケットデータの情報締切、Fixing利用可能時点、参照データ基準時点はそれぞれ入力できる。参照版は基準時点からの自動選択又は明示指定。マーケットデータ作成とPV条件の範囲候補は `getRefSet` の `scopes[].scope`（R1は `JPY_SYN`）を使う。自動選択時は `listRefSets(ref_as_of)` の先頭版で候補を表示し、確認時にAPIが解決した版を示す。取引、明示マーケットデータ／最新マーケットデータ、P1・E1、任意の報告通貨を指定して「条件を確認」を押す。明示指定の候補にはデータ基準日・対象範囲・ロック日時・版IDを並べる。確認画面で依頼時の指定と解決されたID・件数を並べる。入力変更で起動を無効にし、再確認により新しいコンテキストを得る。422は不足理由を対象欄に表示する。

**通信断と再読込**　起動・同一条件再実行は、送信前に操作種別・依頼キー・対象ID・要求をタブのセッションに保存する。同じ操作の二重押下を抑止し、応答不明なら同じキーと要求で照会を兼ねて再送する。初回202・再送200のどちらでも返されたジョブURLに移る。409で拒否ジョブIDがあればその理由と「新しい条件を確認」を表示し、IDなしの競合は元の依頼と再確認への導線を示す。新しい再実行を利用者が選ぶたびに別のキーを発行する。その他の更新も応答不明時は元の操作IDで再送する。

**ジョブの追跡**　一覧では種別・元ID・元状態・件数の単位を示す。取込行数、構築構成数、評価の成功取引数はそれぞれの種類で表示する。詳細表示中は進行中の資源を初期値2秒間隔でGETし、最終取得時刻を表示。終端で自動更新を止め、再表示・手動更新では状態と再実行可否を再取得する。通信エラー時は最後に取得した状態・時刻と再取得ボタンを表示する。ジョブ・マーケットデータの遷移はサーバーの応答で確定する。

**取消と再実行**　取消確認には対象ジョブ・現在状態・理由欄を出す。失効回収後のQUEUEDには前試行の終了理由と再試行待ちを表示する。待機中の取消は即CANCELLED、実行中はCANCEL_REQUESTEDから終端を再取得する。完了が先なら公開済み結果へ進む。同一条件再実行は `JobDetail.actions` に従い、非終端とREJECTEDでは理由付きで無効化する。受付拒否からは条件の再確認に進める。対象状態のJ1では元J1・M1と停止理由、評価L1と両ハッシュを示す。一致ワーカー不在なら操作を無効化し、J1の結果・使用版は引き続き開ける。

### OpenAPIの項目と表示

実装時はFastAPIが出力するOpenAPIからTypeScriptの `operations`・`components` 型を生成する。各画面はoperationIdとHTTPコードから要求・成功／エラー型を参照する。例えば起動応答は `operations["startPv"]["responses"][202]["content"]["application/json"]`、409は同操作の409型を参照する。生成時に必須・nullable・enumの差分を確認し、各状態の表示分岐をTypeScriptの型検査に通す。[OpenAPIの要求と応答例](execution_api.md#openapiの要求と応答例)

| 画面項目 | 応答型・参照項目 | 表示・照合 |
|---|---|---|
| 下書き／取引状態 | `TradeVersion.trade_version_id,version_state,contract_state,ref_id,payments` | 契約状態ACTIVE、版状態COMMITTED、登録時のR1と契約日程。ジョブの評価用CFはPV画面で表示 |
| マーケットデータの必須構成 | `MarketDetail.components[].{artifact_id,nodes,annual_spread,build_attempt_id,build_logic_id,fixing_set_id,fixing_count}`、`qa_runs` | TのD1のdf、Z1のadjusted_dfと年率、構築用FB0・0件、作成試行・ロジック版、実測残差と閾値を表示 |
| 解決条件・受付 | `ContextDetail.requested,members,market_id,fixing_set_id,fixing_count,eval_logic_id`、`JobReceipt.job_id,context_id,source_job_id,status` | F0・0件は有効な空集合。元条件と版固定後の値、J3→J1のリンクを表示 |
| 進捗・診断 | `JobDetail.status,progress,coverage,attempts,actions`、`ApiError.code,message,issues,job_id` | 処理進捗率と成功カバレッジを分ける。失敗は対象・処理段階・試行を示す。取消済み途中値には「試行診断」を付ける |
| 原通貨PV・価格 | `PvResults.kind,report_ccy,coverage,items[].{trade_id,trade_version_id,result_ccy,pv,bond_price,cashflows,diagnostic_code}` | 成功JPYは小数2桁・3桁区切り、額面100当たりは小数6桁。報告通貨未指定は通貨別の合計。PV 0は0.00、欠損は「計算失敗」とコード。償還後はCF 0件、価格の3値は0.000000 |
| 結果の公開範囲 | `PvResults.kind` と `JobDetail.status` | OFFICIALで結果を表示。部分成功は成功分の集計と失敗件数を併記。UNIT_ERRORSは全件の確定診断。NO_RESULTはジョブ終了理由、実行中のRESULT_PENDINGは進捗への導線 |
| 根拠版への移動 | `cashflows[].discount_artifact_id` から指定マーケットデータの `components[].artifact_id`、`dependencies[].parent_artifact_id` と `inputs[]` の採用判断・版・`import_id,row_no,raw_line` | J2はM2のZ2→QZ2→I2/2、J1・J3はM1のZ1→QZ1→I1/3。各ZからBASE依存を開くと同じD1→QO1→I1/2の原文を読める |

### 版情報と本人確認

最初の一覧から開ける「版情報」に、UIビルドへ埋め込んだ `git_sha, dirty` と、`getApiVersion` が返した稼働APIの `git_sha, dirty` を別行で表示する。どちらも完全なSHAをコピーできる。API取得失敗は「取得できず」と時刻を出す。本人確認・レビューでは対象SHAと両方の一致、両方の `dirty=false` を照合し、評価ワーカーはジョブのL1から確認する。本人は取引登録、マーケットデータロック、PV・再実行の順に、動作可能になった画面ごとに確認する。[E2E手順](acceptance.md#段階1のブラウザe2e手順)・[実装方針](../implementation_policy.md)

# ジョブ実行とAPI

受渡済みJPY割引債T1を登録し、ロック済み市場M1でPVを計算する。市場をM2へ訂正した後、新規評価J2ではM2を使い、J1からの同一条件再実行J3ではM1を使う。クライアントは確認済みコンテキストID又は元ジョブIDを渡し、ワーカーはそこに固定した入力を読む。[業務モデル](overview.md)・[数理設計](valuation.md)・[受入条件](acceptance.md)

## HTTPと型の共通契約

ブラウザと検証用スクリプトは同じローカルHTTP APIを使う。下表のパスには `/api/v1` を付ける。FastAPIの `/openapi.json` を実装時の型生成元とし、各操作に表の `operationId` を付ける。本文のT1・M1等は生成されたUUIDの別名である。

| 項目 | OpenAPIと保存・表示の対応 |
|---|---|
| ID・日付 | 生成IDは `string/uuid`、業務キー（ブック、クォート識別子等）は文字列。業務日は `string/date`、時刻はUTCオフセット必須の `string/date-time`。サーバーがコミット・ロック・受付時刻を記録する。画面の時刻はAsia/Tokyo |
| 数値 | 契約額・入力クォート・正規化した十進値は桁を保持する文字列。計算したPV・係数・残差は丸め前の有限なJSON数値。金額には通貨、残差には単位が付く。失敗額は `null` と診断コード。比率の分子・分母と処理件数は整数 |
| 理由・メモ | 更新要求の `reason` にNUL文字（U+0000）を含めると、422 `INVALID_FIELD` を返し、`issues[].field` に `reason` を示す。理由の必須・任意は各操作の規約に従う |
| 操作・エラー | 詳細の `actions[]` は `{name, enabled, reason_code, message}`。更新時はサーバーで再判定。失敗応答は共通型 `ApiError`。400は解釈不能な要求、404は指定IDなし、422は項目又は入力の組合せが不適格、409は競合・状態不適合。項目不備は `issues[]` に対象・項目・理由を返す。市場・取引版の更新競合では `conflict` にロック下で読んだ現在状態と市場の改訂番号又は取引版の編集トークンを返す |
| 一覧 | 応答は `{items, page, page_size, total}`。1始まりのページ、初期50件。APIがフィルタ→型付きのソート→ページングを行う。指定列で同値ならID昇順、NULLは末尾。文字列化した名目で大小を決めない。取引一覧・市場一覧の行にはそれぞれ取引ID＋表示版ID、市場IDを含める |
| 書込みと通信断 | 評価の起動と再実行には後述の依頼キーを使う。その他の作成・更新ではクライアントが操作ごとのUUIDを `X-Operation-Id` に付けて送る。APIは監査の操作IDと対象・要求・処理結果を同じDB更新で記録する。同じ操作IDの再送には既存の対象IDと受付結果を返し、内容違いは409。同時要求は操作ID単位で直列化する。意図した再取込・再構築は新しい操作IDとなる |

### 参照・環境の取得

| operationId・要求 | 200応答と用途 |
|---|---|
| `getApiVersion` GET `/system/version` | `{component:"api", version, git_sha, dirty}`。稼働中API自身の完全なGit SHA、ビルド元の未コミット変更有無。UIは配信されたUIビルドの同じ2項目を別に表示する |
| `listRefSets` GET `/reference-sets`、`getRefSet` GET `/reference-sets/{ref_id}` | 公開候補、及び指定版の有効期間・公開時刻、通貨・ブック・発行体・指数・カレンダー・用途別規約・市場範囲 `scopes[].scope`（R1には `JPY_SYN`）。一覧は任意の `ref_as_of, set_key` を受け取る。時点ありは指定セット（キー省略時はSTANDARD）の公開・有効版を公開時刻、版番号の降順で返す。時点なしは全状態の履歴を返し、キー指定時だけセットで絞る。詳細は指定版 |
| `listSettings` GET `/settings`、`getSetting` GET `/settings/{setting_id}` | `kind,state` で候補を取得。指定版の業務キー・版番号・前版・状態・規則と単位。段階1の管理スクリプトで検証・公開したB1・P1・E1を選択できる |
| `getFixingSet` GET `/fixing-sets/{fixing_set_id}`、`getLogicVersion` GET `/logic-versions/{logic_id}` | 前者は構成件数・採用版リスト（F0は0件・空配列）。後者はセマンティック版、完全なGit SHA、dirty、実行物・依存ロックの各SHA-256。構築試行と評価コンテキストから各自の使用版を参照する |

管理スクリプトは `createRefSet` POST `/reference-sets` でセット業務キー・版番号・有効期間・構成・理由を送り、201でDRAFTのR1を得る。`validateRefSet`、`publishRefSet`（POST `/reference-sets/{ref_id}/validate`、`/reference-sets/{ref_id}/publish`）で順にVALIDATED、PUBLISHEDを200で返す。続いて `createSetting` POST `/settings` で種別・業務キー・版番号・規則・理由を登録し、`publishSetting` POST `/settings/{setting_id}/publish` で規則と参照先を検証してB1・P1・E1を公開する。未公開の参照先や単位不備は422。同じ業務キー・版番号を再投入する際は既存内容を照合し、内容違いは409で新版が必要となる。画面は公開版の選択と参照を行う。

## 取引登録と市場取込

通常操作の `reason` は省略又は空文字列を許容する。任意メモの空白だけの入力は空文字列として保存する。記入の有無にかかわらず、取引版・採否判断・作成・ロックの履歴を保存する。必須操作の新規受付では省略・空文字列・空白だけの入力を422とする。旧版で空白だけの理由を受け付けた操作IDには、同じ要求の再送時に保存済み応答を返す。

| operationId・要求 | 入力例と確定内容 | 応答・失敗例 |
|---|---|---|
| `createTrade` POST `/trades` | `product=DISCOUNT_BOND, side=BUY, book_key=SYN-BOOK-1, issuer_key=SYN-ISSUER, ref_id=R1, cf_ccy=JPY, collateral_ccy=JPY, csa_id=null`。trade_date 2025-04-10、settlement_date 04-14、maturity_date 2026-04-15、effective_from はオフセット付き時刻。`notional="1000000", redemption_amount="1000000", purchase_amount="975000"`、R1の支払規約キーを指定 | 201 `TradeVersion` に `trade_id=T1, trade_version_id=V1, version_state=DRAFT, draft_token`。日付は全て年付きで送る |
| `updateTradeDraft` PATCH `/trades/{trade_id}/versions/{version_id}`、`previewTrade` POST 同パス末尾 `/preview` | 編集は変更項目と読込時の `draft_token`。プレビューは保存した下書きから検証・契約日程を返す読取操作 | 200。プレビューの `payments[]` は04-14の−975,000 JPYと翌年04-15の+1,000,000 JPY。償還額不足は422と `field=redemption_amount` |
| `commitTrade`／`discardTrade` POST 同版パス末尾 `/commit`／`/discard` | `{draft_token,reason}`。初回確定の理由は任意、変更版の確定と破棄の理由は必須。トークンは版IDと保存済み条件の改訂を識別する。対象・トークン・R1を親行ロック下で検証し、コミット時に契約・イベント・記録時刻・監査を一括確定 | 200、`COMMITTED` 又は `DISCARDED`。入力エラーは422、先行編集・確定済みの変更要求は409。最新の下書きを再読込して差分を表示 |
| `listTrades` GET `/trades`、`getTradeVersion` GET `/trades/{trade_id}/versions/{version_id}` | 一覧は `book_key, product, cf_ccy, version_state, contract_state, business_at, record_cutoff, sort`。通常は取引ごとの表示版、過去照会は両時点で解決。例 `sort=notional` | 指定版の200には条件、`ref_id, version_state, contract_state, payments, history, job_ids`。登録根拠R1とコミット時刻を表示可能 |
| `createImport` POST `/imports` | `multipart/form-data` の `file, market_date, build_setting_id`。B1の列・単位規則で読み込む。訂正ファイルはZの1行でも可 | 202 `{import_id:I1,status:QUEUED}`、Locationは詳細。受信不能・ファイル欠落は422。受付済みファイルの行エラーは取込詳細に残る |
| `getImport` GET `/imports/{import_id}`、`decideQuote` POST `/quotes/{quote_version_id}/decisions` | 詳細はファイル名、市場日、状態、試行番号・終了理由、件数、原行・正規化値・入力QA・判断履歴。採否は `{decision:ADOPT または EXCLUDE,reason,previous_decision_id}`（初回はnull） | 詳細200、判断201 `{quote_version_id,decision_id,decision,reason,decided_at}`。正常行の初回採用だけは理由を省略可。不正行は採用不可。除外・既存判断の更新での理由不足は422、別タブが先に判断を更新した場合は409 |
| `listQuotes` GET `/quotes` | 市場日の `market_date` と `decision=ADOPT` を必須とし、任意の `quote_key`、`observation_cutoff` で絞る。通常検索は取込市場日がmarket_dateと一致する各取込を横断し、各版の現行判断が採用の行を返す。先物の過去清算日は[清算価格検索](#euribor先物の登録決済評価)に従う。締切は観測時刻と同時を含む | 200の共通一覧。各行は `quote_key, quote_version_id, decision_id, raw_value, raw_unit, normalized_value, normalized_unit, observed_at, import_id, row_no`。同じキーの旧版・訂正版は採用中なら両方を表示し、利用者が判断IDを選ぶ |

取引の下書きは作成時に商品種別を指定する。償還額などの未入力の契約条件は省略又はnullで保存できる。PATCHでは省略は変更なし、nullは未入力に戻す指定。作成・更新とも入力済みの値について型・表記を検証する。保存済み版の `previewTrade` と `commitTrade` は同じ必須項目・契約検証を行い、償還額が空ならどちらも422（`issues[].field=redemption_amount`）でDRAFTを保持する。プレビューを経ずにコミットした場合もこの検証を行う。

CSVのヘッダーは `quote_id,value,unit,observed_at,source`。UTF-8、カンマ区切り、引用符によるエスケープ、LF／CRLFを受け付ける。行番号はヘッダーを1とした原ファイルのレコード開始行。識別子・情報源は空欄不可。値は有限な十進表記、単位はB1のOISが `%`、Zが `bp`、観測時刻はオフセット必須。原本を取込IDに結び付けて受付時に永続化してから202を返す。取込処理は保存した原本から原行・正常値・行エラー・件数を同じ完了更新で確定する。中断後は同じ取込IDで再開し、取込ID＋原行番号で重複を防ぐ。ファイル形式自体が不正な場合はファイル単位の診断を残す。[合成CSVと単位](acceptance.md#合成入力)

段階1の取込原本は `import_batch` に紐付くバイト列としてDBダンプに含める。取込試行は初回を含め計3回まで。APIの定期回収は取込親行をロックし、RUNNING・現行試行ID・60秒のリースの失効を再確認する。1・2回目は同じ取込IDをQUEUEDに戻し、新試行が原本から読み直す。3回目はFAILED・障害理由 `IMPORT_LEASE_EXPIRED` を確定し、原本と履歴を保持する。原行・正常値・行エラー・件数は現行試行が期限内に完了した単一トランザクションで保存する。失効試行の部分行は0件。採否は取込の終端後に正常行に対して受け付け、後続の再取込は新しい取込IDとする。

I1の2行目は `raw_value="1.000000", raw_unit="%", normalized_value="0.01", normalized_unit="decimal"`。3行目の正常値は `"0.0102522412817563"`。3行目を未知単位で送った別取込では、OISは採用候補、Zは採用不可となる。次はその取込の `issues` 要素の例である。

```json
{"import_id":"00000000-0000-4000-8000-000000000050","row_no":3,"field":"unit","raw_value":"xyz","code":"UNKNOWN_UNIT","message":"ISSUER-Z-SYN の単位に bp を指定してください"}
```

## 市場の構築・QA・訂正

各更新はサーバーが返した `expected_revision` 用の値（読込時の `revision`）を送る。市場の内容改訂番号、状態、現行試行・QAのIDを区別する。APIは市場親行ロック下で照合し、対象が変わっていれば409と現在の状態・改訂番号を返す。状態だけが変わる操作でもQA・状態の照合を行う。

| operationId・要求 | 許可状態・要求例 | 成功応答・不成立時 |
|---|---|---|
| `createMarket` POST `/markets` | `{market_date,scope,observation_cutoff,fixing_cutoff,build_setting_id:B1,ref_id:R1,decision_ids:[採用OIS,採用Z],reason?}`。構築用途の稼働版をサーバーで解決して保存する | 201 `{market_id:M1,state:DRAFT,revision,...}`。同じ業務キーの二重採用・除外版指定・観測締切超過は422。不足構成は下書きで表示 |
| `listMarkets` GET `/markets`、`getMarket` GET `/markets/{market_id}` | 検索は `market_id,market_date,state,usable,sort`（例 `sort=-locked_at`）。詳細は指定版に固定 | 一覧は200の共通一覧。詳細は200 `MarketDetail` に親市場、入出力版、`components[], quotes[], build_attempts[], qa_runs[], stop, actions[]`、利用ジョブID。入力の `import_id,row_no,decision_id` から原行へ戻れる |
| `replaceMarketQuotes` PATCH `/markets/{market_id}/quotes` | DRAFT。例 `{expected_revision,replace_decision_ids:[採用QZ2],remove_quote_keys:[],reason}`。対象キーだけを入れ替える | 200、新revision、再構築を要する構成と無効になったQA。段階2では差替え後の構築用Fixingの充足状況も返す。OISの依存が同じならD1を保持 |
| `startBuild` POST `/markets/{market_id}/builds`、`getBuild` GET `/builds/{build_attempt_id}` | DRAFT。`{expected_revision,component_keys:["JPY_DISCOUNT","ISSUER_Z"]}`。この2キーはB1内で割引（JPY,JPY）と発行体の信用調整を識別する。部分構築では対象を選べる | 202 `{build_attempt_id,market_id,state:BUILDING}`。詳細200に試行状態・対象・ノード・依存・B1/R1/構築用Fixingとロジック版・診断。D1だけ成功なら市場はDRAFT、全必須完了でQA_PENDING |
| `runMarketQa` POST `/markets/{market_id}/qa` | QA_PENDING（B3のFX・先物範囲では全構成を流用できるDRAFTも可）。`{expected_revision}`。対象構築物と試行を固定して計測し、保存時に再照合 | 201 `{qa_id,market_id,state,passed,checks[]}`。必須QA不合格も実施結果として201・QA_FAILED。各行に `check_no,artifact_id,input_value,model_value,residual,unit,tolerance,severity,passed` |
| `ackWarning` POST `/markets/{market_id}/qa/{qa_id}/acknowledgements`、`lockMarket` POST `/markets/{market_id}/lock` | QA_PENDING。警告確認は `{expected_revision,check_no,reason}`、ロックは `{expected_revision,qa_id,reason?}`。警告の許容理由は項目単位で必須、ロック時の補足は任意 | 確認201、ロック200。ロック時に採用集合・必須構成・試行・合格QA・全警告の確認を突合し、ロック時刻と監査を一括保存。未完了・古いQAは409、必須不合格は警告として許容不可 |
| `returnMarketDraft`／`discardMarket` POST 市場パス末尾 `/return-to-draft`／`/discard` | `{expected_revision,reason}`。BUILD_FAILED・QA_PENDING・QA_FAILEDから差戻し／破棄可、DRAFTからも破棄可 | 200、新状態と残作業。BUILDINGとLOCKEDからの差戻し・破棄は409 |
| `cloneMarket` POST `/markets/{market_id}/clones`、`stopMarket` POST `/markets/{market_id}/stop` | LOCKED。複製は `{expected_revision,reason}`、利用停止は `{expected_revision,successor_market_id:M2,reason}`（後継は任意） | 複製201に新ID M2・DRAFT・親M1。停止200にM1・LOCKEDと `stop={stopped_at,reason,successor_market_id}`。旧結果を参照可能。ロック済み版への入力変更・再構築・QA再実行は409 |

作成・差替え時は、R1の `scopes` と指定範囲を照合し、新たに選んだ各判断IDが対象市場日・B1のキー／単位・観測締切に適合する現行の採用判断かを検証する。除外済みの候補を送ると422。ロック済み市場の照会では、その市場に保存した判断IDを返す。

**市場詳細の構築物と来歴**　`getMarket` の `MarketDetail.components[]` は指定市場の各構成を `component_key, state, artifact_id` で識別する。未構築なら `artifact_id=null`。採用構築物がある場合は、次の項目を同じ構成に返す。

| 応答項目 | 値の取得元とM1での例 |
|---|---|
| `nodes[]`、`annual_spread` | 基準構成D1は `{node_date,df}`（Tで0.990098876056846）。信用構成Z1は連続複利の年率 `annual_spread`（正規化した十進文字列 `"0.0102522412817563"`）と `{node_date,adjusted_df}`（Tで0.98）を返す。各DFは固定した構築物から得た丸め前の数値。[信用調整式](valuation.md#発行体の信用調整と訂正) |
| `dependencies[]`、`inputs[]` | 直接依存は `{role,parent_artifact_id}`（Z1はBASE→D1、D1は空配列）。直接入力は `{quote_key,quote_version_id,decision_id,import_id,row_no,raw_line}`。採用判断は指定市場の採用集合でキーと版を照合し、原文はその版の取込・行番号から返す。Z1はQZ1・I1/3、D1はQO1・I1/2 |
| `build_attempt_id, build_logic_id, fixing_set_id, fixing_count` | 各構築物を生成した試行と、その試行の実測ロジック版・構築用Fixing集合（FB0、0件）。M2に流用したD1も元の試行を返す。M2のZ2はQZ2・I2/2と同じD1を指す |

構築開始の確定時から60秒のリースを持つ。ワーカーは固定した入力でDBロックを解放して計算し、完了更新時に市場・revision・現行試行・期限を検証する。途中失敗はBUILD_FAILED、期限切れはAPIの回収で `BUILD_LEASE_EXPIRED` とし、差戻し後に新試行を開始できる。M2のロックにはM2自身のQAを要求する。[市場のトランザクション境界](data_model.md)

## 条件確認・起動の契約

`confirmPv` POST `/contexts/pv` は入力を検証し、整合したDBスナップショットで具体的な版と件数を解決して保存する。確認に成功した時点のHTTPは200。次は4月15日16:00 JSTのC1を作る要求例である。新規の市場指定は `mode=LATEST`＋市場範囲、又は `mode=EXPLICIT`＋市場IDで識別する。

```json
{
  "valuation_date":"2025-04-15",
  "trade_ids":["00000000-0000-4000-8000-000000000010"],
  "trade_as_of":"2025-04-15T16:00:00+09:00","trade_record_cutoff":"2025-04-15T16:00:00+09:00",
  "market":{"mode":"LATEST","scope":"JPY_SYN"},"market_cutoff":"2025-04-15T16:00:00+09:00",
  "fixing_cutoff":"2025-04-15T16:00:00+09:00","ref_as_of":"2025-04-15T16:00:00+09:00",
  "ref_id":"00000000-0000-4000-8000-000000000001",
  "pricing_setting_id":"00000000-0000-4000-8000-000000000003",
  "execution_setting_id":"00000000-0000-4000-8000-000000000004","report_ccy":null
}
```

| 処理・operationId | APIが決めること | 返す識別子・例外 |
|---|---|---|
| `confirmPv` | 各締切を含めて取引・Fixing・公開参照版・設定を選ぶ。「最新」は市場日≦評価日、最終観測・ロック≦市場情報締切を満たす候補を市場日、最終観測時刻、ロック時刻、UUIDの降順で選ぶ。明示指定は指定IDを使う。両方式ともロック済み・現在利用可能、市場原点と商品規約の適合、担保・割引曲線、残存CF・債券価格（元利金と経過利息）に `FORECAST` がある指数・テナーだけの予測曲線、報告通貨、対象1件以上、生存する評価ワーカーの単一版を検証 | `ContextDetail` に `context_id=C1, requested, resolved_at, trade_set_id=TS1, members=[(T1,V1,JPY)], market_id=M1, fixing_set_id=F0, fixing_count=0, ref_id=R1, build_setting_id=B1, pricing_setting_id=P1, execution_setting_id=E1, eval_logic_id=L1, report_ccy=null, warnings[]`。未ロック・不足は422、確認失敗時はC・Jともに0件 |
| `getContext` GET `/contexts/{context_id}` | 確認時の動的指定、時点と解決済み版をIDで照会 | 200で保存済み `ContextDetail`。停止等の現在の注意事項は操作可否と併記し、履歴表示には元の市場・評価版を使う |
| `startPv` POST `/jobs/pv` | `{context_id:C1}` と `Idempotency-Key`。既存キーを最初に照合し、新規なら未使用C1、M1の停止有無、L1と実行物・依存ロックの一致を親ロック下で再検証 | 初回202でJ1・QUEUED。M2ができてもM1を使う。M1停止又は稼働版の変化は409・J1相当の拒否ジョブ1件。C1はその依頼に消費される |
| `replayJob` POST `/jobs/{source_job_id}/replays` | 元J1、空の本文、新しい依頼キー。既存キー照合後、元ジョブ行のロック下で状態を検証する。受付済みの終端4状態（COMPLETED、COMPLETED_WITH_ERRORS、FAILED、CANCELLED）だけが対象。保存済みC1とL1を参照し、M1の停止理由を表示 | 元状態が対象外なら409 `SOURCE_JOB_NOT_REPLAYABLE`、`job_id=null,status=null`、新規ジョブ0件。対象状態で元L1・両ハッシュに一致する生存ワーカーが0台なら409・拒否ジョブID。一致すれば202 `{job_id:J3,source_job_id:J1,context_id:C1,status:QUEUED}`。いずれも市場の構築試行は増えない |

`confirmPv` では `ref_as_of` が必須、`ref_id` は任意。PUBLISHED、公開時刻≦基準時点、有効期間 `[from,to)` に基準時点を含むことを検査する（終了未設定は上限なし）。ID省略時はSTANDARDの適格版を公開時刻・版番号の降順で選ぶ。ID明示時はそのIDが属するセットで指定版の適格性を検証する。候補なし・指定不適格は422でC・Jともに作成しない。市場範囲は解決した参照版の `scopes` と照合する。

確認した入力を編集したら再確認する。`getContext` は保存済みの指定・版を読み出し、`members[]` の各要素に `trade_id, trade_version_id, collateral_ccy` を返す。新規起動で既に消費した場合は `submitted_job_id` も返す。J2用の新規確認ではC1から市場情報締切だけを16:30へ進め、他の時点・設定は同じにしてM2を選ぶ。稼働ワーカーが0台又は複数評価版が混在する場合、条件確認は422、確認済み条件の新規起動は409となる。生存通知10秒・TTL 30秒で、停止登録・用途・両ハッシュを検証する。元版を指定する再実行は他版との併存中も一致版を使用できる。[稼働評価版の選択](data_model.md#稼働評価版の選択)

### OpenAPIの要求と応答例

次のOpenAPI抜粋は新規PVの起動を単独で読める形にしたもの。202／200は同じ成功型、409は `job_id` の有無で履歴を開けるかを識別する。再実行も同じ応答型を使う。

```yaml
openapi: 3.1.0
info: {title: pyquant PV submission, version: "1"}
servers: [{url: /api/v1}]
paths:
  /jobs/pv:
    post:
      operationId: startPv
      parameters:
        - {name: Idempotency-Key, in: header, required: true, schema: {type: string, format: uuid}}
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [context_id]
              additionalProperties: false
              properties: {context_id: {type: string, format: uuid}}
            example: {context_id: "00000000-0000-4000-8000-000000000030"}
      responses:
        "202": {$ref: "#/components/responses/Receipt"}
        "200": {$ref: "#/components/responses/Receipt"}
        "409":
          description: 受付拒否又は依頼の競合
          content:
            application/json:
              schema: {$ref: "#/components/schemas/ApiError"}
              examples:
                stopped:
                  value: {code: MARKET_STOPPED, message: 確認後に市場が利用停止されました, issues: [], job_id: "00000000-0000-4000-8000-000000000049", status: REJECTED}
                consumed:
                  value: {code: CONTEXT_CONSUMED, message: この条件は既に起動に使用されています, issues: [], job_id: null, status: null}
        "404": {$ref: "#/components/responses/Error"}
        "422": {$ref: "#/components/responses/Error"}
        "400": {$ref: "#/components/responses/Error"}
components:
  responses:
    Receipt:
      description: 新規受付又は受付済み要求の再送
      content:
        application/json:
          schema: {$ref: "#/components/schemas/JobReceipt"}
          example: {job_id: "00000000-0000-4000-8000-000000000040", context_id: "00000000-0000-4000-8000-000000000030", source_job_id: null, status: QUEUED}
    Error:
      description: 失敗理由と関連する実行ID
      content:
        application/json:
          schema: {$ref: "#/components/schemas/ApiError"}
  schemas:
    JobReceipt:
      type: object
      required: [job_id, context_id, source_job_id, status]
      properties:
        job_id: {type: string, format: uuid}
        context_id: {type: string, format: uuid}
        source_job_id: {type: [string, "null"], format: uuid}
        status: {type: string, enum: [RECEIVED, VALIDATING, REJECTED, QUEUED, RUNNING, CANCEL_REQUESTED, CANCELLED, FAILED, COMPLETED_WITH_ERRORS, COMPLETED]}
    FixingRequirement:
      type: object
      required: [index_id, tenor, observation_date, due_at, status, fixing_version_id, uses]
      properties:
        index_id: {type: string}
        tenor: {type: string}
        observation_date: {type: string, format: date}
        due_at: {type: string, format: date-time}
        status: {enum: [ACTUAL, FORECAST, MISSING]}
        fixing_version_id: {type: [string, "null"], format: uuid}
        later_confirmed_version_id: {type: [string, "null"], format: uuid}
        later_confirmed_at: {type: [string, "null"], format: date-time}
        uses:
          type: array
          minItems: 1
          items:
            type: object
            required: [purpose, from_date, to_date, days]
            properties:
              purpose: {type: string, examples: [COUPON, BUILD, FRA_SETTLEMENT, BOND_PRICE, ACCRUED]}
              from_date: {type: string, format: date}
              to_date: {type: string, format: date}
              index_value_date: {type: string, format: date}
              index_maturity_date: {type: string, format: date}
              days: {type: integer, minimum: 1}
              trade_version_id: {type: string, format: uuid}
              leg: {type: string}
              period: {type: integer, minimum: 1}
              component_key: {type: string}
            oneOf:
              - required: [trade_version_id, leg, period]
              - required: [component_key]
      allOf:
        - if: {properties: {tenor: {const: 3M}}}
          then: {properties: {uses: {items: {required: [index_value_date, index_maturity_date]}}}}
        - if: {properties: {tenor: {const: "ON"}}}
          then: {properties: {uses: {items: {properties: {index_value_date: false, index_maturity_date: false}}}}}
      if: {properties: {status: {const: ACTUAL}}}
      then: {properties: {fixing_version_id: {type: string, format: uuid}}}
      else: {properties: {fixing_version_id: {type: "null"}}}
    ApiError:
      type: object
      required: [code, message, issues, job_id, status]
      properties:
        code: {type: string}
        message: {type: string}
        issues:
          type: array
          items:
            type: object
            required: [code, message]
            properties:
              code: {type: string}
              message: {type: string}
              field: {type: string}
              row_no: {type: integer}
              import_id: {type: string, format: uuid}
              raw_value: {type: [string, "null"]}
              severity: {type: [string, "null"], enum: [WARNING, ERROR, null]}
              fixing_requirement: {$ref: "#/components/schemas/FixingRequirement"}
              trade_version_id: {type: string, format: uuid}
              cf_ccy: {type: string}
              collateral_ccy: {type: string}
              contract_spec_id: {type: string, format: uuid}
              clearing_date: {type: string, format: date}
              coverage_through: {type: [string, "null"], format: date}
              parameter_name: {type: string}
              execution_setting_id: {type: string, format: uuid}
              index_id: {type: string}
              tenor: {type: string}
            if: {properties: {code: {const: MISSING_FIXING}}}
            then:
              required: [fixing_requirement]
              properties: {fixing_requirement: {properties: {status: {const: MISSING}}}}
        fixing_cutoff: {type: string, format: date-time}
        job_id: {type: [string, "null"], format: uuid}
        status: {enum: [REJECTED, null]}
        what_if_source:
          type: object
          additionalProperties: false
          required: [context_id, job_id, status]
          properties:
            context_id: {type: string, format: uuid}
            job_id: {type: string, format: uuid}
            status: {enum: [RECEIVED, VALIDATING, QUEUED, RUNNING, CANCEL_REQUESTED, REJECTED]}
        conflict:
          oneOf:
            - type: object
              additionalProperties: false
              required: [current_state, current_revision]
              properties:
                current_state: {enum: [DRAFT, BUILDING, BUILD_FAILED, QA_PENDING, QA_FAILED, LOCKED, DISCARDED]}
                current_revision: {type: integer, minimum: 0}
            - type: object
              additionalProperties: false
              required: [current_state, current_draft_token]
              properties:
                current_state: {enum: [DRAFT, COMMITTED, SUPERSEDED, DISCARDED]}
                current_draft_token: {type: [string, "null"]}
            - {type: "null"}
      if: {properties: {code: {const: WHAT_IF_SOURCE_NOT_ELIGIBLE}}}
      then: {required: [what_if_source]}
      else: {properties: {what_if_source: false}}
      oneOf:
        - properties: {job_id: {type: string, format: uuid}, status: {const: REJECTED}}
        - properties: {job_id: {type: "null"}, status: {type: "null"}}
```

例えば市場の古い改訂番号で入力を差し替えたとき、409応答の `conflict` は `{"current_state":"DRAFT","current_revision":3}`。取引版の先行編集なら `{"current_state":"DRAFT","current_draft_token":"v1-r3"}` を返し、既に確定・破棄した版ではトークンはnull。どちらも `job_id,status` はnull。他のエラーでは `conflict` は省略又はnullとする。

### 競合と再送

| 発生点 | HTTPと永続化 | 利用者の次の操作 |
|---|---|---|
| 「最新」で適格市場なし、評価版が照合不能、条件・項目不足 | 確認422。`NO_ELIGIBLE_MARKET`、`NO_EVAL_WORKER`、`AMBIGUOUS_EVAL_LOGIC`、`INVALID_FIELD` 等。作成0件 | 対象欄・締切又は稼働版を確認して再確認 |
| 新規PVでの市場利用停止、又は新規PV・対象状態からの再実行で評価版が利用不能 | 409 `MARKET_STOPPED`／`EVAL_LOGIC_UNAVAILABLE`。受付キー・C1使用確定（新規時）・`RECEIVED → VALIDATING → REJECTED` を同一トランザクションで記録。試行0件 | 拒否ジョブで理由を確認。新規PVは新しい条件確認へ |
| 新しい再実行依頼の元がREJECTED又は非終端 | 409 `SOURCE_JOB_NOT_REPLAYABLE`。ワーカー照合前に返し、ジョブ・試行は増分0件 | 元ジョブに理由を表示。受付拒否なら条件確認へ戻る |
| 同操作・同キー・同要求 | 受理済みは200と現行状態、拒否済みは元の409・ID・理由。追加ジョブ0件 | 元の実行を開く。通信断時は保持した同じ要求を送る |
| 同キーで異なる正規化要求／新しいキーで使用済みC1を新規起動 | 409 `IDEMPOTENCY_CONFLICT`／`CONTEXT_CONSUMED`。新規実行IDなし、`job_id=null,status=null` | 先行依頼の履歴を確認。別計算なら再確認 |
| 接続断・タイムアウト・5xxで受付の確定有無が不明 | コミット済みなら同じ要求への再送で既存ジョブを返す。ロールバック済みならキーとC1を消費しておらず、再送を初回として扱う | 同じ依頼キー・同じ本文で再送し、返ったIDを開く |

キーの一意性は（計測ごとの新規起動又は再実行の操作種別, キー）。要求の比較にはパスの元ジョブIDを含む全入力を使う。親ロックとDB一意制約の下で、キー登録・コンテキスト消費・ジョブ・受付結果を一括確定する。同時挿入の競合は確定したレコードから再判定する。[起動と再送の判定](overview.md#起動と再送の判定)

## 計算・公開・照会

```mermaid
sequenceDiagram
    participant U as ブラウザ
    participant A as API
    participant D as PostgreSQL
    participant W as 評価ワーカー
    U->>A: confirmPv（時点・指定条件）
    A->>D: 版を解決しC1と構成員を同時確定
    A-->>U: 200 C1と固定入力
    U->>A: startPv（C1・依頼キー）
    A->>D: キー照合・再検証・J1の受付を確定
    A-->>U: 202 J1
    W->>D: 版が一致するJ1を排他取得し試行を確定
    D-->>W: V1・M1・F0・R1・P1・E1・L1
    W->>W: 共有市場を準備、取引別にCF・PVを計算
    W->>D: 現行試行に結果を仮保存
    W->>D: 親行ロック・期限照合・正式明細と終端状態を一括確定
    U->>A: getJob と getPvResults（J1）
    A-->>U: COMPLETED、成功1/1、JPY明細
```

取得は評価版が一致するQUEUEDの親行を `FOR UPDATE SKIP LOCKED` で選び、試行IDとリースを確定する。市場の読込・数値計算中は親ロックを解放する。M1の派生データをジョブで1回準備し、同じ市場の全取引で共有する。段階2は試行内で、基準市場・変化定義版と項目・バケット・方向、基準市場の構築時参照版・構築設定版・構築用Fixing集合と実行する `eval_logic_id` を照合して市場を共有する。各市場を先に準備し、準備失敗はその市場を使う出力単位だけに伝える。両側差分は上下両方が成功して1件となる。[共通設計](../design_plan.md)

更新・公開は親ロックを得た直後のDB時計を使い、RUNNING・現行試行ID一致・公開試行IDなし・リース期限内（等号含む）を全て要求する。生存通知とは別に試行リースを10秒ごとに更新し、60秒を超えた旧試行は回収前も書込み不可。APIは起動時と10秒ごとに失効を回収する。RUNNINGならその試行を `LEASE_EXPIRED` で閉じて現行IDを解除し、初回を含む計3回の上限未満は `RUNNING → QUEUED`、3回目は基盤障害のFAILEDを同時に記録する。待機中は取消可能で、一致ワーカーが取得した時だけ同じジョブに次の試行を作る。取消要求が先ならCANCELLEDで終える。入力・数値失敗は単位ごとの診断に記録する。公開時は現行試行のステージングだけから対象単位の充足を検証する。[終端時の公開規約](data_model.md#試行別の明細と終端時の公開)

| operationId・操作 | 応答と公開範囲 |
|---|---|
| `getJob` GET `/jobs/{job_id}` | 200 `JobDetail`。ID・元ジョブ・受付時刻・context_id・状態／処理段階、進捗、対象／成功／失敗件数とカバレッジ（計測種別の出力単位）、試行と終了理由・監査・actions。`actions[name=replay]` は元状態を先に判定し、対象外は `enabled=false, reason_code=SOURCE_JOB_NOT_REPLAYABLE`。対象状態では照会時点の稼働状況を判定 |
| `cancelJob` POST `/jobs/{job_id}/cancel` | `{reason}`。QUEUEDは親ロック下で2遷移を記録し200 CANCELLED。RUNNINGは202 CANCEL_REQUESTED、現行試行又は失効回収が新試行を作らずCANCELLEDを確定。新たな取消操作より完了・取消の確定が先なら200で終端状態、取消要求中は202。既存操作IDの再送後も最新状態は `getJob` で読める |
| `getPvResults` GET `/jobs/{job_id}/pv` | 完了なら200 `PvResults`。全件成功／部分成功では公開試行の正式行、失敗単位は診断、集計は成功分のみ。全件計算失敗は200・`kind=UNIT_ERRORS` で確定診断から `pv=null` とコードを返す。基盤障害・取消・受付拒否は200・`kind=NO_RESULT`、行0・理由付き。実行中は409 `RESULT_PENDING` |
| `getAttemptDiagnostics` GET `/jobs/{job_id}/attempts/{attempt_id}/diagnostics` | 試行の診断・終了理由・途中値には `official=false` と試行IDを付ける。別ジョブの試行を指定した場合は404 |

J1の `PvResults` 例を示す。末尾040はJ1、030はC1、010はT1、011はV1、061はZ1を表す合成UUIDである。数値は表示丸め前の値で、結果詳細に必要な版は `getContext → getMarket` でたどれる。

```json
{
  "kind":"OFFICIAL","job_id":"00000000-0000-4000-8000-000000000040","context_id":"00000000-0000-4000-8000-000000000030","report_ccy":null,
  "coverage":{"success":1,"target":1,"failed":0,"unit":"TRADE"},
  "items":[{"trade_id":"00000000-0000-4000-8000-000000000010","trade_version_id":"00000000-0000-4000-8000-000000000011","result_ccy":"JPY","collateral_ccy":"JPY",
    "pv":980000.0,"status":"SUCCESS","diagnostic_code":null,"model":"DISCOUNT_BOND_Z",
    "bond_price":{"settlement_date":"2025-04-15","clean":98.0,"dirty":98.0,"accrued":0.0,"unit":"PER_100"},
    "cashflows":[{"event_key":"REDEEM","payment_no":1,"payment_date":"2026-04-15",
      "ccy":"JPY","amount":1000000.0,"discount_artifact_id":"00000000-0000-4000-8000-000000000061","discount_factor":0.98,"discounted_amount":980000.0}]}]
}
```

段階2では `getPvResults` の公開試行の `items[].cashflows[]` に `leg, period, observations[]` を追加する。`leg` はIRSの `FIXED`／`FLOAT`、FRAの `FRA`、債券利息の `COUPON`、FX受渡の `BASE`／`QUOTE`。利息期間に属さない償還・対価は `leg,period` がnull。固定額の観測配列は空。債券の `items[].bond_price.accrued_observations[]` には経過分に使った観測だけを、同じ型で返す。過去の割引債の結果も空配列で読める。

| 各観測の項目 | 応答と画面での照合 |
|---|---|
| `index_id, tenor, observation_date, from_date, to_date, days, rate` | 使用した指数と対象日、この明細に適用した半開区間・暦日数、計算で使った年率小数（JSON数値）。経過利息は価格表示用受渡日までの適用分 |
| `next_business_date, due_at` | 元の観測日の翌指数営業日と、契約観測に固定した公表期限（時差付き）。適用区間を経過分に切り詰めても両値を維持する |
| `index_value_date, index_maturity_date` | 3Mでは実績・予測とも契約で固定した指数価値日Uと満期Vを日付で返す。ONの結果では両方null |
| `status=ACTUAL, fixing_version_id` | 当該評価の固定集合の版ID。`getFixingVersion` でその版の情報源、手入力又は原CSVの `import_id,row_no` を取得する。予測用項目はnull |
| `status=FORECAST, forecast_artifact_id, build_attempt_id, forecast_from_date, forecast_to_date` | 固定市場の指数別予測曲線の構築物ID、その生成試行（`build_attempt_id`）と、Q比を照会した元の指数区間。`fixing_version_id` はnull。予測区間と適用区間はスタブや経過利息で異なり得る |

受入例J1の変動CFには04-18の `ACTUAL`（F1、3日、0.0365）と04-21の `FORECAST`（SYN-ONの構築物、1日、0.073）が並ぶ。同条件の後決め変動債では経過利息の配列に04-18の1件だけを返す。取引が失敗した場合は診断を返し、正式なCF・価格行を作成しない。

### 共通ジョブ一覧の状態対応

`listRuns` GET `/runs` は `kind, display_state, market_id, trade_id, book_key, valuation_date, requested_date, has_issues` を受け付ける。各行に `kind, run_id, native_status, display_state, requested_at, started_at, ended_at, market_id, counts, count_unit` を持つ。キーは（種別, 元ID）。評価はジョブID、取込は取込ID、構築は構築試行IDでそれぞれの詳細へ進む。

| 種別 | 元状態 → 一覧の共通表示 | 件数と詳細 |
|---|---|---|
| EVALUATION | RECEIVED・VALIDATING・QUEUED → 待機、RUNNING → 実行中、CANCEL_REQUESTED → 取消中、CANCELLED → 取消済、REJECTED → 受付拒否、COMPLETED → 完了、COMPLETED_WITH_ERRORS → 一部失敗、FAILED → 失敗 | PV・PLはTRADE、シナリオはTRADE_SCENARIO、感応度はTRADE_SENSITIVITY_OUTPUT。終端時の `counts.{target,success,failed}` と `count_unit` は `getJob`・結果の `coverage.{target,success,failed,unit}` と同じ確定値 |
| IMPORT（マーケットデータ）、FIXING_IMPORT（確定レート） | QUEUED → 待機、RUNNING → 実行中、SUCCEEDED → 完了、PARTIAL → 一部失敗、FAILED → 失敗 | 単位はCSVデータ行。正常行と行エラーが混在すればPARTIAL、全行失敗・ファイル不正・試行上限到達はFAILED。上限到達は取込単位の障害理由を表示 |
| BUILD | QUEUED → 待機、RUNNING → 実行中、SUCCEEDED → 完了、FAILED → 失敗（リース失効含む） | 単位は今回選択した構成。選択したD1のみ成功なら一覧は「構築完了」、市場はDRAFT。全必須構成が揃えば市場はQA_PENDING。市場状態・評価のカバレッジとは別欄 |

`display_state` は順に待機 `WAITING`、実行中 `IN_PROGRESS`、取消中 `CANCELLING`、取消済 `CANCELLED`、受付拒否 `REJECTED`、完了 `DONE`、一部失敗 `PARTIAL`、失敗 `FAILED`。ブラウザはこの共通表示と `kind` を使って一覧を描き、操作可否は各詳細の元状態と `actions` から表示する。[画面設計](ui_flow.md)

## 評価日What-ifの受付

段階2のPVでは、条件確認に元PVジョブID又は保存済みの解決済みPVコンテキストIDと新評価日を渡す。確認成功時は元コンテキストと別のIDを返す。起動にはその新IDと依頼キーを使う。

| 判定箇所 | 条件 | 応答と保存 |
|---|---|---|
| 確認時の起点 | 元PVジョブが `COMPLETED`、`COMPLETED_WITH_ERRORS`、`FAILED`、`CANCELLED` のいずれかなら、保存済み入力から開始できる。未起動の確認済みPVコンテキストは直接指定できる。起動済みコンテキストを直接指定した場合も、その起動ジョブに同じ状態判定を適用する | `REJECTED` 又は非終端なら409 `WHAT_IF_SOURCE_NOT_ELIGIBLE`、元状態を返し、新規コンテキスト・ジョブは各0件 |
| 確認時の共通条件 | 指定日が元市場日又は直前の条件の評価日より前、旧P1等の非対応設定、対象に未対応商品が1件でも混在、又は必須の版・集合そのものが解決不能 | 422、理由と該当日・設定版・取引版等。新規コンテキスト・ジョブは各0件 |
| 確認時の市場・ワーカー | 元市場はロック済み・利用可能であること。元評価ロジック版・実行物と依存ロックの両ハッシュに一致する生存ワーカーが1台以上必要。他版との併存は可 | 停止済みなら422 `MARKET_STOPPED`、一致版がなければ422 `EVAL_LOGIC_UNAVAILABLE`。各0件。後継市場・現行ロジックで評価するには新しい基準PVを作る |
| 起動時の競合 | まず既存の依頼キーを照合。新規キーの場合は上記の起点・市場の停止・一致版の生存を受付時に再検証する | 適格なら202で元版を固定した新ジョブ。確認後に不適格となった場合は409、該当理由付きの `REJECTED` 1件・試行0件。受付済みの同一依頼の再送は既存の受付結果・実行IDを返す |
| 取引の計算と報告換算 | Fixing集合内の必須観測・先物清算価格の欠損、必要日のカーブ・カレンダー範囲外は、該当取引で判定する。確認時に特定できても警告として提示して起動を許可する。対象1件でも同じ扱い | 原通貨PVの失敗はその取引を `null`、成功分だけを集計し、一部成功は `COMPLETED_WITH_ERRORS`、全件失敗は `FAILED`。報告換算だけの失敗は原通貨の成功件数・ジョブ状態を維持し、換算不能件数を別に返す |

固定Fixing集合が空でも集合自体は有効である。確認APIは固定済みの日程・観測・清算日のキーから不足を検査する。全取引の価格計算は起動後に行う。結果には不足の対象、計算工程（原通貨評価又は報告換算）と根拠版を残す。[数理規約](valuation.md#段階2の評価日what-if)・[境界の受入例](acceptance.md#段階2の評価日what-if)

### 評価日What-ifの確認と再実行

条件確認を `confirmPvWhatIf` POST `/contexts/pv/what-if` に追加する。要求は次の2形式のoneOfで、IDは実際のUUID、valuation_dateはISO日付。ジョブを起点とする例を示す。

```json
{"source_job_id":"00000000-0000-4000-8000-000000000010","valuation_date":"2026-04-15"}
```

もう一方はsource_job_idをsource_context_idに置き換える。IDは一方だけを必須とし、他方のキーはnullでも受け付けない。市場・締切・対象取引・設定・報告通貨等の上書きも422 INVALID_FIELDと該当パス。存在しないIDは404、PV以外の起点は422 INVALID_FIELD。保存操作なのでX-Operation-Id必須。同一操作ID・同一要求は保存済みの200と同じ子context_id、内容違いは409 OPERATION_CONFLICT。

| 操作 | 固定する条件・判定 |
|---|---|
| confirmPvWhatIf | ジョブIDなら指定したジョブ自身の状態とcontext_idを使う。コンテキストIDならその条件を初回消費したジョブの状態を使い、未消費なら確認可。後続のreplayの状態で初回の状態を上書きしない。起点状態、日付・設定・必須版、元市場の停止、元評価版の可用性を検査する。状態別HTTPは上表に従う。日付の後退はINVALID_VALUATION_DATE、Carry非対応の設定・商品はINVALID_SETTING、保存すべき入力版自体が欠ける場合はMISSING_CONTEXT_INPUT。原PVと同じ実行物がCarryを実行できない場合は422 EVAL_LOGIC_UNAVAILABLE。 |
| 確認200・getContext 200 | 子には新context_idを付け、valuation_dateは指定日。元のtrade_as_of・trade_record_cutoff・market_cutoff・fixing_cutoff・ref_as_ofと解決済み各版を返す。requestedは確認要求。派生条件だけにwhat_ifを追加し、mode=CARRY、source_context_id（直前）、source_job_id（ジョブ指定時のID、条件指定時はnull）、root_context_id（最初の通常PV）、market_date、base_valuation_date（rootの評価日）、source_valuation_date（直前）、valuation_date、issues[]を必須とする。既存warningsの現在の市場停止等と、確認時に保存したissuesを個別に返す。 |
| startPv | 既存のPOST /jobs/pvへ子の{context_id}とIdempotency-Keyを送る。新規キーでは子の未使用と直前の起点の適格性を再検査する。コンテキスト指定で確認後に親が初回消費されていれば、そのジョブの現在状態を調べる。元市場の停止と、元の評価版・両ハッシュに一致する生存ワーカーも再検査する。他版と併存しても元版で受付。成功は202、新しいEVALUATIONが1件、受付のsource_job_idはnull。適格性喪失は子を消費して409・REJECTEDのjob_idと原因、試行0件。 |
| 再送・同条件再実行 | 同じ起動キー・同じ子は200で同一受付ジョブ、拒否済みなら同じ409とID。別の子に同じ起動キーは409 IDEMPOTENCY_CONFLICT、消費済みの子に新キーは409 CONTEXT_CONSUMED、ともに新規ジョブ0件。replayJobは既存経路を使い、元What-ifジョブと同じ子context_id・指定日・元版を使う。元市場停止後も同一条件再実行可。同じ子からさらに日付を進める操作にはconfirmPvWhatIfで別の子を作る。 |

WHAT_IF_SOURCE_NOT_ELIGIBLEの409ではwhat_if_sourceに判定時の起点context_id・job_id・statusを返す。コンテキスト指定時も初回消費ジョブのIDを示す。確認拒否のトップレベルjob_id・statusはnull、起動拒否では新しい子job_id・REJECTED。再送は受付時の親状態を返す。

固定EXECUTIONのrules.what_if_report_collateral_ccyは、公開時に指定するなら文字列USDのみ。confirmPvWhatIfはt1>dかつreport_ccy指定、かつ固定対象に異通貨が含まれる場合だけUSDを必須とする。各単一通貨商品のcf_ccy（先物は清算通貨）、FXではBASEとQUOTEを調べ、PV額の試算は不要。必須でキーがなければ422 INVALID_SETTINGのissuesにexecution_setting_idとfield="rules.what_if_report_collateral_ccy"を返す。通常・同日、報告未指定、又は全原通貨が報告通貨と同じ条件ではキーを省略できる。P2＋E2のJPY IRSも対象となる。

**不足の照会。** 既存previewFixingRequirementsのpurpose=WHAT_IF（source_context_id・valuation_date）は固定集合を読む。purpose=CONTEXTに派生条件を渡した場合も同じ指定日の判定を返す。再派生を含め、最初の通常PVの評価日と比較してFixing期限を決める。WHAT_IFプレビューも日付の後退を422 INVALID_VALUATION_DATEとし、照会では子条件・ジョブを作成しない。後日の確認済み版を引かない。確認200のwhat_if.issuesは判明した取引別の警告で、各行にtrade_id,trade_version_id,codeと不足根拠を付ける。MISSING_FIXINGは既存のfixing_requirement（全uses・due_at）とfixing_set_id、清算価格不足はcontract_spec_id,clearing_date,price_kind、明細不足はstatement_id,coverage_through、範囲外は対象の構成／カレンダーキーと照会日・両端。固定入力から確認できる必須Fixingと清算日の欠落、判定可能な決済明細の確認期間不足をすべて列挙する。同一対象・業務キーは1行、取引ID・コード・業務キー順。受払額の算出や全件の試算を確認の前提にしない。

**結果の照会。** getJobとgetPvResultsは派生条件に同じwhat_ifの来歴を返し、listRunsはkind=EVALUATION、valuation_dateは子の日付で絞る。同日を含め再計算した値をgetPvResultsの従来のitems・product_details・report_resultsへ載せる。原通貨の全成功／一部成功はOFFICIAL、全件計算失敗はUNIT_ERRORS、拒否・取消・基盤失敗はNO_RESULT。派生結果のunit_issues[]には終端時に確定した取引別の失敗根拠を確認時と同じ型で返す（成功取引・NO_RESULTは該当行0件）。部分失敗でも失敗行はpv=null・cashflows=[]、成功分だけを通貨別に集計する。coverageは取引単位でFXも1件。複数原因を持つ失敗取引は判明した独立の原因をすべてunit_issuesに載せる。取引内ではcodeのASCII昇順、同コードは型ごとの業務キー順（指数・テナー・観測日、又は仕様ID・清算日・種別など）に並べる。先頭をitems各通貨行のdiagnostic_codeとする。

派生PVのcashflowsにはcarry_discountを追加し、前進時に割引を行った行だけに {artifact_id,valuation_date,payment_date,df_at_valuation,df_at_payment} を返す。割引係数は後者を前者で割った値。その他の行はこの項目を省略する。通常PVはwhat_if・unit_issuesを省略し、旧結果も従来の形式で取得できる。

単一通貨商品もFX各脚も、非ゼロ異通貨寄与は通常・同日にMARKET_SPOT、前進時にCARRY_FORWARDを使う。rateは元市場で導いた報告通貨額／原通貨1単位、spot_dateは新しい共通受渡日、market_idは元市場、collateral_ccy=USD。spot_componentsに経路順で各原スポット・向き・観測版と原行・元受渡日、その日と新受渡日で使ったUSD担保両曲線のID・係数・換算値を返す。各辺のspot_dateは原観測の受渡日、common_dateはv1。hub_discountsは元曲線の絶対日付の係数。

取引価格のspot_componentsは各辺を元ペアのv0へ揃えた根拠（common_date=v0）で、product_detailsのspotは取引担保でv1へ送った値、spot_date=v1、discountsはt1を原点とするv1・Tの係数。前進時のOUTSTANDINGでは元ペアの受渡日と取引担保の係数をcarry_origin={spot_date:v0,spot:S,discounts:{base,quote}}にも返し、各通貨ではdf_at_origin_spot、df_at_valuation、df_at_spot、df_at_deliveryを元曲線上で示す。SETTLEDではこの根拠を省略する。

ZERO／IDENTITYの順序と省略項目は既存の[原通貨と報告寄与の契約](#現物受渡fxの登録と評価)に従う。同日再現は元評価日の報告方式。レートを得る前の失敗ではmarket_idを保持し、rate・spot_dateはnull、spot_components=[]、算出済みの照会日は診断側に残す。有限レートを得た後の積の失敗ではレートと辺を保持する。換算だけの失敗は該当寄与とその取引の報告額がnull、diagnostic_codeと不足した構成／日付を示し、conversion_failedを取引につき1増やす。計算できた寄与と原通貨額・原通貨の成功件数を保持する。指定なし又は換算成功0件のreport_totalはnull。先物の価格と決済は[EURIBOR先物の応答型](#euribor先物の登録決済評価)を使う。

各contributions要素はcollateral_ccyとdiagnostic_detailをキーとして返す。collateral_ccyはCARRY_FORWARDならレート算出前の失敗を含めUSD、ZERO／IDENTITY／MARKET_SPOTはnull。diagnostic_detailは成功ならnull。新しい失敗寄与には {stage,component_key,calendar_key,query_date,valid_from,valid_to} を返す。stageはCALENDAR／CURVE／SPOT／MULTIPLY、日付はISO日付、決まらない値はnull。CURVE_OUT_OF_RANGEは該当component_key・照会日・両端、CALENDAR_OUT_OF_RANGEはcalendar_key・最初の範囲外探索日・両端を必須とする。複数の曲線／カレンダーが失敗するときは経路順、同一辺はBASE→QUOTEの最初を返す。旧版の失敗で詳細の保存がなければnull。報告だけの失敗はcontributionsとreport_resultsの診断で参照する。

#### JPY_CARRYの市場・構築・QA応答

getMarket（市場更新応答を含む）、getBuild、runMarketQaのoneOfに `market_format="JPY_CARRY"` を加える。getBuild.inputsは受付時の全採用入力、artifactsは当該試行で実際に生成したもの。BUILTのinputs・dependencies・生成ID・有効区間は[市場詳細の構築物型](#市場構築取込の応答型)と同じで、各入力のdecision_id・quote_version_id・import_id・row_no・raw_lineを返す。全状態でcomponent_key・state・artifact_id・role・construction_methodを返し、次の3種類を区別する。

| component_key | role・construction_methodと種別項目 | BUILTのnodes・inputs・dependenciesと日付照会 |
|---|---|---|
| JPY_DISCOUNT | DISCOUNT・OIS、cf_ccyとcollateral_ccyはJPY | 日付昇順の{node_date,df}が3件、OIS入力2件、親0件。discount_at_date={date,df} |
| ISSUER_Z | CREDIT・ISSUER_Z、同じ通貨と担保、issuer_key | nodes=[]、Z入力1件、DISCOUNT親1件。annual_spreadは正規化した年率の十進文字列。discount_at_dateには照会日の親係数にZを適用した値 |
| SYN_ON_FORECAST | FORECAST・SIMPLE_DEPOSIT、index_id=SYN-ON、tenor=ON | {node_date,df}が2件、預金入力1件、親0件。forecast_at_date={date,df} |

日付照会項目はgetMarketのcurve_date指定時だけ返す。MISSINGはartifact_idと指定日の照会値がnullで、BUILT固有項目を省略する。いずれかの採用曲線で指定日が範囲外なら422 CURVE_OUT_OF_RANGEに該当構成・日付と有効両端を返す。startBuildは対象の必須入力欠落を422 MISSING_QUOTE（不足銘柄ごとのissuesにcomponent_key,quote_key）、Zの親が未採用・未選択なら422 MISSING_CURVEとする。部分構築では対象の親を先に生成し、全必須構成の採用後にQA_PENDINGに進む。

runMarketQa.checksとgetMarket.qa_runs[].checksは[REPRICEの応答型](#qa実行と履歴のチェック行)。check_no順に比較日、component_key、quote_key、collateral_ccy=JPY、代表artifact_idとartifact_ids、照合した原行1件、入力・モデル値・残差（bp）、許容差と合否を返す。Z行の代表は信用構築物、artifact_idsには親も含める。必須3行／4行と入力版・比較日の対応は[JPY_CARRYの封印規約](data_model.md#円のcarry市場の構築とqa)に従う。

## Fixing管理と商品別取引のAPI

以下はいずれも `/api/v1` 配下。確定レートの候補を取り込む操作と、公表済みの値を評価に使用可能にする「確定」を分ける。更新は既存の `X-Operation-Id` 受付を使い、同じ要求の再送は元の応答、同じIDで内容が違えば409。日時はオフセット付き、入力レートは十進文字列。参照版の指数・テナー・対象日・単位・公表用カレンダーを検証する。CSV・手入力の観測日は `YYYY-MM-DD`。実公表日時は指数のタイムゾーンで観測日当日以降を受け付ける。観測日以降の早着は、予定公表時刻を待たず実公表時刻から確定できる。既存の下書きも確定時に同じ日付関係を照合する。

| 操作 | 要求 | 成功・エラー・永続化 |
|---|---|---|
| `createFixingImport` POST `/fixing-imports`、`getFixingImport` GET `/fixing-imports/{id}` | multipartの `file,ref_id`。UTF-8 CSVのヘッダーは `index_id,tenor,observation_date,value,unit,published_at,source`。ONを明示。`%` は100、`bp` は10000で割り、`decimal` はそのまま | 原本保存後202・取込ID。詳細200は状態、件数、原行番号・原値と正規化値、列別の問題、同一キーの候補／現行版ID。未知指数・非営業日・時差なし・非有限・未知単位は行エラーで選択不可。同一ファイルの同一キーは行エラーを含む全原行に `DUPLICATE_KEY` 警告を付ける。`related_candidates` は取込をまたいで同じキーの正常行を返す。各行の選択可否は `selectable` で示す。ファイル間の重複も現行版を自動変更しない |
| `listFixingCandidates` GET `/fixing-candidates` | 指数・テナー・対象日範囲・取込ID・下書き作成済み／未選択で絞る | 共通ページの各行は `import_id,row_no`、正規化値、同一キーの現行版、原行を占有する版へのリンクを返す。破棄済みだけの原行は再び選択可能で、破棄版も履歴から参照できる。取込をまたいで選択可能な原行を検索できる |
| `listFixings` GET `/fixings`、`getFixingVersion` GET `/fixing-versions/{id}` | 指数・テナー・対象日範囲・版状態、任意の `as_of`。時点検索はキー別の当時の確定版。下書きと確定履歴は現在の状態でも検索できる | 共通ページ。詳細は業務キー、前版・版履歴、入力元 `source_kind`（CSV／MANUAL）、CSVなら `import_id,row_no`、手入力なら両方null、実公表・記録・確定日時、理由、対象版を使った集合への参照を返す。該当なしは一覧0件 |
| `createFixingDraft` POST `/fixing-versions` | CSVでは `{import_id,row_no,previous_version_id}`、手入力では `{ref_id,index_id,tenor,observation_date,value,unit,published_at,source,previous_version_id}`。初版は前版null。訂正は現行版IDと必須の `reason` を加える | 201 `{fixing_version_id,version_no,state:DRAFT,draft_token}`。候補行か手入力の一方だけを受け付ける。訂正で業務キーが変わる要求は422。古い前版又は同じ原行にDRAFT／CONFIRMED／SUPERSEDEDがある場合は409と競合対象の版ID。破棄後の作り直しには新しい操作IDと現在の前版を使う |
| `confirmFixing` POST `/fixing-versions/{id}/confirm`、`discardFixing` POST `/fixing-versions/{id}/discard` | 両方に `draft_token`。確定には `expected_current_version_id`（初版null）。初回確定メモは任意、訂正理由は下書きで保存済み。破棄には理由必須 | 200で版・状態・サーバー時刻。初回確定はCONFIRMED、訂正確定は前版をSUPERSEDEDにする。トークン・前版・状態の競合は409、未来の公表・理由不備は422。`draft_token` は読み込んだ下書きに対する確定・破棄の競合検出に使い、成功時に失効する。入力の修正は理由付き破棄・新規作成で行う。前版が古くなっても破棄でき、同じ原行から新しい現行版を指定して訂正をやり直せる |
| `previewFixingRequirements` POST `/fixing-requirements/preview` | 副作用のない照会。通常PVは `{purpose:"PV",conditions:{…confirmPvと同じ条件…}}`、構築は `{purpose:"BUILD",market_id,fixing_cutoff}`、保存済みPVは `{purpose:"CONTEXT",context_id}`、What-ifは `{purpose:"WHAT_IF",source_context_id,valuation_date}` で固定済み集合を使う | 200に判定時点と `items[]`（共通型 `FixingRequirement`）。statusはACTUAL／FORECAST／MISSING、usesは取引版・脚・期間・用途又は構築構成に加え、各用途の適用区間・暦日数を持つ。キー数と影響取引件数を別に返す。プレビュー後に通常PVを確認するときは再解決する |
| `getFixingSet` GET `/fixing-sets/{id}`、`getContext`、`getPvResults` | 集合ID、コンテキストID、ジョブIDで固定済み入力・結果を取得 | 集合のcount・membersは使用可能な確定版。別の要求内訳に予測・不足を表示する。評価結果のCF・価格専用の利息・経過利息から観測の用途、実績版と原行、又は予測曲線と日付に到達できる |
| `resolveBuildFixings` POST `/markets/{id}/fixing-set` | DRAFTの `expected_revision, fixing_cutoff, reason?`。構築入力の日程について不足をプレビューしてから選ぶ | 成功200で新しい構築用集合・cutoff・revision、依存構成とQAは再構築対象。必須不足は422とキー・用途（既存集合は維持）、状態・revision不一致は409。ロック済み市場の訂正は複製先で行う。既採用の実績版をすべて引き継ぎ、未充足キーを初めて埋める更新はメモ任意（そのための締切変更を含む）。採用済み版の差替え・除去、締切だけの変更には理由必須。操作・旧新の集合・締切はどちらも監査に残す |

`createMarket` は初回の締切で解決できた実績を構築用集合として下書きに結び、不足キーも返す（実績0件なら空集合）。`startBuild` は選択した構成の必須不足を422で返し、全必須構成の成功とQAをロック条件にする。`listRuns(kind=FIXING_IMPORT)` からは確定レート取込の詳細へ進む。

`replaceMarketQuotes` は差替え後の観測を下書きの現締切・保持中の集合に照合し、200の `fixing_set_id, fixing_cutoff, refresh_required_components[], fixing_counts, missing_fixings[]` を `getMarket` と同じ形式で返す。`fixing_counts` はその条件の観測キー件数を `required_keys, actual_keys, forecast_keys, missing_keys` で返す。`missing_fixings[]` は保持中の集合に不足する必須キーを用途付きで返す。今回の差替えで実績として必要なキーが追加・除去された構成を再解決対象とし、差替え操作では別版を自動採用しない。`startBuild` は対象構成に未解決の不足があれば422 `MISSING_FIXING`、不足行が0件でも対象構成が再解決待ちなら422 `FIXING_SET_REFRESH_REQUIRED`。対象外の構成は部分構築できる。`resolveBuildFixings` 成功後は現revisionの再解決対象を解除する。ロックには全必須構成が解決済みであることも要する。

通常PVの `confirmPv` は期限到来済みの不足に422 `MISSING_FIXING` を返し、コンテキスト／ジョブは0件。`ApiError.fixing_cutoff` は要求の締切、`issues[]` は不足業務キーごとに1件とし、`code, message, fixing_requirement` を返す。`fixing_requirement` はプレビューの `MISSING` 行と同じ型で、`uses[]` に影響する全取引版・脚・期間・用途を含む。`job_id,status` はnull。構築の不足422も同じ形式で、用途に `component_key` を返す。`FORECAST` があり対応曲線がない場合は、通常PVの422 `MISSING_CURVE` に `issues[].index_id,tenor` を示す。利用者は不足表示から確定操作へ進み、適切な締切で再確認する。評価日What-ifでは元集合を固定し、前節の取引別警告・部分失敗を適用する。構築済み市場が使った実績と評価用の実績が別版でも、それぞれの来歴を保存する。

通常PV・構築のライブ照会では、`MISSING` のキーに対して照会時の現行確定版が指定締切より後に確定していれば `later_confirmed_version_id,later_confirmed_at` を案内用に返す。該当なしなら両方null。締切時点の `status,fixing_version_id`、集計件数、集合員はそのまま使う。保存済みコンテキスト・再実行・What-ifの固定入力ではこの後日情報を引かない。

例は21日10:10にF1を確定した直後、同じ10:05 JSTの締切で開き直した通常PVの不足プレビュー。`uses` は同じキーを使う全箇所を返す。末尾018のUUIDがF1、021がこのIRSの取引版。

```json
{
  "fixing_cutoff": "2025-04-21T10:05:00+09:00",
  "required_keys": 2, "actual_keys": 0, "forecast_keys": 1, "missing_keys": 1, "affected_trades": 1,
  "items": [
    {"index_id":"SYN-ON","tenor":"ON","observation_date":"2025-04-18","due_at":"2025-04-21T10:00:00+09:00","status":"MISSING","fixing_version_id":null,"later_confirmed_version_id":"00000000-0000-4000-8000-000000000018","later_confirmed_at":"2025-04-21T10:10:00+09:00","uses":[{"trade_version_id":"00000000-0000-4000-8000-000000000021","leg":"FLOAT","period":1,"purpose":"COUPON","from_date":"2025-04-18","to_date":"2025-04-21","days":3}]},
    {"index_id":"SYN-ON","tenor":"ON","observation_date":"2025-04-21","due_at":"2025-04-22T10:00:00+09:00","status":"FORECAST","fixing_version_id":null,"uses":[{"trade_version_id":"00000000-0000-4000-8000-000000000021","leg":"FLOAT","period":1,"purpose":"COUPON","from_date":"2025-04-21","to_date":"2025-04-22","days":1}]}
  ]
}
```

### 取引APIの拡張

`createTrade`、`updateTradeDraft`、`previewTrade`、`commitTrade`、`getTradeVersion` と既存PVジョブ経路を共用する。商品を判別子に持つ型で `terms` を定義し、同じAPIで旧DISCOUNT_BONDのフラットな要求・応答も受け付ける。この節の金利・債券商品の共通項目は取引日・発効時刻・参照版・ブック・CF通貨・担保通貨・正の名目。次表のレッグ日程は開始・終了・頻度又は単一期・規約キーと契約別上書きから解決する。プレビューとコミットは同じ入力を検証し、失敗時は例として `terms.float_leg.tenor` のような項目パスを返す。

| product | 商品固有のterms | プレビュー・評価明細の違い |
|---|---|---|
| IRS | `fixed_leg{direction,rate,schedule}, float_leg{direction,index_id,tenor,spread,schedule}`。観測方式は指数版から解決 | 両脚の期間、固定額、変動側の観測要求と未定額。評価後は符号付き2脚と合計PV |
| FRA | `side, start_date, end_date, fixed_rate, index_id, tenor, settlement_method=ISDA_START, rule_key` | 観測日・期首決済日・精算額式。評価後は精算1行又は決済後残存0行 |
| FIXED_BOND／FLOATING_BOND | `side,issuer_key,credit_rule,settlement_date,redemption_amount,consideration,coupon_schedule`。固定はcoupon_rate、変動はindex_id・tenor・spread。considerationは金額、Dirty価格、又はClean価格＋合意済み経過利息のいずれか | 利息・償還・取引対価を区別。評価後は価格用受渡日・Clean・Dirty・経過利息と使用した観測を返す |

IRSの名目・固定金利・スプレッドはASCIIの十進文字列で渡す。符号と指数表記を使用できる。PATCHの省略・null規則は脚と日程の各項目にも適用する。複数期の明示ロール日は、最終スタブでは契約開始日、初回スタブでは契約終了日と一致させる。指定日がその月に存在しない場合は月末を用いる。矛盾は営業日調整前に `terms.<脚>.schedule.roll_day` の422とする。変動脚の `observation_shift, lookback, lockout` はON・3Mとも省略・null・整数の0を受け付け、すべて調整なしとして扱う。プレビュー・コミット・版照会の受払は `payment_date,event_key,payment_no` 順、各期間の観測は `observation_no` 順で返す。

例えば合成IRSの変動脚は `{"direction":"RECEIVE","index_id":"SYN-ON","tenor":"ON","spread":"0","schedule":{"start":"2025-04-18","end":"2025-04-22","frequency":"TERM","rule_key":"SYN-365-P1"}}`。固定脚は同一日程、PAY、rate="0.0365"。両脚の契約プレビューで04-23の支払を確認し、変動側のamountはnullと算式、評価後の `getPvResults` には額500.06と使用した2観測を返す。[検算・操作手順](acceptance.md#fixingと線形商品の受入例)

### 前決めIRSの登録と評価

実装単位2では上記のIRSにSYN-TERM／3Mを追加する。受入用の参照セットは `JPY_TERM`、ブックは `SYN-BOOK-1`。PV画面は `listRefSets(ref_as_of, set_key=JPY_TERM)` から選んだ版のIDを `previewFixingRequirements` の `conditions.ref_id` と `confirmPv` の `ref_id` に渡す。市場をLATESTで選ぶ際は選択版の `getRefSet` が返す `scopes[].scope` を使う。3Mでは取引・市場のBUILD・PRICING・EXECUTIONの各参照版の一致と、価格モデル `TERM_IRS` を不足プレビュー・条件確認の両方で検査する。

次は `createTrade` の短い末尾スタブの要求例。例示のUUIDは公開したJPY_TERMの実IDに置き換える。通常期の要求例を作るには、両脚の `end` を04-02、`frequency` を `TERM` として `roll_day, stub` を外す。この例では任意の `stub_rate_rule` も省略する。

```json
{
  "product": "IRS", "ref_id": "00000000-0000-4000-8000-000000000002",
  "book_key": "SYN-BOOK-1", "cf_ccy": "JPY", "collateral_ccy": "JPY",
  "trade_date": "2024-12-27", "effective_from": "2024-12-27T00:00:00+09:00", "notional": "1000000",
  "terms": {
    "fixed_leg": {"direction": "PAY", "rate": "0.03",
      "schedule": {"start": "2025-01-02", "end": "2025-05-02", "frequency": "3M", "roll_day": 2, "stub": "SHORT_FINAL", "rule_key": "SYN-360-P0"}},
    "float_leg": {"direction": "RECEIVE", "index_id": "SYN-TERM", "tenor": "3M", "spread": "0", "stub_rate_rule": "REGULAR_TENOR",
      "schedule": {"start": "2025-01-02", "end": "2025-05-02", "frequency": "3M", "roll_day": 2, "stub": "SHORT_FINAL", "rule_key": "SYN-360-P0"}}
  }
}
```

変動脚の各項目は次表に従い、`previewTrade` と直接の `commitTrade` は同じ判定を行う。表の200は他の契約条件も適格な場合。422は `INVALID_FIELD` と `issues[].field` に該当項目の完全なパスを返す。

| 項目 | ON | 3M・通常期のみ | 3M・端数期あり |
|---|---|---|---|
| `terms.float_leg.stub_rate_rule` | 省略・nullは200。値を指定すると422 | 省略・null・`REGULAR_TENOR` は200。明示値は契約に保存し、通常期の計算は同じ。その他は422 | `REGULAR_TENOR` のみ200。省略・null・その他は422 |
| `terms.float_leg.observation_shift`、`terms.float_leg.lookback`、`terms.float_leg.lockout`（各項目） | 省略・null・整数0は200。その他は422 | ONと同じ | ONと同じ |

3M変動脚の `terms.float_leg.schedule.frequency` は `TERM` または `3M`。例えば `6M` はこのパスで422となる。固定脚の頻度は固定脚の日程規約に従う。

| 操作 | 保存・応答・失敗の契約 |
|---|---|
| `createTrade, updateTradeDraft, previewTrade, commitTrade, getTradeVersion` | 規約エラーの下書きは修正できる。確定版の端数期規約は `terms.float_leg.stub_rate_rule` で照会する。3Mの各変動期の `payments[].observations[]` に `tenor, index_value_date, index_maturity_date` を返す。既存の `applied_from, applied_to, due_at` は引き続き適用期間と期限を表す。変動額はnull、固定額は符号付き。旧ON入力の省略項目を操作受付の照合内容に追加しない。 |
| `previewFixingRequirements`（PV） | キーは（指数・テナー・観測日）。`items[].uses[]` は実績・予測・不足のいずれも3Mなら `index_value_date, index_maturity_date` の両方を日付で返し、ONなら両項目を省略する。`from_date, to_date, days` は利息の適用区間と日数を返す。同じキーを2契約が使えば必要数1件・用途2件。決済済みCFは用途から外す。 |
| `confirmPv, startPv` | `ACTUAL` だけなら割引のみの市場でも確認できる。対応する実績版を評価用集合に固定する。`FORECAST` ならSYN-TERM／3Mの構成を要求し、不在なら422 `MISSING_CURVE` に指数とテナーを返す。期限到来済みの不足は422 `MISSING_FIXING` に用途付きの行を返す。いずれの422でも条件・ジョブの増分0件。成功時は確認で得たcontext_idから起動する。 |
| `getPvResults` と同一条件再実行 | 3Mの `observations[]` は実績・予測とも `index_value_date, index_maturity_date` に契約のU,Vを返す。ONではこの2項目はnull。`next_business_date` は観測日の翌指数営業日。`FORECAST` の `forecast_from_date, forecast_to_date` はU,Vで、当時の `forecast_artifact_id, build_attempt_id` を返す。`ACTUAL` はこの4項目がnull、`fixing_version_id` から入力元をたどれる。各CFの `discount_artifact_id, discount_factor, discounted_amount` は割引側の根拠。元ジョブから再実行するときは固定した集合・市場・取引・評価ロジック版を読む。 |

3Mの観測方式と日数方式は取引が指定した公開参照版から取得する。段階1の割引債の観測配列は空。実装時はFastAPIから生成したOpenAPI型で上表の入力と応答を型検査する。[契約観測の保存](data_model.md#前決めirsの保存と移行)・[時点別の受入値](acceptance.md#前決めirsの実装と検算)

### FRAの登録と評価

`createTrade` の `product="FRA"` で次の下書きを作る。`ref_id` は公開済みJPY_TERM v1の実IDに置き換える。`notional` と年率小数の `terms.fixed_rate` はIRSと同じ有限なASCII十進文字列（符号・指数表記可、PostgreSQLのnumericの保存範囲内）。手入力Fixingの値・単位と、市場CSVの百分率はそれぞれの取込規約に従う。

```json
{
  "product": "FRA", "book_key": "SYN-BOOK-1",
  "ref_id": "00000000-0000-4000-8000-000000000002",
  "trade_date": "2024-12-27", "effective_from": "2024-12-27T00:00:00+09:00",
  "notional": "1000000", "cf_ccy": "JPY", "collateral_ccy": "JPY",
  "terms": {
    "side": "BUY", "start_date": "2025-01-02", "end_date": "2025-04-02",
    "fixed_rate": "0.03", "index_id": "SYN-TERM", "tenor": "3M",
    "settlement_method": "ISDA_START", "rule_key": "SYN-360-P0"
  }
}
```

FRAの作成・PATCHで売買方向を指定する場所は `terms.side`（BUY／SELL）。トップレベルの `side` は、値がnull・同値・異値のいずれでも422、`issues[].field="side"`。FRAの版応答は下書き・確定後ともトップレベルのsideキーを省略する。下書きの売買方向は入力済みなら `terms.side`、明示nullで消去した場合は同項目を省略する。確定後は親の正本値を `terms.side` として返す。

| 検証時点 | 422 `INVALID_FIELD` の条件と `issues[].field` |
|---|---|
| 作成・PATCH | 名目・固定年率にJSON数値、全角数字、NUL、空文字、非有限表記等を指定した場合は `notional` 又は `terms.fixed_rate`。未知の契約項目は `terms.<key>`、BUY／SELL以外の非null値は `terms.side`。未入力項目を含む下書きは保存できる。PATCHの省略は元の値を保持する。 |
| プレビュー・直接コミット | 名目が未入力又は0以下なら `notional`、固定年率・売買方向の欠落は各項目のパス。開始・終了日単独の不備は各日付のパス。開始日≧終了日（未調整又は調整後）、期末と指数満期の不一致は `terms.end_date`。未知又は後決めの指数は `terms.index_id`、その指数の未対応テナーは `terms.tenor`、精算方式・規約の不備は `terms.settlement_method`・`terms.rule_key`。両操作で同じJPY建て・JPY担保と日程の規約を検証する。 |

この例の `previewTrade`、`commitTrade`、確定版の `getTradeVersion` は次の同じ契約日程を返す。DBでNULLのレッグ・期間は、APIでイベントに対応するFRA・1に写す。

| 応答内の位置 | 値（取引版IDは実ID） |
|---|---|
| `payments[0]` | `trade_version_id` は対象版、`event_key=FRA_SETTLEMENT, leg=FRA, period_no=1, payment_no=1, ccy=JPY`。調整後の `start_date=2025-01-02, end_date=2025-04-02`、入力の `unadjusted_date=2025-01-02`、`payment_date=2025-01-02, amount=null`、`formula="符号 × N × α × (L − K) / (1 + α × L)"`。 |
| `payments[0].observations[0]` | `trade_version_id` は精算行と同じ版、`leg=FRA, period_no=1, observation_no=1, index_id=SYN-TERM, tenor=3M`。Oは `observation_date=2024-12-31`、`next_business_date=2025-01-01`、`index_value_date=applied_from=2025-01-02`、`index_maturity_date=applied_to=2025-04-02`、`due_at` は2024-12-31 11:00 JSTと同じ時刻。 |

| 操作 | 応答と検証 |
|---|---|
| 下書き作成・更新、プレビュー・確定・版照会 | 作成201、更新・プレビュー・確定・照会は200。編集トークンの競合409と操作ID再送は共通契約を使う。プレビューと直接コミットの422は下書きを保持する。 |
| `previewFixingRequirements, confirmPv` | 前決めIRSと同じく時点に適格なJPY_TERMの明示ref_id、市場、価格・実行設定を使う。残存精算の `uses[]` は `purpose="FRA_SETTLEMENT", leg="FRA", period=1`、from_date=A、to_date=B、days=B−A、index_value_date=U、index_maturity_date=V。公表期限以降の実績不足は422 `MISSING_FIXING`、予測が必要で対応構築物がない場合は422 `MISSING_CURVE`（SYN-TERM／3M）。プレビューはいずれも200で観測を分類し、確認422では条件・ジョブの増分0。 |
| `startPv, getPvResults, replayJob` | FRAの `items[].model` は成功・失敗とも `FRA_ISDA_START`、bond_priceはnull。全件失敗のUNIT_ERRORSでもモデル名を返し、失敗行は診断コード・pv=null・cashflows=[]を持つ。残存精算CFの `observations[0]` は前決めIRSと同じ実績版又は予測構築物・生成試行、契約のU,V、適用区間、年率を返す。OpenAPIのCFはイベント別の型とし、FRA精算では `settlement_method="ISDA_START", year_fraction, settlement_denominator` が必須。割引債・IRSを含む他のCFではこの3キーを省略する。年数は調整後の利息期間[A,B)の実暦日数÷360（初期はA=U、B=V）、分母は採用試行の値で、いずれも丸め前のJSON数値。amountは期首精算額、discount_factorはD(t,A)、discounted_amountは原通貨PV。決済済みは成功・PV 0・空配列。同一条件再実行は元の取引版・集合・市場・評価ロジック版を使う。 |

OpenAPI 3.1でCF共通項目に重ねるイベント別の制約は次のとおり。

```yaml
type: object
required: [event_key]
oneOf:
  - properties:
      event_key: {const: FRA_SETTLEMENT}
      settlement_method: {const: ISDA_START}
      year_fraction: {type: number, exclusiveMinimum: 0}
      settlement_denominator: {type: number, exclusiveMinimum: 0}
    required: [settlement_method, year_fraction, settlement_denominator]
  - properties:
      event_key: {type: string, not: {const: FRA_SETTLEMENT}}
      settlement_method: false
      year_fraction: false
      settlement_denominator: false
```

12-31正午の買いの `cashflows[0]` の抜粋。日付は調整後の精算日、数値はJPYの金額又は無次元の係数。観測の `fixing_version_id` は実際のF1のIDになる。

```json
{
  "leg": "FRA", "period": 1, "event_key": "FRA_SETTLEMENT", "payment_no": 1,
  "payment_date": "2025-01-02", "ccy": "JPY", "settlement_method": "ISDA_START",
  "year_fraction": 0.25, "settlement_denominator": 1.01,
  "amount": 2475.247524752475, "discount_factor": 0.99, "discounted_amount": 2450.4950495049505
}
```

FRA対応の新しい公開PRICING版（設定キー `JPY_TERM_LINEAR`）は `rules.models` で `IRS → TERM_IRS, FRA → FRA_ISDA_START` を指定する。前者はSYN-TERM／3Mの前決め契約用。不足プレビューと条件確認で各取引に適合するモデルを検査し、実行と結果表示でも固定した設定の同じモデルを使う。単一モデルの旧設定版もその対応商品で使える。旧TERM_IRS設定でFRAを選んだ場合、又はJPY_TERM_LINEARでDISCOUNT_BONDやSYN-ON／ONの後決めIRSを選んだ場合は、単独でも対応商品との混在でも不足プレビュー・条件確認ともに422 `INVALID_SETTING`。市場・参照候補と取引版を解決したら、各取引版の商品・指数規約がモデルの対象かを参照版同士の一致検査より先に判定する。条件・ジョブの増分は0件。OpenAPIでは取引・結果を商品別に型付けし、必要Fixingの用途にFRA_SETTLEMENTを加える。[契約・結果の保存](data_model.md#fraの契約と精算明細の保存)・[試験時計と期待額](acceptance.md#fraの実装と検算)

### 固定利付債の登録と評価

次は円建て・円担保の受渡済み買い。ref_idは公開したJPY_BOND v1の実IDに置き換える。`notional` は額面、`coupon_rate` は年率小数。初期プロファイルが提供する信用規約はZ_SPREADで、合成発行体の元利金を評価する。

```json
{
  "product": "FIXED_BOND", "ref_id": "00000000-0000-4000-8000-000000000002",
  "trade_date": "2025-01-02", "effective_from": "2025-01-02T00:00:00+09:00",
  "book_key": "SYN-BOOK-1", "cf_ccy": "JPY", "collateral_ccy": "JPY", "notional": "1000000",
  "terms": {
    "side": "BUY", "issuer_key": "SYN-ISSUER", "credit_rule": "Z_SPREAD",
    "settlement_date": "2025-01-02", "redemption_amount": "1000000", "coupon_rate": "0.04",
    "consideration": {"kind": "AMOUNT", "amount": "1000000"},
    "coupon_schedule": {"start": "2025-01-02", "end": "2025-04-02", "frequency": "TERM", "rule_key": "SYN-360-P0"}
  }
}
```

| 操作・型 | 入出力と判定 |
|---|---|
| 作成・更新 | FIXED_BONDは商品固有条件を要求・版応答ともterms内に置く。次の8キーはトップレベルからの作成・PATCHでは同値・nullでも422 INVALID_FIELD（そのキー）、固定債の全状態の版応答では省略する。対象はside, issuer_key, settlement_date, maturity_date, redemption_amount, purchase_amount, payment_rule, csa_id。無効な方向はterms.side、未知の対価種別はterms.consideration.kind。方向はBUY／SELL。額面・率・金額・価格の入力はすべて有限なASCII十進文字列（符号・指数可、numeric保存範囲内）。JSON数値・空文字列・全角・NUL・未知キーは作成／PATCHで該当パスの422。部分入力の作成201、更新200。PATCHの省略は保持、nullは入力解除。対価の部分更新は下表に従う。共通のdraft_token競合409・X-Operation-Id再送を適用する。 |
| 確定可能なconsideration | OpenAPIはkindで識別し、AMOUNTはamount、DIRTY_PRICEはdirty_price、CLEAN_PRICEはclean_priceとagreed_accruedを必須とする。単位はamountだけ原通貨、他はすべて額面100当たり。完備した型の他種別キーは禁止。部分型で保存した下書きもプレビュー・直接コミットで同じ分岐を検査する。合意済み経過は0・負値も明示できる。合意経過は評価日時点の経過利息から補完しない。 |
| プレビュー・直接コミット | 公開参照版のブック・通貨・発行体・規約を照合する。未登録発行体はterms.issuer_key、無効な信用規約はterms.credit_rule、非正の額面・償還額はnotional／terms.redemption_amount、欠落・不正な利率はterms.coupon_rate。必要な対価項目の欠落はterms.consideration以下の該当キー。合意対価の積・換算額がnumeric保存範囲外又は換算額が非正ならterms.consideration、利息の積・計算額が保存範囲外ならterms.coupon_rate。規約外の日数方式・日程規則はterms.coupon_schedule.rule_key。権利落ちはterms.ex_coupon（省略又はNONEが有効）、支払遅延はterms.coupon_schedule.payment_lag_business_days（省略又は0）。不適格は422 INVALID_FIELD。 |
| 日程 | coupon_schedule.start,endは未調整日、frequencyはTERM又は1M・3M・6M・1Y、ロール・スタブはIRSの日程規約。参照規約で境界と入力受渡日を調整する。未調整開始≧終了、調整後の空・逆転期間はterms.coupon_schedule.end、約定日が入力又は調整後の受渡日より後、又は調整受渡日が調整満期を過ぎればterms.settlement_dateで422。 |
| プレビュー200・コミット200・確定版照会200 | 同じ取引版、terms、計算済み代金resolved_consideration_amount・調整受渡日resolved_settlement_dateを返す。coupon_periods[]は全期間のperiod_no、未調整始終日（unadjusted_start,unadjusted_end）、調整始終日（start_date,end_date）、payment_date、coupon_amount（保有者側）を持つ。payments[]は取引の契約受払をpayment_date,event_key,payment_no順に返す。BOND_COUPONのlegはCOUPON・period_noは元の期番号、BUY_SETTLEとREDEEMは両方null。payment.bond_period_noは全商品のAPIで省略する。各行に版ID・キー・番号・未調整日・支払日・通貨・符号付きamount・空のobservations[]がある。契約上の金額・率・価格は十進文字列。固定債のresolved_consideration_amount、coupon_periods[].coupon_amount、payments[].amountは指数なし・正符号なしで小数末尾のゼロと不要な小数点を除き、負のゼロを含むゼロを"0"とする。例は"1000000"。3操作とも同じ表記を返す。省略されたterms.ex_couponとterms.coupon_schedule.payment_lag_business_daysはプレビュー・確定・確定版照会でそれぞれ"NONE"・0に解決する。割引債・IRS・FRAの版応答はresolved_consideration_amount、resolved_settlement_date、coupon_periodsの3キーを省略する。変動利付債は下記の契約に従う。下書きの未生成日程は空配列、解決前の派生値はnull。 |
| 不足プレビュー・条件確認 | 通常PVではJPY_BONDのref_id・適格な取引版・同じ参照版のBUILD／PRICING／EXECUTIONを指定する。参照版はlistRefSetsで選び、LATESTにはgetRefSetのscopes[].scope、EXPLICITにはロック済みmarket_idを渡す。JPY_FIXED_BONDは単一モデルの公開設定で、rules.model="FIXED_BOND_Z"を使う。両操作とも、時点に適格な市場・参照候補・全取引版と公開設定を解決し、対象全体の商品とモデルの適合を検査してから参照版IDの相互一致を検査する。固定債に旧モデル、又はJPY_FIXED_BONDに他商品を単独・混在で選ぶと422 INVALID_SETTING。正しい設定で固定債だけを選べば不足プレビュー200、実績・予測・不足すべて0、items=[]。確認ではPVとDirtyに残る元利金の日付の和集合が空でないときだけ、発行体・通貨・担保に一致する構築物を要求する。元利金が価格にだけ残る場合も対象。償還日当日以降はこの検索と係数照会を省略する。発行体不足は422 MISSING_CURVE・条件／ジョブ増分0。成功は200、空のFixing集合を固定し、startPvは202。 |
| 結果・再実行 | getPvResultsの固定債items[].modelは成功・失敗ともFIXED_BOND_Z。合意解約前の成功時のbond_priceはsettlement_date=t, unit=PER_100, clean, accrued, dirty, accrued_observations=[]、discount_artifact_idは価格の発行体構築物（償還日当日以降は明示null）。PvUnit直下のprice_discount_artifact_idは全商品で省略。固定債のcashflows[]は残存する取引支払だけで、各行にleg・periodを必須とし、利息はCOUPON・元の期番号、対価と償還は各null。period_noは固定債の結果CFで省略し、observations=[]。割引構築物ID・係数・金額・PV寄与を各行に返す。旧割引債のbond_priceはaccrued_observations=[]を返し、discount_artifact_idを省略する。評価数値は丸め前のJSON数値。失敗単位はpv=null, bond_price=null, cashflows=[]と診断。replayJobは元の取引版・市場版・集合・設定・ロジックを使う。 |

**対価の下書き**　作成・PATCHは要求中のキーを検証してから保存する。種別と異なるキーは値がnullでも、そのキーのパスで422 INVALID_FIELD。エラーでは下書き・トークンは変わらない。下表のパスはterms.considerationからの相対表記。

| 要求 | 保存・応答 |
|---|---|
| kindを指定、又はPATCHで省略 | 指定kind、又は保存済みkindを使う。同じ種別では指定した項目だけを更新、明示nullはその項目だけを解除する。種別変更時は旧種別の値をすべて消し、要求中の新種別の項目だけを保存。欠落は下書きで許容し、プレビュー／直接コミットで検出する。 |
| 種別に合わない値 | 例としてAMOUNTにdirty_priceを同送すると、作成・更新・種別切替のいずれもterms.consideration.dirty_priceで422。旧種別の金額を同じ切替要求に含めた場合もそのキーで422。 |
| consideration全体がnull、又はkindだけが明示null | 種別・原値を一括解除し、下書きのtermsからconsiderationを省略。kind:nullと値キーを同送した場合は値キーで422。作成時・種別未設定時にkindを省略して値キーだけを送るとterms.consideration.kindで422。 |

**曲線不足の応答**　SYN-ISSUER-Bの不足もFixingプレビューは200（required_keys, actual_keys, forecast_keys, missing_keys, affected_tradesがすべて0、items=[]）。元利金の割引が必要な通常PVの確認では、不足した取引版ごとに次のissues要素を1件返す。issuer_key・cf_ccy・collateral_ccy・credit_ruleは文字列、trade_version_idはUUIDで、すべて発行体不足の分岐で必須。指数曲線不足の既存分岐はindex_id・tenorを使う。償還済みの同じ発行体はM1で確認200・起動202・PV 0。

```json
{"code":"MISSING_CURVE","message":"発行体の割引曲線がありません","issuer_key":"SYN-ISSUER-B","cf_ccy":"JPY","collateral_ccy":"JPY","credit_rule":"Z_SPREAD","trade_version_id":"00000000-0000-4000-8000-000000000021"}
```

確定可能な `terms.consideration` に適用するOpenAPI 3.1の形を示す。各金額の文字列には上記の十進検証を適用する。下書き用部分型のnullは該当キーを解除し、版応答では解除したキーを省略する。

```yaml
oneOf:
  - type: object
    additionalProperties: false
    required: [kind, amount]
    properties:
      kind: {type: string, const: AMOUNT}
      amount: {type: string}
      dirty_price: false
      clean_price: false
      agreed_accrued: false
  - type: object
    additionalProperties: false
    required: [kind, dirty_price]
    properties:
      kind: {type: string, const: DIRTY_PRICE}
      dirty_price: {type: string}
      amount: false
      clean_price: false
      agreed_accrued: false
  - type: object
    additionalProperties: false
    required: [kind, clean_price, agreed_accrued]
    properties:
      kind: {type: string, const: CLEAN_PRICE}
      clean_price: {type: string}
      agreed_accrued: {type: string}
      amount: false
      dirty_price: false
```

基準例の契約受払は01-02のBUY_SETTLE −1000000、04-02のBOND_COUPON +10000とREDEEM +1000000（各payment_no=1）。03-03の結果は後二者だけで、割引係数は各0.98、PV寄与は9800・980000。価格を取引の売買方向にかかわらず照合できる。[評価規約](valuation.md#固定利付債の受渡と価格)・[固定利付債の受入](acceptance.md#固定利付債の実装と検算)

### 変動利付債の登録と評価

固定利付債と同じ登録・プレビュー・コミット・評価操作を使う。次は後決めの要求例。ref_idはシードが返す公開JPY_FRN v1のIDを使う。前決めの基準例は約定・発効・受渡・期首を2025-01-02、期末を04-02、指数・テナーをSYN-TERM／3M、規約をSYN-360-P0、spreadを"0.01"に替える。

```json
{
  "product": "FLOATING_BOND", "ref_id": "00000000-0000-4000-8000-000000000002",
  "trade_date": "2025-04-18", "effective_from": "2025-04-18T00:00:00+09:00",
  "book_key": "SYN-BOOK-1", "cf_ccy": "JPY", "collateral_ccy": "JPY", "notional": "1000000",
  "terms": {
    "side": "BUY", "issuer_key": "SYN-ISSUER", "credit_rule": "Z_SPREAD",
    "settlement_date": "2025-04-18", "redemption_amount": "1000000",
    "consideration": {"kind": "AMOUNT", "amount": "1000000"},
    "index_id": "SYN-ON", "tenor": "ON", "spread": "0",
    "coupon_schedule": {"start": "2025-04-18", "end": "2025-04-22", "frequency": "TERM", "rule_key": "SYN-365-P0"}
  }
}
```

| 操作 | 契約 |
|---|---|
| createTrade／updateTradeDraft | 作成201・更新200。親の共通項目とtermsの区別、8つの旧割引債用トップレベルキーの拒否と応答での省略、対価種別切替・明示null、draft_tokenと操作ID再送は[固定利付債のAPI](#固定利付債の登録と評価)に従う。spreadは年率小数の有限ASCII十進文字列で、0・負値・符号・指数表記を許す。空文字、改行、JSON数値、PostgreSQLのnumericに保存できない値は保存時に422 terms.spread。coupon_rateは送信時に値がnullでも422 terms.coupon_rate。未知のキーはそのパスで422。 |
| previewTrade／commitTrade | 部分入力は下書きに保存できる。両操作は未入力spread、未知指数、未登録テナーをそれぞれterms.spread、terms.index_id、terms.tenorで422 INVALID_FIELD。3Mの頻度はTERM又は3M、端数期はterms.stub_rate_rule=REGULAR_TENOR必須、通常期は指定可。ONの頻度はTERM・1M・3M・6M・1Y、stub_rate_ruleは省略又はnull。未調整日程のロール・スタブはIRSと同じ。規約不一致はterms.coupon_schedule.rule_key、不適格な頻度はterms.coupon_schedule.frequency、0以外の支払遅延はterms.coupon_schedule.payment_lag_business_days。terms.lookback・terms.observation_shift・terms.lockoutはそれぞれ省略・null・整数0を許す。422で版とトークンを保持する。 |
| previewTrade／commitTrade／getTradeVersion | 3操作の確定可能な応答は同じterms、resolved_settlement_date、resolved_consideration_amount、全coupon_periods[]、契約payments[]。解決済みの権利落ちNONE・遅延0と観測調整3項目の0を返す。coupon_periods[]は固定債と同じ未調整日・調整日・支払日・期番号を持ち、coupon_amountはnull。契約観測と算式の項目は下記に従う。帰属する利息のpayments[]はevent_key=FLOATING_BOND_COUPON、amount=null、leg=COUPON、period_noは元の期番号。解決済み代金と既知の支払額には固定債と同じ正規化十進文字列を使う。償還・対価は契約どおりの符号を持ち、leg・period_noはnull、observations=[]。内部の期間FK列を公開しない。 |
| previewFixingRequirements／confirmPv | 時点に適格な取引・市場と公開設定を解決し、商品のモデル適合、ref_idの相互一致の順に検査する。JPY_FLOATING_BONDのrules.modelはFLOATING_BOND_Zで両観測方式に共通。旧価格設定や他商品との混在は422 INVALID_SETTING。プレビューは200でキーごとに全用途を返す。確認は必須実績不足を用途付きで422 MISSING_FIXING、次に必要な予測曲線不足を422 MISSING_CURVE（index_id,tenor）、発行体不足を固定債と同形式の422にする。いずれも条件・ジョブ増分0。成功は確認200、startPvは202。 |
| getPvResults／replayJob | モデル名は成功・失敗ともFLOATING_BOND_Z。取引CF・債券価格は同じ公開試行から返す。失敗単位はpv=null, bond_price=null, cashflows=[]と診断。通常PVの確認後に判明する非正の複利因子・曲線範囲外は取引別の失敗。全件計算失敗はUNIT_ERRORS。元条件再実行は元の取引版・参照版・市場・Fixing集合・設定・ロジックを使用する。 |

**下書きの検証時点**　createTradeとupdateTradeDraftはstub_rate_ruleに文字列又はnull、lookback・observation_shift・lockoutに厳密なJSON整数又はnullを許す。各欄の省略は作成時に未入力、PATCHでは保持、明示nullは入力解除。型違い（調整欄のtrue・0.0・"0"を含む）やNULは保存時に422 INVALID_FIELDで当該terms配下のパスを返す。規約適合はpreviewTradeと直接のcommitTradeで同じ検査を行う。例えばstub_rate_rule="OTHER"、ONにREGULAR_TENOR、調整欄の整数1は下書きとして保存でき、両操作で当該欄の422となる。失敗したPATCHでは入力・トークンを保持する。

**下書き照会**　DRAFTのgetTradeVersionは保存した入力を返す。coupon_periodsとpaymentsは空配列、resolved_consideration_amountとresolved_settlement_dateは明示null。ex_coupon・支払遅延・観測調整の省略欄に既定値を補わない。プレビューは読み取り専用で、成功後に再照会しても同じ下書きとなる。プレビュー成功応答と確定済みの版では上表の解決値を返す。

契約のcoupon_periods[].observations[]の各行はtrade_version_id、leg="COUPON"、period_no、observation_no、index_id、tenor、observation_date、next_business_date、due_at、applied_from、applied_to、index_value_date、index_maturity_dateを必須キーとし、観測番号順に返す。末尾2項目は3Mで日付、ONで明示null。帰属する変動利息のpayments[]にも同一の観測を返す。coupon_periods[].formulaは前決めが「N × (L ＋ spread) × ACT/360」、後決めが「N × (複利因子 − 1 ＋ spread × ACT/365F)」。payments[].formulaは変動利息でその先頭に「符号 × 」を付け、償還・対価でnullとする。

確定版termsの指数部分に使うOpenAPI 3.1の分岐を示す。spreadのpatternはPydantic v2の既定エンジンでも使用する。OpenAPIのnotで末尾改行を含む字句を除き、サーバーは既存の十進文字列の全体一致とnumeric範囲検査を使う。期限・端数期は確定検証で判定する。下書きでnullのstub_rate_ruleは解除を表し、確定版で未指定なら省略する。

```yaml
oneOf:
  - type: object
    required: [index_id, tenor, spread]
    properties:
      index_id: {type: string, const: SYN-TERM}
      tenor: {type: string, const: 3M}
      spread: {type: string, pattern: '^[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[Ee][+-]?[0-9]+)?$', not: {pattern: '[^0-9Ee.+-]'}}
      stub_rate_rule: {type: string, const: REGULAR_TENOR}
  - type: object
    required: [index_id, tenor, spread]
    properties:
      index_id: {type: string, const: SYN-ON}
      tenor: {type: string, const: "ON"}
      spread: {type: string, pattern: '^[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[Ee][+-]?[0-9]+)?$', not: {pattern: '[^0-9Ee.+-]'}}
      stub_rate_rule: false
```

不足プレビューのuses[]には `purpose=COUPON | BOND_PRICE | ACCRUED`、trade_version_id、leg=COUPON、period、from_date, to_date, daysを返す。全期と経過で同じキーを使ってもキー数は1、用途は別行。3Mでは各用途にindex_value_dateとindex_maturity_date、ONではこの2キーを省略する。コンテキスト照会・再実行は固定済みの入力で用途を再現する。

| 成功結果の観測の位置 | 表示する範囲と根拠 |
|---|---|
| cashflows[].observations | COUPONだけを変動利息CFに載せる。償還・対価は空配列。各CFにleg・periodを返す。CF内の観測は共通の評価観測型で、period・observation_noは省略し、契約の観測番号順に並べる。内部のperiod_noもCF・観測の両方で省略する。利息に発行体割引構築物と計算済み金額・PV寄与を返す。 |
| bond_price.price_only_observations | BOND_PRICEだけを載せる変動債専用の必須配列。帰属利息と共有する全期分は上のCFでたどれる。価格だけに使った期間がなければ[]。他商品ではキーを省略する。 |
| bond_price.accrued_observations | ACCRUEDの適用区間だけを返す。価格の2配列ともperiod・observation_no付き、期番号・観測番号順。年率・days、ACTUALのfixing_version_id、FORECASTの構築物・生成試行・元の照会区間は[共通の観測明細](#計算公開照会)で定める表現に従う。3配列の各観測にはnext_business_date・due_atを含む共通型の全項目を返す。index_value_date・index_maturity_dateは3Mで日付、ONで明示null。価格の2配列に加える識別項目はperiod・observation_noで、period_noは省略する。 |

**債券の結果型**　OpenAPI 3.1ではPvUnitをmodelで分岐するoneOfで表す。成功時のbond_priceはsettlement_date、clean、dirty、accrued、unit=PER_100、accrued_observationsを共通の必須キーとし、商品別の追加キーは下表に従う。「省略」は当該プロパティをfalseスキーマとして禁止し、nullの送出も拒否する。失敗はどのモデルでもbond_priceが明示nullとなる。

| 成功単位のmodel | bond_price.discount_artifact_id | bond_price.price_only_observations | bond_price.accrued_observations |
|---|---|---|---|
| DISCOUNT_BOND_Z | 省略 | 省略 | 必須、空配列 |
| FIXED_BOND_Z | 必須、発行体構築物のUUID又は償還済みのnull | 省略 | 必須、空配列 |
| FLOATING_BOND_Z | 必須、同じ規約 | 必須、BOND_PRICEの配列 | 必須、ACCRUEDの配列 |

変動債の償還後は両配列が空になる。価格に使う元利金が残る限り、取引の利息CFが0行でも価格用の割引・予測・実績を照合できる。[登録から再実行までの受入手順](acceptance.md#変動利付債の実装と検算)

## マルチCSAと先物のAPI

すべて既存の `/api/v1` 配下。市場取込、採用、下書き、構築・QA・ロック、取引コミット、PV確認・起動・結果取得の経路を共用する。追加項目は商品・構成の判別子で型を選ぶ。FX取引の通貨・名目はペアと基準通貨額、先物の通貨・数量は契約仕様版と枚数から解決する。単一通貨商品の名目入力は従来の契約に従う。

| 操作 | 入出力・判定 |
|---|---|
| `createImport, decideQuote, listQuotes, createMarket, replaceMarketQuotes` | B3の銘柄辞書で用途、価格差／pips、百分率／bp／年率小数、価格ポイント、a・σの正規化を決める。価格・価格差とモデルの絶対単位は倍率1。観測時刻と別にペアの受渡日、経過日付き清算銘柄は清算営業日を特定する。`listQuotes` で対象市場日・観測締切を指定し、清算価格用途では系列・限月・清算日範囲で過去の採用候補も取得できる。下書きの作成・差替えでは清算価格だけ `clearing_date <= market_date`、他用途は同一市場日、全判断IDで `observed_at <= observation_cutoff` が必須。最新市場の選択には全採用版の最大観測時刻を使い、評価側の市場情報締切と照合する |
| `startBuild, getMarket, getBuild, runMarketQa, lockMarket` | 市場・構築詳細で構成別に `role, cf_ccy, collateral_ccy` 又は `index_id,tenor`、`construction_method, inputs[], dependencies[], valid_from, valid_to` を返す。導出構成は式版と全親IDを持つ。QA応答はテストの種別（校正再評価／共通日三角／担保間／独立相場）、比較日・ペア・CSA・入力・計算・残差・単位・閾値・合否を返す。失敗時のHTTP応答と市場状態は下表に従う。訂正は既存の複製・入力差替え・再QAを使う |
| `createTrade, previewTrade, commitTrade` | `product=FX_FORWARD` の `terms={base_ccy,quote_ccy,side,base_amount,strike,delivery_date}` と担保通貨。sideはBUY_BASE／SELL_BASE。異なる通貨・正のN,K・ペアの受渡営業日を検証し、プレビューは符号付き2通貨CF。 `product=STIR_FUTURE` の `terms={contract_spec_id,delivery_month,side,contracts,trade_price}` はBUY／SELL、正の整数枚数・取引ティック・限月と最終取引時刻を検証し、EUR・乗数・H,U,Vを仕様版から解決する。最終取引日の約定にはオフセット付き約定時刻が必要。先物の金額入力は枚数で、契約名目やVMを利用者に二重入力させない |
| `createVmStatement` POST `/trades/{trade_id}/vm-statements`、`getVmStatement` GET `/trades/{trade_id}/vm-statements/{id}` | 確定済み先物の `{previous_statement_id,coverage_through,source,receipts[],reason?}` を登録し、201で版ID・取引内版番号・サーバー記録時刻を返す。取得は200。初版は前版null、確認対象日は約定日以降。新版は現行版を指定し、対象日は前版以上（同日訂正可）。履歴訂正は理由必須。清算日は約定日からHまでの取引所清算営業日。清算日≦決済日≦確認対象日で、決済日はH後も可。仕様通貨の有限な非ゼロ額を入金は正・出金は負で登録する。誤記は同じ `receipt_key` を訂正し、実際の返金は別キー・反対符号で同じ取引・清算日の元受払を `reverses_receipt_key` で参照する。対象日だけを進める版も既存受払を引き継ぐ。約定から確認対象日まで実受払がなければ空配列を明示する。別取引・重複受払キー・入力不備422、古い前版409。取引詳細から各版IDで登録内容を照会できる。同一操作IDの再送で版・決済CFを増やさない |
| `confirmPv, startPv, replayJob` | 残存するFXは有効な市場と両脚の曲線・ペア・共通受渡日、先物は仕様版と約定日からmin(t,H)までの各清算営業日の採用価格（H前はDAILY、HはFINAL）を解決する。H前の評価だけEURIBOR 3M予測とモデル版を要求する。決済明細は `recorded_at <= trade_record_cutoff` の最新版を記録時刻・取引内版番号の降順で1件選び、その版で `coverage_through >= t` を確認する。例外は `t > H`、`coverage_through >= H`、FINALを含む全価格が揃い、確認済み期間内に最終全額決済が成立した場合（その後のPVは0）。決済額は `paid_on <= t` の行だけを使い、確認期間不足なら旧版を再検索しない。確認で特定できる通常PVの不足は422、コンテキスト・ジョブ0件。例は `MISSING_CURVE, MISSING_SETTLEMENT_PRICE, VM_STATEMENT_INCOMPLETE, MISSING_MODEL_PARAMETER`。各issueは `trade_version_id` に加え、割引不足なら `cf_ccy,collateral_ccy`、清算価格不足なら `contract_spec_id,clearing_date,price_kind`、決済履歴不足なら `contract_spec_id,coverage_through`（該当版がなければnull）、モデル不足なら `parameter_name` を持つ。確認後の新規起動と再実行は保存した版を使う。What-ifは元版を固定し、確定できないVM等は既定の取引別警告・失敗として返す |
| `getPvResults` | 原通貨別 `items[]`・取引単位のcoverageと既存の報告換算結果を維持。取引単位の `product_details[]` に下記診断を1件置き、`trade_id,trade_version_id` で結ぶ。FXの受払は該当通貨の行に紐付く。先物の過去の決済はVM明細に表示し、残存契約CF合計へ足し直さない |

**市場入力を検証する工程**

| 入力と検出箇所 | 応答・状態・診断 |
|---|---|
| `createImport` で辞書にない銘柄・不適格な単位がある | ファイル受付は202。行の検証結果を保存し、`getImport` の200応答に原行・列・原因を返す。正常行と混在ならPARTIAL、全行不正ならFAILED。不正行は採用できない |
| `createMarket, replaceMarketQuotes` で有効な別商品の銘柄（例・元本リセット型）をB3の定元本枠に選択 | 422 `INSTRUMENT_MISMATCH` と判断ID・要求する商品規約。未来清算日・観測締切超過もこの工程で該当日付と判断IDを付けて422。新規作成は市場0件、差替えは元のDRAFTとrevisionを保持 |
| 採用行が揃わない下書きで `startBuild` | 不足のある下書き自体は201で作れる。対象ハブでtからvへの短期入力が途切れる場合は422 `MISSING_FX_SHORT_ANCHOR` とペア・不足区間を返し、DRAFT・試行増分0。入力が適格なら202、実行中に根が求まらなければ `getBuild` は200で失敗診断、市場はBUILD_FAILED |
| `runMarketQa` で三角QAの観測時刻が不一致 | 201・QA_FAILED、必須チェックの `passed=false`、診断 `QA_OBSERVATION_TIME_MISMATCH`、入力版と各観測時刻を返す。比較不能のため残差はnull。同時点の数値不一致なら実測残差と閾値を返す。いずれも `lockMarket` は409 |

残存するFXの `product_details[]` は `pair,side,collateral_ccy,spot,spot_date,spot_quote_ids,delivery_date,discount_artifact_ids,spot_cash,forward,strike,theoretical_pv,theoretical_ccy` を含む。取引CSAの係数は両通貨について取引ペアの共通日w・受渡日Tの値を返す。決済後の各欄は[SETTLEDの結果型](#現物受渡fxの登録と評価)による。

同じ明細の `spot_components[]` は取引ペアの順に並べる（直接・逆向きは1辺、クロスは2辺）。各辺は `source_pair, inverted, decision_id, quote_version_id, import_id, row_no, observed_spot, spot_date, common_date, spot_cash, aligned_forward` と、原ペアのbase／quote各通貨の `hub_discounts{base,quote}`（各 `artifact_id, df_at_spot, df_at_common`）を返す。辺の値・係数は原表記で、積を求めるときだけ `inverted` を適用する。`spot_quote_ids` は並び順どおりのクォート版ID。各辺は採用原行と生成試行を固定し、再実行でも同じ入力を返す。

シナリオ・FXスポット感応度の結果取得でも、現物受渡FXの原通貨2行を主結果とし、報告通貨を指定したときは各側のSによる換算合計の差を返す。価格検証用のB建て理論PV差は商品明細で表示する。

先物では `contract_spec_id,contracts_signed,multiplier,statement_id,vm_open,vm_currency,vm_days[]` と `theory{index_curve_id,model_parameter_id,forward_rate,convexity_bp,adjusted_rate,price_points}` を返す。各VM行に清算日・基準／当日価格と出所ID・発生額・決済行ID・決済日・決済額を持つ。最終清算後は `theory=null` と最終清算価格版・理由を返す。正式な出力は成功単位に限り、失敗額はnull。

受入例の入力抜粋を示す。FXの担保にEURを指定する。先物の06-16決済明細は06-13の取引以降をカバーし、06-13のVMは0。初回登録の例で、既に前版があればそのIDを渡す。

```json
{
  "fx_terms": {"base_ccy":"USD","quote_ccy":"JPY","side":"BUY_BASE","base_amount":"100000","strike":"146","delivery_date":"2026-06-16"},
  "future_terms": {"contract_spec_id":"00000000-0000-4000-8000-000000000031","delivery_month":"2026-06","side":"BUY","contracts":8,"trade_price":"95.960"},
  "vm_statement": {"previous_statement_id":null,"coverage_through":"2025-06-16","source":"SYN","receipts":[{"receipt_key":"VM-0616","clearing_date":"2025-06-16","paid_on":"2025-06-16","amount":"100.00","ccy":"EUR"}]}
}
```

[業務データと履歴](data_model.md#複数通貨の構築物と先物の清算記録)・[受入例](acceptance.md#マルチcsaと先物の受入例)

### マルチCSA市場の構築とQAのAPI

B3のFX範囲は `FX_CSA_SYN`。既存の市場API・X-Operation-Id・expected_revisionを使う。作成要求の例では、ref_id・build_setting_idはシードが返した公開ID、decision_idsは下の受入CSVの16件をdecideQuoteで採用したIDに置き換える。

```json
{"market_date":"2025-06-16","scope":"FX_CSA_SYN","observation_cutoff":"2025-06-16T17:00:00Z","fixing_cutoff":"2025-06-16T17:00:00Z","ref_id":"00000000-0000-4000-8000-000000000003","build_setting_id":"00000000-0000-4000-8000-000000000013","decision_ids":[]}
```

| 操作 | B3の入出力と状態 |
|---|---|
| createImport → decideQuote → createMarket | multipartのmarket_date・build_setting_id・fileを受け付け（202）、5列の正常行ごとにADOPT（201）。原単位は辞書と照合し、%は10⁻²、bpは10⁻⁴、価格・価格差は倍率1。pips指定の銘柄だけペアのpip幅を掛ける。正常行のnormalized_valueは正確な十進文字列、normalized_unitは年率ならdecimal、FXなら元ペアの価格単位（例JPY/USD）。Spotと価格差は銘柄用途で区別する。市場作成201、空配列でも下書き保存可。取込に使ったBUILD版・市場日が同一で、observed_atが観測締切以下の採用判断を選ぶ。入力銘柄の枠と規約は[公開設定](data_model.md#マルチcsaの構築物とqaの保存)から解決する。 |
| startBuild → getBuild | BuildInputの選択肢にB3の9キーを追加し、DRAFTで選択したcomponent_keysをその市場の公開BUILDに照合する。重複キー・範囲外のキーは422。対象の必要な親は「同じ要求で選択」又は「この市場で採用済み」が条件。未選択で未構築の親は422 MISSING_CURVEにcomponent_keyとmissing_component_keysを返す。短期アンカー欠損は422 MISSING_FX_SHORT_ANCHOR（pair,from_date,to_date）、他の必須校正銘柄不足は422 MISSING_QUOTE（component_key,quote_key）。独立QA銘柄は構築時の必須入力から除く。受付202、依存順に生成。選択した全構成が成功するとgetBuildは200・SUCCEEDED、市場は部分ならDRAFT、全必須が揃えばQA_PENDING。 |
| getMarket／getBuild | 新形式のBUILT構成にrole=DISCOUNT、cf_ccy、collateral_ccy、construction_method（OIS／USD_HUB／DERIVED）、valid_from、valid_to、build_attempt_idを返す。直接曲線のnodesは原点を含む日付順の {node_date,df}、導出はnodes=[]でformula_versionと3役割のdependenciesを返す。inputs[]は当該構成の直接入力とその生成時のdecision_id。getMarket.components[]とgetBuild.artifacts[]がこの来歴を返し、getBuild.inputs[]はQA専用銘柄も含む受付時の市場全採用入力を返す。USDハブはpair・spot_date・spot_cash（原表記のS₀）を返す。各構成のdependencies[]は {role,parent_artifact_id}。未構築はMISSING・artifact_id=null。従来の単一親用parent_artifact_id・単一入力用quote_version_idは新形式の構成で省略する。 |
| getMarket の日付照会 | B3市場に任意のクエリ `curve_date=YYYY-MM-DD` を渡すと、各構成に `discount_at_date={date,df}` を返す。MISSINGではnull、日付指定を省いた場合は項目を省略する。BUILTの有効区間外なら422 CURVE_OUT_OF_RANGEでissues[]に該当するcomponent_key、date、valid_from、valid_toを返す。照会でrevision・採用・QAは変わらない。 |
| runMarketQa → lockMarket | 全構成が揃ったQA_PENDINGでQAを実行する。B3では、クローン又はQA専用入力の差替えをしたDRAFTでも、全9構成と親が現採用に一致しFixing再解決待ちがなければ同じ操作を許す（actionsにも反映）。QAは201、必須合格でQA_PENDING・不合格でQA_FAILED。実行応答と履歴は下記「QA実行と履歴のチェック行」に従う。合格した当該市場・revision・qa_idでロック200、古いQA・必須不合格は409。 |
| cloneMarket／replaceMarketQuotes | LOCKEDから理由付き複製201。現行revisionで採用判断を差し替えると200、revisionを進めQAを失効させる。校正入力（判断IDを含む）が変わった構成とその全子孫はMISSING。独立QA相場だけなら9構成すべてBUILTのまま再QAできる。流用の入力・実行物・親については[保存規約](data_model.md#マルチcsaの構築物とqaの保存)に従う。 |

受入例では構築対象を次の2回に分けてもよい。revisionは直前のgetMarketの値を使う。未構築の9キーを1回で指定した場合も、生成対象は計9本で、依存順と係数は同じ。期限切れ試行の遅延完了と古いrevisionによる差替えは拒否する。同じ操作ID・内容の再送は元の受付を返す。[合成CSVと期待明細](acceptance.md#マルチcsa市場の構築と訂正の受入手順)

```json
{"expected_revision":1,"component_keys":["D_USD_USD","D_EUR_EUR","D_JPY_JPY"]}
```

```json
{"expected_revision":1,"component_keys":["D_EUR_USD","D_JPY_USD","D_USD_EUR","D_JPY_EUR","D_USD_JPY","D_EUR_JPY"]}
```

#### 市場・構築・取込の応答型

OpenAPIは市場詳細（更新操作が返す詳細を含む）、構築詳細、QA実行結果の各トップレベルに必須の `market_format` を追加し、`LEGACY`（B1/B2）と `MULTI_CSA`（B3のFX範囲）を判別する。先物用に[EUR_STIR](#euribor先物の登録決済評価)、円のCarry基準市場用に[JPY_CARRY](#jpy_carryの市場構築qa応答)、日次PLのUSD発行体付き市場用に[PL_MULTI_CSA](#取引改訂と日次plの入出力)を追加する。生成型でもこの値で絞り込めるよう各応答をoneOfとする。LEGACYのcomponents・artifacts・checksは従来の項目とnull規約を使う。例えば旧BUILTはparent_artifact_idとannual_spreadを必ず返し、旧MISSINGはcomponent_key・state・artifact_idだけを返す。正しい日付を付けた旧市場のgetMarketは従来どおり200で、curve_dateを無視する。

MULTI_CSAの `components[]` はstateでMISSING／BUILT、BUILT内はconstruction_methodで次の3型を判別する。すべてのセルで `component_key,state,artifact_id,role=DISCOUNT,cf_ccy,collateral_ccy,construction_method` が必須。MISSINGはartifact_id=null、通貨・方式は公開BUILDから引く。下表の「追加項目」は該当型だけに含め、他の型ではキーを省く。B3では単一入力・単一親の旧列とannual_spreadを返さない。

| 型 | 追加項目 |
|---|---|
| MISSING | 日付を指定したgetMarketだけdiscount_at_date=null。ノード・入力・親・生成試行は省略 |
| BUILT共通 | valid_from、valid_to、build_attempt_id、build_logic_id、fixing_set_id、fixing_count、nodes[]、inputs[]、dependencies[]。inputsの各要素は直接のquote_key・quote_version_id・decision_id・import_id・row_no・raw_line・raw_value・raw_unit・normalized_value・normalized_unit・quote_role・observed_at。dependenciesの各要素はrole・parent_artifact_id。日付指定時のgetMarketだけdiscount_at_date={date,df} |
| OIS | 原点を含むnodesと直接入力2件、dependencies=[] |
| USD_HUB | 原点を含むnodes、直接入力4件、親2件、pair・spot_date・spot_cash |
| DERIVED | nodes=[]、inputs=[]、親3件、formula_version |

B3では `getImport.rows[]`、`listQuotes.items[]`、`getMarket.quotes[]` に同じ `normalized_unit,quote_role` を返す。FX範囲の用途は `CALIBRATION` 又は `QA`、先物の清算価格は `SETTLEMENT`。getImportの版を作れなかった原行では両項目ともnull。旧正常行の正規化単位はdecimal、用途はCALIBRATION。getBuild.artifacts[]は当該試行が新規生成したBUILTだけを返す。

**構築対象と件数**　B3のDRAFTでは、重複・範囲と状態を検証した後、要求のうち現revisionで有効なBUILTを流用する。1本以上MISSINGなら202、`getBuild.requested_component_keys` は元の要求、`component_keys` は今回生成するキーだけ。target_countと成功時のsuccess_count、artifacts[]の件数はすべて生成対象数。9本を指定して5本流用なら各4。getBuildはtarget_count・success_countをrunから返す。選択がすべて有効なBUILTなら422 `NO_BUILD_TARGET`、新規受付・試行0、状態とrevisionを保持する。9本が揃ったDRAFTはrunMarketQaに進める。QA_PENDING等のDRAFT以外は先に状態競合409とする。B1/B2の全選択時の受付・対象件数には従来の規約を適用する。

**市場用の422**　ErrorDetailのcodeに加え、issues[]の各要素に同じcodeとmessageを必須にする。下表はB3市場で拡張する診断の必須項目。該当しない追加項目は省略する。日付はISO日付、判断IDはUUID。QAの実施結果で生じるMISSING_QUOTEは201のチェック行で返す。

| issues[].code | 追加項目 |
|---|---|
| CURVE_OUT_OF_RANGE | component_key, date, valid_from, valid_to（域外の構成ごとに1行） |
| MISSING_CURVE | component_key, missing_component_keys（未採用かつ未選択の直接の親キーの配列） |
| MISSING_FX_SHORT_ANCHOR | pair, from_date, to_date |
| MISSING_QUOTE | component_key, quote_key |
| NO_BUILD_TARGET | component_keys（指定した既構築キーの配列） |
| INSTRUMENT_MISMATCH | decision_id, quote_key, component_key, slot_quote_key, expected_instrument, actual_instrument。後二者はnotional_reset（真偽）、spread_leg（通貨）、principal_exchanges（期首・満期の交換を示す配列）を持つ |

#### QA実行と履歴のチェック行

`runMarketQa.checks[]` と `getMarket.qa_runs[].checks[]` は同じ型・値を返す。B3ではQAごとにcheck_no順。全行にqa_id、check_no、kind、comparison_date、artifact_id、artifact_ids、inputs、input_value、model_value、residual、unit、tolerance、severity、passed、ack_reason、diagnostic_code、missing_quote_keysを含む。診断なしはdiagnostic_code=null、欠落なしはmissing_quote_keys=[]、未確認のack_reasonはnull。モデル値−比較値をresidualに入れる。必須相場欠落ならdiagnostic_code=MISSING_QUOTEと欠落キー、観測時刻不一致ならQA_OBSERVATION_TIME_MISMATCHと空の欠落キー配列を返す。どちらもinput_value・model_value・residualの3キーに明示null、価格差で閾値超過なら3値を返してpassed=falseとする。

| kind | comparison_dateと種別固有のキー | 代表artifact_id | unit |
|---|---|---|---|
| ORIGIN_DF | 市場日。component_key, collateral_ccy | 当該構成 | 1 |
| REPRICE | スポットは受渡日、他は最終日。component_key, quote_key, collateral_ccy。ハブの銘柄だけpairも必須 | 当該銘柄を校正した構成 | 金利・ベーシスはbp、FXはペアの価格単位 |
| INVERSE | 比較日。pair, collateral_ccy | 表示ペアA/BのD_A_C（Cは対象担保） | 1 |
| TRIANGLE | 比較日。pair=EUR/JPY, collateral_ccy, spot_components | D_EUR_USD | JPY/EUR |
| COLLATERAL | 比較日。pair, collateral_ccy（EUR又はJPY）, comparison_collateral_ccy=USD | 比較する非USD担保のD_A_C | ペアの価格単位 |
| INDEPENDENT_CROSS | 独立相場の受渡日。pair=EUR/JPY, quote_key, collateral_ccy=USD, spot_components | D_EUR_USD | JPY/EUR |
| LEGACYのチェック行 | 従来のqa_id, check_no, artifact_id, input_value, model_value, residual, unit, tolerance, severity, passed, ack_reason。B3のkind以下の追加項目は省略 | 従来の構築物 | bp |

unitは文字列で、無次元は `"1"`。pairは左／右の通貨をASCIIのスラッシュで結ぶ（例 `USD/JPY`）、価格単位は逆順の `JPY/USD`。表の種別固有キーは該当行だけに存在する。artifact_idsは代表IDを含むUUID文字列の配列。検査に用いた係数・S₀の構築物と依存先を再帰的に集め、重複を除き構成キー昇順で返す。COLLATERALには比較両担保の根拠が入る。

inputsはQAで直接照合した原行の配列。REPRICEは当該1件、TRIANGLEは両ハブの校正8件、INDEPENDENT_CROSSはその8件と当日の独立相場1件（欠落時8件）、他の種別は空。各要素に `quote_key,decision_id,quote_version_id,observed_at,import_id,row_no,raw_line` を必須とし、quote_key順で返す。差替え前のB3のQAも保存済みの判断・版から取込原本を引く。欠落した相場はmissing_quote_keysにキーを記録する。

クロス2種のspot_componentsはEUR/USD、USD/JPYの順の2要素。各要素に `source_pair,inverted,decision_id,quote_version_id,import_id,row_no,observed_at,spot_date,observed_spot,common_date,aligned_forward` を含める。IDと原行は各辺のスポットを指す。observed_spotは正規化十進文字列、aligned_forwardは有限のJSON数値で両方とも原表記、両辺ともinverted=false。QAのcommon_dateはその行のcomparison_date（T行は2026-06-16）。TRIANGLEでは対象担保、INDEPENDENT_CROSSではUSD担保で、各辺のS₀から同じ比較日へのフォワードを計算する。観測時刻不一致でも各辺の単独で計算できる値・原時刻を返し、両辺の比較ができないことは行の診断と3値nullで示す。取引明細にある同名の共通日は取引ペアのスポット日である。

### 現物受渡FXの登録と評価

マルチCSAシードの公開R3・B3・P3・FX_CSA_EXECを使う。P3は `rules.model="FX_FORWARD"`。R3はSYN-BOOK-1とUSD・EUR・JPYを登録し、FX_CSA_EXECはこの3通貨への市場スポット換算を許す。取引の作成例のref_idはシードの実IDに置き換える。

```json
{
  "product":"FX_FORWARD", "book_key":"SYN-BOOK-1",
  "ref_id":"00000000-0000-4000-8000-000000000003",
  "trade_date":"2025-06-16", "effective_from":"2025-06-16T09:00:00Z",
  "collateral_ccy":"EUR",
  "terms":{"base_ccy":"USD","quote_ccy":"JPY","side":"BUY_BASE","base_amount":"100000","strike":"146","delivery_date":"2026-06-16"}
}
```

| 操作 | FX_FORWARDの契約 |
|---|---|
| createTrade／updateTradeDraft | productで判別した作成型。PATCHは保存済み商品の型で検証。作成時の必須はproductのみ。book_key・ref_id・trade_date・effective_from・collateral_ccyの省略・nullは未入力、termsの省略・null・空オブジェクトはいずれも201、terms={}。他商品の専用キーと未知のキーはnullでも422 INVALID_FIELDと項目パスを返す。termsは上例の6項目。N・Kは既存の有限なASCII十進文字列（符号・指数表記可）。前後をトリムせず全体一致で検査し、末尾改行・全角数字・JSON数値は422でterms.base_amount又はterms.strikeを返す。各入力のnumeric範囲も保存時に検査する。通貨は英大文字3字、sideはBUY_BASE／SELL_BASE、delivery_dateはISO日付。型・表記の不正は保存時に422、PATCH失敗で内容・トークン据置。欠落を含む作成は201、PATCHはdraft_token必須、指定キーだけを更新し200。termsの明示nullは全解除、子のnullはその欄の解除。DRAFT照会はtermsの入力済みキーだけとpayments=[]。全解除後はterms={}。 |
| previewTrade／commitTrade | 保存済み版から同一の必須検証を行う。R3のブック・ペア（逆表記可）・担保通貨、N>0、K>0、T≥約定日、両カレンダーの範囲と共通営業日、受払積の保存可能性を検証。欠落・非正・未知通貨・休日などは422 INVALID_FIELD、同一通貨はterms.quote_ccy、日程はterms.delivery_date、積が表現不能ならterms.strikeに理由を付ける。プレビューは200、受払2行を示しDB上のDRAFTは保持。直接コミットも同じ日程で200。commit／discardは既存の理由・操作ID・トークン規約に従う。 |
| getTradeVersion／listTrades | 版のtermsは契約の向き・売買・数量・レート・Tを返す。数量・K・受払額は指数と正符号を付けず、小数の不要な末尾ゼロを除いた十進文字列。受払はFX_DELIVERYのpayment_no順、1がBASE、2がQUOTE。各行にevent_key, payment_no, unadjusted_date, payment_date, ccy, amount（符号付き十進文字列）。確定版照会とプレビューの受払は一致。一覧も選択した版のtermsを返す。product=FX_FORWARDで1取引1行、cf_ccy検索は両通貨のどちらにも一致する。sort=notionalはBASE数量、sort=maturity_dateはTを使い、従来どおり同値はtrade_id順。 |
| previewFixingRequirements／confirmPv | PV条件にR3のref_idとP3・実行設定IDを指定。両操作で市場選択と時点有効性、対象商品のモデル、契約版・B3・価格／実行設定の参照版一致を検証する。FXに旧価格モデルを指定する場合、又はFX専用P3に他商品を指定する場合は単独・混在とも422 INVALID_SETTING。報告通貨は未指定又は実行設定で許された通貨。対象外の指定は422 INVALID_REPORT_CCY。FXのFixingプレビューは200、必要／実績／予測／不足は各0、items=[]。確認は適格なロック市場を選び、残存取引なら市場日=t（不一致は422 INCOMPATIBLE_MARKET）を要求し、2脚の(CF通貨,C)とスポット経路・必要日w・Tが有効かを照合する。割引不足は422 MISSING_CURVE（trade_version_id,cf_ccy,collateral_ccy）、経路不足は422 MISSING_FX（trade_version_id,pair）、既知の域外は422 CURVE_OUT_OF_RANGE（trade_version_id,component_key,date,valid_from,valid_to）。失敗は新規条件・ジョブ0件。全取引決済済みの通常PVは以前の適格な市場でも確認でき、価格入力は照会しない。 |
| startPv／replayJob | 確認200で固定した1取引版につき対象1件。元の市場・各版・空の評価用Fixing集合・実行物を使い、startPvとreplayJobは各依頼にIdempotency-Keyを付けて202。replayは元context_idに新job_id、元入力から再計算する。条件確認後の別市場のロックや評価後の採用訂正は元の入力を変えない。 |

**取引応答の型。** listTradesのページ（items, total, page, page_size）の各行と、create・update・preview・commit・discard・getTradeVersionの版応答はproductを判別子とするoneOf。FXの一覧行はproduct、trade_id、trade_version_id、version_no、version_state、contract_state、committed_at、draft_token、共通入力5欄とtermsを持つ。共通入力の未入力欄はnull、termsは入力済みの子だけを持つ。版応答は同じ項目にpayments・history・job_idsを加える。両型ともトップレベルのside, cf_ccy, notional, settlement_date, maturity_date, issuer_key, redemption_amount, purchase_amount, payment_rule, csa_idはキーごと省略する。時点検索・ソート・ページ分割には表示対象版に結んだtermsを使う。下書きのソートキー欠落は昇順・降順とも末尾。

不足プレビューの本文は `{"purpose":"PV","conditions":…}`、confirmPvは同じconditionsを直接受け取る。基準例ではvaluation_dateとtrade_idsに受入の評価日と確定取引ID、trade_as_of・trade_record_cutoff・market_cutoff・ref_as_ofに18:00 UTC、fixing_cutoffに17:00 UTCを指定する。marketは `{"mode":"EXPLICIT","market_id":"<M1の実ID>"}`、ref_id・pricing_setting_id・execution_setting_idはシードの実ID、report_ccyはJPY。

**結果型。** getPvResultsは旧ジョブを含む全ての200で既存項目にproduct_details・report_results（配列）、conversion_success・conversion_failed（整数）を加える。itemsはtrade_id昇順、同じFX取引内はBASE→QUOTE順。UNIT_ERRORSでもこの順とする。両明細配列はtrade_id昇順。FXの各items行はmodel=FX_FORWARD、bond_price・clean・dirty・accrued・settlement_dateはnull、成功時のpvは有限のJSON数値。残存なら各行のcashflowsに当該通貨のFX_DELIVERYが1件（leg=BASE／QUOTE、period=null、period_noは省略、observations=[]）。決済後は空配列。CFの評価額・係数はJSON数値、契約の正確な額は版と受払キーから取得できる。残存する非ゼロの受払・割引額を評価用float8に変換して無限大又はゼロになる場合もNON_FINITE_RESULTとする。

product_details[]は成功FXごとに1件。pairは契約順の文字列（例 USD/JPY）。state・product=FX_FORWARD・trade_id・trade_version_id・pair・side・base_amount・strike・delivery_date・collateral_ccy・theoretical_ccy（quote_ccyの通貨コード）を必須にする。N・Kは契約の十進文字列。評価値は丸め前のJSON数値。次表の2状態でOpenAPIを分岐する。元の単一通貨商品にはFX明細を生成しない。

| state | product_detailsの必須値 |
|---|---|
| OUTSTANDING | spot・spot_date・spot_cash・forward・theoretical_pv（QUOTE建て）・theoretical_pv_base（BASE建て）。discount_artifact_ids={base,quote}の値は各脚で用いた取引担保割引曲線の構築物UUID、discounts={base,quote}の各要素はdf_at_spot・df_at_delivery。spot_quote_idsは原スポットの版ID列、spot_componentsは[入力来歴の辺](#マルチcsaと先物のapi)で、両配列は取引経路順。各辺のobserved_spotは原表記の正規化十進文字列。spot_cashとaligned_forward、両日の係数は有限のJSON数値。 |
| SETTLED | theoretical_pv=theoretical_pv_base=0。spot・spot_date・spot_cash・forward・discount_artifact_ids・discountsは明示null、spot_quote_idsとspot_componentsは空配列。取引版・約定値・Tは保持。 |

報告通貨を指定した原通貨成功取引につき、report_resultsは1行（trade_id,trade_version_id,report_ccy,value,diagnostic_code,contributions）。FXのcontributionsはBASE、QUOTE順の2件。各寄与はsource_ccy, source_pv, method, market_id, rate, spot_date, spot_components, value, diagnostic_codeを必ず持つ。実装単位5以降の応答ではcollateral_ccyとdiagnostic_detailも返す。market_idは寄与に置き、次の規則で返す。

| 寄与 | method・市場の根拠 | value・診断 |
|---|---|---|
| 原通貨PVが厳密に0／非ゼロで同一通貨 | 順にZERO／IDENTITY。market_id・rate・spot_dateはnull、辺は[] | 0／原額、diagnostic_code=null |
| 異通貨の換算成功 | MARKET_SPOT。market_idは固定市場ID、rateは報告通貨額／原通貨1単位、spot_dateは当該ペアの共通日、辺は経路順の全件 | 原通貨PV×rate、diagnostic_code=null |
| レートを確定できない | method=MARKET_SPOT、market_idは固定市場ID。クロスの片辺欠落を含め、rate・spot_dateはnull、spot_components=[] | value=null。欠落はMISSING_FX、非有限レートはNON_FINITE_RESULT |
| レート確定後に換算積が範囲超過 | MARKET_SPOT。成功時と同じ市場ID・有限レート・日付・全辺 | value=null、NON_FINITE_RESULT |

取引の報告額は寄与の和。失敗した寄与があれば報告額はnull、診断は上記の順序で最初の失敗コード。もう一方の寄与は計算結果を返す。合計だけが範囲超過なら寄与を保持して親の額をnull、診断をNON_FINITE_RESULTとする。conversion_success・conversion_failedは報告行の成功数・失敗数。report_totalは成功行の合計で、成功0件ならnull。未指定は報告行0件、両件数0、report_total=null。報告結果は原通貨のcoverageを変えない。

旧単一通貨PV（JPY割引債・IRS等）のproduct_detailsは[]。報告JPYを指定した場合は、公開済みの各成功取引のJPY結果から1寄与の報告行を読み出し時に構成する。PVが非ゼロならIDENTITY、ゼロならZEROで、いずれも換算成功1件に数える。同じ丸め前の額を従来の順序・精度で合計するので、report_totalは従来のtotals_by_ccyのJPY額（成功ゼロ額だけなら0）に一致する。原通貨失敗取引は報告対象外。UNIT_ERRORS／NO_RESULTでは報告行0件・両件数0・report_total=null。

原通貨評価の片脚又は必須の理論明細が計算不能ならその取引は失敗1件。部分失敗（OFFICIAL）と全件計算失敗（UNIT_ERRORS）の両方で当該取引の2通貨行に同じ診断、pv=null・cashflows=[]を返す。当該取引のproduct_detailsと報告行は0、totals_by_ccyは成功取引だけで集計する。全失敗時は確定した取引別診断と必要通貨から失敗行を返し、totals_by_ccy={}。NO_RESULTでは全結果配列が空、totals_by_ccy={}、report_total=null。取引版・市場・試行の結合条件は[保存と公開](data_model.md#fxフォワードの契約と評価試行の保存)による。

### EURIBOR先物の登録・決済・評価

**市場データ。** 市場・構築・QA応答のmarket_formatにEUR_STIRを追加する。構成キーEUR_OIS・EURIBOR_3M・EUR_HW1FのroleはDISCOUNT・FORECAST・MODEL_PARAMETER、construction_methodはOIS・PAR_FRA・HW1F_CONSTANT。共通のstate・artifact_idと、割引はcf_ccyとcollateral_ccy、予測・モデルはindex_id=EURIBORとtenor=3Mを返す。BUILTは生成試行・構築ロジックと入力の来歴（build_logic_id,inputs[],dependencies[]）・Fixing集合・有効期間・nodesを持つ。モデルのnodesは空で、有効日は市場日、parameters[]にname、value（正規化十進文字列）、unit、decision_idをa・sigmaの順に返す。curve_date指定時は割引にdiscount_at_date、予測にforecast_at_date={date,df}を返し、MISSINGは値null、モデルは日付照会対象外とする。getBuildは新規生成分だけを返す。

listQuotesは常にmarket_dateとdecision=ADOPTを必須とする。build_setting_idのみを追加すれば通常の同日検索をその取込BUILD版で絞れる。清算用の4条件（contract_spec_id、clearing_date_from、clearing_date_to、price_kind）のいずれかを指定すると清算価格検索に切り替える。このとき対象の先物用build_setting_id、同じ参照版のcontract_spec_id、日付の両端が必須。price_kind省略ならDAILY・FINALの両方を対象とする。条件不足・不正な組合せ・from > toは422 INVALID_FIELDと該当欄を返す。

清算価格検索は指定BUILDで取り込んだSETTLEMENTのうち、指定仕様・種別に合い、`from ≤ clearing_date ≤ min(to, market_date)` を満たす版を対象とする。取込に指定した市場日は各行のclearing_dateであり、要求のmarket_dateは上限である。現行ADOPT、quote_key、observed_atの締切（同時を含む）、並び・ページングは通常検索と同じ。候補と市場の採用行にcontract_spec_id、delivery_month、clearing_date、price_kindを返す。createMarket／replaceMarketQuotesも取込BUILD版と市場のBUILD版の一致を先物入力ごとに再検査する。他範囲の同名キーの判断を直接渡すと422 INELIGIBLE_QUOTE。

runMarketQaとgetMarketのQA行は共通型を使う。OISとFRAはREPRICE（各満期、bp）、a・sigmaはPARAMETER（市場日、1/year・rate/sqrt_year）とし、component_key,quote_keyとその構築物・入力版を返す。PARAMETERのinput_valueは採用相場、model_valueは構築物の正規化値、residualはmodel_value−input_value、toleranceは0。合否は表示用の丸め前に十進で判定する。a≤0又はsigma<0は取込時にgetImportの行エラーINVALID_VALUE（value）となる。清算価格のみ差替えたDRAFTは全必須構成が有効なら直接runMarketQaを受け付ける。各市場範囲の行数は[シードと保存規約](data_model.md#euribor先物の入力版と清算明細の保存)による。

**取引登録。** R3の先物用参照セットと仕様IDをgetRefSetから選ぶ。次は初回作成の例。2つのUUIDは公開シードの実IDに置き換える。

```json
{
  "product":"STIR_FUTURE","book_key":"SYN-BOOK-1","ref_id":"00000000-0000-4000-8000-000000000003",
  "trade_date":"2025-06-13","effective_from":"2025-06-13T08:00:00Z",
  "terms":{"contract_spec_id":"00000000-0000-4000-8000-000000000031","delivery_month":"2026-06","side":"BUY","contracts":8,"trade_price":"95.960"}
}
```

| 操作 | 入力・応答と検証 |
|---|---|
| createTrade／updateTradeDraft | 作成はproductのみで可。termsの省略・null・{}はいずれも201、terms={}。共通入力は上例の4欄と任意のtraded_at（オフセット付き約定時刻）。termsは上例の5欄。contractsは1～2147483647の厳密なJSON整数で真偽値・文字列を拒否。trade_priceは有限でnumericに入るASCII十進文字列（全体一致）。delivery_monthはYYYY-MM。別商品の入力（名目・CF通貨・担保通貨等）、未知のキーはnullでも422 INVALID_FIELDと項目パス。PATCHは版のdraft_tokenを照合し、省略は保持、nullは解除し、成功200。下書きのtermsには入力済みキーだけを返す。 |
| previewTrade／commitTrade | ブック・公開参照版・約定日・発効時刻・terms全欄を要求。仕様が同じref_id・限月で有効、約定日が取引営業日かつ上場期間内、価格が正確に取引ティックの整数倍であることを検査する。H当日はtraded_at必須で最終取引時刻未満、指定時は約定時刻をロンドンに換算した日付がtrade_dateと一致。価格を100以下に制限しない。422はterms.trade_price、terms.delivery_month、traded_at等の原因欄。両操作とも200で仕様から解決したEUR、乗数、H/U/V、最終取引時刻を表示、payments=[]。取引確定は版・監査・操作受付を一括保存する。 |
| listTrades／getTradeVersion | product別oneOf。先物の一覧は版識別・状態・共通入力・terms、仕様から解決したcf_ccy、collateral_ccy（EUR、未解決はnull）。side・notional・settlement_date・maturity_date・issuer_key・redemption_amount・purchase_amount・payment_rule・csa_idは省略。cf_ccy検索はEUR、sort=maturity_dateはH、sort=notionalの先物キーはNULLで末尾、同値はtrade_id順。詳細はさらにresolved_contract（contract_spec_id,delivery_month,ccy,collateral_ccy,multiplier,trade_tick,last_trade_at,observation_date,index_start,index_maturity。末尾3日付はH,U,V。未解決はオブジェクトがnull）、payments、history、job_idsとvm_statements[]（同取引のstatement_id・version_no・coverage_through・recorded_at、版番号降順）を返す。記録済み受払は個別のgetVmStatementで読む。 |

**十進値の入出力。** trade_priceと各receiptのamountは既存IRSのASCII十進書式（符号・指数可）にトリムせず全体一致し、numericに正確に保存できる有限値を要求する。amountは非ゼロ。末尾改行・全角数字・JSON数値は422 INVALID_FIELDでterms.trade_price又はreceipts[i].amountを示す。先物の応答で十進文字列と定めた全項目（価格・ティック・乗数・受払・VM残高・正規化パラメータ等）は指数と正符号を付けず、小数末尾のゼロを除き、小数部分が空なら小数点も除く。符号付きゼロも`"0"`。例は`"95.960" → "95.96"`、`"+1.00e2" → "100"`。CSV原行とraw_valueは入力時の表記を保持する。

**VM決済明細。** createVmStatementとgetVmStatementは[上表のパスと本文](#マルチcsaと先物のapi)を使う。POSTのreceiptsは必須で、確認対象日までに存在する**全受払のスナップショット**を送る。対象日だけを進めるときも全行を送る。初版のprevious_statement_idは明示null。新版は直前版のIDを必須とし、同じtrade_idのtrade_version第1版をロックしてから照合する。未存在取引は404 NOT_FOUND、他商品は422 INVALID_FIELD（trade_id）、先物で登録時点に有効な確定版がなければ409 INVALID_STATE（初回下書きを含む）。同じ取引の古い前版は409、別取引のIDは422。実際の追加入出金は新しいreceipt_key、記載訂正は同じキー。旧行の変更、誤登録行を除く訂正、前版のcoverage_through以前をpaid_onとする受払の追加は理由必須。実際の返金は元行を保持し、新規行のreverses_receipt_keyで同じ取引・版・清算日の元行を参照する。逆符号、元行の決済日以降、自己・循環参照なしを検査する。未決済の確認は空配列で表せる。receipt_key・sourceは空白のみ不可、ccyはEUR、amountはPostgreSQLのnumericで正確に表現できる符号付き非ゼロの有限十進文字列。日付・重複・参照不正は422と該当欄。エラーで明細版・受払・監査は増えない。

201／GET 200はtrade_id、statement_id、version_no、previous_statement_id、coverage_through、source、reason、recorded_at、receiptsを返す。受払要素はreceipt_key、clearing_date、paid_on、amount（十進文字列）、ccy、reverses_receipt_key（元行なしはnull）の6キーすべてを返す。順序はclearing_date,paid_on,receipt_keyの昇順（キーはC照合順）。別取引のパスで版をGETすれば404。同じX-Operation-Id・同じ要求の再送は前版検査より先に元の応答を返し、別内容は既存の409。取引版の編集トークンはVM明細の追加で変えない。

**PV確認と結果。** 既存のpreviewFixingRequirements（purpose=PV）、confirmPv、startPv、getPvResults、replayJobを使う。対象商品・価格モデル・参照版・BUILD・EXECUTIONの対応を検証し、先物にFX用P3を指定すると422 INVALID_SETTING。先物のFixingプレビューは必要／不足0・items=[]。通常確認は既存の入力表とvm_statementをSHAREロックして、取引業務時点と記録締切で確定契約を解決する。明示trade_idsのいずれかで評価日t < trade_dateなら422 NO_ELIGIBLE_TRADE（trade_ids、対象trade_id）。清算・予測の不足判定へ進まず、条件・ジョブは0件。適格な場合は同じトランザクションで次を固定する。

1. EXPLICIT又はLATESTの適格なロック市場、契約仕様、当該取引の決済明細1版。H前は市場原点=評価日が必須。t≥Hは市場日≤tのEUR_STIR_LIVE・EUR_STIR_FINALをともに許す。EXPLICITは指定市場、LATESTは指定scope内の通常の順位で1市場を選び、その市場の全清算価格を検査する。FINAL不足で他市場へ戻らない。両範囲ともH以降のPVはQ・モデルを照会しない。約定日以後の各清算営業日にDAILY又はFINALを1件選ぶ。選択対象は市場に固定された採用判断で、同じ系列・限月・日付でも種別違いは別入力。
2. 清算価格欠落は422 MISSING_SETTLEMENT_PRICE（trade_version_id,contract_spec_id,clearing_date,price_kind）。明細不足は422 VM_STATEMENT_INCOMPLETE（trade_version_id,contract_spec_id,coverage_through、不在はnull）。記録締切以前の最新明細で判定し、後日の入出金は集計から外す。H前だけ予測不足はMISSING_CURVE（index_id,tenor）、パラメータ不足はMISSING_MODEL_PARAMETER（parameter_name=a又はsigma）。同時に不足するQ・各パラメータはissuesにすべて含める。Qの範囲外はCURVE_OUT_OF_RANGEと対象日・構成キー・有効両端を返す。H前の市場日不一致はINCOMPATIBLE_MARKET、設定外の報告通貨はINVALID_REPORT_CCY。確認失敗はコンテキスト・ジョブ0件。成功200のconfirmPvとgetContextではmembers[]の先物各要素にfuture_inputsを返す。契約・明細はcontract_spec_id,statement_id、価格列はsettlement_prices[]（clearing_date,price_kind,decision_id,quote_version_id）、理論入力はindex_curve_id,model_parameter_id（H以降は両方null）。startPvは202。取引ごとの確定入力に後から明細を結び直さない。
3. getPvResults.itemsは成功1取引につきEURの1行、model=EURIBOR_FUTURE_HW1F、pvは未決済残高の有限JSON数値、cashflows=[]、債券価格関連欄はnull。報告EURなら既存のIDENTITY／ZEROで1寄与、未指定なら報告行0件。成功した先物のproduct_detailsはproduct="STIR_FUTURE"・trade_id・trade_version_id・contract_spec_id・contracts_signed・multiplier・statement_id・vm_open・vm_currency・vm_days・theory・final_quote_version_id・theory_reasonを必須とする。
4. vm_daysは日付昇順でclearing_date,price_kind,base_price,base_trade_version_id,base_quote_version_id,settlement_price,decision_id,quote_version_id,import_id,row_no,accrued_vm,paid_vm,open_vm,receiptsを返す。比較元の2 IDは初日が取引版、それ以降は前清算日の価格版だけが非null。当日価格のquote_version_idから解決したimport_id・row_noを使い、getImport(import_id)の同じrow_noの原行を開く。比較元は初日なら約定取引版、以後は直前の日次行の原行。receiptsは固定statement_id内の同じ清算日かつpaid_on≤tの行で、getVmStatementと同じ6キー（clearing_dateも含む）、paid_on,receipt_keyの昇順。該当なしは空配列。価格ポイント・契約乗数・台帳金額・vm_openは正規化十進文字列。 実装単位6の改訂対応条件では通常PVと実損益の各日にclearing_at、record_version_id、terms_version_id、contracts_signedも返す。枚数変更日の比較元は引き続き直前の清算値。旧条件の応答には追加項目を要求しない。
5. 理論と台帳のいずれかが計算・保存範囲を超える場合（正確な非ゼロ額が評価用float8でゼロになる場合を含む）はNON_FINITE_RESULTの取引失敗1件。pv=null、商品明細・報告行・CFは0件。部分失敗／全失敗・試行リース・旧版互換は[結果の公開契約](#現物受渡fxの登録と評価)を継承。元条件再実行は元のcontext_idで新job_idとなり、清算版・決済版・予測曲線・モデル入力・評価実行物の各IDを引き継ぐ。

先物の商品明細は次の排他的なOpenAPI oneOfとする。両型でproductはSTIR_FUTURE固定、theory・final_quote_version_id・theory_reasonは必須キー。

| 評価日 | theory | final_quote_version_id／theory_reason |
|---|---|---|
| t < H | [既定の6項目](#マルチcsaと先物のapi)とa,sigma,h,u,v,delta,q_u,q_vを持つオブジェクト。index_curve_idとmodel_parameter_idは使用した構築物のUUID。評価値は有限JSON数値。forward_rateとadjusted_rateは年率小数（基準例0.04、0.0405）、convexity_bpはbp（5）、price_pointsは価格ポイント（95.95）。q_u,q_vは評価日を原点とするQ(U),Q(V)。前進はQ₀(U)/Q₀(t1),Q₀(V)/Q₀(t1)、通常・同日は元評価の係数 | ともにnull |
| t ≥ H | null | 採用FINALのクォート版UUID／固定リテラルFINAL_SETTLEMENT |

## 日次PLとリスクのAPI

既存の `/api/v1`、`ContextDetail`、ジョブ・試行・依頼キーを共用する。各条件は確認APIが一貫した読取時点で固定する。PLの各側を通常PVジョブとして別々に起動する必要はない。

| operationId と経路 | 要求と応答 |
|---|---|
| `createTradeRevision` POST `/trades/{trade_id}/versions` | `source_version_id, operation, effective_from, reason`、変更差分から同じ取引の下書き版を作る（201）。CHANGE／CORRECT／CANCELを区別し、合意解約はCHANGEに終了日、消滅・残存受払、合意精算の符号付き十進額・通貨・支払日を指定する。支払日は終了日以降。既存のプレビューで差分を確認し、コミットで元記録版・トークンを親ロック下で再検査する。競合は409、登録取消は精算金を生まない |
| `confirmPl` POST `/contexts/pl` | `purpose=ACTUAL または HYPOTHETICAL, scope, common, base, compare`。共通入力は参照基準時点・任意の参照版、価格／実行設定版、報告通貨。各側は評価日、取引基準時点・記録締切、市場指定・情報締切、Fixing締切。仮想の比較側は取引集合・条件版を指定不可、取引基準時点を基準から継承する。比較側の記録締切で先物の決済実績と期間の有効日程を解決し、仮想PLのVM帰属を検査する。200で両側の解決結果、対象件数・採用理由、期間受払件数・根拠版、CF換算規則・計上日ごとの使用市場（d1は比較市場、途中日は比較締切までの適格版）、警告を返す |
| `confirmScenario` POST `/contexts/scenario`、`confirmSensitivity` POST `/contexts/sensitivity` | 同じ `scope, common, base` と `definition_id`、任意の `item_ids`（省略は全項目）を受ける。取引、観測、価格設定、実行設定、ロジック版は全方向で基準と同じ。200で固定済み対象・定義版、因子・項目・単位、方向ごとの市場準備予定と対象単位数。再構築の参照版・設定版・構築用Fixing集合・生成元ロジック版と実行する評価ロジック版を示す。銘柄、単位、モデル入力、固定曲線／再構築の指定を照合する。対象銘柄が基準市場の採用版に存在しない定義は確認422。入力が揃っていても校正後の値が得られないケースは起動後の市場準備で判定する |
| `startPl, startScenario, startSensitivity` POST `/jobs/pl`、`/jobs/scenario`、`/jobs/sensitivity` | 対応する確認済み `{context_id}` と `Idempotency-Key`。同じキーを先に照合。新規はコンテキストの種別・単回使用、使用する両側・期間用の市場の停止、稼働評価版を既存の受付規約で検証する。初回202、受付済みの再送200・同一ジョブ。確認後の市場停止は409・理由付きの拒否ジョブ。再実行は既存の `replayJob` から元の条件・定義版・確定時の不足も引き継ぐ |
| `getPlResults, getScenarioResults, getSensitivityResults` GET `/jobs/{job_id}/pl`、`/scenario`、`/sensitivity`（後二者も同じジョブパス末尾） | 200の `kind, job_id, context_id, coverage, items[], totals[], report_ccy, report_results[], report_totals[], conversion_success, conversion_failed`。coverage単位はTRADE／TRADE_SCENARIO／TRADE_SENSITIVITY_OUTPUT。出力単位を1件とし、原通貨ごとの明細を返す。報告行は報告通貨を指定した原通貨成功単位ごとに1件。集計と診断の形式は下記に従う。実行中は409、全件の計算失敗はUNIT_ERRORS、基盤障害・取消・拒否はNO_RESULTで既存PVと同じ公開境界 |

`scope` は取引IDリスト又はブック等の検索条件・公開ポートフォリオ版。実損益では同じ指定を両側と期間帰属へ適用する。例えばPL-Aを確認する全要求は次の通り。共通設定IDは試験用の公開版に割り当てた例である。

```json
{
  "purpose": "ACTUAL", "scope": {"book_key":"PL-A"},
  "common": {"ref_as_of":"2025-04-15T16:00:00+09:00","ref_id":"00000000-0000-4000-8000-000000000020","pricing_setting_id":"00000000-0000-4000-8000-000000000021","execution_setting_id":"00000000-0000-4000-8000-000000000022","report_ccy":null},
  "base": {"valuation_date":"2025-04-15","trade_as_of":"2025-04-15T16:00:00+09:00","trade_record_cutoff":"2025-04-15T16:00:00+09:00","market":{"mode":"LATEST","scope":"PL_JPY_BOND"},"market_cutoff":"2025-04-15T16:00:00+09:00","fixing_cutoff":"2025-04-15T16:00:00+09:00"},
  "compare": {"valuation_date":"2025-04-17","trade_as_of":"2025-04-17T16:00:00+09:00","trade_record_cutoff":"2025-04-17T16:00:00+09:00","market":{"mode":"LATEST","scope":"PL_JPY_BOND"},"market_cutoff":"2025-04-17T16:00:00+09:00","fixing_cutoff":"2025-04-17T16:00:00+09:00"}
}
```

仮想は `purpose` を変え、`compare.trade_as_of` を省略する。リスク確認では上例の `scope,common,base` に定義版を加える。[リスク定義と確認要求の例](#シナリオ感応度の定義と実行)に項目の型・単位・方向をまとめる。

| 判定 | 条件・結果 |
|---|---|
| 受付前に実行不能 | d1≦d0、両側で共有すべき版の上書き、仮想の比較側に別の取引指定、適用不能な定義・単位・項目、必須の側のロック市場なし、全対象0件は確認422。条件・ジョブは作らない。PLの片側が空でも対象の和集合があれば実損益は200 |
| 単位別に結果を出せる | PL・リスクの取引固有の不足（例・期間利息の実績不足）は、確認で判明すれば対象・キー・側／期間を `warnings[]` に固定して200。対象が1単位だけでも確認は警告付き200、起動は202。その単位が失敗すればジョブはFAILED、結果はUNIT_ERRORS。通常の `confirmPv` で確認時に判明した必須Fixing・清算価格の不足は422で条件・ジョブともに0件。構築の計算失敗は起動後に `SHOCK_BUILD_FAILED` と共有市場ID・クォート・方向・構築器の原因を返す。換算専用のFX不足は報告額のnullと `conversion_failed` に限定する |
| 結果を開く | PL明細は `trade_id,result_ccy,base_version_id,compare_version_id,base_status,compare_status,base_pv,compare_pv,period_cf_total,pl,payments[]` と成否・診断。期間行は安定キー、採用条件版、計上日・符号付き計算額（数値）・通貨、確定額を入力した場合の原額（十進文字列）、Fixing／VM／換算入力へのリンクを持つ。リスク明細は `item_id,bucket,base_value,valuations[],value,unit,status,diagnostic`。成功した単位について各方向の使用市場・クォートの変更前後・曲線版・価値を返す。先物は調整後理論価格と乗数・枚数、FXはSとF・価格検証用の理論PV差を追加する |

PL-Aの新規債について、`getPlResults` が返す1通貨行の表示用項目を抜粋する。成功した行の `NOT_IN_SCOPE` は取引がその側の対象外、`VALUED` は決済後PVを評価済み（正常な0を含む）を表す。片側の評価が失敗すれば `FAILED` とし、PLはnullにする。

```json
{
  "result_ccy":"JPY", "base_version_id":null, "compare_version_id":"00000000-0000-4000-8000-000000000031",
  "base_status":"NOT_IN_SCOPE", "compare_status":"VALUED",
  "base_pv":0, "compare_pv":1000000, "period_cf_total":-990000, "pl":10000, "status":"SUCCESS",
  "payments":[{"event_key":"BUY_SETTLE","payment_no":1,"payment_date":"2025-04-17","ccy":"JPY","amount":-990000,"source_amount":"-990000","trade_version_id":"00000000-0000-4000-8000-000000000031"}]
}
```

### 取引改訂と日次PLの入出力

**改訂。** 次はPL-DのV1に対する `createTradeRevision` の全要求。URLの取引IDと本文の元記録版IDは登録結果から転記する。

```json
{
  "source_version_id":"00000000-0000-4000-8000-000000000041",
  "operation":"CHANGE", "reason":"合意解約",
  "effective_from":"2025-04-16T00:00:00+09:00",
  "termination":{
    "end_date":"2025-04-16",
    "extinguish":[{"event_key":"REDEEM","payment_no":1}],
    "retain":[],
    "settlement":{"amount":"980000","ccy":"JPY","payment_date":"2025-04-18"}
  }
}
```

- `source_version_id` はその取引の最新確定**記録版**。変更元の条件は、その記録版の日程から要求のeffective_from時点で選ぶ。終了境界effective_toは省略時に次の既存区間開始、なければ上限なし。指定時は同一区間内の後の時刻まで（上限を含まない）。以後の条件は元の日程を引き継ぐ。履歴の空白、無効な区間、異なる取引の指定を拒否する。
- CHANGE／CORRECTは商品の下書き差分 `changes`（例 `{"book_key":"PL-OUT"}`）又は `termination` の一方を取る。版・取引ID、商品、登録参照版は変更不可。解約の発効は終了日開始（JST）。消滅・残存は既存の受払キーの配列。残存の変動額は確定根拠と額が必要。retainの該当要素に符号付き `amount` と `fixing_version_ids[]` を持たせ、必要な全観測と契約式の額を照合する。精算は符号付き十進文字列・参照版の通貨・調整済み営業日。PL-Dの訂正はsourceをV2、operationをCORRECT、発効は同じ、元の消滅・残存指定を保持し、同じ精算を `"981000"` に置換する。既存の解約を訂正する際は解約前の条件と現精算を併記する。精算自体の誤登録を取り消すCORRECTはsettlementを明示nullとし、payment_changesで当該キーをVOIDとする。
- 新旧の日程を一意に対応付けられない場合や計上済みの訂正は `payment_changes[]` に旧 `event_key,payment_no`、`action=KEEP|REPLACE|VOID`、置換なら再生成後の版内キー `replacement` を指定する。例の単一精算の訂正は同じキーへのREPLACEと解釈する。商品条件から生成した日程との一致が必要。CANCELは発効区間と理由だけを指定し、変更・解約・精算を指定できない。
- 既存のPATCH、previewTrade、commitTrade、discardTradeを使う。読取とプレビューを除く書込みはX-Operation-Idで再送する。プレビュー・版照会に `source_version_id,operation,effective_from,effective_to,contract_state,reason,termination,payment_diff[]`（経済キー、操作、変更前後の条件版・版内キー・日付・通貨・金額又は式）を追加する。確定はプレビューと同じ検証を行い、必須理由は最終保存した値と照合する。日程・キー不整合は422と項目パス、編集競合・前版相違は409と現行版ID。競合下書きは元版が更新されても自身のトークンと理由で破棄できる。[採用規約](valuation.md#取引改訂と日次plの解決順)
- 改訂用PATCHはdraft_tokenと変更する欄だけを送る。変更可能なのはreason、effective_from、effective_to、changes、termination、payment_changes。省略は保持、オブジェクト・配列は指定欄全体を置換する。effective_toのnullは次の区間まで、payment_changesのnullは指定解除。changesとterminationの切替は片方をnull、他方を非nullにして同時に送る。CANCELではこの3欄の指定を拒否する。source_version_id・operationは変更不可。成功は200と更新後トークン、不正は422 INVALID_FIELDで変更なし。
- 改訂の作成・reason編集・確定で理由は前後空白を除いて非空。確定は `{draft_token,reason}` を必須とし、省略・空白のみは422 REASON_REQUIRED、null・型違い・NULは422 INVALID_FIELD、保存済み理由とトリム後に異なる場合は422 REASON_MISMATCH。いずれもfield=reason、下書きと監査は変更しない。改訂理由を変える場合は先にPATCHする。初版確定の任意メモと破棄時の独立した理由は従来通り。
- retainの変動額は[確定額の十進規約](valuation.md#取引改訂と日次plの解決順)を使う。必要な実績版の不足・重複・キー違い、未確定・公表前の版、契約式と異なる金額はプレビューと直接確定で422 INVALID_FIELD（該当するfixing_version_ids又はamount）。確定後は当該版と金額を参照する。

**終了後の通常PV。** getPvResultsは解約済みの債券で成功時もbond_price=nullを返す。通貨行は元の商品順の後に未登録の精算通貨を追加する。終了後は消滅した商品の価格明細を省き、未決済の残存額・精算だけを通貨別のcashflows[]に含める。精算行はevent_key=TERMINATION_SETTLE、payment_no=1、trade_version_id、payment_date、ccy、符号付きamount（数値）とsource_amount（十進文字列）、discount_artifact_id、discount_factor、discounted_amount、leg=null、period=null、observations=[]。変動額を確定して残した行も同じ金額・割引項目で返し、元のキー・脚・期間とretainのfixing_version_idsを識別できるようにする。支払日以降はそのCFを返さず、通貨行は残す。報告成功・換算不足とも原通貨成功取引ごとに1行、contributionsは全通貨行と同じ順・件数で返す。

**公開ポートフォリオ。** 管理スクリプトはcreateSettingにkind=PORTFOLIO、setting_key、version_no、ref_id、rules、reasonを送り、201で得たsetting_idをpublishSettingで公開する（200）。rulesは `{"book_keys":["PL-A"],"products":["DISCOUNT_BOND"],"cf_ccys":["JPY"]}` など。book_keys、products、cf_ccys、trade_idsのうち1項目以上。各配列は空・重複・null不可、未知の項目を拒否する。公開時は公開参照版のブック・通貨、対応商品、同じ参照版に確定履歴を持つ取引UUIDを検証し、不適合は422 INVALID_SETTINGと項目パス。項目内はOR、項目間はAND。通貨は取引のCF通貨（FXはどちらかの脚）で判定する。管理スクリプトからの利用終了・破棄はPOST /settings/{setting_id}/deprecate・/discard、本文は必須reason、成功200、状態違い409。全書込みにX-Operation-Idを使う。

**条件の型。** OpenAPIではPLの要求をpurposeで、ContextDetailの追加項目を計測種別で判別する。余分な項目を拒否する。全日付は暦日、時刻はオフセット必須。各締切を独立に保存し、業務日への切捨てや相互の代入を行わない。

| 項目 | 検証と解決 |
|---|---|
| scope | 空でなく重複のない `trade_ids[]`、`book_key`、`portfolio_version_id` のいずれか。直接検索ではbook_keyに商品とCF通貨の絞込み（`product,cf_ccy`）を併用できる。portfolio_version_idは設定ID。未存在、別種、DRAFT・DEPRECATED・DISCARDED、commonのref_idと不一致は422 INVALID_SETTING（scope.portfolio_version_id）。公開版IDと展開rulesをgetContextに保存し、両端と期間帰属で同じ条件を使う。未存在の直接指定IDがあれば422 NO_ELIGIBLE_TRADE。存在しても下書きだけ・記録締切後・新規取引の仮想などで採用されないIDは除外してexcluded_trade_ids[]に返す。全対象が空なら422 NO_ELIGIBLE_TRADE。片側だけ該当しない取引は残す |
| common | ref_as_of、任意のref_id（省略時STANDARD）、公開pricing_setting_id・execution_setting_id、任意のreport_ccy。参照の有効性はconfirmPvと同じ。両側・期間だけの対象も含めて商品のモデル、設定と参照版の一致、報告可能通貨を検証する。期間換算規則はEXECUTIONの `rules.period_cf_fx` から決める（省略時COMPARE_DATE）。新規確認時はDAILY_PL対応の生存評価版が1種類必要 |
| base・compare | 両側必須。取引基準時点を仮想の比較側に送ると422。実績・清算価格・決済明細の不足を単位別警告にする点を除き、各側の時点解決は通常PVと共通。LATESTのscope又はEXPLICITのmarket_idの一方でロック済み、使用可能、市場日≦評価日の版を選ぶ。LATESTは最終観測とロックがともに市場情報締切以下の候補を通常PVの順で選ぶ。EXPLICITは指定IDを保持し、動的な順位付けはしない。両側とも指定版の参照・市場原点と対象商品の整合を確認する。途中日の換算市場・経路不足は警告で保存し、原通貨を計算できる |
| confirmPl・getContext | `kind=PL,context_id,requested,resolved_at,purpose,ref_id,pricing_setting_id,execution_setting_id,eval_logic_id,report_ccy,period_cf_fx,base,compare,targets[],payments[],payment_markets[],warnings[],submitted_job_id`。各側に評価日・全時点、取引集合・市場・Fixing集合ID、`members[]`（取引、記録版、条件版、担保）、先物の決済明細版と価格版。仮想は比較側のtrade_as_ofに継承値を表示。動的な停止情報と保存済み警告を区別する |
| 対象・受払 | `targets[]` はtrade_id、`reasons[]`（BASE／COMPARE／PERIODの集合）、`currencies[]`、該当時はVMの比較記録版・照合区間と差分。各対象を1回数え、件数は `counts.{base,compare,period_only,target,payments}`。先物は帰属検査の両端・比較した条件版・不足時のcoverage_throughと必要日を表示する。期間のみはreasonsがPERIODだけの取引数。paymentsは固定した計上予定行数で、金額未解決を含む。受払は取引、経済キー、種別、記録版、条件版、帰属版、元の支払明細又はstatement_idとreceipt_key、日付・通貨、確定額又は算式・必要観測。仮想VMの帰属不一致は候補を証跡にだけ残す。実損益で期間中だけ保有した先物の決済明細が不足し、受払の有無を確認できない場合はPERIODを理由に含め、警告を付ける。架空の入出金行は返さない |
| 換算・警告 | `payment_markets[]` は換算適用日、scope、market_cutoff、market_id又は不足原因。警告・確定診断は `code,trade_id,location,field`（locationはBASE／COMPARE／PERIOD）と判明した版・受払キー・観測業務キー・期限・締切・不足入力、換算専用なら `conversion_only=true`。PL-GはPERIODのFLOATING_BOND_COUPON、SYN-ON／ON／04-15、期限04-16 10:00 JST、MISSING_FIXING。重複する観測は同じ版に用途を列挙する |

**日次PL用の市場。** [PL-E・Hの試験市場](acceptance.md#日次plの実装と検算)は公開BUILDのmarket_format=PL_MULTI_CSA、scope=PL_FXを使う。publishSettingはマルチCSAの9構成、USDのZの親・発行体・銘柄単位、全QA日程を検査する。createMarketは当該日程と同じBUILD版で採用された17行を固定する。getMarket・getBuild・runMarketQaは市場形式と依存を返す。curve_date指定時の9本の通貨別係数と、発行体の信用調整後係数を区別する。PL_JPY_BONDとPL_JPY_ONはJPY_CARRYの既存APIで扱う。

PL_MULTI_CSAの市場・構築・QAの各応答は、9本の割引曲線にMULTI_CSAと同じ型を使い、10本目だけrole=CREDIT、construction_method=ISSUER_Z、component_key=ISSUER_Z、issuer_key=SYN-ISSUER、cf_ccy=collateral_ccy=USDとする。MISSING／BUILT、annual_spread、inputs、dependencies、curve_date指定時だけのdiscount_at_date={date,df}（信用調整後）と範囲外422はJPY_CARRYのISSUER_Z型に従う。getBuild.artifactsは新規生成分のみ。runMarketQaとgetMarketのchecksは1〜115番を従来の9本の検査と同順、116番をZのREPRICE（comparison_date=W、component_key=ISSUER_Z、quote_key=USD-PL-Z、collateral_ccy=USD、unit=bp、tolerance=1e−6、REQUIRED）とする。代表artifact_idはZ、artifact_idsはZと親、inputsはZの採用原行。

**起動と照会。** confirmPlはX-Operation-Id、startPlとreplayJobはIdempotency-Key。再送は市場・稼働版の検査より先、内容違いは409。初回起動で競合した別キーは409 CONTEXT_CONSUMED・追加ジョブ0件。停止・評価版変更による初回拒否は1件で条件を消費する。通常PV・What-if・PLの起動先の取り違えは422・未消費。再実行は元ジョブの状態と元版ワーカーを既存規約で検査し、停止後も元の市場、欠落を含む両側の入力、期間受払、換算用の市場を使う。結果を変えるには新しい条件を確認する。

- `listRuns` はkind=EVALUATION。PLは共通のmarket_idに基準市場IDを返し、両側の市場ID・評価日・目的を併記する。valuation_dateはどちらかの評価日、market_idは両側又は期間換算、trade_id・book_keyは両側又は期間帰属に照合する。同じジョブは1行。詳細と結果は同じcontext_id、TRADE件数、結果区分を返す。
- `getPlResults` のkindはOFFICIAL／UNIT_ERRORS／NO_RESULT。存在しないジョブは404 NOT_FOUND。PLに/pv又はPV（What-if含む）に/plを指定した場合は進行状態を調べる前に422 JOB_KIND_MISMATCH（field=job_id）。itemsは取引ID、原通貨順。成功時のpaymentsはその通貨だけを日付・キー・番号順に返す。確認時の根拠に丸め前のamount、実績版・原行、VMなら `event_key="VM:"+receipt_key`（全文）、payment_no=1、清算日と入金日を付ける。両側の価格根拠には条件版・残存CF・割引構築物・使用観測又は清算日別残高を付ける。報告行は取引ごとに `base_pv,compare_pv,period_cf_total,value,contributions[],diagnostic`。内訳は側又は受払キー・原額・通貨・規則・適用日・市場・経路各辺の向きと採用版・受渡日・S・換算額を返す。換算失敗時は不足箇所を示し、不完全な合計はnull。
- PAYMENT_DATEの途中日に適格市場がないときはpayment_markets[]のmarket_id=null、diagnostic_code=NO_ELIGIBLE_MARKET。同じコードをwarnings[].codeに付け、location=PERIOD、conversion_only=trueとする。市場を選択できて相場経路だけが欠けた場合はpayment_marketsの市場IDを保持してdiagnostic_code=null、該当する通貨の警告にMISSING_FX。非ゼロで異通貨なら両ケースとも報告寄与はmethod=MARKET_SPOT、同じmarket_idとdiagnostic_code、rate・spot_date・valueはnull、spot_components=[]、報告親のvalue=nullと同じ原因。必要な市場がない場合のnullはPL固有。評価で厳密なゼロと分かったらZEROを優先し、換算失敗に数えない。
- 原通貨失敗は全必要通貨でstatus=FAILED。側の状態はNOT_IN_SCOPE／VALUED／FAILED、期間は失敗箇所を診断で示す。両PV・期間合計・PLはnull、paymentsと価格根拠は空。確定診断はBASE、COMPARE、PERIOD、業務キー、コード順にすべて表示し、成功した側の値は試行診断で照会する。原通貨成功で換算だけが失敗した場合、ジョブの成功件数・終端状態は変わらない。[画面確認](ui_flow.md#日次plの画面確認)

### 結果の集計と失敗診断

PL・シナリオ・感応度の結果APIは、正式結果全体をサーバーで集計する。ページ分割や画面の表示丸めは合計に影響しない。集計に使う値はPLの `pl`、リスクの `value`。

| 配列 | 行のキーと件数・金額 |
|---|---|
| `totals[]` | PLは `result_ccy`、シナリオは `(scenario_item_id,result_ccy)`、感応度は `(item_id,bucket,result_ccy,unit)`。シナリオキーは明細の定義項目IDと同じ。行の `value` はその原通貨で成功した**出力単位**の丸め前の合計。グループの `coverage.{target,success,failed,unit}` は当該項目・必要通貨に属する単位を数える。成功0件のグループは行を作らず、失敗は明細と全体のcoverageに残す。通貨未特定の失敗は全体だけに数える |
| `report_results[]` | 報告通貨指定時、必要な全原通貨が成功した単位を1回換算する。成功なら換算額、FX不足なら額nullと診断を返す。原通貨失敗の単位には報告行を作らない |
| `report_totals[]` | 原通貨集計の通貨・表示単位を報告通貨・その表示単位に置き換え、項目・バケットごとに集計する。各行の `value` は換算成功額の和、`conversion_success, conversion_failed` は換算行の成否別件数。換算対象が0件なら行を作らず、換算対象の全件が換算不能なら `value=null` とする。トップレベルの両件数は全グループの和。報告通貨未指定なら両報告配列は空、両件数は0 |

`COMPLETED_WITH_ERRORS` の失敗行と全単位失敗の `UNIT_ERRORS` は同じ確定診断を参照する。リスクの失敗行は `base_value=null, value=null, valuations=[]` と失敗原因を返す。両側とも失敗なら判明した原因をそれぞれ返す。成功した片側の途中値は `getAttemptDiagnostics` に試行IDと `official=false` を付けて返す。全単位失敗時は集計・報告の各配列が空となる。`NO_RESULT` は明細・診断行を含むすべての結果配列が空で、ジョブの終了理由を返す。

R-Cの失敗した2Yの明細抜粋は次の通り。クォート版IDから基準市場の採用原行へ戻れる。

```json
{
  "item_id":"OIS_2Y", "result_ccy":"JPY", "bucket":"2Y", "unit":"JPY/bp", "status":"FAILED",
  "base_value":null, "valuations":[], "denominator":null, "value":null,
  "diagnostic":{"code":"SHOCK_BUILD_FAILED","causes":[{
    "direction":"DOWN","risk_market_id":"00000000-0000-4000-8000-000000000078","shift":"-6000","shift_unit":"BP","quote_key":"JPY-CARRY-OIS-2Y",
    "quote_version_id":"00000000-0000-4000-8000-000000000042","reason":"INVALID_OIS","compound_factor":-0.2
  }]}
}
```

R-Cの結果では `coverage={success:1,target:2,failed:1,unit:"TRADE_SENSITIVITY_OUTPUT"}`、1Yの `value=-1.5625, unit="JPY/bp"`、2Yの `value=null`。ジョブ一覧・詳細でも対象2、成功1、失敗1と同じ計数単位を返す。失敗のコードは、期間変動額の実績不足は `MISSING_FIXING`、基準契約に帰属するVM実受払を特定できない場合は `VM_STATEMENT_INCOMPLETE`、換算レート不足は `MISSING_FX`。原因の入力版又は不足キーを付ける。[受入例](acceptance.md#シナリオと感応度の受入例)

### シナリオ・感応度の定義と実行

**定義を公開する。** 単位6の設定版APIにkind=SCENARIOとSENSITIVITYを加える。段階2では管理スクリプトからcreateSetting（201）、publishSetting・deprecate・discard（200）を呼び、画面では公開版を選択する。新規作成にはkind、setting_key、正のversion_no、ref_id、reason、rulesを指定する。全書込みにX-Operation-Idを使う。listSettingsで公開版を検索し、getSettingで取得したsetting_idをdefinition_idとして使う。以下は[円のR-BとR-C](acceptance.md#シナリオ感応度の実装と検算)のrules全文。build_setting_idと後述の確認要求のUUIDはシードの実IDに置き換える。

```json
{
  "format_version":1,"build_setting_id":"00000000-0000-4000-8000-000000000071",
  "items":[
    {"item_id":"FLAT","name":"無ショック","shocks":[]},
    {"item_id":"UP_BOTH","name":"円OIS 2銘柄を各1 bp上昇","shocks":[
      {"seq":1,"factor":"RATE_QUOTE","quote_key":"JPY-CARRY-OIS-1Y","mode":"ABSOLUTE","shift":"0.0001","input_unit":"RATE_DECIMAL","rebuild":"DEPENDENTS"},
      {"seq":2,"factor":"RATE_QUOTE","quote_key":"JPY-CARRY-OIS-2Y","mode":"ABSOLUTE","shift":"0.0001","input_unit":"RATE_DECIMAL","rebuild":"DEPENDENTS"}
    ]}
  ]
}
```

```json
{
  "format_version":1,"build_setting_id":"00000000-0000-4000-8000-000000000071",
  "items":[
    {"item_id":"OIS_1Y","name":"円OIS 1年","bucket":"1Y","factor":"RATE_QUOTE","quote_key":"JPY-CARRY-OIS-1Y","mode":"ABSOLUTE","shift":"0.6","input_unit":"RATE_DECIMAL","display_width":"6000","display_unit":"BP","difference":"CENTRAL_PER_UNIT","denominator_unit":"BP","rebuild":"DEPENDENTS"},
    {"item_id":"OIS_2Y","name":"円OIS 2年","bucket":"2Y","factor":"RATE_QUOTE","quote_key":"JPY-CARRY-OIS-2Y","mode":"ABSOLUTE","shift":"0.6","input_unit":"RATE_DECIMAL","display_width":"6000","display_unit":"BP","difference":"CENTRAL_PER_UNIT","denominator_unit":"BP","rebuild":"DEPENDENTS"}
  ]
}
```

- itemsは空でない配列。item_idは版内一意の空白でない文字列。感応度の1項目は1因子・1バケット・1出力、シナリオの1項目はshocks内の操作全体で1出力。seqは配列順に1から連番。空のshocksだけでも有効。nameと感応度のbucketは空白不可。定義版IDとitem_idの組で識別し、同じ名前やテナーの別項目を合算しない。
- 公開時に同じ参照版の公開BUILDと因子を検証する。quote_keyはそのBUILDで校正又はモデルに用いる一意な入力を指す。独立QA・公式清算値・Fixingは操作不可。因子の通貨、担保、指数・テナー、対象構成、用途と親子関係を解決して返す。バケットの名称から対象銘柄を検索しない。実装単位7の金利はクォート操作で、ノード操作・Vegaを指定すると422。
- modeはABSOLUTE／RELATIVE。shiftと感応度のdisplay_widthは既存の有限ASCII十進文字列。感応度では正を要求する。RELATIVEはinput_unit=RATIO、感応度のdisplay_unit=PERCENT、display_width=shift×100。ABSOLUTEの金利はRATE_DECIMAL、BP表示がshift×10,000、FXはペア価格単位でshiftと同値。表示幅の不一致、未知項目、適用不能な組合せは422 INVALID_SETTINGとrules内の項目パス。シナリオは符号付き幅を許し、display_width・display_unitを要求に含めない。
- 感応度のdifferenceはFORWARD_AMOUNT（denominator_unitなし）、FORWARD_PER_UNIT、CENTRAL_PER_UNIT。後二者は金利ならBP、FXならペア価格単位のdenominator_unitが必須。結果unitは金額なら通貨、単位当たりなら例としてJPY/bp、JPY/(JPY/USD)。分母0は実行時にINVALID_DENOMINATOR、非有限値はNON_FINITE_RESULT。正のDF等の成否は公開・確認時に推測しない。

| factor | 追加する対象と許す操作 |
|---|---|
| RATE_QUOTE | quote_keyを指定。OIS・預金・FRA・ベーシス・Z等の年率、DEPENDENTS。シナリオ・感応度とも使用可 |
| FX_SPOT | pairで対象と向きを指定。FIXED_CURVESは3通貨でfixed_pairを必須とし、逆表記を同じ辺と見て対象と異なる1辺を指定する。対象と固定辺で全通貨を結べること。quote_keyは送らず、ハブ入力と各向きを解決する。2通貨なら固定辺なし。シナリオのDEPENDENTSだけは代わりにハブの原表記のpairと直接のquote_keyを要求し、fixed_pairは不可。ABSOLUTEのUSD/JPYはinput_unit=JPY/USD |
| MODEL_PARAMETER | シナリオのみ。quote_keyは先物モデルのa又はσ、DEPENDENTS。ABSOLUTEのinput_unitは順に1/year、rate/sqrt_year。変更後のa≤0又はσ<0は市場準備の失敗 |

**条件と起動。** 次はR-Cで両項目を選ぶconfirmSensitivityの要求。confirmScenarioはdefinition_idをシナリオ版に替え、例えばitem_idsにUP_BOTHだけを渡す。

```json
{
  "scope":{"book_key":"RISK-JPY"},
  "common":{"ref_id":"00000000-0000-4000-8000-000000000070","ref_as_of":"2025-04-15T16:00:00+09:00","pricing_setting_id":"00000000-0000-4000-8000-000000000072","execution_setting_id":"00000000-0000-4000-8000-000000000073","report_ccy":"JPY"},
  "base":{"valuation_date":"2025-04-15","trade_as_of":"2025-04-15T16:00:00+09:00","trade_record_cutoff":"2025-04-15T16:00:00+09:00","market":{"mode":"LATEST","scope":"RISK_JPY_BOND"},"market_cutoff":"2025-04-15T16:00:00+09:00","fixing_cutoff":"2025-04-15T16:00:00+09:00"},
  "definition_id":"00000000-0000-4000-8000-000000000074",
  "item_ids":["OIS_1Y","OIS_2Y"]
}
```

| 操作 | 契約 |
|---|---|
| 確認の検証 | [日次PLの入力](#取引改訂と日次plの入出力)のscope・common・baseだけを使い、取引は基準側で抽出する。definition_idは計測種別に対応する公開設定ID、基準市場のBUILD版に一致させる。定義版のref_idはBUILDの登録参照版。評価用参照版との互換性は通常PVと同じ。item_idsは省略で全項目、指定時は空・重複・版外を禁止し定義順に解決する。違反は422 INVALID_SETTING（definition_id又はitem_ids）。対象0件はNO_ELIGIBLE_TRADE。対象因子に必要な構成・入力が基準市場で未採用なら422 MISSING_QUOTEとitem_id、quote_key。固定FXに必要なハブ入力欠落も同じ扱い。いずれも条件を作らない |
| 確認200・getContext | kind=SCENARIO／SENSITIVITY、context_id、requested、resolved_at、共通版・基準の解決結果、definition_id、items[]、warnings[]、submitted_job_id。各項目は公開規則と解決した対象、採用入力の版・原行、directions[]と変更予定構成を含む。BASEは共通で表示する。countsはtrades、items、target、unit、markets（BASEを含む予定数）。基準PVの不足は取引と影響項目を警告に固定する。基準市場・各構成の生成試行・構築用集合・生成版・評価版を表示し、取引別の評価用集合と区別する |
| 受付と再実行 | 確認はX-Operation-Id、起動とreplayJobはIdempotency-Key。新規確認では解決時刻に生存するEVALワーカーのlogic_idを重複なく数える。0版はNO_EVAL_WORKER、複数版はRISK対応の有無にかかわらずAMBIGUOUS_EVAL_LOGIC、1版でRISK非対応ならEVAL_LOGIC_UNAVAILABLE。いずれも422で条件を作らない。RISK対応の1版なら複数台でもよい。使用済み・別目的・市場停止・版変更と再送はPLと同じ。利用終了前に確認した定義は起動可。再実行は元の条件、指定項目、警告、元版ワーカーで方向別市場を再作成する。基準のロック市場・定義・実績は再選択しない |
| 進捗 | getJobではmarket_progressのplanned、ready、failedと、処理済み出力単位数を分ける。市場共有数や方向数をcoverageに含めない。listRunsはEVALUATIONで市場・評価日・対象の検索はBASEを使う。計測種別違いの結果URLは422 JOB_KIND_MISMATCH |

**結果の照会。** [集計と失敗の規約](#結果の集計と失敗診断)に従う。結果にはkind、definition_id、計測種別と確定元の `attempt_id` を必ず含める。全成功・部分成功（OFFICIAL）はpublished_attempt_id、全単位失敗（UNIT_ERRORS）はfailed_attempt_id、取消・拒否・基盤失敗（NO_RESULT）は試行履歴の有無にかかわらずnullを返す。

`items[]` はOFFICIAL・UNIT_ERRORSとも項目の定義順、trade_id昇順、同一単位内は `risk_unit_currency.seq` 昇順とする。通常PVと同じく単一通貨はcf_ccy、FXはBASE→QUOTEの順で、解約精算通貨が未登録なら末尾に追加する。各行は単位ID、取引・条件版、item_id、result_ccy、unit、status、base_value、valuations[]、denominator、value、diagnosticを持つ。金額差のdenominatorはnull、シナリオのbucketはnull。成功時の方向はSCENARIO、UP、又はUP・DOWN。各方向と基準の根拠には試行内のrisk_market_idと評価額、参照した構成IDを付ける。FXの未決済分は各側のS・F・S₀と価格検証差、先物の最終清算前は調整後理論価格・枚数・乗数・価格差による金額を表示する。決済済みFXの照会不要なレート、FINAL後の理論価格はnull。単位失敗時は分母もnull、途中値を出さない。

単位別の結果・基準額・評価額・計算に使った分母は丸め前のJSON数値。definition_idとitem_idから定義の十進文字列・表示幅・分母単位を参照できる。R-Cで成功する1Yの明細抜粋は次の通り。方向の順は基準、SCENARIO又はUP、DOWN。複数原因はこの順、同じ方向なら操作順、原因コード、対象キーの順に並べ、先頭の失敗を代表にする。

```json
{
  "item_id":"OIS_1Y","result_ccy":"JPY","bucket":"1Y","unit":"JPY/bp","status":"SUCCESS",
  "base_value":1020000,"valuations":[
    {"direction":"UP","risk_market_id":"00000000-0000-4000-8000-000000000075","value":1016250},
    {"direction":"DOWN","risk_market_id":"00000000-0000-4000-8000-000000000076","value":1035000}
  ],"denominator":12000,"value":-1.5625,"diagnostic":null
}
```

報告明細はunit_idとitem_id、基準・方向ごとの換算合計と寄与（原通貨、額、ZERO／IDENTITY／MARKET_SPOT、相場、向き、受渡日、使用市場）、分母、unit、valueを含む。換算不能はvalue=nullと方向・不足ペアを返す。シナリオの集計キーscenario_item_idはitem_idと同じ。報告通貨を選ばなければ報告行と両件数は空・0のまま。

**市場準備の失敗。** SHOCK_BUILD_FAILEDの `diagnostic.causes[]` では、感応度のshiftはdisplay_widthに方向の符号（UPは正、DOWNは負）を付けた十進文字列、shift_unitはdisplay_unitとする。シナリオでは原因となった操作のseqを示し、その操作の符号付きshiftとinput_unitをそのままshiftとshift_unitに返す。例えばR-Dの正のσに相対変化−110%を適用して負になった場合の診断は `{"direction":"SCENARIO","seq":1,"shift":"-1.1","shift_unit":"RATIO","reason":"INVALID_MODEL_PARAMETER"}` となる（抜粋）。

getScenarioResults・getSensitivityResultsのmarkets[]は確定試行の市場を1件ずつ、BASE、項目、方向順に返す。基準市場IDと試行内IDを区別し、操作順、変更前後の正規化値・単位・採用版、構成ごとの流用元／再計算ID、検証結果、失敗理由を示す。失敗単位からも原因を追える。公開する評価額は成功単位だけで、失敗方向の途中ノードや片側だけ成功した評価額はgetAttemptDiagnosticsで照会する。NO_RESULTのmarketsは空。

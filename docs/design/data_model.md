# データモデルと履歴

結果行 `(J1, T1, JPY)` から、償還CF、取引版V1、ロック済み市場M1、その基準カーブと発行体スプレッドの採用CSV行までたどれる構造とする。市場訂正後のJ2と元条件によるJ3も同じ表に別の実行として記録する。以下はPostgreSQLの論理スキーマである。段階1で使う関係と、後続商品のために段階1で決めるキーを示す。[受入条件](acceptance.md)・[業務モデル](overview.md)・[市場構築と商品評価](valuation.md)

## ER図

最初の図は1回のPVから見た入力と市場の来歴を示す。市場は同じ構築物を複数のスナップショットから参照できる。構築物自身は作成時の試行・入力を保持する。

```mermaid
erDiagram
    TRADE ||--o{ TRADE_VERSION : has
    REF_VERSION o|--o{ TRADE_VERSION : validates_at_commit
    TRADE_VERSION ||--o{ CONTRACT_EVENT : defines
    TRADE_VERSION ||--o{ TRADE_SNAPSHOT_MEMBER : selected_as
    TRADE_SNAPSHOT ||--o{ TRADE_SNAPSHOT_MEMBER : contains
    TRADE_SNAPSHOT ||--o{ CONTEXT_SIDE : fixes_trades
    FIXING_SNAPSHOT ||--o{ CONTEXT_SIDE : fixes_fixings
    MARKET_SNAPSHOT ||--o{ CONTEXT_SIDE : fixes_market
    CALC_CONTEXT ||--|{ CONTEXT_SIDE : contains
    SETTING_VERSION ||--o{ CALC_CONTEXT : prices_or_executes
    REF_VERSION ||--o{ CALC_CONTEXT : resolves_terms
    LOGIC_VERSION ||--o{ CALC_CONTEXT : values_with
    CALC_CONTEXT ||--o{ JOB : used_by
    JOB ||--o{ JOB_ATTEMPT : attempted_as
    JOB_ATTEMPT ||--o{ ATTEMPT_UNIT_STAGING : stages
    ATTEMPT_UNIT_STAGING ||--o{ ATTEMPT_CURRENCY_STAGING : requires
    ATTEMPT_UNIT_STAGING ||--o{ ATTEMPT_PV_STAGING : stages_currency
    ATTEMPT_PV_STAGING ||--o{ ATTEMPT_CF_STAGING : stages_payment
    ATTEMPT_PV_STAGING ||--o| ATTEMPT_BOND_PRICE_STAGING : stages_price
    JOB_ATTEMPT ||--o{ JOB_UNIT_ERROR : records_final_errors
    JOB ||--o{ PV_RESULT : publishes
    MARKET_SNAPSHOT ||--o{ MARKET_COMPONENT : selects
    ARTIFACT o|--o{ MARKET_COMPONENT : supplies
    MARKET_SNAPSHOT ||--o{ BUILD_ATTEMPT : built_in
    BUILD_ATTEMPT ||--o{ ARTIFACT : produces
    LOGIC_VERSION ||--o{ BUILD_ATTEMPT : built_with
    FIXING_SNAPSHOT ||--o{ BUILD_ATTEMPT : fixes_fixings
    ARTIFACT ||--o{ ARTIFACT_INPUT : consumes_quote
    QUOTE_VERSION ||--o{ ARTIFACT_INPUT : supplies_quote
    IMPORT_ROW ||--o| QUOTE_VERSION : normalized_as
    MARKET_SNAPSHOT ||--o{ QA_RUN : checked_in
```

次の図のPL・シナリオ・感応度・報告換算は段階2以降で使う。左側の成功判定1件から右側の原通貨行が複数生じる。キーの列順と条件は「CF・結果とカバレッジ」に示す。

```mermaid
erDiagram
    JOB ||--o{ OUTPUT_UNIT : counts
    OUTPUT_UNIT ||--o{ UNIT_CURRENCY : requires
    OUTPUT_UNIT ||--o{ PV_RESULT : valued_in
    OUTPUT_UNIT ||--o{ PL_RESULT : explains_pl_in
    OUTPUT_UNIT ||--o{ SCENARIO_RESULT : shocked_in
    OUTPUT_UNIT ||--o{ SENSITIVITY_RESULT : bumped_in
    OUTPUT_UNIT ||--o| REPORT_RESULT : converted_total
    CONTRACT_EVENT ||--o{ EVENT_PAYMENT : pays
    EVENT_PAYMENT ||--o{ PV_CF : discounted_as
    PV_RESULT ||--o{ PV_CF : backed_by
    EVENT_PAYMENT ||--o{ PERIOD_CF : booked_as
    PL_RESULT ||--o{ PERIOD_CF : includes
```

## キー・型・保存規約

- 以下の `PK` は主キー、`UQ` は一意制約、矢印は外部キー（FK）を示す。業務IDと版IDは別の列とし、生成IDとそのFKにはPostgreSQLのネイティブ `uuid` 型を使う。同率の市場版はこの16バイトの型の順序で比較し、照合順序に依存しない。本文の短いIDは試験用の別名。親を持つ版には `UQ(親ID, 版ID)` も設け、前版・明細・採用版が同じ親に属することを複合FKで保証する。履歴の参照先は削除制限とする。
- 日付は `date`、発効・観測・公表・記録・ロック・実行時刻は `timestamptz`、接続の時刻基準はUTC。範囲は有効時間 `[from,to)`、記録締切は同時刻を含む。受払日やカレンダー収録日には暦日を使う。金額・レート・Fixingの原入力は原表記・単位と有限な `numeric`、ノード・モデル値・残差・PVは丸め前の有限な `double precision`。両型でNaN・正負の無限大を明示的に拒否する。失敗値はSQL NULLと診断で記録する。
- 検索・FK・単位・金額・版は列又は子表に置く。可変な入力指定の写し、正規化した通信要求、診断の補足だけにスキーマ版付き `jsonb` を使い、書込時に検証する。照会・索引は下記の型付き列を使う。採用集合、曲線点、結果行は個別に検索可能とする。

## 参照データ・設定・実行物

| 関係・キー | 主要列・制約 |
|---|---|
| `ref_version`（PK `ref_id`） | セット業務ID、版番号、前版、状態、発効開始・終了、記録・公開時刻、理由。セット内で版番号は一意。通貨・指数・テナー・ブック・発行体・市場範囲の明細は `(ref_id, 業務キー)` で一意。R1の市場範囲は `JPY_SYN`。取引の通貨や市場範囲の業務キーは、使用する公開セットの構成員かを登録・解決時に照合する |
| `calendar`、`calendar_day_rule`、`schedule_rule` | カレンダーはPK `(ref_id, calendar_key)`、収録両端・週末規則・公表済み／規則生成の区間・取得日・出所・利用条件。休日例外はカレンダー内の日付で一意。用途別規約に日数方式、営業日調整、カレンダーFK、観測シフト・支払遅延を持つ。R1は2020-01-01〜2065-12-31の合成規則 |
| `setting_version`（PK `setting_id`） | 種別、業務ID、版番号、同種同業務の前版、状態、有効期間・記録時刻・公開時刻・理由。`UQ(種別, 業務ID, 版番号)`。構築、価格計算、実行、シナリオ、感応度、プリセット、ポートフォリオの各型を区別し、参照元では種別付きFK又は対応する型別子表へのFKを使う |
| `build_rule`、`build_instrument`、`qa_rule`、`pricing_rule`、`execution_rule` | B1に必要な構成キー・依存、採用クォートキー・許容単位、OIS開始／終了・脚・日程規約、log DF補間・外挿禁止、Zスプレッド方式、残差単位・閾値を置く。P1に対応商品、価格用受渡日、信用適用方式とEx-CF、E1に報告通貨・換算時点・方向・集計単位を置く。規則行は親設定版内のキーで一意 |
| `logic_version`（PK `logic_id`） | セマンティック版、完全なGit SHA、dirtyフラグ、依存ロックと配布実行物の各SHA-256、両保管物の識別子。版情報と両ハッシュの組が一意。構築試行と評価コンテキストが各自の使用版を参照し、評価試行には起動時の実測版も残す |

## 取引とFixingの時点

| 関係・キー | 主要列・制約 |
|---|---|
| `trade`（PK `trade_id`）、`trade_version`（PK `trade_version_id`） | 取引ごとの連番、前版、商品、売買、ブック、契約状態、版状態、改訂対象の有効開始・終了、記録・コミット時刻・理由。`UQ(trade_id, version_no)`。商品条件の子表 `discount_bond` は取引版をPK/FKとし、発行体・名目・償還額・購入代金・通貨・約定／受渡／償還日・日程規約を持つ。コミット時に正の名目・日付順・必須条件を検証。取引先・ネッティングセット・CSAの業務IDは任意、それぞれ設定時に関連先を参照する |
| `trade_effective_slice`（PK `(record_version_id, valid_from)`） | 同一取引の記録版が公表した**有効日程全体**。区間の終端 `valid_to`、該当区間の条件 `terms_version_id` を持ち、両方の版を同じtrade_idへ複合FKで結ぶ。記録版内の有効範囲は重複禁止（時刻範囲の排他制約）。各改訂で変更対象だけを置換し、前後の区間を元の条件版のまま引き継ぐ |
| `contract_event`、`event_payment` | イベントのPKは `(trade_version_id, event_key)`、受払はこれに `payment_no` を加えたPK。種別、調整前日、通貨、絶対額・方向又は算定規約を記録する。訂正後も同じ経済的受払に同一の `(trade_id, event_key, payment_no)` を継承し、新たな受払には新キーを付ける。V1のBUY_SETTLEとREDEEMは各1受払。コミット時にdiscount_bondの条件から生成し、評価は保存した受払条件と固定した日程規約を使う |
| `trade_snapshot` と `trade_snapshot_member` | ヘッダPK `trade_set_id`、構成員PK `(trade_set_id,trade_id)`。解決した記録版と条件版に同一取引のFK。条件版が結果に表示する取引版。スナップショット確定後は構成を固定する |
| `fixing_version` | PK `fixing_version_id`。指数・テナー（翌日物も明示）・観測対象日を業務キーとし、版番号を加えて一意。前版、値・単位・出所、記録・公表・確定時刻、状態。CSV入力は取込原行を参照する。訂正時は同じ業務キーをロックして新版を確定し、旧版の内容・確定時刻を保持する |
| `fixing_snapshot`、`fixing_member` | PK `fixing_set_id`、構成員PK `(fixing_set_id, Fixing業務キー)`。構成員の業務キーと採用版を複合FKで照合する。締切までに公表・確定済みの候補から該当キーの最新確定版（同時は版番号順）を選び固定する。構築の締切と評価の締切は各使用箇所に保存する。段階1の構築用FB0・評価用F0はともにヘッダあり、構成員0行 |

DRAFTでは償還額など未入力の契約条件にNULLを許す。プレビューとコミットで必須条件を検証し、コミット時に登録検証と契約日程の確認に使った公開済みの `ref_version.ref_id` を `trade_version.ref_id`（FK）へ固定する。契約の詳細画面はこの版で当時の日程を再現する。評価日程については、保存した契約条件と `calc_context.ref_id` で使用規約を特定する。新しいR2を公開した後も、V1の登録根拠と元ジョブC1の評価根拠はそれぞれR1を指す。

`version_state` は4種の列挙値に制限し `NOT NULL` とする。取引版には次の制約を設ける。

```sql
CHECK (
    (version_state IN ('COMMITTED', 'SUPERSEDED') AND committed_at IS NOT NULL AND ref_id IS NOT NULL)
 OR (version_state IN ('DRAFT', 'DISCARDED') AND committed_at IS NULL)
)
```

**履歴照会例**。取引ごとに記録締切で記録版を一つ決め、その版の日程の中から業務時点に対応する条件版を選ぶ。条件版の契約状態が `CANCELLED` なら新規解決の対象外とする。合意解約は終了日と精算イベントを持つ条件改訂として扱い、残存する精算受払を保持する。次はT1のみを照会する例である。

```sql
WITH known AS (
    SELECT trade_version_id
    FROM trade_version
    WHERE trade_id = :trade_id AND committed_at <= :record_cutoff
    ORDER BY committed_at DESC, version_no DESC
    LIMIT 1
)
SELECT v.trade_id, v.trade_version_id, v.contract_state, v.ref_id
FROM known k
JOIN trade_effective_slice s ON s.record_version_id = k.trade_version_id
JOIN trade_version v ON v.trade_version_id = s.terms_version_id
WHERE s.valid_from <= :business_at
  AND (s.valid_to IS NULL OR :business_at < s.valid_to)
```

V1は04-10に発効・コミット。別の履歴試験で04-10発効のV2を04-16にコミットすると、業務時点が04-15でも、記録締切04-15ならV1、04-16のコミット以後ならV2を返す。現在の版状態が `SUPERSEDED` のV1も当時の候補になる。後続版のコミットはtrade親行をロックし、想定前版を照合した上で、旧版の状態、新版のコミット時刻、全区間と監査を同時確定する。下書き・破棄版の `committed_at` はNULLである。[業務モデルの時系列](overview.md#市場訂正と再実行の時系列)

## 取込・市場構築・ロック

| 関係・キー | 主要列・制約 |
|---|---|
| `import_batch`、`import_row`、`import_error` | 取込ごとに新ID、市場日、元ファイル名・出所、B1のFK、原本（`bytea`）、依頼／開始／終了・状態・件数・終了理由。現行試行ID・取得時に加算する試行番号・リース期限を保持する。行PK `(import_id,row_no)` にUTF-8の原行・原表記・単位を置く。行エラーは同じ行と列・コード・理由へ結ぶ |
| `quote_version`、`quote_decision` | 各有効行からPK `quote_version_id`、業務 `quote_key`、原行FK（一意）、十進正規化値・単位・観測日時・情報源を生成。判断はPK `decision_id` ごとに採用／除外、版・理由・時刻を追記。正常行の初回採用では理由を空文字列で保存できる。採用済みの履歴は後の判断後も参照可能 |
| `market_snapshot`、`market_quote`、`market_stop` | PK `market_id`、市場範囲・市場日、採用最終観測時点、構築用締切、B1・R1・指定構築logic_id、親市場ID、状態・内容の改訂番号 `revision`、作成／ロック時刻。`market_quote` はPK `(market_id,quote_key)`、選択版・その版を採用したdecision_idと流用元を参照。停止記録はPK/FK `market_id`、停止時刻、理由、任意の後継市場FK。複製元・後継には別IDを要求する |
| `market_component` | PK `(market_id,component_key)`、構築対象・状態・採用artifact_id（未構築時NULL）。構成キーは種別付き。割引は（CF通貨,担保通貨）、信用調整は（発行体,CF通貨,担保通貨,方式）、予測は（指数,テナー）。キーの型別に必須列と一意制約を持つ |
| `build_attempt`、`artifact`、`curve_node`、`issuer_spread` | 試行PK `build_attempt_id` に下書き市場・開始時revision、B1・R1・構築用Fixing集合と締切、実際のlogic_id、開始／終了・状態・反復等を記録。`artifact` はPK `artifact_id`、構成キー・作成試行FK、原点と適用区間。ノードはPK `(artifact_id,node_date)`、有限な基準DF、補間規約。信用構成はPK/FK `artifact_id` に年率s・方式を持ち、基準カーブ版は依存関係で固定する |
| `artifact_input`、`artifact_dependency` | 前者のPK `(artifact_id,quote_key)` に `quote_version_id`、後者のPK `(artifact_id,role,parent_artifact_id)` に参照先の構築物を記録。依存先は作成済みの版で循環を禁止する。信用構成からZクォート版と役割BASEの基準構築物を、基準構築物からOISクォート版をたどる |
| `qa_run`、`qa_check`、`warning_ack` | QA試行PK `qa_id` に市場・revision・B1・対象構成とそのartifact_id（集合は子行）を固定。チェックPK `(qa_id,check_no)` に対象、入力値・モデル値・符号付き残差・単位・閾値、重み（必須／警告）、合否・診断。警告確認は対象チェックへのFKと主体・理由・時刻。ロック時にmarket_snapshotへ合格した現在のqa_idを紐付ける |

**市場のトランザクション境界**

取込の完了と回収は、同じ取込親行をロックした後のDB時計でRUNNING・現行試行ID・リース期限を照合する。期限内の完了時に原行・クォート版・行エラー・件数・終端状態を一括保存する。失効時は現行ID・期限を解除し、試行ID・番号・理由を監査に記録する。初回を含む3回のうち1・2回目は同じ取込をQUEUEDへ戻し、3回目はFAILED・`IMPORT_LEASE_EXPIRED`・終了時刻を同時確定する。失効した試行からの行は0件で、原本は再取得できる。

1. 採否はクォート版をロックして判断履歴に追記する。下書き作成・差替えで新たに選ぶ判断は、対象クォート版を一定のID順にロックして現行の採用判断と照合する。下書きの採用行・設定を変更する操作は市場親行を先にロックし、状態と画面で読んだrevisionを照合する。改訂番号を進め、依存グラフに沿って対象を要再構築、QAを要再確認にする。終了済みの試行・QAは過去履歴として残す。段階2では差替え後の日程と現在の構築用Fixing集合を同じトランザクションで照合し、再解決が必要な構成を改訂番号に結び付ける。再解決では同じ市場親行のロック下で集合への参照と構成・QAの有効性を更新する。試行開始時の入力集合（採用版・構成・依存版・構築用Fixing集合）は試行の子行に固定する。構築物を流用する場合も、対象の市場日・構成・入力集合・B1・R1・使用Fixing・構築ロジック版の一致を確認する。
2. 構築開始は同じ市場親行をロックし、試行・初回のリース期限・`market_snapshot.current_build_attempt_id`・`BUILDING` を一括確定する。親の現行試行は `(market_id, current_build_attempt_id)` の複合FKでその市場の試行を指す。ワーカーは `build_attempt.heartbeat_at` と `lease_expires_at` を更新する。更新・完了とも親を先にロックし、その後のDB時計で「BUILDING・同一試行ID・開始時と同じrevision・期限内」を確認する。完了時は構築物と診断を登録し現行試行IDを解除する。失敗は `BUILD_FAILED`、必須構成に残作業がある部分成功は `DRAFT`、全て揃えば `QA_PENDING`。必須QA不合格は `QA_FAILED`。
3. ロックは同じ市場親行をロックし、現在の採用版集合・設定・構築物の依存版／試行・QA対象・許容警告を突き合わせ、`LOCKED`・ロック時刻・qa_id・監査を同時確定する。ロック後は親内容と子の採用行・ノード・QAを固定する。市場・子表の更新経路で親状態を検証し、共有する構築物は作成後追記専用とする。利用停止はmarket_stopへの追記。M2は新規下書きとして別の市場行を持ち、元の採用行と再利用した構築物の出所を保持する。
4. 最新の新規選択は同一市場範囲で `LOCKED`、停止記録なし、市場日≦評価日、最終採用観測時点・ロック時点≦市場情報締切を満たす行から、市場日・最終採用観測時点・ロック時点・market_idの降順で1件取る。現在の停止有無は受付時にも同じ親行のロック下で検証する。[受入ケースA02–A04・A09](acceptance.md#段階1の受入ケース)

APIの起動時と稼働中の定期回収処理が、構築ワーカー停止中も期限切れの `BUILDING` を処理する。市場親行ロック取得後に状態・試行ID・revisionと `lease_expires_at < 判定時刻` を再確認し、試行に `BUILD_LEASE_EXPIRED`・終了時刻、実行中の対象構成に失敗、市場に `BUILD_FAILED`・現行試行ID解除を同時記録する。旧試行の遅延書込みは回収前でも期限条件で拒否する。利用者は構築失敗・QA待ち・QA失敗から `DRAFT` に戻し、新しい試行IDで再構築できる。これら3状態と下書きからは理由付きで `DISCARDED` にできる。

## コンテキスト・ジョブ・試行

| 関係・キー | 主要列・制約 |
|---|---|
| `calc_context`（PK `context_id`） | 計測種別・目的、元の動的指定、解決時刻、参照データ基準時点・ref_id、価格・実行設定版、評価版 `eval_logic_id`、報告通貨（任意）。利用時はシナリオ／感応度定義版、プリセット・ポートフォリオの元版も参照する。確認は整合した読み取りスナップショットで全体を解決し、子行と一括保存、失敗時は全体をロールバック |
| `context_side`、`context_trade` | 側のPK `(context_id,side)`。評価日、取引基準時点・記録締切、trade_set_id、市場情報締切・market_id、Fixing利用可能時点・fixing_set_id。PVはBASEが1行、PLはBASE・COMPAREの2行。取引ごとの確定担保通貨は `(context_id,side,trade_id)` に保存し、側のtrade_set_idと構成員に複合FK。割引に使用する通貨・CSAと報告通貨を個別に記録する |
| `job`（PK `job_id`） | context_id、操作種別、依頼キー、正規化要求、元ジョブFK（再実行時必須）、状態、受付結果・理由、依頼／開始／終了時刻、現行試行ID・公開試行ID、進捗、対象・成功・失敗件数。`UQ(操作種別,依頼キー)`。新規起動に限るcontext_idの部分一意索引で単回使用を保証する。再実行は元コンテキストへの複数の参照を許す |
| `job_attempt`、`worker_runtime` | 試行PK `attempt_id`、job_id、試行番号（同一ジョブ内で一意）、ワーカーの起動ID、実測logic_id、実行物・依存ロックの照合結果、開始・終了・ハートビート・リース期限、終了理由。`(job_id,attempt_id)` に対するFKで現行／公開試行の所属を検証。稼働登録はプロセス起動ごとのID、用途、実測版・両ハッシュ、`last_seen_at`、停止時刻 `stopped_at` を持つ |
| `audit_event` と対象別の履歴 | 操作ID・主体（本人／スクリプト／ワーカー）・記録時刻・操作・旧状態／新状態・理由。対象版／市場／ジョブ／試行との対応は型別FKで保持し、状態変更と同じコミットで追記する。取込・構築試行と評価ジョブは固有の状態を持ち、ジョブ一覧では処理種別と元IDを表示する |

HTTPの作成・更新で複数の監査行を残す場合、同じ操作IDの下でイベント連番を付ける。評価起動・再実行はjobの依頼キーで照合する。他の書込みは操作IDで一意な受付記録に、操作・対象・正規化要求のハッシュ・確定応答を保存し、監査行、業務更新と同時にコミットする。CSVの場合は照合対象に原本のハッシュも含む。[HTTPと型の共通契約](execution_api.md#httpと型の共通契約)

### 稼働評価版の選択

生存判定・リースにはDBの時計を使う。段階1の運用初期値は生存通知10秒間隔、生存TTL 30秒、評価・構築・取込試行のリース60秒（10秒間隔で更新）、APIの回収間隔10秒。有効期限ちょうどまで有効、超過で失効とする。生存通知はアイドル中も送る。試行のリースはその試行の更新時だけ延長する。停止登録済みの起動IDへの通知は拒否する。

| 操作 | 対象ワーカーと判定 | 不成立時 |
|---|---|---|
| 新規条件確認・新規起動 | 用途が評価、`stopped_at IS NULL` かつ `last_seen_at + TTL >= 判定時刻` の稼働登録を使う。全台の実測版・両ハッシュが版記録と照合でき、組が1種類なら、その版を確認時に固定する。起動時は同じ規則でC1の評価版と照合する | 0台、照合不能、異なる版の混在は理由を区別する。確認は422でコンテキスト・ジョブ0件。未使用C1の起動は版の変更も含め409・拒否ジョブ1件 |
| 同一条件再実行 | 元ジョブが下記の対象状態で、元評価版・両ハッシュと一致する生存中の評価ワーカーが1台以上なら受付可能。他版との併存時も元版のワーカーが担当する | 元状態が対象外なら409・追加ジョブ0件。対象状態で一致0台は旧ジョブの参照と理由を表示。直接起動は409・拒否ジョブ1件 |
| 待機ジョブの取得 | 自身が生存中で両ハッシュを照合済みの評価ワーカーだけが `job.status = 'QUEUED'` かつ `calc_context.eval_logic_id = 自身のlogic_id` の行を `FOR UPDATE OF job SKIP LOCKED` で取得する。試行開始直前にも元版・両ハッシュを照合する | 一致ワーカー不在の間は `QUEUED` で待機し、理由を表示。利用者の取消又は一致版の復帰で進む |

### 受付・取消・試行の排他

- 最初に操作・依頼キーと全パラメータの正規化値を照合する。既存の同一要求は既存ジョブ、新しい内容とのキー競合・別キーでの確認済み条件再使用は409で新行0件。新規起動はコンテキスト・選択市場の行をロックし、利用可否・評価用稼働版を再検証する。キー、コンテキスト消費、ジョブ・遷移履歴を同一トランザクションで確定する。同時挿入で一意制約に当たった側は短い取引をやり直し、確定したキーと要求を再照合する。
- 新規PVは使用可能ならキューへ進め、受付時の市場停止・ロジック不一致なら `REJECTED` と理由を記録し、試行・結果は0件。別キーの同一条件再実行は元ジョブ行をロックし、`COMPLETED, COMPLETED_WITH_ERRORS, FAILED, CANCELLED` のいずれかであることを最初に検証する。REJECTED・非終端なら `SOURCE_JOB_NOT_REPLAYABLE`（409、job_idはnull）で新規行を作らない。対象なら元C1の入力で評価用L1と両ハッシュを照合する。市場M1の停止記録を表示し、一致版でJ3を受付、不一致なら拒否ジョブ1件を記録する。[起動と再送の判定](overview.md#起動と再送の判定)
- 取得時に試行IDとリース期限（NOT NULL）を割り当てて `RUNNING` を確定する。試行の生存通知・中間書込み・完了は同じ親ジョブ行を排他ロックし、取得**後**に `clock_timestamp()` を一度読んで判定する。トランザクション開始からロック待ちの間に期限を越えた試行も失効となる。対象試行を `(job_id, current_attempt_id)` で結合し、次の4条件が揃った場合にだけ計算値を保存できる。

```sql
job.status = 'RUNNING'
AND job.current_attempt_id = :attempt_id
AND job.published_attempt_id IS NULL
AND job_attempt.lease_expires_at >= :checked_at
```

| 親行ロック下で確認した状態 | その場で確定する操作 |
|---|---|
| `QUEUED`・現行試行なしで取消 | APIが同じトランザクションで `QUEUED → CANCEL_REQUESTED → CANCELLED` の2遷移を監査に記録する。新規試行0件・正式結果0件。再試行待ちなら過去の失効試行を保持する |
| `RUNNING` で取消が先 | APIが `CANCEL_REQUESTED` を確定。現行・期限内のワーカーは次の通知・中間書込み・完了時に計算を止め、試行の取消終了・`CANCELLED` を一括確定する。この経路で正式表への書込み・リース延長は0件 |
| `CANCEL_REQUESTED` でリース失効 | 定期回収が親ロック後に状態・現行ID・期限を再確認して `CANCELLED` を確定。新試行は0件。旧ワーカーによる終端更新も拒否する |
| `RUNNING` でリース失効 | 回収は親ロック取得後の状態・現行ID・期限を再確認し、現行試行に終了理由 `LEASE_EXPIRED` と終了時刻を記録、`current_attempt_id=NULL` とする。同じコミットで計3回の上限未満なら `RUNNING → QUEUED`、3回目なら基盤障害の `FAILED` を確定し遷移を監査する。回収では新試行を作らず、一致版のワーカーによる次の取得又は待機中の取消に進む |
| 完了公開が先に確定し、後から取消 | APIは確定済みの終端状態・公開試行IDを返す。再度の完了通知も既存の結果を保持する |

### 試行別の明細と終端時の公開

| 関係 | キーと内容 |
|---|---|
| `attempt_unit_staging`、`attempt_currency_staging` | PKは `(job_id,attempt_id,unit_id)` と同キー＋結果通貨。試行の複合FK、対象取引、必要な通貨、計算状態・診断を保持する |
| `attempt_pv_staging`、`attempt_cf_staging`、`attempt_bond_price_staging` | 各正式表のPKにattempt_idを加える。PVは同じ試行の単位・通貨に、CF・債券価格は同じ試行のPVに複合FKで結ぶ。未完了チャンク・失効した試行も試行IDで識別する |
| `job_unit_error` | 段階1では全出力単位の計算失敗が確定した場合の診断。段階1のPKは `(job_id,trade_id,result_ccy)`。unit_id、確定元attempt_id（ジョブとの複合FK）、コード・原因を保存する。明細APIはこの表から通貨と `pv: null` を返す |

完了時は上記4条件を検証し、`(job_id, 現行のattempt_id)` でステージングを絞る。コンテキストから求めた対象単位・必要通貨が全て成功又は診断付き失敗に確定したことを照合する。明細・件数・試行終了・終端状態は一つのトランザクションで確定する。`job.status` はNOT NULLとし、`CHECK ((status IN ('COMPLETED', 'COMPLETED_WITH_ERRORS')) = (published_attempt_id IS NOT NULL))` で公開済み状態と公開試行IDの対応を保証する。`FAILED` にはジョブの終了理由として全件計算失敗か基盤障害かも記録する。

| 終端状態・理由 | 正式結果・診断の保存と参照 |
|---|---|
| `COMPLETED`／`COMPLETED_WITH_ERRORS` | 当該試行の単位・必要通貨・PV・CF・債券価格を正式表へ一括反映する。失敗単位は状態とコード、失敗のPV行はNULL、金額集計は成功単位のみ。失敗単位の途中CF・途中価格は診断用にステージングに留める。段階2の部分失敗では同じ終端更新で `job_unit_error` と原因行も確定する |
| `FAILED`・全単位の計算失敗 | 全件の確定診断を `job_unit_error` へ転記し、対象N・成功0・失敗Nを保存。正式結果表は0行。明細APIから各失敗の対象と理由を照会できる |
| `FAILED`・基盤障害 | 保存失敗時は完了トランザクションをロールバック。再試行上限等で確定不能となった時点でジョブ・試行に障害理由を保存。正式結果・確定した単位診断とも0行 |
| `CANCELLED`／`REJECTED` | 正式結果は0行。取消時の途中明細は試行ID付きの診断照会に限る。受付拒否はジョブの拒否理由を返す |

受入ケースでは取消と公開の両順序、失効後かつ回収前の遅延完了、旧試行にだけ残った行を個別に検証する。[受入条件](acceptance.md#段階1の受入ケース)

## CF・結果とカバレッジ

| 関係 | 主キー・根拠・集計規約 |
|---|---|
| `output_unit`、`unit_currency` | 出力単位のPK `(job_id,unit_id)`、対象trade_id・種別・成功状態・診断。種別別の一意制約はPV/PLが（ジョブ,取引）、シナリオが（ジョブ,取引,シナリオ項目）、感応度が（ジョブ,取引,定義版の出力項目）。項目IDは該当定義に対するFK。必要な原通貨は `(job_id,unit_id,result_ccy)` で列挙する。通貨行の所属取引と項目も単位に対する複合FKで一致させる |
| `pv_result`、`bond_price` | PVのPK `(job_id,trade_id,result_ccy)`、unit_id、使用取引版、原通貨PV・モデル・状態・診断。成功なら有限なPV、失敗ならNULLとコード。`bond_price` は成功した割引債のPV行と1対1で、価格用受渡日、Clean・Dirty・経過利息、額面100当たりの単位を持つ。償還日決済後も価格日tと3値すべて0の1行を保存し、`pv_cf` は0行 |
| `pv_cf` | PV行と該当event_paymentを複合FKで参照し、PK `(job_id,trade_id,event_key,payment_no)`。使用取引版、調整前日・計上日、原通貨・符号付き額、割引に使った構築物 `discount_artifact_id`、係数・割引額を持つ。使用する構築物が当該側の市場に属することを保存時に照合。残存CFが空でも結果行は残す |
| `pl_result`、`period_cf`（段階2） | PLもPK `(job_id,trade_id,result_ccy)`。両端のPV・期間CF・PL・状態。期間CFは `(job_id,trade_id,event_key,payment_no)` で一意、支払の根拠版と計上日・額・通貨を持つ。二時点の入力とは別にコンテキストに期間イベントの採用版・必要な判定時点の市場／Fixing・換算規則を固定し、期間内だけ保有した取引を含める。契約上存在しない側は寄与0、不足はNULL。仮想PLの条件版は両側とも基準側を参照する |
| `scenario_result`、`sensitivity_result`（段階2以降） | PKは順に `(job_id,trade_id,scenario_item_id,result_ccy)`、`(job_id,trade_id,sensitivity_output_id,result_ccy)`。項目は定義版内の一意な項目版ID。感応度ではファクター・バケット・幅・単位・差分方式・再構築範囲を特定する。基準・方向別の評価と使用市場を保存し、必要な両方向完了で1件成功。現物受渡FXの主結果には両脚の原通貨別差分を格納し、報告通貨指定時は各側の換算合計の差を `report_result` に保存する。S₀での理論PV差は価格診断に格納する |
| `report_result`、換算根拠（段階2以降） | 報告通貨指定時に原通貨成功単位の `(job_id,unit_id)` ごとに換算額・換算状態を持つ。原通貨失敗単位は対象外。構成額ごとに元通貨・金額・適用側又は期間受払ID、換算時点・市場版・市場スポットS・向き・スポット受渡日を固定。両端PVには各時点のS、期間CFにはE1の換算時点（初期は比較日）を使う。換算不足はこの集計から当該単位を除いて件数を別記する |

段階1の報告通貨未指定ではreport_resultは0行。全原通貨が揃ったoutput_unitだけを成功件数と金額集計に入れる。カバレッジは成功単位数／対象単位数で保存・表示し、通貨行数や処理進捗は別に記録する。評価日What-ifの報告換算には、元の観測とUSD担保で導出したレート・受渡日・カーブ版を対応付ける。同一通貨・原通貨額ゼロによる換算省略は理由を保存し、レートは空欄とする。換算だけの失敗は報告額とその診断に記録する。[換算根拠と失敗の範囲](valuation.md#what-ifの報告通貨換算)・[設計計画の共通設計](../design_plan.md)・[UI方針9章](../plan_UI.md)

| 後続段階でこの粒度を使う例 | 保存行・成功の期待 |
|---|---|
| JPY建てFXオプション本体+2,000 JPY・未払プレミアム−10 USD | 同一ジョブ・同一取引のPVはJPYとUSDの2行、成功単位は1件。1 USD=150 JPYで報告通貨JPYを指定した場合のみ別表に+500 JPY。USD支払日のPLにはUSD行と支払CFが残る |
| 同じ金利バンプを複数取引が使用 | ジョブ内の市場準備を後述の試行内の市場キーで一意にし、各取引の方向別評価から共有市場を参照する。1取引・2バケットで片方の市場だけ失敗なら成功1・失敗1、カバレッジ1/2 |

## サンプル行と逆引き

以下は全て受入例と同じ業務日・JST。V1、原行、構築物、スナップショットはジョブ間で参照を共有する。基準割引係数と信用調整後係数の導出式は数理設計に従う。[市場構築](valuation.md#市場構築)・[受入ケースA07・A08](acceptance.md#段階1の受入ケース)

| 行（試験内の別名） | 主要な値・参照 |
|---|---|
| V1、TS1 | T1・SYN-BOOK-1・JPY・買い。V1のコミット時参照データはR1、TS1の構成員は（T1,V1）。04-14のBUY_SETTLEと2026-04-15のREDEEMを各1件定義。CSA IDはNULL、C1のcontext_tradeで担保JPYに解決 |
| QO1、QZ1、QZ2 | 取込I1のCSVデータ行1・2がOIS 1.000000 %とZ 102.522412817563 bp。別取込I2のデータ行1はZ 112.522412817563 bp。ヘッダーを1行目とする原ファイル上の行番号は順に2, 3, 2。採用版ごとに当時の判断IDを保持 |
| D1、Z1、Z2 | D1のTノードは0.990098876056846、入力QO1。Z1・Z2とも基準依存はD1、直接入力は各QZ1・QZ2。Z1の年率0.0102522412817563、Z2は0.0112522412817563。各作成試行からB1・R1・FB0・構築logic_idを参照 |
| M1、M2 | 市場日04-15、最終観測15:00。M1はD1・Z1を15:45にロック。M2はM1から複製しD1・Z2を16:20にロック、各市場に自身のQA。M1に16:25の利用停止と後継M2を追記 |
| C1、C2 | BASE側の評価日04-15、取引基準・記録締切、Fixing利用可能・参照基準は16:00、TS1・F0・R1・P1・E1・評価用L1、報告通貨NULL。C1は市場締切16:00でM1、C2は市場締切16:30でM2 |
| J1、J2、J3 | J1→C1、J2→C2、J3→元J1・C1。各PVは（J1,T1,JPY）980,000.000000、（J2,T1,JPY）979,020.489837、（J3,T1,JPY）980,000.000000。各1単位・1通貨・償還CF1行。J1のCFはREDEEMの1番、係数0.98、金額+1,000,000 JPY |

J1の採用クォートの逆引き例を示す。価格を計算したZ1から依存先D1までさかのぼり、M1が採用した同じ版の原行を表示する。J2に替えるとスプレッドだけがI2へ切り替わり、J3ではJ1と同じ2行を返す。

```sql
WITH RECURSIVE used(artifact_id) AS (
    SELECT discount_artifact_id FROM pv_cf
    WHERE job_id = :job_id AND trade_id = :trade_id AND result_ccy = :ccy
    UNION
    SELECT d.parent_artifact_id
    FROM used u JOIN artifact_dependency d ON d.artifact_id = u.artifact_id
)
SELECT q.quote_key, q.quote_version_id, m.decision_id, r.import_id, r.row_no, r.raw_line
FROM used u
JOIN artifact_input i ON i.artifact_id = u.artifact_id
JOIN quote_version q ON q.quote_version_id = i.quote_version_id
JOIN import_row r ON (r.import_id, r.row_no) = (q.import_id, q.row_no)
JOIN job j ON j.job_id = :job_id
JOIN context_side s ON s.context_id = j.context_id AND s.side = 'BASE'
JOIN market_quote m ON m.market_id = s.market_id AND m.quote_key = q.quote_key
                   AND m.quote_version_id = q.quote_version_id
ORDER BY q.quote_key
```

取引・設定の逆引きは `pv_result → job → calc_context` でP1・E1・評価用L1・R1、BASE側からTS1の構成員（T1,V1）、F0・M1を引く。構築物からbuild_attemptを経てB1・構築時R1・FB0・構築用logic_idを引く。履歴表示・同一条件再実行ともこの経路を使い、停止理由をM1に添える。参照側FK、取引の `(trade_id,committed_at,version_no)`、市場範囲と最新選択の並び順、Fixing業務キーと確定時刻、待機ジョブの状態・依頼時刻に索引を設ける。

## 初期投入・マイグレーション・復元

1. 空の開発・本人確認用DBと独立したテスト用DBへ、順序・識別子・内容ハッシュを記録する版管理済みマイグレーションを適用する。PK/FK・一意／排他・有限値・状態と値の整合制約を作成する。既存DBの更新は新しい列・表を用意し、旧行の根拠版で埋めて件数・参照を検証してから制約を有効にする。根拠不明の旧行を現在の版で埋める移行は失敗とする。
2. 管理スクリプトはAPIと共通の検証を通す。R1を下書き→検証→公開、B1・P1・E1を下書き→検証して公開。版の公開時に内容と型別子行を固定する。各下書きの破棄、公開設定の利用終了は状態・理由・時刻・監査を一括保存し、使用済み版を保持する。シードは安定した業務キー・版番号・内容の照合で再投入可能とし、同じ版の内容違いは新版として扱う。動作確認用のT1・CSVは通常のコミット・取込経路を通す。L1は実際の保管物・起動版から登録する。
3. 移行前のDBをバックアップし、DBダンプ、適用済みスキーマ版、構築・評価の実行物と依存ロック・版記録を組にして保管する。別の空のPostgreSQL 18系DBへ `pg_restore` で復元し、マイグレーション履歴、FK・件数、M1/M2のノード・入力原行・QA・停止履歴、J1の結果・イベント・全使用版を確認する。
4. 復元DBに接続した評価ワーカーを保管物から事前起動する。L1の両ハッシュを照合し、J1を新規ジョブとして再実行して98万円・成功1件・市場の構築試行増分0件を確かめる。不一致では元結果を表示でき、再実行要求は理由付きで拒否される。移行失敗時は移行前ダンプを別DBへ復元してこの照合を通し、利用先を戻す。重複依頼、差戻し・再構築、失効試行の遅延書込み、復元後再実行は実PostgreSQL結合試験の対象とする。[受入ケースA03・A06・A08–A11](acceptance.md#段階1の受入ケース)・[実装方針](../implementation_policy.md)

## 段階2のFixingと線形商品の保存

| 保存先（既存名を含む） | キー・制約と書込み境界 |
|---|---|
| 取込原本・行 | `run.kind=FIXING_IMPORT` を追加し、`fixing_import_batch(import_id PK/FK→run, ref_id, filename, original)` に公開参照版とCSV原本を保存する。`fixing_import_row` の主キーは `(import_id,row_no)`。原行・正規化値・単位・行診断を持つ。共通の試行・リースを使い、対応ワーカーだけが取得する。行の公開・件数・終端状態を同時確定する。マーケットデータの既存の `IMPORT` と `import_batch` は従来の経路を使う。 |
| Fixing業務キー・版 | 安定した `(index_id,tenor,observation_date)` の親を一意に作り、現行確定版への参照を持つ。翌日物もtenor=ON、出所・参照版は版属性。各下書きに一意の版番号、前版（初版はNULL）、入力時の参照版、原値・単位・正規化値、実際の公表時刻、記録時刻、出所、手入力／原行FK、下書きの状態遷移を照合する `draft_token` を持たせる。CSV由来の版は `(import_id,row_no)` に `WHERE state <> 'DISCARDED'` の部分一意索引を持つ。原行に結び付く版がすべて破棄済みなら、新しい版ID・版番号・トークンで作り直せる。確定経験のある版はSUPERSEDEDでも原行を占有し、破棄履歴と原行FKも保存する。下書き作成では親を一意制約付きで取得又は作成し、親ロック下で現行版と次の版番号を確定する。確定時も同じ親をロックし、下書きの前版＝要求の想定前版＝現行版、状態DRAFT、トークンの一致を検証する。理由付き破棄はDRAFTとトークンを照合し、先に他の版が確定済みでも行える。確定・破棄時にトークンを失効させる。新CONFIRMED、旧SUPERSEDED、親の切替、サーバー確定時刻・監査・操作受付を一括保存する。現行CONFIRMEDはキーごとに最大1件。確定済み内容は不変。競合では409と現行ID、入力下書きは残る。 |
| 実績の時点検索・集合 | 締切cに対して `published_at <= c AND recorded_at <= c AND confirmed_at <= c` を満たす確定経験のある版から、同じキーで確定時刻・版番号の降順先頭を選ぶ。状態SUPERSEDEDも検索に含め、DRAFT・DISCARDEDは除く。確定時に未来の公表時刻を拒否する。現行版の交代と同時刻の照会は新確定版を選ぶ。必要キーの解決・構成員挿入・親コンテキストへの参照は一貫したDBスナップショットで確定する。物理表 `fixing_set` に `fixing_member` を追加し、集合内の業務キーを一意、キーと確定版を複合FKで照合。評価・構築の元集合は追記禁止。 |
| 取引条件と支払 | `trade_version` の商品判別にIRS・FRA・固定債・変動債を加え、商品別条件とレッグ・クーポン期間を取引版に従属させる。IRSは固定／変動各1脚・逆方向、FRAは1期間・1精算、債券は額面・発行体・対価と償還条件が必須。DRAFTは未入力可、コミット時に種別別に検証し、契約日程と一括固定。既存 `payment` のキーを継承し、金額が評価時に決まる受払だけamountをNULLとする。IRSの変動利息はレッグ・期間FK、FRAの期首精算は専用の `fra_reset` と受払の複合FKで観測期間に結び付ける。変動債の未定額イベントFLOATING_BOND_COUPONは（取引版ID, floating_bond_period_no）で契約期間に結び、期別の観測を引く。利息・償還・対価・FRA精算を別のイベントとして識別する。 |
| 結果と不足 | 契約上の観測要求は期間ID・観測番号・指数キー・適用開始終了・年数・期限を持つ。評価試行別に使用観測を残し、実績なら集合内のFixing版、予測なら指数曲線版・参照区間を必須にする。失敗にはキー・期限・用途・影響取引と原因を保存。成功時だけCF・観測内訳・債券価格を同じ公開試行から参照可能にする。1つの実績が複数の受払に使われても集合員は1件。経過利息の使用観測も債券価格からたどれる。 |

Fixing取込では、行エラーの原文と診断を残し、`normalized_value` をNULLにする。重複警告だけの正常行は正規化値を保存し、下書きの候補にできる。初回確定時に任意入力したメモは確定イベントの `audit.reason` に保存し、訂正理由は下書き作成時の版に保存する。

`SYN-365-P1` の `irs_period.end_date` は調整後の利息期末で、支払日はその1営業日後となる。未調整の利息境界を使う規約を追加する際は、月末のModified Followingで支払日が未調整期末より前になるケースを商品別の保存制約・受入例に加える。

段階1からの移行では割引債専用のCHECKを商品別制約に置き換え、既存支払を既知金額として扱う。`run.kind` の制約を拡張し、専用の下位表とFixingワーカーの取得・期限切れ回収を追加する。移行時はAPIと回収処理を新版に切り替え、旧評価版は固定済みジョブの再実行に使用する。設定の検証は参照版・設定形式ごとに行い、R1/B1/P1の入力も受理する。過去の空集合・契約日程・FK・ジョブIDを保存し、旧版の `getFixingSet` のcount=0・members=[]と98万円のPVを再現する。新規取込やPVでは構成員数を実データから求める。スキーマ移行後も旧実行物の再現に必要な読書き経路を維持し、旧DBダンプからの移行・旧ロジック再実行をPostgreSQLで検証する。[受入条件](acceptance.md#fixingと線形商品の受入例)

### 前決めIRSの保存と移行

以下は007適用済みのDBに対する次の移行（008以降）の設計。契約と結果を結ぶキーには既存の `trade_version_id, period_no, observation_no` を使う。観測日の業務キーと、金利を求めた区間をそれぞれ照合できるようにする。

| 保存先 | 書き込む値と整合性 |
|---|---|
| 公開参照版・設定版 | ON用に公開済みのR2/B2/P2/E2は参照可能なまま保持する。受入用に別の参照セット `JPY_TERM` v1を公開し、SYN-JPY、SYN-ON（担保OIS用）、SYN-TERM／3M、後述の2市場範囲、ACT/360・遅延0の `SYN-360-P0` を登録する。BUILDは `JPY_TERM_DISCOUNT`（割引のみ）と `JPY_TERM_3M`（割引と3M予測）を別scope・別設定キーにし、PRICINGは `TERM_IRS`、EXECUTIONはJPY集計・決済後の既存規約を用いる。いずれも同じ新ref_idに紐付けて公開する。シードは既存の段階2シードに追加で指定できるようにし、同じ入力の再投入は同じ版IDを返す。 |
| 市場の構成とロック | 必須キーはBUILD版から取得する。割引のみは `{JPY_DISCOUNT}`、予測付きは `{JPY_DISCOUNT, SYN_TERM_3M_FORECAST}`。全構築完了とロックは採用済み構成キー集合が必須集合と一致するかで判定する。ロック時は現revisionのQAが同じ構築物IDの集合を検査済みで、必須QA合格・要確認警告は承認済み、Fixing再解決待ち0件を照合する。段階1のBUILD版には既定の割引・発行体の2キーを適用する。 |
| 契約・受払 | `irs_terms.tenor` のCHECKは `IN ('ON','3M')`。下書きの未入力はNULL可、コミット時はテナー必須。下書き原入力は `entered_terms`。確定時に両脚の規約と参照版の指数／テナーを照合する。端数期規約の正本は追加列 `irs_terms.stub_rate_rule` とし、NULLまたは3Mの `REGULAR_TENOR` を許す。端数期を含む3Mではコミット時に明示値を必須とする。通常期だけでも指定値は保存する。確定版照会・契約の復元はこの列から読み、原入力がNULLでも規約を復元する。確定日程は `irs_period`、既知の固定額・未定の変動額は `payment` に保存する。3Mの行はCHECKで観測番号を1に限定する。既存の主キーで同一期の重複を防ぎ、コミット時に全変動期で1行あり、適用区間が期首・期末と一致することを検査する。確定版の変更禁止、後決めの連続・完全被覆検査を維持する。 |
| 契約観測 | `irs_observation` に `tenor text NOT NULL DEFAULT 'ON'`（CHECKは `IN ('ON','3M')`）と `index_value_date, index_maturity_date` を追加する。旧ON書込み用のDEFAULTは移行後も保持し、新版は契約のテナーを明示挿入する。3Mは両日付をNOT NULL相当のCHECKで必須とし、SYN-TERMの2営業日起算に従い `O < next_business_date < U`、`U = A AND U < V AND A < B` を検査する。Oは `observation_date`、A,Bは `applied_from,applied_to`、公表期限は `due_at`。既存の `next_business_date` は両方式ともOの翌指数営業日。ONの指数区間は従来のO・翌営業日から読めるため、新しい日付列はONでNULLとする。ONでは従来の `O <= A AND A < B AND B <= next_business_date` を検査する。条件側の `(trade_version_id,index_id,tenor)` に一意制約を置き、観測側から複合FKで結ぶ。 |
| 評価試行 | `pv_observation` は既存のCF・契約観測へのFKと、実績版／予測構築物の排他を使う。`validate_pv_observation` は実績ならコンテキストの集合員と（指数・**契約のテナー**・O）の一致、予測なら固定市場が採用した**同じ指数・テナーの予測構成**とartifact_idの一致を検査する。3Mの構成キー `SYN_TERM_3M_FORECAST` を構築・QAのAPI型と `artifact` の許容値に追加する。構築物には市場原点・指数満期・末端係数・入力版・生成試行を保存する。予測区間は不変の契約観測のU,V、使用率は当該試行のrateから返す。公開した試行だけを結果に採用する。 |

移行ではONの行と過去の `pv_cf, pv_observation, fixing_member` のID・値を維持し、新しい列は末尾に置く。旧版の凍結トリガーを解除して履歴を書き換える手順は不要。移行前に保存した段階1の割引債とStep 1cのIRSを別DBへ復元し、移行後のAPIで元の結果を取得、各元版wheelで同一条件再実行する。ONの金曜・月曜の観測、F1・元の予測曲線、98万円と100.06円を照合する。新しい3Mの取引では、他テナーのFixing、他市場／他指数の構築物、第2観測の追加、テナー省略で3M契約にON行を挿入する操作、翌営業日がO以前又はU以降の行を実PostgreSQLで拒否することを検証する。[必要なテストと期待値](acceptance.md#前決めirsの実装と検算)

### FRAの契約と精算明細の保存

前決めIRSの移行後に次の未使用番号で追加する。FRAは1取引版・1観測・期首の1精算を持つ。観測日の計算と締切検索・評価用集合は前決めIRSと共用する。FRAの支払日は観測に金利を適用する期間の**期首**なので、契約行は専用の子表に保存する。

| 保存先 | キーと整合性 |
|---|---|
| `trade_version, fra_terms` | 親の商品CHECKにFRAを加える。FRAのCOMMITTED／SUPERSEDEDでは `side IS NOT NULL AND side IN ('BUY','SELL')`、割引債用の `issuer_key, payment_rule, settlement_date, maturity_date, redemption_amount, purchase_amount` はすべてNULLとする。`fra_terms` は取引版IDを主キーとし、商品をFRAに固定した複合FKで親に結ぶ。部分入力を `fra_terms.entered_terms`（jsonb）で保持し、PATCHの明示nullはその項目を未入力に戻す。確定時は親のsideに加えて、子の未調整開始・終了日、固定年率、指数、テナー、規約キー、精算方式の正本列をすべて必須とする。確定版の照会・復元・評価は原入力JSONがNULLでもこの正本から行う。 |
| `payment` | FRAまでの移行ではIRS変動利息とFRA精算で `amount IS NULL` を必須とし、他イベントは既知額を持つ。FRA_SETTLEMENTには行CHECKで `payment_no=1 AND leg IS NULL AND period_no IS NULL` を課す。BEFORE INSERT OR UPDATEトリガーは親取引版を共有ロックして商品を読み、FRA_SETTLEMENTをFRAに限り許可し、FRA取引版への他のイベントも拒否する。親の商品を変更する更新でも既存支払と同じ対応を検査する。既存のIRS期間FKはIRSの両脚に適用する。 |
| `fra_reset` | 取引版IDが主キー兼 `fra_terms` へのFK。非NULLのイベントキー・支払番号はCHECKでFRA_SETTLEMENT・1に固定し、取引版IDを含む複合FKで `payment` に結ぶ。`observation_date, next_business_date, index_value_date, index_maturity_date, due_at` は必須、O<翌営業日<U<V。Fixingの業務キーは同じ取引版IDでJOINした `fra_terms.index_id, fra_terms.tenor, fra_reset.observation_date` から得る。 |
| `pv_cf, pv_fra_observation` | 観測子表の主キー兼FKはCFの（job・attempt・trade・結果通貨・イベント・支払番号）。CHECKで `event_key='FRA_SETTLEMENT' AND payment_no=1`。`rate, settlement_denominator` はともに `finite_float NOT NULL`、分母は正。実績は集合ID＋版IDの集合員FK（MATCH FULL）、予測は構築物IDのFKを使い、どちらか一方を必須とする。挿入・更新時はCFの取引版が当該単位・コンテキストの取引版と一致することを検査する。その取引版の上記JOINを使い、実績なら当該集合かつ同じ指数・テナー・O、予測なら固定市場の同じ指数・テナーの採用構築物であることを照合する。 |

**契約確定時の検査**　`commit_fra` は `trade_version` のBEFORE INSERT OR UPDATEで、新状態がCOMMITTED又はSUPERSEDEDのFRAを検査する。正本と参照版からA,B,O,U,V・翌営業日・期限を再計算し、A=U、B=V、精算1件・観測1件を照合する。精算行は `unadjusted_date=fra_terms.start_date`、`payment_date=fra_reset.index_value_date`、`ccy=trade_version.cf_ccy`。条件・観測・支払に下書き限定の更新制約を適用する。

**評価の終端時の検査**　評価用 `run` のBEFORE UPDATEで、完了・一部失敗として `NEW.published_attempt_id` を設定する直前にその試行を、全件計算失敗（FAILED／ALL_UNITS_FAILED）では `OLD.current_attempt_id` を検査する。対象FRAの `unit_result.pv IS NULL` なら同じ試行・取引・結果通貨のCFは0行。成功なら精算日が評価日より後のときだけ精算CF1行・その観測1行、それ以外は両方0行を要求する。不一致は終端更新をロールバックする。全件失敗時の診断は当該失敗試行から読む。

実PostgreSQLでは、終了日Bを支払日にした契約、第2の精算、別版・別市場からの観測の混入、確定行への変更を拒否する。旧IRS用の `irs_period, irs_observation, pv_observation` と既存のCFキーは保持する。旧ダンプを移行し、割引債・後決めIRS・前決めIRSを各元版で同一条件再実行する。FRAのダンプ復元では精算→実績版／予測試行→入力元と、元ジョブ再実行の精算額を照合する。[受入手順](acceptance.md#fraの実装と検算)

### 固定利付債の条件・期間と価格の保存

FRA移行後の次の未使用番号で追加する。001〜007と先行商品の移行履歴は保持する。固定債の取引版・利息期間・契約受払を同一トランザクションで確定する。期間には受渡以前の分も残す。これにより、取引に帰属する支払と、ある価格用受渡日の保有者が受け取る元利金を同じ版から求められる。

**構築設定と発行体の照合**　JPY_BOND_ZのBUILDは `format_version=2, scope=JPY_BOND_Z, cf_ccy=JPY, collateral_ccy=JPY`。既存の `components.JPY_DISCOUNT` はSINGLE_PERIOD_OIS・SYN-ONで、quotesに銘柄別の開始日と満期を持つ。新しい `components.ISSUER_Z` の形は次のとおり。日付は親曲線から継承し、unitsではOIS各銘柄を%、ISSUER-Z-SYNをbpとする。

```json
{"type":"ISSUER_Z","issuer_key":"SYN-ISSUER","parent_component":"JPY_DISCOUNT","quotes":{"ISSUER-Z-SYN":{}}}
```

設定公開時に発行体が参照版にあり、親が同じ設定の担保曲線であることを検査する。ISSUER_Z自体の構築に必要なFixingは0件。子の構築には同一市場で採用する親が必要で、同時構築では親を先に作る。子には親のartifact_id・origin・end_date、採用Zのquote_version_id・annual_spread（年率小数）を保存する。QAは満期の両係数の比からZを逆算して入力とbpで照合する。入力差替え・削除時には変更銘柄を使う構成から子孫まで、当該下書きの採用とQAを無効にする。Zだけの変更なら親を流用する。OISの変更では両構成を再構築し、新Zの親IDと市場が採用したJPY_DISCOUNTのIDが一致して初めてロックできる。

発行体の正本は構築物を生成した公開BUILDの `rules.components.ISSUER_Z.issuer_key`、単一通貨BUILDの通貨・担保は同じrules直下のcf_ccy・collateral_ccy、信用規約は型ISSUER_Zに対応するZ_SPREAD。評価とDB検査は固定市場のmarket_componentからartifact→build→生成元market.build_setting_id→settingをたどり、この組と親IDを照合する。別の市場で生成した構築物の流用時も同じ経路を使う。既存の割引債用BUILDの発行体は従来どおりrules.issuer_keyから得る。 PL_MULTI_CSAは通貨・担保もcomponents.ISSUER_Zから読む。単一親列の市場ではparent_artifact_id、JPY_CARRY・PL_MULTI_CSAではartifact_dependencyのrole=DISCOUNTの唯一の親を、その固定市場のparent_componentの採用IDと照合する。割引債もこの形式別の対応を使う。

| 保存先 | キー・列・検査 |
|---|---|
| `trade_version, fixed_bond_terms` | 商品CHECKにFIXED_BONDを追加。子表のPKは取引版ID、商品定数との複合FKで親に結ぶ。下書きの部分入力はentered_termsに保持する。確定時、親に方向、額面、発行体、入力受渡日、未調整満期、償還額、計算済みの正の代金、支払規則と共通項目を保存。子に未調整日程（始終日・頻度・ロール・スタブ・規約）、年率、信用規約、権利落ち規約と合意対価の種別・原値を保存する。確定経験のある固定債の親CHECKは必須列、正の額面・償還額・代金、trade_date≦入力受渡日を検査する。未調整settlement_date≦maturity_dateは割引債の分岐に置く。固定債は確定トリガーでtrade_date≦調整受渡日≦調整満期を検査する。日程は参照版に固定。金額・率・価格は有限numeric（amount_value）。確定後はentered_termsがNULLでも親子の正本列から入力形式と日程を再現する。 |
| 合意対価 | 種別AMOUNT/DIRTY_PRICE/CLEAN_PRICEに対し、確定時は順に金額のみ、Dirtyのみ、Cleanと合意済み経過利息のみを非NULLとする。0の合意経過も値として保持。種別・全必須列の非NULLと正の換算後代金を検査し、原値から十進数で再計算した値が親のpurchase_amountと一致することを要求する。 |
| `fixed_bond_period, payment` | 期間PKは（取引版ID, period_no）。未調整・調整後の両境界、支払日、保有者側クーポン額は必須。期間番号は1から連番、調整後の始期<終期=支払日、隣接境界が一致する。期間の取引版IDはfixed_bond_termsへのFK。支払は既存PK（取引版ID,event_key,payment_no）を使う。固定債のBUY_SETTLEは常に1件、REDEEMは帰属する場合に1件で各payment_no=1。BOND_COUPONは帰属する期ごとに作り、初版のpayment_noは元の期番号とする。固定債のpayment.leg,period_noは両方NULLとして既存IRS期間FKを保つ。利息行の対応は新しいpayment.bond_period_noと（取引版ID,bond_period_no）→fixed_bond_periodの複合FKで保証し、版・期間ごとに利息支払を高々1行とする。 |
| 確定と不変性 | paymentの行CHECKはBOND_COUPONだけbond_period_no必須、それ以外はNULL。親商品を照合し、固定債で許すイベントをBUY_SETTLE・BOND_COUPON・REDEEMに限定し、BOND_COUPONを他商品に書き込む操作も拒否する。親の商品を変更するときも既存支払を照合する。各支払のunadjusted_dateは順に入力受渡日・該当期のunadjusted_end・coupon_schedule.endと一致させる。親を挿入・更新してCOMMITTED／SUPERSEDEDにするとき、必須列、参照版から再計算した全期間と調整受渡日、支払キー・日付・符号付き金額・通貨の集合を完全一致で照合する。元利金はP>sだけ、対価は必ず1件、固定債の全支払は既知金額。子行の挿入・更新・削除時は親版をロックしてDRAFTであることを検査し、確定・旧版化と競合する後書きを防ぐ。 |
| `unit_result, pv_cf` | 価格は既存の同一試行・取引・結果通貨のsettlement_date, clean, dirty, accruedに保存する。固定債用に価格算定で採用した発行体構築物を指す price_discount_artifact_id（nullable FK→artifact）を追加。合意解約前の固定債の成功時は価格日=tで3値は有限・必須、残存元利金が価格にあれば当該IDも必須、償還済みはNULLで3値0。CFは残存する取引帰属行だけを契約支払に結び、同じ取引版・支払日・金額を要求する。利息・償還は指定発行体の採用構築物、対価は同じ固定市場の基準構築物に照合し、正の有限な係数を保存する。pv_cfには行CHECK `discount_factor > 0` を加える。unit_resultの書込み時に取引版の商品を引き、割引債・IRS・FRAはprice_discount_artifact_id IS NULL、固定債と後続の変動利付債の非NULL値は上記の市場・発行体・通貨・担保・親IDと照合する。固定債にはCF観測・経過観測を作らない。 |
| 試行終端 | 評価runの終端更新前に、完了・一部失敗ではNEW.published_attempt_id、FAILED／ALL_UNITS_FAILEDでは非NULLを要求したOLD.current_attempt_idを対象試行とする。evaluation.context_idからcontext_memberを起点に、固定債の全対象について同一ジョブ・対象試行・取引・版・結果通貨に一致するunit_resultが各1行あることを検査する。欠落・対象外行・不整合は終端更新を拒否する。成功なら上記の価格1組・契約から求めた残存CF集合、失敗ならpvと価格列・価格構築物はNULL、正式CF0件が必要。価格のみに寄与する期間は保存済みの取引版・価格日・価格構築物から照会できる。旧試行の価格やCFは充足判定から除く。 |

**契約額の再計算**　プレビュー、直接コミット、DBの確定トリガーは同じ十進規約を使う。登録参照版のcoupon_rules[rule_key].day_countでYをACT/360なら360、ACT/365Fなら365とし、未知の規約を拒否する。旧JPY_BONDのSYN-360-P0は引き続き360とする。利息の積 N×K×日数を正確に求め、その絶対値÷Yを既約分数にする。分母の素因数が2と5だけなら有限小数を正確に保存する。それ以外は商の先頭の非ゼロ桁から34桁を残す位置に合わせ、整数の商qと余りr、正の除数bを求める。2r>b、又は2r=bかつqが奇数のときだけqを1増やし、小数点と符号を戻す。DBでも整数の除算・剰余で比較する。PostgreSQLのnumericの通常除算・roundによる桁数決定は使わない。合意対価の和・積と100による十進2桁シフトは正確に行う。不要な末尾ゼロを除いても積・計算結果がnumeric保存範囲外なら、プレビュー／直接コミットは利息で422 `terms.coupon_rate`、対価で422 `terms.consideration`。DB直書きで同じ不整合を確定しようとした場合もトランザクションを拒否する。

段階1の割引債の結果・入力には固定債専用列を要求しない。旧ダンプで割引債・IRS・FRAの元条件を、新ダンプでは固定債の原入力形式・期間・割引根拠・価格を復元して照合する。[実PostgreSQLの受入](acceptance.md#固定利付債の実装と検算)

### 変動利付債の契約観測と評価明細の保存

固定利付債の移行後に次の未使用番号で追加する。既存の割引債・固定利付債・IRS・FRAの契約と試行を元のキーで読めることを旧ダンプ移行で照合する。固定利付債で定義した親の債券条件、受渡代金の十進演算、期間生成、発行体構築物の照合を共用する。[固定利付債の保存規約](#固定利付債の条件期間と価格の保存)

| 保存先 | キー・検査と書込み時点 |
|---|---|
| trade_version, floating_bond_terms | 新商品FLOATING_BONDの親CHECKは固定利付債と同じ必須列、正の額面・代金・償還額、入力・調整受渡日の検査を使う。子のPKは取引版ID、商品定数との複合FKで親に結ぶ。下書きの部分入力、確定時の未調整日程・規約・権利落ちNONE・信用規約・対価3形式の原値に加え、index_id, tenor, spread（amount_value）、stub_rate_ruleと観測規約を保存する。参照版とこの正本から、entered_termsがNULLでも確定・旧版を照会できる。 |
| floating_bond_period, floating_bond_observation | 期間は（取引版ID, period_no）がPK、当該条件にFK。未調整・調整後の境界、支払日を全期保存。観測は期間FK＋observation_noがPK。条件表の（取引版ID,index_id,tenor）を一意とし、観測の複合FKで同版の指数・テナーに結ぶ。各行はO、翌指数営業日、期限と適用始終日を持つ。3Mは各期1行・番号1、U,V必須、O<翌営業日<U=A、U<V、適用区間は[A,B)。ONはU,VともNULL、O≦適用開始<適用終了≦翌営業日。日程・公表期限・全期の連続かつ重複しない被覆を参照版と照合する。売手帰属の期も保存する。 |
| payment | 変動債に許すイベントはBUY_SETTLE、REDEEM、FLOATING_BOND_COUPON。前二者の番号・日付・金額・符号は固定債と同じ。変動利息は帰属する期ごとに1件でamount IS NULL、初版のpayment_noは元の期番号。新しいfloating_bond_period_noはこのイベントだけ非NULL、期間への複合FKと版・期間の一意制約を持つ。この利息のunadjusted_dateは対応する期のunadjusted_end、payment_dateは同じ期の調整後支払日と一致させる。IRS用のleg,period_noと固定債用bond_period_noはNULL。既存の金額CHECKにこの未定額分岐を追加する。書込み時は親取引版をロックして商品を照合し、他商品へのFLOATING_BOND_COUPONの挿入・更新を拒否する。 |
| 契約確定 | 条件・全期間・全観測・支払の書込みは親版ロック下のDRAFT限定。親のCOMMITTED／SUPERSEDEDへの挿入・更新で、全必須正本、実日程、イベント・金額・通貨・帰属の一致を検査する。親商品変更時にも専用イベント・子表の対応を検査。確定・版切替・日程・監査・操作受付は同一トランザクション。 |
| unit_result, pv_cf | price_discount_artifact_idを使える商品にFLOATING_BONDを追加する。成功時の価格4列と発行体構築物、償還済みのゼロ、取引の残存イベント集合は固定債と同じ。変動利息のpv_cf.amountはワーカーが当該試行の観測から求めた σ × N × g(B) を保存する。ゼロ・負値も有効。変動利息の額に対するDB検査は既存の `amount_value NOT NULL`（有限numeric）とし、SQLでの利息の再計算は行わない。算定値・符号は価格単体試験と結果APIの金額許容誤差で検証する。対価・償還は契約額と厳密に一致させる。 |
| pv_floating_bond_observation | PKは（job_id,attempt_id,trade_id,result_ccy,period_no,observation_no,purpose）。同じunit_resultへのFKと（trade_version_id,period_no,observation_no）の契約観測FKを持ち、結果単位・コンテキストの取引版と一致させる。purposeはCOUPON／BOND_PRICE／ACCRUED。COUPONだけevent_key・payment_noがともに必須で、同一試行・取引・通貨のpv_cfへの複合FKを持つ。他2用途は両列NULL。`CHECK (event_key IS NULL OR event_key='FLOATING_BOND_COUPON')` を加える。COUPONの書込みトリガーはこのFKで引いたpv_cfから（trade_version_id,event_key,payment_no）でpaymentにJOINし、同じ取引版かつ `payment.floating_bond_period_no = NEW.period_no` を検査する。年率finite_float NOT NULL、両端NOT NULLで `CHECK (applied_from < applied_to)` を満たす適用区間、実績の(fixing_set_id,fixing_version_id)又は予測構築物IDを保存する。 |

実績の2列にはMATCH FULLの集合員FK、予測はartifactへのFKとし、実績・予測のちょうど一方を必須にする。実績の集合はコンテキストの集合、版は当該指数・テナー・Oに一致させ、保存年率は `NEW.rate = v.normalized_value::double precision` の厳密一致で検査する。予測は固定市場で採用した同じ指数・テナーの構築物に結ぶ。Qの照会区間は不変の契約観測から（3MはU,V、ONはO,翌営業日）、生成試行はその構築物から復元する。全期の用途は期ごとにCOUPON又はBOND_PRICEの一方で、適用始終日は契約観測の両端と一致する。

ACCRUEDは評価日tを含む当期（A<t<B）の契約観測oのうち `o.applied_from < t` の行を採る。始端はo.applied_from、終端は `least(o.applied_to,t)`。金曜→月曜の観測を月曜に評価すれば、経過用途にも3日が残る。各用途の書込み時に契約・区間・入力元を検査する。同じ単位・試行・期・観測番号の全期行と経過行が両方あれば、実績版／予測構築物ID（NULLを含めIS NOT DISTINCT FROMで比較）とrateを一致させる。相手がまだなければ保存できる。runの終端検査で必要な行の組と入力元・年率の一致を再照合し、どちらの挿入順でも同じ結果を要求する。

変動債の評価試行では、unit_result・CF・使用観測の各書込みとrunの終端更新を同じ親runのロックと現行試行・リース検査の下で行う。終端更新時には固定債と同じcontext_member起点の検査を行う。COMPLETEDとCOMPLETED_WITH_ERRORSは `NEW.published_attempt_id = OLD.current_attempt_id` の非NULLの試行、FAILEDかつ理由ALL_UNITS_FAILEDは非NULLのOLD.current_attempt_idを使う。各状態とも当該試行のunit_resultと全対象（取引・版・結果通貨）の集合を完全一致させ、pv IS NOT NULLを成功S、pv IS NULLを失敗Fとして数える。target_count=S+F>0、success_count=S、failed_count=Fを照合する。COMPLETEDはF=0、COMPLETED_WITH_ERRORSはS>0かつF>0、ALL_UNITS_FAILEDはS=0かつ公開試行IDはNULL。他の終了理由には既存の取消・基盤障害の規約を適用する。

成功単位ごとに契約・s・tから導いた残存CF、用途別の観測番号・区間の集合と保存行を完全一致させる。この照合には各COUPONの参照先CFの版・期も含める。利息の取引CFが0件でも価格用観測は検査する。失敗単位は診断付きpv=NULL、価格列・価格構築物NULL、CF・全用途観測0行。対象単位の欠落・別試行の流用・経過用途の欠落では公開更新を拒否する。[復元と試行の受入](acceptance.md#変動利付債の実装と検算)

## 複数通貨の構築物と先物の清算記録

| 関係とキー | 入力・制約・再現 |
|---|---|
| R3の通貨ペア・先物仕様、B3の構築商品 | ペアの向き、pip幅、スポットラグ・両決済カレンダー、各規約の有効範囲。上場系列は（取引所、商品コード、限月、仕様版）で、指数、通貨、乗数の単位、取引ティック、最終清算丸め、取引・指数・清算の日程を持つ。FXスワップは近・遠日、XCCYは両脚の日程、元本交換、スプレッド脚を保存。各採用値は既存の原値・単位・正規化値・取込行・判断版に結ぶ |
| 市場構成・構築物 | 1市場で割引は（CF通貨,担保通貨）、予測は（指数,テナー,規約キー）、モデル入力は（モデル,通貨,対象指数,パラメータ集合）を用途別に一意とする。直接校正には複数ピラー（構築物ID,日付）・複数入力版、導出には式版と複数の親（子ID,役割,親ID）を結ぶ。USDハブ・自国OIS・導出の区分、共通有効区間を保存。市場の採用と、構成の生成試行の双方から追える。独立クロスQAは検証用判断版・各観測時刻・比較日・CSA・向き・参照した全構築物に結ぶ。`qa_check` は数値比較なら入力値・モデル値・残差を必須、観測時刻不一致又は必須QA相場不足なら比較不能の診断コード・必須不合格とし、数値欄にはNULLを許す。旧QA行は数値比較として移行する |
| FX取引・結果 | 取引版にA,B,N,K、受払方向、契約受渡日、担保通貨。条件コミットで同日・異通貨の受払2件を一括登録。正式結果キー（ジョブ,取引,原通貨）は2行、カバレッジは取引で1件。FXの理論評価明細は同じ試行・取引につき1件で、両脚結果・理論PVとその通貨を参照。残存時には取引CSAのwとTの各曲線版・係数・S₀・Fも保存。決済後はゼロ2通貨・価格根拠の辺0件。子明細は（試行,取引,辺の順番）で一意。原ペア・反転有無、市場内の採用判断とクォート版、原値とvᵢ・共通日w、両通貨のUSDハブ版とvᵢ・wの係数、辺の当日価値と共通日レートを保存する。指定市場の採用判断から取込ID・原行番号まで結ぶ。報告換算は既存の別結果に保存する |
| 清算価格と先物契約 | 取引版は仕様版と限月、売買・枚数、約定価格と日を参照。清算クォートの業務キーに（系列・限月、清算営業日、日次／最終）を含める。VMの終値はH前はDAILY、HはFINALの採用版1件。清算価格に限り過去日も含め `clearing_date <= market_date`、全入力で `observed_at <= observation_cutoff` とし、下書き作成・差替え時に検証する。市場内では業務キーごとに判断IDとクォート版IDを1組固定する。最新市場のソートに使う最終採用観測時点は、過去日を含む全採用版の `max(observed_at)`。日次価格と最終価格は価格ポイントとして十進保存する |
| VM決済明細版 | 取引ごとの版に `statement_id, version_no, previous_statement_id, coverage_through, recorded_at, source`。約定から対象日までの**累計の決済履歴が完全**という入力で、各行は `receipt_key, clearing_date, paid_on, amount, ccy`。同版で受払IDを一意とし、対象取引・日次VMに結ぶ。未決済なら受払行がなくても対象日までの確認版を登録する。部分決済は同じVMへの異なる受払ID。新版には履歴を引き継ぎ、誤記の訂正は同じ受払IDを継承する。実際の返金は別の受払IDを付け、`reverses_receipt_key` で同じ版・清算日の逆符号の元受払を参照する。有限・非ゼロの十進額は入金が正、出金が負。取引所の清算営業日かつ約定日≦清算日≦H、清算日≦決済日≦確認対象日。取引親ロック下で前版を照合し、確認対象日は初版で約定日以降、新版で前版以上、版番号は取引内で単調増加とする。版・全行・サーバー記録時刻・操作受付・監査を一括保存する |
| 先物の条件・結果 | 条件側の各取引に、解決した決済明細版とロック市場上の清算価格版列を固定。`recorded_at <= trade_record_cutoff` の版から `(recorded_at DESC, version_no DESC)` の先頭1件を選ぶ。その版に対して `coverage_through >= t` を検査する。例外は `t > H` で `coverage_through >= H`、Hまでの公式価格列とFINALが揃い、確認対象日までに最終全額決済済みの場合。残高計算では決済日がtより後の行を除く。版なし・確認期間不足で旧版には戻らない。日次VMは（取引,清算日）で1件、基準・当日価格の版、符号付き枚数・乗数・発生額を持つ。期間CFには受払ID・決済日・額を使う。既存のイベントキーには `VM:` にreceipt_keyの全文を連結した安定キー（例 `VM:VM-0616-A`、payment_no=1）を割り当て、同じ取引で同じ入出金を再度集計しない。評価日に未決済のVMは残高明細に保存し、将来の決済日を仮定した契約CFを要求しない。評価試行に未決済残高と、Q・モデル・a,σ・時間・未調整金利・調整量・理論価格を保存。訂正で連続2日のVMが変わる場合も同じ固定価格列から再計算し、既に支払った額は決済明細版から読む |

段階1の `artifact` の単一親・単一クォート・2種限定CHECKは、役割別の依存表と入力表へ移行する。旧D1/Z1を元の親・クォートで埋め、複数入力や直接クォートを持たない導出式も保存可能にする。旧ジョブのID・旧列を読む評価版との互換を保ち、旧ダンプからの98万円再現と、新市場の第三通貨曲線から全親・CSVの逆引きを復元試験で照合する。生成試行のロジック・設定・採用入力・依存が一致する構築物だけを複製先で流用する。FXの2行および先物の残高・理論明細の公開は既存の試行リース・終端トランザクションに従う。[市場・商品規約](valuation.md#マルチcsa割引とfxフォワード)

### マルチCSAの構築物とQAの保存

先行商品の移行後、次の未使用番号で追加する。市場の構成キーと（受払通貨,担保通貨）の対応、銘柄別の用途・単位・日程・依存役割、必須QAは公開BUILDの正本とする。設定公開時に全9組の一意性、R3のペア・カレンダー、必須銘柄の存在、親のキー・通貨対応と循環なしを検証する。以下の9構成・FX用QAの制約はFX_CSA_SYNのB3に適用する。

**参照版と公開設定**　`seed --stage 2 --profile multi-csa` は次の4版をすべてv1として作る。各setting.ref_idは同じ公開R3を指す。R3の適用開始は2020-01-01T00:00:00+09:00、試験時計で観測締切以前に公開する。同じキー・版・内容の再投入は同じIDを返す。

| 種別・キー | rulesの正本 |
|---|---|
| REFERENCE（set_key=MULTI_CSA） | format_version=3、currencies=["USD","EUR","JPY"]、books=["SYN-BOOK-1"]、scopes=[{"scope":"FX_CSA_SYN"}]。calendars、fx_pairs、indices、index_conventionsは下記の構造 |
| BUILD（setting_key=FX_CSA_SYN） | format_version=3、scope=FX_CSA_SYN、interpolation=LOG_LINEAR_DF、extrapolation=ERROR。components、units、qa_quotes、alternate_quotesを定める。ペア・指数はR3のキーを参照する。各自国OISのindex_idとtenor=ONが予測と割引の対応を決める。rules.qaはcomparison_dates（ISO日付5個）、absolute_tolerances（df・ratioは1e−10、rate_bpは1e−6、fx_priceは1e−8）、required_kinds（[受入表](acceptance.md#マルチcsa市場の構築と訂正の受入手順)の6種）を持つ |
| PRICING（setting_key=FX_DELIVERABLE） | `{"format_version":3,"model":"FX_FORWARD","settlement":"PHYSICAL","ex_cf":true,"theoretical_fx":"SPOT_CASH"}` |
| EXECUTION（setting_key=FX_CSA_EXEC） | `{"format_version":3,"aggregation":"ORIGINAL_CCY","report_ccys":["USD","EUR","JPY"],"report_fx":"MARKET_SPOT","period_cf_fx":"COMPARE_DATE"}` |

R3のcalendarsはキーSYN-USD、SYN-EUR、SYN-JPYの辞書。各値はstart="2020-01-01"、end="2065-12-31"とholidays配列を持ち土日休。追加休日はJPYの2025-06-17だけ。fx_pairsはUSD/JPY、EUR/USD、EUR/JPYをキーとし、各値にbase_ccy、quote_ccy、pip_size（十進文字列、順に0.01、0.0001、0.01）、spot_lag_business_days=2、settlement_calendars（両通貨順のキー2個）を持つ。indicesは次表のindex_idの配列。index_conventionsは同じIDをキーに、各値にindex_id、tenor=ON、ccy、day_count、observation_calendar、publication_calendar、publication_lag_business_days=1、publication_time、timezone、source=SYNを持つ。

| index_id | ccy・day_count | 両カレンダー | publication_time・timezone |
|---|---|---|---|
| SOFR | USD・ACT/360 | SYN-USD | 08:00・America/New_York |
| ESTR（表示名€STR） | EUR・ACT/360 | SYN-EUR | 08:00・Europe/Berlin |
| TONA | JPY・ACT/365F | SYN-JPY | 10:00・Asia/Tokyo |

validateRefSetとpublishRefSetはMULTI_CSAの形式3でペアと通貨の順、両カレンダー、正のpip幅、指数・公表規約の参照を検査する。publishSettingはkindとformat_versionで検証し、P3・実行設定の列挙値、B3全構成の通貨・指数・日程・単位と公開R3の整合を確認する。このプロファイルはシードのref_idでR3を選ぶ。時点検索にはlistRefSetsのset_key=MULTI_CSAを指定し、既存のref_as_of検索はset_key省略時にSTANDARDを使う。

B3の `rules.format_version=3`、`rules.scope=FX_CSA_SYN`。各構成に受払・担保通貨を持たせる。例えば `rules.components.D_JPY_EUR` は次の定義である。

```json
{"construction_method":"DERIVED","cf_ccy":"JPY","collateral_ccy":"EUR","formula_version":"USD_HUB_V1","parents":{"CASHFLOW_HUB":"D_JPY_USD","COLLATERAL_OIS":"D_EUR_EUR","COLLATERAL_HUB":"D_EUR_USD"},"quotes":{}}
```

OISはquotesに銘柄名をキーとして役割OISと開始・満期、USD_HUBは4銘柄それぞれの役割SPOT・CASH_SPOT・FX_SWAP・BASISとペア、近日・遠日又は両脚の日程・規約を持つ。parentsの役割は[構築順の表](valuation.md#マルチcsa市場の構築順と検算式)による。rules.unitsは通常CSVの16銘柄と下記の比較用1銘柄の取込単位を固定する。独立2銘柄はrules.qa_quotesに対象ペア・受渡日・比較担保を持ち、各構成のquotesに含めない。

**校正枠と取込辞書**　B3のJPYベーシス枠はcomponents.D_JPY_USD.quotesのキーJPY-USD-BASIS-W。商品規約instrumentは `{"notional_reset":false,"spread_leg":"JPY","principal_exchanges":["INITIAL","FINAL"]}`。同じB3で取込可能な別銘柄の定義を示す。

```json
{"alternate_quotes":{"JPY-USD-RESET-W":{"slot_quote_key":"JPY-USD-BASIS-W","instrument":{"notional_reset":true,"spread_leg":"JPY","principal_exchanges":["INITIAL","FINAL"]}}}}
```

この銘柄の単位はbp、用途はCALIBRATION。対象ペアと日程はslot_quote_keyの枠から引く。公開時に各別銘柄が一意な既存の校正枠を指すこと、辞書の単位の整合を検査する。正常市場の入力は14校正枠と独立相場2件。createMarket／replaceMarketQuotesは判断IDから取込時のB3とquote_keyを取得し、別銘柄ならslot_quote_key、通常の校正銘柄なら自身のキーで枠を決める。採用可否は実銘柄のinstrumentと枠の要求規約の全項目を比較して決める。定元本枠とリセット型の不一致は市場更新前に422となる。

quote_versionにはnormalized_unitとquote_roleを必須で保存し、normalized_quoteビューにも両列を公開する。取込時の公開B3でQA専用ならQA、校正候補ならCALIBRATION、正規化単位は金利ならdecimal、FXならR3のbase_ccy・quote_ccyから得る価格単位（quote_ccy/base_ccy）。移行時は既存の正常版をdecimal・CALIBRATIONで埋める。不正な原行はquote_versionを持たない。

| 保存先 | キーと照合 |
|---|---|
| artifact、artifact_node | artifactは既存PKと生成buildへのFKを保ち、新形式で構成キー・構築方式・区間を保存する。単一quote_version_id・parent_artifact_id・terminal_df・annual_spreadはMULTI_CSAでNULL、旧形式には従来の商品別制約を課す。直接曲線のノードは（artifact_id,node_date）をPK、dfを有限・正・非NULLとする。全ピラーの集合、原点1、終端と設定の一致を採用時に検査。USDハブには原表記のペア、スポット日、生成入力から得た正かつ有限の当日価値S₀も固定する。導出には式版と親を保存し、独自ピラー0件。旧単一ノードの構築物は既存列でも読める。 |
| artifact_input、artifact_dependency | 直接入力のPKは（artifact_id,quote_key）。生成試行IDを持ち、（artifact_id,build_attempt_id）をartifactに、（build_attempt_id,quote_key）をbuild_inputに複合FKで結ぶ。双方に保存するquote_version_idも複合FKで一致させる（参照先に対応するUNIQUEを追加）。decision_idはそのbuild_inputから一意に引く。OISは2組、ハブは4組、導出は0組。依存は（child_artifact_id,role）をPKにし、parent_artifact_idをartifactに結ぶ。ハブは2役割、導出は3役割。キー集合・役割・親IDは設定と当該市場の採用先に完全一致させる。別市場で生成された親も、同じ原点・参照版・構築設定で当該市場が採用したIDを使う。 |
| market_component、build | 構築受付で市場・revision・選択キー・実行物と構築用集合、build_inputの採用集合、流用する親のIDを固定する。同一バッチ内の新しい親は生成後のIDに子を結ぶ。既存のリースと親ロック下で現行試行・市場状態・revisionを再照合し、全対象のノード・入力・親・採用を終端更新と一括保存する。1本でも失敗、又は失効した試行ならその試行からの採用は0件。前に成功した部分構築はその試行IDのまま残る。 |
| qa_run、qa_checkとその根拠 | QA単位に市場・revision・全構成の（キー,artifact_id）を固定する。各checkの既存PK（qa_id,check_no）に検査種別、対象キー／ペア、比較日・担保・診断コードを持たせる。複数の構築物・入力はcheckの子として役割付きのFKで保存し、当該QAの市場・revisionの採用集合から確定したdecision_idとquote_version_idの組を固定し、観測時刻・原行を引く。クロスの時点検査で使った銘柄と欠落キー、各辺の原スポット日・共通日・換算値を保存する。既存の単一artifact_idはAPIのkind別規則で定まる代表IDと一致させる。数値比較は入力値・計算値・符号付き残差が有限・非NULL。時刻不一致又は必須相場不足は3値NULL、対応する診断・passed=false・severity=REQUIRED。旧QAは各数値が必須の分岐に置く。 |

**構築の受付と封印**　B3は次の順でDBに保存する。DBが種別を判定できるよう市場の形式を作成時に公開BUILDと照合して固定し、構築物・QAは生成元市場の形式を継承する。

1. 市場をロックしてrevisionを検査し、実際に生成する構成と生成元の設定・実行物・Fixing集合を固定する。`build_input` は全採用判断のスナップショット。`build_parent(build_attempt_id,child_component_key,role,parent_artifact_id)` は先頭3列をPKとし、今回生成する子が使用する既存の親だけを固定する。同一バッチで生成する親は公開BUILDの役割から解決する。これらのスナップショットは受付で封印し、後の挿入・更新・削除を拒否する。ワーカーはbuild_inputとbuild_parent、同一バッチで解いた親、固定設定・集合から計算する。
2. BUILDで市場とrunの両方を扱う処理は、API受付、claim、heartbeat、完了・失敗、recoverのすべてで **market → run → attempt → 構築物** の順にロックする。claim・recoverは候補IDだけを読み、市場を先にロックし、1市場ごとのトランザクションで処理する。runを先にロックする共通走査からBUILDを除き、ロック後に状態・revision・current_build_id・current_attempt_idを再読する。リースがDB時計以上なら有効、未満なら失効。回収は期限を再確認し、現行の期限切れBUILDだけを失敗にする。
3. B3のartifactは生成元のrunとworkerのattempt_idを複合FKで結び、sealed=falseでのみ挿入する。DBトリガが現行BUILDING・revision一致・当該runのRUNNING／現行attempt・期限内を検査する。子3表は挿入時に親をロックし未封印を確認、UPDATE／DELETEを拒否する。既存の一律のartifact更新禁止はB3のfalse→trueだけ許し、他の列は同一であることを検査する。封印時にノード日・値、直接入力と生成時の判断、役割・親IDの完全一致を照合。親はすべて封印済みで、固定した流用親又は同試行で先に作った親に限る。遅延制約トリガで未封印のままのコミットを拒む。旧構築物は移行で来歴を補完して封印済みとする。
4. market_componentへの新規採用は上の現行試行が生成した封印済みIDを要求する。別試行のIDを挿す例外は複製時に限り、専用の複製処理でLOCKED親の同一キーの採用行を、新規DRAFTに同一トランザクションで写す。原点・R3・B3・実行物・必要なFixing・直接入力と親が一致することを検査する。複製による流用はDBの複製関数に限定し、通常の採用トリガは現行試行からの挿入だけを許す。完了更新時にも上記ロック下でDB時計と試行を再検査し、失効なら生成・子・採用のトランザクション全体を取り消す。旧試行が既存の採用行を書き換える経路は設けない。

**QAの確定と市場ロック**　B3のqa_runも同一トランザクションで未封印から封印する。採用集合（quote_key,decision_id,quote_version_id）、構成集合（component_key,artifact_id）と役割別の親、checksとその子を確定する。原行は固定したquote_versionからimport_id・row_noで引く。子の追加は未封印の親をロックして行い、遅延制約で未封印のコミットを拒否する。封印時に[種別ごとの対象・代表ID・原行・辺](execution_api.md#qa実行と履歴のチェック行)の集合、FX_CSA_SYNの115行の業務キーの過不足・重複、数値・診断・閾値・passedと総合合否を検査する。封印済みqa_runの更新・削除と、その子の追加・更新・削除をDBで拒否する。再QAは市場親ロック下で新ID・市場内単調増加のqa_seqを採番し、封印と現行参照の切替を一括保存する。警告確認は別の追記行を現行qa_idとcheck_noに結ぶ。必須失敗に確認は付けられない。B1/B2のQA_PENDINGでは従来のqa_check更新・警告確認経路を保つ。

B3の現行qa_idには、市場形式がB3のときにqa_id、それ以外はNULLを取る生成列b3_qa_idを使い、`(market_id,revision,b3_qa_id)` からqa_runの `UNIQUE(market_id,revision,qa_id)` へ複合FKを張る。QA失効はrevision変更と同時に参照をNULLにする。DBはB3のLOCKEDへの直接INSERTを禁止し、UPDATEの遷移トリガでOLD.state=QA_PENDING、NEW.qa_id=OLD.qa_idかつ非NULL、revision・入力条件の不変、同じ市場・revisionで最新の封印済みQA（qa_seqが最大）を要求し、そのpassed=trueを検査する。同一revisionで旧qa_idを先に親へ戻してもロックできない。市場親ロック下で現採用の判断・版・必須構成（FX_CSA_SYNでは9）・親IDをスナップショットと双方向の集合差で照合し、全必須合格と警告確認を検査する。必須構成数は公開BUILDから取る。すでにLOCKEDの市場には従来の停止操作だけを許す。旧ダンプの移行と新ダンプの復元では旧JPY債の98万円、新市場の各親と流用元の生成試行を元IDで照会する。[受入手順](acceptance.md#マルチcsa市場の構築と訂正の受入手順)

### FXフォワードの契約と評価試行の保存

先行商品の後の未使用番号に追加する。親trade_versionにproduct=FX_FORWARDを許し、取引日・発効時刻・ブック・登録参照版・担保は共通列を使う。FXで使う数量・売買・受渡日は下表の正本に置く。全状態のFX版で `CHECK (product <> 'FX_FORWARD' OR num_nonnulls(side,cf_ccy,notional,settlement_date,maturity_date,issuer_key,redemption_amount,purchase_amount,payment_rule,csa_id)=0)` を課す。既存の単一通貨商品の確定制約は商品別に維持する。

| 保存先 | キー・内容と確定時の検査 |
|---|---|
| fx_forward_terms | PK/FKはtrade_version_id。base_ccy、quote_ccy、side、base_amount・strike（有限numeric）、delivery_date。親がFXのDRAFTの間だけ編集可。未入力はNULL。確定時は取引日・発効時刻・ブック・登録参照版・担保とterms全欄が非NULLであること、参照R3のペア・営業日・金額範囲をAPIと同じ規約で検査する。 |
| payment | 版内の単一イベントFX_DELIVERYに安定したpayment_no 1=BASE、2=QUOTEを割り当てる。両行ともunadjusted_date=payment_date=T、各ccyと符号付きnumeric額は契約から求めた正確な値に一致。既存のIRS用leg・period_noはNULL、役割は番号から解決する。取引親ロック下の1トランザクションで2行・版の確定・有効区間・監査・操作受付を保存する。DBはCOMMITTED／SUPERSEDEDへの遷移と直接挿入時に必須termsと受払集合の完全一致を検査し、他商品へのFX受払、確定後の子の追加・更新・削除、子の付替えを拒否する。DB側も因子の十進係数・指数から積の保存範囲を丸め前に検証し、小数桁超過が0に丸まった受払を通さない。 |
| context_member、output_unit、unit_currency | 入力は固定した取引・条件版・担保と同じコンテキストの市場。1取引につきPV出力単位は1、期待する原通貨を版のbase_ccyとquote_ccyから2行に固定する。既存商品の移行では従来の1通貨。計算対象・失敗件数は単位を数える。 |
| unit_result、pv_cf | 試行のキー（job_id,attempt_id,trade_id,result_ccy）を継承。両通貨行の版はcontext_memberの同じ条件版。各CFはその試行の通貨行と同版のpaymentに複合FKで結び、result_ccy=payment.ccy、番号・支払日・契約額・取引担保と割引構築物が一致することを検査。 |
| fx_valuation_detail・相場の辺 | 親PK（job_id,attempt_id,trade_id）、条件版、固定market_id、状態、各評価値。BASE／QUOTEの両結果へ版・通貨を含む複合FKを張る。残存時の両割引IDは同市場のmarket_componentに（市場,構成キー,ID）で結び、構成の受払・担保通貨を照合。辺は親キー＋経路順をPKとし、原ペア・向き・S・採用判断／クォート版・元スポット日・共通日・S₀・換算値、両通貨のUSDハブ構築物IDと両日の係数を持つ。採用入力の組（market_id,quote_key,decision_id,quote_version_id）は固定市場のmarket_quote、ハブIDは同市場の採用構成に照合する。辺の数・順・向きはR3と契約ペアから求める。決済済みの評価値と空の辺はAPIのSETTLED分岐に一致させる。 |
| report_resultと換算根拠 | FXの物理表は試行内で1単位・指定報告通貨につき1行。各寄与に同試行・版・元通貨のPVを結ぶ。MARKET_SPOTの換算根拠は固定市場の当該原通貨→報告通貨の経路と両通貨の版を保存し、辺には価格明細と同じ来歴を持たせる。両寄与と合計が有限で揃って報告成功1件。換算だけの失敗では報告額NULL・診断付き1件とし、原通貨結果を成功のまま保持する。報告未指定・原通貨失敗は報告行0。経路が揃わなければ寄与は固定市場IDと不足原因を持ち、レート・日付NULL、辺0件。レート確定後の積の範囲超過なら全辺を残す。 |

**実装単位3で追加する物理表と移行。**

| 表 | キー・生成元 |
|---|---|
| output_unit | PVはunit_id=trade_id、PK(job_id,unit_id)。evaluation挿入時にDBトリガがそのcontext_memberから取引・条件版を写す。受付拒否は対象の計算結果を生成しない。evaluationにUNIQUE(job_id,context_id)、context_memberにUNIQUE(context_id,trade_id,trade_version_id)を設け、両方を同じcontext_idで複合FK参照する。 |
| unit_currency | PK(job_id,unit_id,result_ccy)、同じoutput_unitへのFK、単位内のseqを一意とする。通貨と順番は契約版から決め、FXはBASE=1・QUOTE=2、単一通貨はcf_ccyの1行。対象単位・通貨はジョブ受付の同一トランザクションで固定し、再実行は元の条件から新ジョブ用に作る。 |
| run.failed_attempt_id | 全件計算失敗を確定する評価試行のUUID。(run_id,failed_attempt_id)はattempt(run_id,attempt_id)への複合FK。FAILEDかつALL_UNITS_FAILEDの評価だけ非NULLで、published_attempt_idはNULL。その他はfailed_attempt_idがNULL。 |
| job_unit_error | PVのPK(job_id,unit_id)はoutput_unitへのFK。確定元attempt_id、source_ccy（FXはBASE、単一通貨はその通貨）、diagnostic_codeを必須とする。(job_id,attempt_id,unit_id,source_ccy)から同じ取引のunit_resultの既存PKへ複合FKを張る。終端処理で元行のpv IS NULL・コード一致と全必要通貨の同じ失敗を検査する。1取引1診断をunit_currencyへ展開してUNIT_ERRORSの通貨行を返す。部分失敗の失敗行にも同じ診断元を使う。 |
| 評価・換算の参照先 | market_componentにUNIQUE(market_id,component_key,artifact_id)、market_quoteにUNIQUE(market_id,quote_key,decision_id,quote_version_id)を用意して価格・換算の辺から参照する。版まで含む結果FKに対応する同列のUNIQUEをunit_resultにも設ける。 |

旧ダンプ移行では、既存evaluationと固定context_memberからoutput_unit・unit_currencyを補う。部分失敗はrun.published_attempt_id、全失敗は `run.status='FAILED' AND run.reason='ALL_UNITS_FAILED'` かつ `attempt.run_id=run.run_id AND attempt.attempt_no=run.attempt_no AND attempt.reason='ALL_UNITS_FAILED' AND attempt.ended_at IS NOT NULL` の一意の試行を使う。全失敗ではこの試行をrun.failed_attempt_idに固定する。その試行（部分失敗は公開試行）の診断付き失敗行だけからjob_unit_errorを作り、対象版・通貨・件数が一致しなければ移行をロールバックする。取消・基盤障害・受付拒否の確定診断は0件。移行後は確定診断に保存した試行IDから読む。旧単一通貨の報告行は公開PVからAPIが構成するので、旧ダンプ・旧実行物の再実行とも換算の物理行は不要。

**DBによる試行の書込みと公開。**

1. 合意解約条件を持つ通常PV、固定context_memberの取引版にFX_FORWARD又はSTIR_FUTUREを含む評価ジョブ、PV_WHAT_IF、又は報告通貨指定かつ報告通貨と異なる原通貨を1つ以上含む通常PVを対象とする（後者はunit_currencyで判定する）。対象ジョブでは、unit_result・pv_cf・解約精算の試行明細、pv_observation・pv_fra_observation・pv_floating_bond_observationと、FX価格・辺・報告・寄与、先物評価明細・日次行・決済根拠の各試行行にBEFORE INSERTトリガを置く。親runをSELECT FOR UPDATEしてから、RUNNING、published_attempt_id IS NULL、current_attempt_id=行のattempt_id（非NULL）、lease_until IS NOT NULLかつlease_until ≥ clock_timestamp()を検査する。対象外の取引・版・通貨は拒否する。これらの行のUPDATE／DELETEをDBで拒否する。これ以外の通常PVは既存経路を使用する。
2. 計算結果又は単位診断を確定する終端（COMPLETED、COMPLETED_WITH_ERRORS、FAILEDかつALL_UNITS_FAILED）へのrunのBEFORE UPDATEでは、ロック取得後のOLDから同じ状態・現行試行・期限条件を再検査する。完了2状態はNEW.published_attempt_id、上記1の対象ジョブの全失敗はワーカーが終端UPDATEで明示したNEW.failed_attempt_idが、非NULLのOLD.current_attempt_idと一致することを要求する。これで新旧両試行の件数が同じ全失敗でも、旧試行からの更新を拒否できる。全失敗時はNEW.published_attempt_id IS NULL。上記1の対象外の旧単一通貨通常PVで旧実行物が全失敗時にfailed_attempt_idを指定しない場合だけ、DBが親ロック下のOLD.current_attempt_idで補う。回収による再待機・基盤障害・取消には既存の状態遷移を適用する。
3. その試行の実際の（取引,条件版,原通貨）とコンテキストから求めた集合を双方向に比較する。同じFX取引に成功・失敗を混在させない。残存成功は有限PV 2行・契約に一致するCF各1行・価格明細1件・経路全辺。決済済み成功はゼロ2行・CFと辺0・SETTLED明細1件。価格明細・報告寄与の親PVは全て同じ試行の成功行（pv IS NOT NULL）でなければ公開を拒否する。失敗取引は同じ診断で両通貨額NULL、CF・価格・報告行は各0。
4. context.report_ccy IS NULLなら当該試行のreport_resultと子は0件。指定時は成功したFX取引に物理親1件・BASE→QUOTEの2寄与、異通貨精算を持つ解約版に物理親1件・期待通貨ごとに1寄与（下記の解約時規約を優先）、その他の単一通貨の非ゼロ異通貨取引に物理親1件・1寄与を要求する。通常PV・同日・前進に共通で、換算だけが失敗した取引もこの件数に含める。単一通貨でZERO／IDENTITYのときは物理親・寄与0件とし、公開済みunit_resultから1寄与を返す。原通貨失敗は報告行0件。試行・指定通貨・取引版・原通貨・方式と根拠の完全一致を照合する。取引ごとに数えた対象数=S+F>0、成功数S・失敗数FとNEWの3件数が完全一致し、F=0ならCOMPLETED、S>0かつF>0ならCOMPLETED_WITH_ERRORS、S=0ならALL_UNITS_FAILEDを要求する。
5. 終端トリガが同じトランザクションで失敗単位ごとのjob_unit_errorを確定し、attempt_idは部分失敗のpublished_attempt_id又は全失敗のfailed_attempt_idと一致させる。旧版ワーカーのrun終端更新でも同じ転記を行う。確定診断と固定された対象・通貨の表への直接書込みをアプリに許さず、移行後の生成は該当DBトリガに限る。終端済みrunの公開・確定診断の参照先を後から変更できない。検査不合格は終端更新・診断転記を一括で取り消す。

復元試験では、旧単一通貨ジョブと新しいFXジョブを同じ復元先で照会する。2通貨の契約受払から価格用曲線、相場の原行、生成試行へ逆引きし、複製した市場で流用中の曲線も元の生成IDを返す。元条件再実行は同じ契約版・市場・Fixing集合・R3・設定・評価版を使用する。[APIと状態別明細](execution_api.md#現物受渡fxの登録と評価)

### EURIBOR先物の入力版と清算明細の保存

実装時に `seed --stage 2 --profile euribor-future` で次の版を2025-06-12までに公開する。R3・B3・P3は形式の世代を指す。先物は次の専用キーのv1を使用する。同じ内容の再投入で参照版・設定・仕様IDを引き継ぐ。

| 公開キー | 収録内容 |
|---|---|
| REFERENCE EUR_STIR | scopesはEUR_STIR_LIVE・EUR_STIR_FINAL。EUR、SYN-BOOK-1、EUR翌日物（ESTR、ON）とEURIBOR（3M）、取引所・清算用と指数用の土日休カレンダー。future_specsの要素にcontract_spec_id、ICE Futures Europe／I、delivery_month=2026-06、上場期間、最終取引時刻とゾーン、H・U・V、指数・テナー、清算通貨EUR、EUR担保、multiplier=2500、trade_tick=0.005、最終価格刻み0.001と丸め規約を登録する。試験用の約定可能期間は2025-01-02からHの取引終了まで。getRefSetで公開済み要素を取得する。 |
| BUILD EUR_STIR_LIVE／EUR_STIR_FINAL | 設定と市場範囲は同名。構成キーはEUR_OIS（割引）、EURIBOR_3M（予測）、EUR_HW1F（モデル）。両方にEUR担保のEUR OISを持ち、各市場日の原点から1年・2年の年応当日（試験では営業日）に1回払い、ACT/360、log係数を線形補間する。LIVEはさらにEURIBOR/3M用の単一FRA（U,V）とHull–White用の2相場（a,σ）を別構成にする。予測は原点・Vの2ノード、範囲外はERROR。パラメータ集合はモデル・EUR・指数・同一市場日をキーとし、正規化2値と両入力版を固定する。FINALは清算確認だけに使える市場範囲で、必須構成はOISのみ。 |
| 両BUILDの清算銘柄辞書 | 上場期間の清算営業日ごとに ICE-I-202606-YYYYMMDD（DAILY）、Hに追加で ICE-I-202606-20260615-FINAL（FINAL）。quote_role=SETTLEMENT、raw_unitとnormalized_unitはpoints、倍率1。取込市場日が対象清算日に一致する原本から採用する。検索と市場への採用はimport_batch.build_setting_idで対象BUILD版を識別する。取込は種別・日付・有限値・公式最終値の刻みを検証し、日次価格に約定専用のティック検査を適用しない。清算価格の選択は市場に保存し、OIS・Q・モデルの構築入力には含めない。 |
| PRICING EUR_STIR_HW／EXECUTION EUR_STIR_EXEC | どちらも同じR3。モデルはEURIBOR_FUTURE_HW1F、時間ACT/365F、指数年数ACT/360、日次決済後。a・σの実数値は各市場から解決する。実行設定は原通貨集計、report_ccys=["EUR"]、報告換算MARKET_SPOT。 |

先物の取込ではa≤0又はsigma<0なら該当CSV行のvalueにINVALID_VALUEを保存し、quote_versionを作らない。sigma=0は正常行。

市場構築では[受入CSV](acceptance.md#euribor先物の登録清算と再実行)のOIS2本・FRA1本を各パー金利に戻す。先物用QAの必須行はOIS満期別2行（残差単位bp、閾値1e−6）、LIVEのみFRA1行（同じ閾値）とa・σ各1行（入力値とパラメータ版の値が正規化後に完全一致、a>0、σ≥0）。QAはOISの1年、2年、FRA、a、σの順にcheck_noを割り当てる。PARAMETERの残差は構築物の値から採用入力値を引いた十進値、tolerance=0、単位はaが1/year、sigmaがrate/sqrt_year。各行の対象構築物・入力版を固定し、FINALは2行、LIVEは5行で封印する。原点の係数1、全ノード正・有限、期間内の補間を構築時に検証する。LIVEで必須入力が欠ければ構築受付422 MISSING_QUOTE・該当構成と不足銘柄を返し、ロックできない。清算価格だけを差し替えた複製市場では全構築物の元生成IDを流用し、新revisionに対してQAを取り直す。3通貨9割引構成を前提とするFX_CSA_SYNのチェック行集合はその市場範囲に適用する。

| 保存先 | 一意性・書込みと参照 |
|---|---|
| future_terms・契約仕様 | PK/FK trade_version_id、termsの5欄と任意の約定時刻traded_at（APIでは共通欄）。仕様は(ref_id,contract_spec_id,delivery_month)で参照する。下書きで部分入力可。確定時は親のproduct=STIR_FUTURE・共通必須欄・仕様と日程・整数枚数・価格のティックをAPIと同条件で検査する。全版に `CHECK (product <> 'STIR_FUTURE' OR num_nonnulls(side, cf_ccy, notional, settlement_date, maturity_date, issuer_key, redemption_amount, purchase_amount, payment_rule, csa_id, collateral_ccy) = 0)` を課す。一覧・詳細のcf_ccyとcollateral_ccy、PV条件確認時のcontext_member.collateral_ccyは固定した仕様の清算通貨・担保通貨から解決する（ともにEUR）。確定に伴うpaymentは0件。確定後の契約・子の付替えをDBで拒否する。 |
| artifact_parameter | PK(artifact_id,parameter_name)。EUR_HW1Fのa／sigma各1行。quote_key、unit、正規化値value（有限numeric NOT NULL）を持ち、(artifact_id,quote_key)はartifact_inputへのFK。aはEUR-HW-A・1/year・value>0、sigmaはEUR-HW-SIGMA・rate/sqrt_year・value≥0。生成試行と採用判断はartifact_input→build_inputからたどる。未封印のモデル構築物だけが行を追加でき、封印時に名前の集合と採用版の正規化値の一致を検査する。封印後の追記および行の更新・削除を拒否する。 |
| vm_statement | statement_idがPK、(trade_id,version_no)と(trade_id,statement_id)が一意。前版へは(trade_id,previous_statement_id)から同表(trade_id,statement_id)への自己FK。`UNIQUE(trade_id) WHERE previous_statement_id IS NULL` と `UNIQUE(trade_id,previous_statement_id) WHERE previous_statement_id IS NOT NULL` の部分一意索引で起点と後続の分岐を防ぐ。登録時に有効な確定取引版を(trade_id,trade_version_id)で参照する。 |
| vm_receipt | PK(statement_id,receipt_key)、UNIQUE(statement_id,clearing_date,receipt_key)。返金は(statement_id,clearing_date,reverses_receipt_key)から後者への自己FK（DEFERRABLE INITIALLY DEFERRED）。元行のキーは通常受払でNULL。返金行を元行より先に送れる。 |
| 条件の先物入力 | context_memberの(context_id,trade_id,trade_version_id)から、同一取引の決済版と契約仕様に結ぶ。実装単位6の改訂対応版では親のtrade_version_idは評価時点の条件版とし、日付別の子に清算締め時刻・記録版・清算時の条件版・符号付き枚数を固定する。日付別の子は清算日で一意、(market_id,quote_key,decision_id,quote_version_id)で固定市場のmarket_quoteを参照し、仕様・限月・日・種別を照合する。H前は同市場のmarket_componentへ構成キー・IDを含むFKで予測とモデルを結ぶ。H以降は両IDがNULL。通常確認時に営業日から求めた期待日付・種別の集合との完全一致を検査し、その条件・子を一括で固定する。 |
| 先物評価明細・日次行・決済根拠 | 成功時の親を(job_id,attempt_id,trade_id,trade_version_id,result_ccy)で同試行のEURのunit_resultに結ぶ。日次行の親内PKはclearing_date。改訂対応版は各日の条件版・枚数を固定入力と照合し、各決済根拠は固定statement_id・receipt_keyを参照し日付を照合する。終端時に固定価格列の各日・比較元・発生額、決済日≤評価日の受払集合と符号付き合計、未決済額、親PVの一致を検査する。H前は理論明細とQ・モデル版、H以降はFINAL版が必須。決済額はこの台帳に保持し、pv_cfは0件。再実行も同じ原行・生成試行・決済版を参照する。 |

**決済明細の登録と条件確認の排他**

1. 新規のcreateVmStatementは操作IDを照合した後、行をロックする前にtrade_version、vm_statementの順でROW EXCLUSIVE表ロックを取る。同じtrade_idの`trade_version WHERE version_no=1` の1行をFOR UPDATEし、取引版が増えても初版・訂正で常に同じ行を使う。先物の取引版を確定・切替する処理も、trade_versionのROW EXCLUSIVE表ロックを取ってから第1版行をロックする。ロック取得後の同一サーバー時刻を業務時点と記録締切に指定し、trade_terms_atで有効な確定版を読む。登録時にDBでproduct=STIR_FUTUREかつversion_stateがCOMMITTED／SUPERSEDEDであることを検査する。明細のrecorded_atはこの時刻とし、前版の記録時刻より早ければ登録を拒否する。
2. 第1版行のロック下で封印済みの直前の明細版を再読し、要求のprevious_statement_idと照合する。DBは初版のversion_no=1、新版のversion_no=前版+1とcoverage_throughの非後退を強制する。新しい未封印の親に全受払を挿入し、子の書込みはその親をロックする。封印時に全行を対象として清算日が約定日～Hの清算営業日、clearing_date ≤ paid_on ≤ coverage_through、EUR建ての有限・非ゼロ額であることを検査する。返金は同版・同清算日の元行が存在し、逆符号で決済日が元行以降、参照鎖に自己参照・循環がないことを検査する。旧版との差分に必要な訂正理由も照合する。未封印でのコミット、封印後の親・子の変更・削除と子の追加を拒否する。封印・監査・操作受付は原子的に保存する。
3. confirmPvは入力解決の最初に既存のtrade_version、market、worker_runtime、setting、reference_set、fixing_versionに続けてvm_statementもIN SHARE MODEでロックする。全ロックの取得後に締切以前の封印済み最新版とその受払を読み、条件保存のコミットまで保持する。登録が先ならコミット後の版を締切込みで判定し、確認が先なら登録は待機する。封印済みの子は不変なので複数取引の確認中にも明細が混在しない。

output_unitは1取引1件、unit_currencyは仕様からEURを1件生成する。先物評価にも[試行の終端検査](#fxフォワードの契約と評価試行の保存)を適用する。親ロック後のDB時計で現行試行とリースを再検査し、部分成功のpublished_attempt_id／全失敗のfailed_attempt_idに結ぶ。失敗単位はEURのPVがNULL・job_unit_errorが1件、先物明細・日次行・CF・報告寄与は0件。報告EURの成功単位は従来の単一通貨と同じ読出しで1寄与。旧単一通貨版やFXには先物明細を要求しない。[APIの結果型](execution_api.md#euribor先物の登録決済評価)

## 評価日What-ifの条件と評価根拠の保存

実装単位5のマイグレーションには先行単位に続く未使用の番号を使う。既存のcontext・context_member・evaluation・試行表を使い、元のPVと派生PVを個別のcontext_idで保存する。実装前の通常PV、拒否ジョブ、元版の再実行を含むダンプは同じIDで読めることを移行条件とする。

| 保存先 | キーと確定時の検査 |
|---|---|
| context・pv_what_if | contextに目的PV／PV_WHAT_IF（旧行・旧INSERTの既定はPV）を持つ。pv_what_ifは子context_idをPK/FKとし、source_context_id、root_context_idをcontextへ、ジョブ指定時だけ(source_job_id,source_context_id)をevaluation(job_id,context_id)のUNIQUEへ複合FKで結ぶ。コンテキスト指定時のsource_job_idはNULL。modeはCARRY。子の評価日はcontext.valuation_date、t0はrootの市場、dとsはrootとsourceの評価日から読む。 |
| 元条件と構成員 | 新規に割り当てた子へ元と同じtrade_set_id、market_id、fixing_set_id、ref_id、価格・実行設定ID・eval_logic_id、全情報締切・業務時点とreport_ccyを写す。子のcontext_memberはrootの（取引,版,担保）集合との双方向の集合差が空であることを検査する。BUILD版・構築用Fixing集合は同じ市場から取得する。子が参照する先物価格列と決済明細版はrootのcontext_memberの確定入力を共有する。派生の先物入力は(root_context_id,trade_id,trade_version_id)で元の決済版・日別価格列を参照し、評価・結果も同じ経路で解決する。子のt1で通常PV用の価格充足検査をやり直して元列を書き換えない。 |
| 確認と診断 | 確認時のissuesを子条件に固定する。取引版・欠落観測・用途・集合や清算日・価格種別を保存し、その取引版は子の構成員に照合する。評価時の原因は同試行・取引で別途記録し、部分失敗はpublished_attempt_id、全失敗は明示したfailed_attempt_idからjob_unit_errorと原因行を確定する。報告換算だけの失敗原因はreport_result側に保存する。 |
| 係数と換算根拠 | 前進時に実際に割り引くpv_cfへ、同試行・取引・通貨・イベント・支払番号をPK/FKとする子を置く。元構築物IDは当該CFのdiscount_artifact_idと同一、元市場が採用する構成を参照する。t1、P、D₀(t1)、D₀(P)を保存し、係数は正・有限、親のdiscount_factorがその比であることを検査する。予測の観測には元Qの構築物・U,V・係数、実績の観測には固定集合員FKを使う。同日計算は元商品と同じ根拠形式。先物は発生・決済の日次行で根拠を保存する。 |
| 報告寄与 | CARRY_FORWARDは[既存の報告結果](#fxフォワードの契約と評価試行の保存)の試行・取引・原通貨・報告通貨に結ぶ。各辺の原クォートはroot市場の(market_id,quote_key,decision_id,quote_version_id)、係数は同市場の構成キー・構築物IDに複合FK。報告用担保USD・元／新受渡日・両日の係数・向きを照合する。寄与単位の失敗は同じ市場と解決できた日付・不足原因を残す。現物受渡FXの価格明細の係数は取引担保の元構築物と照会日から求めたCarry係数を検査し、各辺の元相場と派生価格を区別する。単一通貨のZERO／IDENTITYの読出し規約は従来通り。 |

**条件の生成。** 操作ID照合後、直前のコンテキストをロックして初回起動の有無を判定する（通常PVの初回起動も同じ行をロックする）。ジョブID指定ではそのジョブに結ぶ条件を選び、起点ジョブの状態を確認する。元市場の停止とworker_runtimeの生存・ハッシュを既存の受付と同じ時計・トランザクションで検査する。既に確定した通常PVだけをrootとし、直前が派生ならそのrootを継承する。新しく作る子から既に存在する封印済みの親だけを指せるようにし、自己参照、rootの付替え、派生を通常PVとして挿入する操作を拒否する。子の目的とpv_what_if行の1対1、max(t0,s)≤t1、固定列・構成員の一致をコミット時に検査する。親子参照・構成員・警告・操作受付を一括保存し、pv_what_ifを構成員・診断の挿入後に封印行として挿入する。遅延制約で派生contextに必ず封印行が1件あることを検査する。構成員・確定入力・確認診断への追記では子contextをロックし、封印行があれば拒否する。封印行と確定した各行の更新・削除もDBで拒否する。封印済み条件を参照する次の派生には別のcontext_idを割り当てる。通常PVの構成員・先物入力も確定後に追加・変更できないようにする。既存通常条件へは移行時に通常条件用の封印行を補い、新しい通常条件では遅延制約トリガでコミット時に自動生成する。条件の生成順序と旧ワーカーのINSERT形式を保つ。

**起動・試行。** evaluation.source_job_idはreplayの起点用とし、What-ifの初回はNULL、operation=PV。派生元ジョブはpv_what_ifに保存するので既存のsubmit_onceと操作別依頼キーの一意制約がそのまま効く。起動は依頼キーを先に照合し、未処理なら直前→子のコンテキスト、元市場、生存ワーカーの順にロック・再検証する。消費済みの子を別キーで再消費できない。起点ジョブの終端状態は不変で、未消費だった直前の条件の新規起動はその行ロックで直列化する。拒否時はREJECTEDと原因・子の消費を一括保存する。

元のeval_logic_idとPV_CARRYの照合には後述の封印済み宣言を使う。確認・起動時は元版に一致する生存ワーカーを選べばよく、通常PVの「生存版は1種類」の検査は派生に適用しない。取得後は固定したL1のワーカーが通常PV／派生PVの目的を判別する。PV_WHAT_IFには単一通貨だけのジョブも含めて[試行書込み・全失敗終端の検査](#fxフォワードの契約と評価試行の保存)を適用する。単一通貨の報告結果にも上記の通常・同日・前進の物理行規約を適用する。元係数・換算・診断の子も現行試行・有効リースを親runのロック後に検査して追記する。失効試行の子、異なる固定市場の構築物、失敗PVへの成功明細は公開できない。

復元時は元と直前の条件、評価・構築・Fixing・決済版、当時の実行物と両ハッシュを照合する。派生のreplayは同じ子と新job_idを持ち、元条件の市場が停止済みでも元条件の数値を再現する。[条件と復元の受入手順](acceptance.md#評価日what-ifの実装と再現)

### 円のCarry市場の構築とQA

JPY_CARRYの参照版に両scope・発行体SYN-ISSUER・SYN-JPY・SYN-ONを登録する。次はJPY_CARRY_BONDのBUILD.rules。市場作成時に公開BUILDから `market_format=JPY_CARRY` を固定し、構築試行とQAは同じ市場形式を継承する。

```json
{
  "format_version": 4, "market_format": "JPY_CARRY", "scope": "JPY_CARRY_BOND",
  "cf_ccy": "JPY", "collateral_ccy": "JPY", "calendar": "SYN-JPY",
  "business_day_rule": "MODIFIED_FOLLOWING", "day_count": "ACT/365F",
  "interpolation": "LOG_LINEAR_DF", "extrapolation": "ERROR", "qa_tolerance_bp": 0.000001,
  "units": {"JPY-CARRY-OIS-1Y":"%", "JPY-CARRY-OIS-2Y":"%", "JPY-CARRY-Z":"bp"},
  "components": {
    "JPY_DISCOUNT": {"type":"OIS", "index_id":"SYN-ON", "start":"MARKET_DATE", "payment_frequency":"TERM",
      "quotes":{"JPY-CARRY-OIS-1Y":{"tenor":"1Y"}, "JPY-CARRY-OIS-2Y":{"tenor":"2Y"}}},
    "ISSUER_Z": {"type":"ISSUER_Z", "issuer_key":"SYN-ISSUER", "parent_component":"JPY_DISCOUNT", "quotes":{"JPY-CARRY-Z":{}}}
  }
}
```

JPY_CARRY_ONはscopeを同名へ替え、unitsに `"JPY-CARRY-ON-1D":"%"`、componentsに次の1要素を追加する。

```json
{"SYN_ON_FORECAST":{"type":"SIMPLE_DEPOSIT","index_id":"SYN-ON","tenor":"ON","start":"MARKET_DATE","quotes":{"JPY-CARRY-ON-1D":{"business_days":1}}}}
```

publishSettingはscopeごとの構成・親・銘柄・単位と参照版の指数・カレンダー・発行体を照合する。2つのOISは営業日の市場日から開始し、各年応当日（月末を超える場合は月末）をModified Followingで調整した日に両脚を一括払いする。終端の重複又は非正の期間は構築不能。預金の満期は翌営業日。取込は両BUILDとも金利・Zを年率小数に正規化し、quote_role=CALIBRATIONとする。各市場には同じBUILD版で取り込んだ適格な採用判断を銘柄ごとに1件固定する。

| 構成 | artifactの入力・依存・ノード |
|---|---|
| JPY_DISCOUNT | artifact_inputに1Y・2Yの2件、親0件。artifact_nodeに市場日（1）と各調整満期の正・有限のDFを計3件。受入例の固定脚年数は調整済み日間の実日数/365。未公表の翌日物は同じ割引曲線の営業日間DF比で予測する。 |
| ISSUER_Z | Z入力1件、artifact_dependencyにrole=DISCOUNTの親1件、独自ノード0件。annual_spreadだけに採用Zの正規化十進値を固定する。領域は親と同じ。任意の有効日xで親の補間済みDFに exp(−Z×ACT/365F(t0,x)) を掛ける。 |
| SYN_ON_FORECAST | ON範囲だけ。預金入力1件、親0件、市場日（1）と満期の正・有限なQを計2件。満期のQは1/(1+r×実日数/365)。 |

JPY_CARRYのartifactは単一quote_version_id・parent_artifact_id・terminal_dfをNULLとし、annual_spreadはISSUER_Zだけ必須、他はNULL。artifactのmarket_formatは生成試行の市場形式に複合FKで結び、この形式別CHECKで旧形式の列制約と区別する。直接入力はartifact_inputから生成時のbuild_inputの判断・版へ、親は同じ市場で採用する封印済みartifactへ結ぶ。JPY_CARRYの場合だけqa_idを取る生成列carry_qa_idを設け、(market_id,revision,carry_qa_id)からqa_runの同じ市場・revision・qa_idへの複合FKを張る。生成・流用・ノードと入力の完全一致・有効リースの検査、QAの封印と現行qa_idの複合FK・ロック遷移には[構築・QAの封印規約](#マルチcsaの構築物とqaの保存)を適用し、対象集合だけを次の通りとする。

QAの業務キーは(kind=REPRICE,component_key,quote_key,comparison_date)。check_no順にOIS 1Y、OIS 2Y、Z、ON範囲なら預金を加える。比較日は各満期、Zは親の2Y終端。モデル値はOISの翌日物複利の累積利息を固定脚年数で割ったパー金利、Zは −log(信用DF/親DF)/年数、預金は (1/Q−1)/年数。比較値・モデル値とも年率小数を10,000倍してbpに揃え、丸め前の絶対残差≤1e−6 bpを合格とする。全行REQUIRED。DBは封印時とロック時に現revisionの採用集合、行キー3件／4件、各行の照合銘柄1件と使用構築物、合否を検査する。2Y入力の差替えはJPY_DISCOUNTとISSUER_Z、ZだけならISSUER_Z、預金だけなら予測だけを無効にし、いずれも再QAを要する。

### 派生評価の実行物・結果明細

**元評価版の機能宣言。** logic_capabilityのPKは(logic_id,capability)、logic_idはlogic_versionへのFK。登録処理は検証済みwheelの宣言集合を同じ実行物・依存ロックのハッシュ対に結ぶ。logic_version初回INSERTと同じトランザクションでlogic_capabilityを挿入し、logic_idごとの封印行（PK/FKはlogic_id）を確定する。宣言なしは空集合として封印する。既存版は移行時に空集合で封印し、旧登録コードの新規INSERTでは遅延トリガがコミット時に空集合を封印する。新形式では登録時にwheelの機能名一覧を封印行にも保存し、同じ遅延検査でこの一覧と能力行集合の完全一致を要求する。既存版の封印行は空の一覧を持つ。登録と能力のINSERTは同じハッシュ対のlogic_versionをロックし、封印後の追記、能力・封印行の更新・削除を拒否する。既存版への再登録は検証済みハッシュと集合が同じ場合だけ同じIDを返す。旧register_logicの同値UPDATEを許し、識別列・ハッシュの変更は拒否する。アプリロールには能力・封印表への直接書込みを許可しない。

pv_what_ifのeval_logic_idは子contextのUNIQUE(context_id,eval_logic_id)への複合FKで固定し、capabilityはNOT NULLでPV_CARRYに制限する。(eval_logic_id,capability)をlogic_capabilityのPKへ複合FKで結び、封印済みの集合に宣言のある実行物だけで派生できる。ダンプには空の封印も含め、復元時は集合・wheel・依存ロックのハッシュを照合する。

**起点の状態。** WHAT_IF_SOURCE_NOT_ELIGIBLEで子を受付拒否するときは、子のjob_idをPK/FKに、判定に使ったsource_job_id・source_context_id（evaluationへの複合FK）とsource_statusを保存する。コンテキスト起点なら初回消費ジョブを参照する。この不変行を子のREJECTEDと同時に確定し、同一キーの再送には保存した状態を返す。

**原通貨の原因。** 現行試行内のunit_issuesは同じ取引版に結び、(job_id,attempt_id,trade_id,code,業務キー)で一意にする。業務キーはコードごとに定めた非NULLのキー列（取引全体の原因は空タプル）で比較する。取引ごとの代表は[結果APIの順序](execution_api.md#評価日what-ifの確認と再実行)の先頭。終端時に同取引の全失敗通貨行とjob_unit_errorのdiagnostic_codeがそのコードに一致すること、部分成功・全失敗では確定元試行から全原因をたどれることを検査する。先物の理論値を保存する場合、q_u,q_vは評価日原点のQ係数で、元予測構築物・日付U,V,t1から検算する。

**FXの元係数。** fx_carry_originのPK兼FKはfx_valuation_detailの(job_id,attempt_id,trade_id)。元ペア共通受渡日v0、辺の積S（正・有限）を保存する。子のPKは親キー＋leg（BASE／QUOTE）。各脚に取引担保のdiscount_artifact_idと元曲線上のdf_at_origin_spot・df_at_valuation・df_at_spot・df_at_delivery（すべて正・有限）を保存する。照会日は順にv0・子評価日t1・明細のspot_date=v1・契約受渡日T。両脚のID・通貨は価格明細と同じで、固定市場の採用構成への複合FKを使う。

終端検査は前進時(t1>d)かつOUTSTANDINGで親1行・脚2行を要求する。原相場の辺のcommon_dateはv0、向きを適用したaligned_forwardの積はS。取引担保で `F(x)=S×[D_A(x)/D_A(v0)]/[D_B(x)/D_B(v0)]` を評価し、spot=F(v1)、spot_cash=F(t1)、forward=F(T)、各脚の派生係数=D(x)/D(t1)を明細・CFと照合する。元係数は保存した元構築物から同じ補間で再取得する。通常・同日の残存時は各辺のcommon_date=spot_dateを要求する。向きを適用したaligned_forwardの積は明細のspot、各辺の当日価値の積は明細のspot_cashに照合する。通常・同日・SETTLED・失敗ではcarry_origin親子は0件。元係数の親子にも現行試行のリースと変更禁止を適用する。

**報告換算。** pv_what_if封印時、t1>d、report_ccy非NULL、異なる原通貨を含む場合だけ、固定EXECUTION版のrules.what_if_report_collateral_ccyがUSDであることをDBでも検査する。元の通常PVはこのキーを必要としない。方法・報告件数・物理行の有無は[試行の終端検査](#fxフォワードの契約と評価試行の保存)に従う。非ゼロ異通貨の通常／同日はMARKET_SPOT、前進はCARRY_FORWARDで、取得失敗でも選択した方法を保存する。各寄与にnullableなcollateral_ccyとdiagnostic_detailを追加する。前者はCARRY_FORWARDの成功・失敗でUSD、それ以外はNULL。後者は[換算診断のAPI型](execution_api.md#評価日what-ifの確認と再実行)と同じキーのJSONB。寄与の親キー・固定市場に結び、コード、失敗工程、照会日と判明した区間の整合をCHECK／終端トリガで検査する。換算成功時はNULL、親の合計だけの失敗はreport_result.diagnostic_codeに記録する。旧版の診断詳細はNULLのまま読み出す。

## 日次PLとリスクの保存・復元

同じ計算コンテキストの下に側と期間受払を置き、試行で初めて分かる金額・構築失敗はジョブ側に保存する。結果表と成功単位のキーは[CF・結果とカバレッジ](#cf結果とカバレッジ)に従う。

| 保存対象 | キー・制約と根拠 |
|---|---|
| 二時点の条件 | `calc_context` に計測種別とPL目的。PLは `context_side` にBASE・COMPAREを各1行、リスクはBASEのみ。仮想PLは両側のtrade_set_idを同じFKにし、実損益は各側を独立に解決する。共有の参照版・設定・評価ロジックは親にだけ置く。対象取引は両端と期間受払の和集合としてコンテキストに固定し、採用理由（基準／比較／期間）を複数保持できる。期間だけの取引に架空の側の取引版を作らない |
| 期間イベントの固定 | `context_payment` のPKは `(context_id,trade_id,event_key,payment_no)`。計上日・種別・通貨、記録版・根拠条件版と受払への複合FKを固定する。VMは同取引の決済明細版・receipt_keyを参照する別種で、両方の出所を同時指定できない。仮想PLの先物は条件確認時に帰属検査用の比較側記録版、期間に重なる条件版・有効区間、経済条件の差分又は日程の欠落を取引単位に固定する。失敗時も証跡を残し、当該取引の受払を金額計算へ渡さない。確定済み契約額、又は金額式と必要観測キー・比較側のFixing集合、必要な判定市場・用途・選択締切、固定時の不足診断も保持。各記録版の受払日程に安定キー・発効時点・条件版FK・継承／置換／取消を記録し、訂正後の日付で期間検索できるよう（計上日,取引）を索引化する。同じ記録版・キーの有効範囲は重複不可。期間だけのCFの根拠版も検索可能にする |
| PLと報告換算 | `pl_result` は両側の版FK（対象外のみNULL）、側の状態・PV、期間CF和・PL。正式な `period_cf` は同一ジョブのコンテキスト内の受払を参照する。換算入力は側又は受払ごとに固定し、`report_result` の内訳に比較／支払日規則、採用市場・S・向き・受渡日・換算前後額、失敗なら不足キーを置く。途中日の換算市場は同一コンテキストの同一範囲・計上日で一度選び、d1の換算市場FKは比較側と一致させる。原通貨失敗なら換算行0件、換算だけの失敗は金額NULLの1件 |
| 定義版・項目 | シナリオ版の子に項目・適用順とショック、感応度版の子に出力項目・因子・CF/担保通貨・指数／ペア・バケット・対象クォート・単位・幅・方向／差分方式・結果単位を保存。定義の公開時に感応度の正のバンプ幅、分母の単位、対象と操作の対応、順序の一意性を検証する。コンテキストは公開定義のID・対象項目をFKで固定する |
| 市場共有と方向別評価 | 試行内の市場キーは（ジョブ,試行,基準市場,定義版・項目,バケット,方向,基準市場の構築時参照版・構築設定版・構築用Fixing集合の組,実行する `eval_logic_id`）。流用構成も生成試行の入力を使い、各構築物ID・生成元 `build_logic_id`・集合IDの対応を保持する。版違いの再現照合は試行・元構築物・実行版ごとに1回とし、元入力・検証値・成否を保存する。基準は共通のBASEキーとし、不要な次元は種別ごとの一意制約で重複を防ぐ。各キーに変更前後のクォート、利用した基準構築物、再構築ノード・依存と成否・診断を保存する。各取引×項目×方向は同じ試行の市場を参照し、原通貨・方向ごとのPV、先物の理論価格等を持つ。スポットバンプで固定した曲線の参照と報告用の方向別レートを逆引きできる |
| 出力・失敗 | `scenario_result, sensitivity_result` は定義上の出力単位と必要原通貨に属し、比較側・分母・最終値・単位を保存。正式な報告差は別行。段階2では `job_unit_error(job_id,unit_id)` が部分失敗と全単位失敗の確定診断の正本。確定元の `(job_id,attempt_id,unit_id)` を試行の単位へ複合FKで結び、全件失敗でも診断をたどれる。子の `(job_id,unit_id,cause_no)` にコード、該当通貨・側又は方向、幅・単位、クォート版・市場ID等を保持する。成功した片側の値は試行別の仮保存に残す。移行時は旧PVの全件失敗診断と、部分失敗で公開済みの失敗PV行を取引単位に対応付け、旧通貨・元試行を保持する |

サーバーの集計は終端時に確定した同一ジョブの単位と金額行を読む。原通貨は成功単位だけ、報告通貨はそのうち換算成功の単位だけを合計し、項目・通貨・表示単位ごとの件数は異なるunit_idを数える。換算失敗数の根拠は換算行の失敗状態。途中値・原因行数・通貨行数は成功単位数に加えない。[集計のAPI契約](execution_api.md#結果の集計と失敗診断)

PL-Dの04-17→18の例ではBASEが精算条件V2・PV 980,000、COMPAREもV2・PV 0。`context_payment` に `(取引,TERMINATION_SETTLE,1)`、日付04-18、V2を1件固定し、同じキーの `period_cf` に+980,000を保存する。R-Cでは1Y・2Yに別のunit_idを発行し、2Yの失敗単位から同じ試行の下方市場・2Yの採用クォート版・CSV原行を参照する。

**移行と試行の公開。** 物理表 `context, context_member` の既存PVをBASE側へ対応付け、旧ジョブID・旧評価版での読書きと再実行を保つ。共通ジョブ種別はEVALUATIONとし、計測種別・必要な評価版に対応するワーカーだけが取得する。新出力と方向別市場にも試行別の仮保存を加え、公開処理は対象単位数、必要原通貨・方向の充足、現行試行IDとリースを同じトランザクションで検査する。単位失敗の途中値は診断照会に限る。新規ジョブの派生市場は元のロック市場や採用クォートを更新しない。再実行では固定入力から派生市場を新試行に組み立て、元試行の結果と対応付ける。復元試験は旧PVの98万円に加え、期間だけの取引の元受払と、部分失敗した2Y下方のクォート・原因への逆引きを含める。[受入例](acceptance.md#日次plの受入例)

### 日次PLの取引改訂と条件の固定

実装単位6では先行単位の次の未使用番号から追加する。上の論理表と段階1の物理表を次のように対応させる。移行前の取引・評価・依頼キー・旧版での再実行を保持する。

**改訂の確定。** 物理trade_versionの初版（trade_id,version_no=1）を親ロックに使う。後続の下書き作成時に同じロック下で取引内の最大版番号+1を予約し、破棄後も再利用しない。前版は番号の直前に限らず、下書きが参照した最新確定の記録版。履歴には次を追加する。

| 保存先 | 制約 |
|---|---|
| trade_versionと改訂の子 | 初版以外は同一取引のsource_version_id、操作、理由、変更区間、差分を必須とする。業務状態は確定時ACTIVE又はCANCELLED。合意解約はACTIVEと終了日、登録取消はCANCELLEDで精算なし。確定後の条件は不変。COMMITTEDは取引ごとに最大1行。コミット順に記録時刻が逆転しないこと、同時ならversion_noが増えることを検査する |
| trade_effective_slice | 物理valid_rangeは空でない半開区間。記録版ごとに元の日程を複写し、変更区間だけを新条件版で置換する。既存の重複排除と同一取引FKに加え、初回発効からの連続性、前後の継承、条件版が同記録又は以前に確定済みであることを検査。trade_terms_atの記録選択順を保持し、通常検索・計算の対象判定で条件のCANCELLEDを除外する。履歴では取消も読める |
| payment・termination_payment | 各商品固有の契約日程・FKを維持する。解約版は元の契約条件を継承し、解約の子で元キー別の消滅／残存、残存確定額と根拠を固定する。精算は別表のPK(条件版,TERMINATION_SETTLE,1)で符号付き有限numeric、精算通貨、終了日以後の支払日を持つ。FXの2行等、元商品のpaymentには精算を追加しない。契約の残存CFを引く際は必ず終了条件を適用する |
| trade_payment_history | 取引内で不変の経済キー(event_key,payment_no)と、商品版内の明細番号を対応付ける。記録版・経済キーごとにvalid_rangeを排他にし、発効から次の変更まで継承・置換・取消を保存。取消にも旧根拠を保持する。actionはKEEP／REPLACE／VOID（初出はKEEP）。各キーの初出から区間を連続させ、上限なしの末尾を1件持つ。出所はpayment又はtermination_paymentの一方に条件版・版内キーを含めて複合FK。新記録には過去に計上したキー・取消も継承。移行時は初版のpaymentから同じキーで作り、取引ごとの日程と件数を照合する |

操作ID、親、下書きの順に直列化し、保存済みの前版IDとdraft_tokenを再検査する。旧版のSUPERSEDED化、新版、日程、受払、監査と受付を同時確定する。直接の確定や子の追記でも確定済み版の内容変更・異なる取引の参照・キー重複・日程との不一致をDBで拒否する。後日の改訂は既に固定した版を変更しない。

合意解約後の通常PVでも残存額と未決済の精算金だけを使う。先行単位で定めた未解約商品の期待CF集合・本体価格の検査は、終了日到来後は解約の子から求めた残存集合・合意精算の検査に切り替える。精算CFにはpaymentを参照するpv_cfとは別に、同一試行・取引の通貨行とtermination_paymentへ複合FKを持つ明細を設ける。解約条件を含む新規評価にはDAILY_PL対応版を要求し、旧条件は旧版のまま再実行できる。

- 終了後の債券はunit_resultの価格関連列をすべてNULLにし、価格用の元利金・経過観測を要求しない。確定残存額は解約版と同じ取引の元キー・条件版、符号付きnumeric額、必要な全実績版へのFKを持つ。残存CFは解約版のpaymentに結び、変動額では解約の子から確定額と実績版を引く。通常の再計算用観測子は作らず、終端で解約の子との完全一致を検査する。変動額は[契約額の再計算](#固定利付債の条件期間と価格の保存)と同じ整数演算で契約式の最終有理数を検証する。丸め前の中間結果をfloatに変換しない。
- 通常PVのunit_currencyは元の商品順（単一はCF通貨、FXはBASE、QUOTE）に、未登録の精算通貨だけを末尾追加し、支払後も同じ順で0を持つ。解約時は元のFX両脚等の通常の商品明細検査も残存集合の検査に切り替える。複数通貨なら全通貨を同じ試行で検査し、原通貨失敗はseq=1を代表にする。報告指定かつ原通貨成功なら物理report_result 1行、寄与はseq順に各1行でZERO／IDENTITYも含む。単一通貨なら従来の省略規約。PLはこれと別に両側と期間の通貨の和集合で扱う。
- 枚数改訂の先物も新規通常PVにDAILY_PL対応版を要求する。通常PVと実損益の清算日別の子は(取引,記録版,valid_range,条件版)で同じtrade_effective_sliceの一意キーへ結び、締め時刻の包含、枚数・方向を検査する。仮想の基準後は基準版を参照し、比較記録版の区間は帰属検査用に別途持つ。旧条件の日別列は未設定のまま旧単一版を使い、元条件再実行・What-ifは元の方式と清算履歴を引き継ぐ。

次は実損益の契約受払候補を取るSQL。時刻列と範囲はtimestamptz基準。経済キーごとの状態は比較取引基準時点で一意となる。計上日の絞込み後に、同じrecord_version_idの日程で[帰属判定](valuation.md#取引改訂と日次plの解決順)を行う。VMは別途決済明細から取る。

```sql
WITH known AS (
    SELECT DISTINCT ON (trade_id) trade_id, trade_version_id
    FROM trade_version
    WHERE committed_at <= :compare_record_cutoff
    ORDER BY trade_id, committed_at DESC, version_no DESC
)
SELECT h.*
FROM known k
JOIN trade_payment_history h
  ON (h.trade_id,h.record_version_id) = (k.trade_id,k.trade_version_id)
WHERE h.valid_range @> CAST(:compare_trade_as_of AS timestamptz)
  AND h.action <> 'VOID'
  AND h.payment_date > :d0 AND h.payment_date <= :d1
```

**PL_MULTI_CSAの市場形式。** [PL-E・H](acceptance.md#日次plの実装と検算)のBUILDは9本の通貨別構成にUSDのISSUER_Zを加えた10構成を必須とする。採用・構築試行・構築物・QAの各形式を一致させる。Zのannual_spread・入力・親・ノードの制約はJPY_CARRYのISSUER_ZをUSD-PL-ZとD_USD_USDに読み替える。封印時は入力17件、10構成、QAのキー集合116件と照合する。B3と同じ市場親ロック、形式別の現行qa_idの複合FKと遷移検査を適用する。旧B3とJPY_CARRYの必須集合は変えない。 rules.market_formatはPL_MULTI_CSA、scopeはPL_FX。B3の9構成と比較日・QA規則に次のrules.components.ISSUER_Zを追加し、rules.unitsにUSD-PL-Zのbpを追加する。公開時に発行体、親の通貨対とキー、単位、3通貨の暦を照合する。artifactの単一入力・親・終端係数列はNULL、Zの入力と親はartifact_inputとartifact_dependencyから辿る。QAのcheck_noは1〜115をB3と同順、116をWでのZのREPRICEとし、封印時とロック時に検査する。

```json
{"type":"ISSUER_Z","cf_ccy":"USD","collateral_ccy":"USD","issuer_key":"SYN-ISSUER","parent_component":"D_USD_USD","quotes":{"USD-PL-Z":{}}}
```

DAILY_PL_FXの参照規則はMULTI_CSAのcalendarsを継承し、issuersにSYN-ISSUER、payment_rulesにMODIFIED_FOLLOWING、currency_calendarsにUSD→SYN-USD、EUR→SYN-EUR、JPY→SYN-JPYを登録する。coupon_rulesのSYN-365-P0はUSD、calendar=SYN-USD、day_count=ACT/365F、Modified Following、遅延0。参照公開時に通貨ごとの暦と規約の一致を検査する。割引債の登録・DB確定は `calendars[currency_calendars[cf_ccy]]` で受渡・償還を調整する。旧単一暦の参照版だけは従来のcalendarを使う。

**ポートフォリオ版。** setting.kindのCHECKにPORTFOLIOを加え、この種別はref_id必須、状態はDRAFT→PUBLISHED→DEPRECATED又はDRAFT→DISCARDEDとする。他種別の状態制約は維持する。frozen_settingはPORTFOLIOに限り公開版のstateだけを利用終了へ更新できるよう変更し、終了・破棄後の更新と削除を禁止する。変更理由は版のreasonを上書きせず監査に残す。公開時は[抽出条件の契約](execution_api.md#取引改訂と日次plの入出力)を検査する。

settingにUNIQUE(setting_id,kind,ref_id)を設ける。pl_contextは親contextのUNIQUE(context_id,ref_id)への複合FKで同じref_idを保持し、(portfolio_version_id,portfolio_kind,ref_id)からsetting(setting_id,kind,ref_id)を複合FKで参照する。版指定時のみIDと種別がともに非NULLかつ種別PORTFOLIO、それ以外は両方NULLとする。封印時に公開状態とrulesの写し、抽出結果を照合する。確認済み条件は後日の利用終了でも起動・再実行できる。

**PLの確認トランザクション。** 既存のwriteと通常PVに合わせてREAD COMMITTEDで次を順に行う。

1. X-Operation-Idのpg_advisory_xact_lockを取得する。**次のSQL文**でoperation_receiptを読み、既存なら同じハッシュに保存済み応答、異なるハッシュに409を返す。待機前のスナップショットをこの照会に持ち越さない。途中で分離レベルを変更しない。
2. 新規要求だけ `LOCK TABLE trade_version, market, worker_runtime, setting, reference_set, fixing_version, vm_statement IN SHARE MODE` をこの順で実行し、全ロック取得後に解決時刻を1度取得する。以後その時刻で両側・期間の入力とワーカーの生存を判定し、コミットまでロックを保持する。日程や受払等の子は親と一括確定した不変行だけを参照する。
3. 条件・監査・操作受付を同一トランザクションで保存する。失敗時は全体をロールバックする。並行再送は先行処理が確定した場合にその応答を、失敗した場合に初回と同じ手順を使う。他の制約違反を再送成功として扱わない。

物理contextの目的にPLを加え、基準側の必須列と共通版を持たせる。PLは独立の構成員表を使い、context_member・pv_what_ifの挿入を禁止する。旧PVの物理表をBASEとして読む経路を変えない。

| 保存先 | PK・FKと封印時の検査 |
|---|---|
| pl_context・context_side | pl_contextのPK/FKはcontext_id。ACTUAL／HYPOTHETICAL、範囲・公開版と展開条件、period_cf_fx、eval_logic_idと封印済みのDAILY_PL能力を固定する。context_sideは(context_id,side)で2行。BASEは親の全時点・集合・市場と一致。d0<d1。仮想は取引基準時点・取引集合を継承し、比較記録締切は独立。各市場と参照版・設定、側ごとのFixing集合と締切を照合する |
| pl_trade_set・pl_member | 条件内の取引集合ヘッダを空でも作る。構成員PK(context_id,trade_set_id,trade_id)から同一取引の記録版・条件版、解決区間と担保を参照する。仮想では同一集合、実損益は別集合。各側の先物は別に決済版、公式価格の採用版、清算日ごとの条件版を保持する。VM帰属検査の両端B・E、仕様の帰属判定時刻、交差する全区間・欠落・候補明細・照合結果、期間だけの先物では最終帰属日Lを比較側の証跡として保存する |
| pl_target・pl_target_currency | (context_id,trade_id)とその子の通貨。両側・期間の和集合、理由集合、必要通貨と双方向の集合差が空、取引1件以上。入出金の有無が不明な期間保有先物は、該当する帰属区間と明細不足の証跡を要求し、PERIOD・清算通貨を持たせる。各側の参照は構成員がある場合だけ同じ集合の版に結ぶ。側の一方又は両方が空でもよい |
| context_payment | 同じ対象取引に結び、契約なら採用履歴の記録版・経済キー・区間、帰属条件版と元の受払を照合。通常のpaymentと契約の経済キーでは `VM:` 始まりをCHECKで拒否する。VMならevent_keyに予約接頭辞 `VM:` とreceipt_keyの全文、番号1を用い、(取引,決済版)からvm_statement、(決済版,receipt_key)からvm_receiptへのFKを検査。各行の通貨は対象通貨に限る。期間の実績は比較側の集合に含め、必要キーごとに使用版又は不足と全用途を残す。警告・未解決でも対象と出所を消さない |
| pl_fx_input | 報告指定時、側×通貨又は期間受払ごとに換算先と入力候補を保持する。途中日は(context_id,scope,market_date)で選択結果を共有する。使用可能な同一参照版の市場から、日付・両締切条件・順位を検査して1版又は不足を保存する。比較日換算とd1の受払は比較市場へ複合FK。途中日の市場なしはmarket_id=NULLとNO_ELIGIBLE_MARKET、市場内の経路なしは採用IDとMISSING_FXを区別して保持する。未知額には経路又は欠落を先に固定し、厳密なゼロと確定したら換算を省く。既知のゼロ・同通貨・報告指定なしは追加市場不要 |

確認完了時に親と全子を封印し、封印のないPL条件のコミット、封印後の行追加・更新・削除を拒否する。操作再送は保存済みの確認を返す。新規起動では条件をロックし、両側と選択済みの途中日市場をUUID順にロックして停止を再検査する。確認後の新規ロック版や実績の追加で選び直さない。市場停止と受付の順序は同じ市場ロックで決まる。

### 日次PLの試行と公開

1. evaluation挿入時に目的で分岐する。PLの出力単位は `pl_unit(job_id,unit_id=trade_id)` とその子pl_unit_currency。evaluationの(job_id,context_id)とpl_target・pl_target_currencyへ複合FKで結び、再実行時にも同じ対象を写す。PV用output_unitの単一条件版FKはそのまま使う。取得条件はEVALUATION、固定評価版・両ハッシュとDAILY_PL。旧版での取得を禁止する。
2. `pl_attempt_unit(job_id,attempt_id,unit_id)` を同一runの試行と出力単位に結ぶ。pl_resultはこれに通貨を加えたPKで両側の採用版、状態・金額を持つ。各側の割引・使用観測・清算日別根拠は同じ試行と固定入力に結ぶ。period_cfは試行単位と経済キーをPKにし、条件・取引・キーでcontext_paymentへ、通貨を含めてpl_resultへ複合FK。報告行のPKは試行単位。内訳は側と通貨又は受払を一意にし、経路の各辺から選択市場の採用判断・クォート版・構築物へ戻れる。
3. PLの試行に属するすべての行の挿入時に親runをFOR UPDATEし、RUNNING、未公開、当該current_attempt_id、非NULLかつ現在時刻以上のlease_untilを検査する。更新・削除は禁止。計算結果又は単位失敗を確定する終端でも同じ検査を行い、現試行だけで対象単位・通貨集合・両側・期間の期待キーを照合する。成功は全通貨の有限値、対象外の寄与0、同一通貨のCF和とPL式、報告指定に応じた換算行・内訳を要求。取引失敗は全通貨の金額NULL、正式CF・報告行0件、同じ代表原因を要求。途中値は試行診断に隔離する。
4. 上記の論理表のジョブ別一意性は確定元試行に限定して満たす。論理job_unit_errorのPL分は物理pl_job_unit_error(job_id,unit_id)に保存し、確定元試行をpl_attempt_unitへ複合FKで固定する。PV用のunit_resultへのFKを維持し、計測種別で読み分ける。成功ありならpublished_attempt_id、全取引失敗ならfailed_attempt_idを使い、失敗単位ごとの全原因・TRADE件数・終端状態と同時確定する。換算不足は報告行のみに保持。取消・基盤失敗・拒否の結果と確定診断は空。旧試行は充足判定・集計に使わない。[起動と結果](execution_api.md#取引改訂と日次plの入出力)・[移行と復元](acceptance.md#段階2の移行と復元の受入手順)

### リスク定義と基準条件の固定

実装単位7では[定義版と項目](execution_api.md#シナリオ感応度の定義と実行)をsettingの子に展開する。既存の定義・取引・ジョブを再採番しない。以下は上記の論理表に対する物理表と制約の追加分である。

| 保存先 | キー・検査 |
|---|---|
| risk_definition | PKはdefinition_id。setting.kindにSCENARIOとSENSITIVITYを追加し、この2種はPORTFOLIOと同じ状態遷移・理由・利用終了後の保護を適用する。定義のID・種別・ref_idと、対象のbuild_setting_id・定数BUILD・同じref_idをそれぞれsettingの一意キーへ複合FK。いずれも非NULL。構築設定版は1つに限定する |
| risk_item、risk_operation | PKは順に(definition_id,item_id)、これにseqを加えたもの。項目表示順は版内一意。シナリオは操作0件以上、感応度は操作1件とバケット・差分方式・幅の表示・分母規則を持つ。操作は親項目へ複合FK、対象入力と構成は当該BUILDの定義内に限定する。公開時にrulesとの全件一致、連番・因子・単位・適用可否を検証し、公開・破棄後は子の追加も禁止する |
| risk_context | contextの目的に上記2種を追加。context_idをPKに、親の目的・基準市場・eval_logic_idと、定義の種別・登録参照版・BUILDをそれぞれ親の一意キーへ複合FKで結ぶ。市場が当該BUILDを採用したことを検査する。実行版と定数RISKを封印済みlogic_capabilityへ複合FK。ポートフォリオを使う場合はPLと同じ評価用ref_id・種別・版の制約を適用する |
| risk_selection、risk_input | 選択項目は(context_id,definition_id,item_id)で一意。条件と公開項目の両方へ複合FK。入力は条件・構成ごとにロック市場の構築物、生成試行の参照版・構築設定・構築用集合・build_logic_idを固定する。採用判断・クォート版・原行、直接入力と親構成を子に持つ。固定スポット用の直接辺や流用した親の入力も含む |
| context_memberと評価用入力 | 基準の取引と条件版、必要原通貨、評価用参照版・設定・Fixing集合、観測の採用・予測・不足と期限、先物の日別枚数・清算価格・決済明細版、報告換算の経路又は不足を共通に持つ。取引の実績訂正で市場構築用集合を置き換えない。PLの比較側・期間受払とpv_what_ifは作成不可 |

確認は[日次PLと同じトランザクション](#日次plの取引改訂と条件の固定)を使う。READ COMMITTEDで操作IDのロック取得後、別のSQL文で受付を照合する。新規なら同順の入力表SHAREロック後の時刻で解決する。登録済み入力と固定対象、選択項目、基準の不足警告を照合して全体を封印し、監査・操作受付と一括保存する。未封印のままのコミット、封印後の追加・更新・削除を禁止する。新規起動で条件と基準市場をロックし、単回使用・停止と固定評価版を再検査する。再実行は元の封印済み条件を参照する。

### 方向別市場とリスク結果の公開

1. **対象。** evaluation作成時に目的で分岐する。risk_unitのPKは(job_id,unit_id)、一意キーは(job_id,trade_id,definition_id,item_id)。同一context_idでevaluation・context_member・risk_selectionへ複合FK。全取引と選択項目の直積に一致させ、必要な通貨をrisk_unit_currencyに列挙する。各(job_id,unit_id)内でresult_ccyとseqをそれぞれ一意とし、通常PVと同じ商品順に1から連番を付ける。未登録の解約精算通貨は末尾に加え、支払後も順序を保つ。PV用output_unit・unit_resultとPL用pl_unitへの重複登録を禁止する。取得条件はEVALUATION、固定評価版・wheelと依存ロックの両ハッシュ・RISK能力の一致。
2. **市場共有。** risk_marketのPKは(job_id,attempt_id,risk_market_id)。同じジョブの試行へ複合FK。方向は非NULL、BASEのときだけitem_idをNULLにし、`UNIQUE NULLS NOT DISTINCT (job_id,attempt_id,item_id,direction)` で基準も1件に制限する。定義・基準市場・版の組はジョブから、バケットは項目から一意に決まる。評価の(job_id,context_id)と条件の(context_id,definition_id)を非NULLの複合FKで結ぶ。確認時にrisk_selectionの子に予定方向を列挙して封印し、(context_id,definition_id,item_id,direction)へのMATCH SIMPLEの複合FKでBASE以外を照合する。BASEとitem_idのNULLは同値とする。空シナリオもBASEの全構成を参照するSCENARIO行を持つ。
3. **来歴。** 市場ごとの操作番号、変更前後の入力・単位・採用版、評価用スポットの差、検査値・閾値・成否と診断を残す。成功した各計算区間・構成は、基準構築物IDか同じ方向内の生成IDの一方に結ぶ。途中失敗は未生成の構成を参照せず、元入力・失敗操作・原因を記録する。新しいノード・親子・モデルと利用入力は試行内に保存し、通常の市場、構築物、QA、ロック、清算・VM履歴に追加しない。元入力の再現照合は(job_id,attempt_id,元構築物ID)で一意とし、評価版・比較値・許容差・判定を全方向で共有する。
4. **評価。** 基準・方向別の仮評価は市場のPKに取引・原通貨を加えたキーを持つ。基準は取引ごとに共用し、それ以外は市場の項目と取引で単位を特定する。risk_attempt_unitは(job_id,attempt_id,unit_id)で試行と対象単位の双方へ複合FK。risk_resultはこのキーに原通貨を加え、必要通貨へも複合FK。報告行は試行単位ごとに最大1行、換算寄与はその子に市場・通貨ごとに保存する。基準・方向・構成・診断へのFKはjob_idとattempt_idを含め、他試行の評価を参照させない。終端では各結果から参照する市場の項目・方向と当該単位の予定方向を照合し、同じ試行内でも別バケットの値を拒否する。
5. **書込みと終端。** 全試行行の挿入と結果確定で親runをFOR UPDATEし、RUNNING、未公開、当該current_attempt_id、非NULLかつclock_timestamp()以上のlease_untilを要求する。各行は完成時に挿入し、更新・削除を禁止する。終端では現試行に限り予定市場・方向、対象単位・必要通貨の期待キーと実績の集合を双方向に照合する。成功には基準と必要全方向の市場・全通貨評価の成功、有限値、[差分・分母・報告換算](valuation.md#ショックの適用順と再構築の判定)の一致を要求する。換算不足だけなら原通貨は成功。失敗単位の全通貨で金額・分母はNULL、正式な方向別評価・報告行は0件、判明した原因は1件以上とする。
6. **公開。** 成功ありはpublished_attempt_idにより論理scenario_result又はsensitivity_resultを確定し、全成功はCOMPLETED、部分成功はCOMPLETED_WITH_ERRORSとする。全単位失敗はFAILED・ALL_UNITS_FAILED、published_attempt_idはNULLでfailed_attempt_idを確定する。いずれも失敗分の論理job_unit_errorを物理risk_job_unit_error(job_id,unit_id)と原因の子行に保存し、確定元をrisk_attempt_unitへ複合FKで固定する。市場準備の失敗原因には方向・幅・単位を保存し、シナリオでは同じ定義項目の操作をseqで特定する。終端状態・件数・診断を同時確定する。片側の途中額と旧試行は試行診断に限る。取消・基盤失敗・拒否には確定結果・単位診断を作らない。[実行と照会](execution_api.md#シナリオ感応度の定義と実行)・[別DBへの復元](acceptance.md#段階2の移行と復元の受入手順)

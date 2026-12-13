# pyquant

JPY割引債の取引登録からCSV取込、カーブ構築、QA、マーケットデータのロック、PV計算までをブラウザで操作できる。評価結果の償還CFから割引係数・採用したCSVの原行をたどれる。マーケットデータを訂正した後も、確定した取引版とマーケットデータ版を指定して元ジョブを再現できる。[段階1の受入条件](docs/design/acceptance.md)

## 本人確認用の起動

WSL2のPython 3.12・Node.js 24・PostgreSQL 18を使用する。本人確認では対象コミットのクリーンな作業ツリーを開き、専用のロールとDB `pyquant_ui` を用意する。接続はローカルTCP、パスワードはWSLユーザー所有の `~/.pgpass`（600）から取得する。開発・レビューと同時に使う場合のDB・ポートの割当、作業ツリーの作成、DBのUTC設定は環境手順に従う。[環境構築](docs/environment_setup.md)

プロジェクトルートで依存関係を導入する。新しい作業ツリーでは仮想環境も作成する。

```bash
python -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
npm ci --prefix frontend
```

評価用wheelを一度ビルドし、実行時の依存ロックと一緒に保管する。同じコミットでも再ビルドによりwheelのハッシュが変わる場合がある。再実行と復元ではここで保存したファイルを使う。

```bash
mkdir -p dist
artifact_dir=$(mktemp -d "$PWD/dist/stage1.XXXXXXXX")
.venv/bin/python -m build --wheel --no-isolation --outdir "$artifact_dir"
cp requirements.lock "$artifact_dir/"
export PYQUANT_WHEEL=$(find "$artifact_dir" -maxdepth 1 -name '*.whl' -print -quit)
export PYQUANT_DSN='host=127.0.0.1 port=5432 dbname=pyquant_ui user=pyquant_ui'
scripts/run-local
```

起動スクリプトはDBに番号順のSQLマイグレーションを適用し、API、市場CSV取込・Fixing取込・構築・評価ワーカー各1つ、UIを起動する。Ctrl+Cで終了できる。再起動時は同じ `PYQUANT_WHEEL` と `PYQUANT_DSN` を指定する。既存データを保持したまま再起動できる。APIポートは `PYQUANT_API_PORT`、UIポートは `PYQUANT_UI_PORT` で指定できる。

旧版で送信済みの取引下書きPATCHは、更新後に同じ操作IDを再送すると409になる。旧版の受付記録では項目の省略と明示的な `null` を区別できないため、取引版を再取得し、未反映の変更があれば新しい操作として保存する。

別のターミナルで、起動した環境のAPIに初期参照版R1と設定版B1・P1・E1を投入する。コマンドは各版のIDを出力し、再送しても同じ版を返す。

```bash
PYTHONPATH=src .venv/bin/python -m pyquant.cli seed --api http://127.0.0.1:8002
```

段階2の後決めIRSの試験には、同じコマンドに `--stage 2` を付けて参照版R2・構築設定B2・価格計算設定P2・実行設定E2を追加する。Step 1aでは、確定レートの時点判定・IRSのPV・開始済みOISの校正をpytestで検証する。

Windowsブラウザで [本人確認用UI](http://localhost:5175) を開く。「版情報」でUIとAPIの完全なGit SHAが対象コミットに一致し、未コミット変更が両方 `false` であることを確認する。APIの入出力仕様は [ローカルAPI](http://localhost:8002/docs) で確認できる。

## Step 1bのFixing管理をAPIから確認する

この受入例は2025年4月18日のSYN-ON（ON）を登録する。専用の空DBと対象コミットのwheelを上の手順で準備し、API・ワーカーの起動前に共通の試験時計を指定する。

```bash
export PYQUANT_CLOCK_FILE=$(mktemp)
echo '2025-04-21T09:00:00+09:00' > "$PYQUANT_CLOCK_FILE"
echo "$PYQUANT_CLOCK_FILE"
scripts/run-local
```

別のターミナルで、最後の引数に表示された時計ファイルのパスを指定する。シードはR2・B2・P2・E2を検証・公開する。再現スクリプトはHTTPでCSVを送信し、下書き・確定ごとに時計を進める。再度最初から実行するときは、新しい確認用DBを使う。

```bash
PYTHONPATH=src .venv/bin/python -m pyquant.cli seed --stage 2 --api http://127.0.0.1:8002
.venv/bin/python examples/fixing_workflow.py --api http://127.0.0.1:8002 --clock /tmp/表示された時計ファイル
```

| 操作（パスは `/api/v1` 配下） | 照合する値 |
|---|---|
| `POST /fixing-imports` にR2の `ref_id` と `examples/fixing.csv` を送信。202の `Location` をGET | `SUCCEEDED`、原行2、3.65%、正規化値 `"0.0365"`、確定0件 |
| 10:05に `POST /fixing-versions` で取込ID・行2・前版nullを指定。10:10に `/fixing-versions/{版ID}/confirm` を同じ版のトークン・想定前版nullで実行 | F1を確定。初回メモは版詳細の `history` で確認できる |
| 12:45に同じ業務キーで公表12:30・7.30%の手入力下書きを作成。前版F1と訂正理由を指定し、13:00に確定 | F2が現行。F1詳細は `SUPERSEDED`、F2詳細の `reason` は訂正理由 |
| `GET /fixings?as_of=…` の採用版IDから `GET /fixing-versions/{版ID}` を開く | 10:09:59は0件、10:10・12:00・12:59:59はF1、13:00ちょうどはF2。12:00の版から元の取込ID、行2と `raw_line` を取得できる |
| 365 bpを手入力し、下書きの詳細をGET。照合後に `POST /fixing-versions/{版ID}/discard` で理由を指定 | 正規化値 `"0.0365"` が元CSVと一致。下書きは `DISCARDED` |

各更新はUUIDの `X-Operation-Id` を受け付ける。同じ要求の再送には元の操作IDを使う。選択可能な正常行は `GET /fixing-candidates?selected=false` で取込を横断して検索できる。並行確定・競合版の破棄と原行の再利用は、実PostgreSQLで次のAPI試験を実行すると再現できる。[合成CSV](examples/fixing.csv)・[HTTPでの再現スクリプト](examples/fixing_workflow.py)

```bash
.venv/bin/python -m pytest -q tests/test_fixing_api.py::test_history_concurrent_correction_and_csv_reuse
```

## Step 1cの後決めIRSを画面から確認する

上記の起動手順で専用の空DB、対象コミットのwheel、試験時計を用意する。最初は時計を `2025-04-18T09:00:00+09:00` にしてR2・B2・P2・E2をシードする。以下の日時はすべて日本時間。時計の変更は起動時と同じファイルへ時差付きの日時を書き込む。

| 操作 | 照合する値 |
|---|---|
| 4月18日に「取引」→「後決めIRSを登録」。R2、名目1,000,000円、固定PAY 0.0365、変動RECEIVE SYN-ON/ON・スプレッド0、両脚4月18日〜22日、TERM・SYN-365-P1で下書き保存→日程プレビュー→コミット | 4月23日払が2行。固定は−400円。変動は未定、観測対象日は18日と21日 |
| 時計を21日09:30にする。「マーケットデータ」のCSV取込で基準日4月21日・B2を選び、合成市場CSVを取り込んで両行を採用。「新規作成」でR2/B2・JPY_IRS_SYN、同じ市場日、観測・Fixing締切とも09:30、両入力を選ぶ。「構築」で2構成を構築→「品質確認（QA）」→ロック | JPY_DISCOUNTの割引係数1、SYN_ON_FORECASTの終端係数1/1.0002。2構成ともQAの残差は絶対値0.000001 bp以内 |
| 時計を10:05にする。「現在価値（PV）計算」でIRSと市場を明示選択。評価日4月21日、各情報締切10:05、P2・E2を指定し「条件を確認」。不足行の「登録候補を確認」から合成Fixing CSVを取り込んで行2を選び、10:10にF1を確定。「元の計算条件に戻る」を選ぶ | 必要2、実績0、予測1、不足1。元の締切10:05と、締切後10:10の確定版リンクが表示される。「この版を使う条件に変更」で実績1、予測1、不足0 |
| Fixing締切を12:00に変更し条件確認→PV計算を起動→結果を開く。元のジョブIDを控える | J1は **100.06円**。固定−400円、変動＋500.06円。変動脚の実績リンクからF1とCSVの行2、予測の参照区間は4月21日〜22日。予測リンクから構築物・構築試行を経て合成市場CSVの行3を開ける |
| F1詳細から「訂正版を作成」。12:45に実公表12:30、7.30%、訂正理由を入力して下書き作成→13:00にF2を確定。同じ取引・市場でFixing締切だけ13:00に変えて新規評価。次にJ1詳細で「同一条件で再実行」 | J2は **400.12円**、J3は **100.06円**。J3の実績リンクはF1。評価日を23日にすると残存CFは0行、PVは0円 |

[合成市場CSV](examples/irs_market.csv)・[合成Fixing CSV](examples/fixing.csv)・[受入例](docs/design/acceptance.md#金曜実績と月曜予測を使うirs)

APIで同じ例と開始済みOISの集合更新を再現するには、リポジトリ直下で次を実行する。専用の一時PostgreSQLと試験時計を使い、取引登録・市場構築・Fixing確定・PV起動のAPI応答を検証する。ブラウザ試験では決済後の残存CFと、DB復元後の同一条件再実行から実績・予測の原行までを確認する。開始済みOISの市場では、Fixing登録後に「市場の構築に戻る」で元の締切と不足内訳が開き、「この版を使う条件に変更」で実績1・予測1・不足0になる。「構築用集合を更新」を押すと新しい締切が保存される。

```bash
.venv/bin/python -m pytest -q tests/test_irs_workflow.py
.venv/bin/python -m pytest -q tests/test_browser.py -k "overnight_irs or market_fixing_return"
```

## 前決めIRSを画面から確認する

上の「本人確認用の起動」に従って空の確認用DB、対象コミットのwheelと環境変数を準備する。`scripts/run-local` の実行前に試験時計を設定する。以降はすべて日本時間。

```bash
export PYQUANT_CLOCK_FILE=$(mktemp)
echo '2024-12-27T08:00:00+09:00' > "$PYQUANT_CLOCK_FILE"
echo "$PYQUANT_CLOCK_FILE"
scripts/run-local
```

別のターミナルで次を実行する。JPY_TERM v1、構築設定JPY_TERM_DISCOUNT・JPY_TERM_3M、価格計算設定TERM_IRS、実行設定JPY_TERM_EXECを公開する。STANDARDの既存版と併用でき、再投入時は同じIDを返す。

```bash
PYTHONPATH=src .venv/bin/python -m pyquant.cli seed --stage 2 --profile term-irs --api http://127.0.0.1:8002
```

[本人確認用UI](http://localhost:5175)の版情報を確認し、表の順に操作する。試験時計を進めるには、起動時に表示したファイルへ `2024-12-31T11:04:00+09:00` のように時差付きの日時を書き込む。

| 時計と操作 | 照合する値 |
|---|---|
| 2024年12月27日に「取引」→「前決めIRSを登録」。JPY_TERM v1・SYN-BOOK-1・JPY・100万円、固定支払0.03、変動受取SYN-TERM／3M・スプレッド0、両脚2025年1月2日〜4月2日・TERM・SYN-360-P0で下書き保存→日程プレビュー→コミット | SYN-JPYの営業日に従い、4月2日払の固定−7,500円、変動は「評価時に決定」。観測は12月31日、公表期限11:00 |
| 同日に別の取引として両脚の終了日を5月2日、頻度を3M、スタブをSHORT_FINAL、ロール日を2に変更。「端数期に使用する金利」に「通常の3か月金利」を指定して保存→プレビュー→コミット | 受払4行。最終期の観測は3月31日、指数期間は4月2日〜7月2日、利息期間は4月2日〜5月2日 |
| 12月31日11:04に「確定レート」で取込参照版JPY_TERM v1を選び、[合成Fixing](examples/term_fixing.csv)を取り込む。原行2から下書きを作り、11:05に確定 | 実績F1は4%、正規化値0.04 |
| 2025年3月3日09:30に[割引のみのCSV](examples/term_discount.csv)を基準日3月3日・構築設定JPY_TERM_DISCOUNTで取り込み、1行を採用。市場を新規作成し、同日・同設定・JPY_TERM v1、観測とFixingの締切は同日09:00とし、採用行を選択。構築→品質確認（QA）→ロック | 割引1構成。4月2日の割引係数0.99 |
| 3月3日正午に通常期の取引詳細から「この取引でPVを計算」。評価日は3月3日、基準日時・締切5項目は同日正午、最新市場の範囲はJPY_TERM_DISCOUNT。必要な確定レートを照会→条件確認→PV計算 | **+2,475.00円**。変動明細から実績F1とCSV原行2に進める |
| 3月28日09:30に[予測付きのCSV](examples/term_market.csv)を基準日3月28日・構築設定JPY_TERM_3Mで取り込む。2行を採用し、同じ手順で当日09:00締切の市場を構築・QA・ロック | 割引と3M予測の2構成。構築用のFixing集合は空 |
| 3月28日正午に[PV計算](http://localhost:5175/calculations/pv)で端数期付きの取引だけを選ぶ。参照セットJPY_TERM・v1、評価日3月28日、基準日時・締切は同日正午、最新市場の範囲はJPY_TERM_3M。照会→条件確認→PV計算 | 実績1、予測1、不足0。最終期は91日間の予測年率4%を30日分適用し、割引後の寄与は+825円。取引全体は **+3,321.41円**。予測曲線→構築試行→パーFRAの原行3までたどれる |

[受入例](docs/design/acceptance.md#前決めirsの実装と検算)の予測+4,950円、公表期限前後、訂正後+3,712.50円と元ジョブの再実行は、専用の一時PostgreSQLで次の試験を実行すると再現できる。訂正と端数期付き取引には別々のDBを使う。

```bash
.venv/bin/python -m pytest -q tests/test_term_irs.py tests/test_browser.py::test_browser_term_irs
```

## 順番に画面で確認する

1. **取引**。「割引債を登録」で契約に使う参照データ版、取引ブック、受払通貨を確認する。初期値は買い、約定2025-04-10、受渡04-14、売買代金975,000円、償還2026-04-15、額面金額・償還金額1,000,000円。「下書き保存」→「受払日程を確認」と進み、「取引を確定」を押す。照合した内容は任意でメモに残せる。一覧から開き直し、保存した条件と支払・償還の2件を確認する。
2. **マーケットデータ**。「CSV取込・取込履歴」でデータ基準日2025-04-15、構築設定B1を選ぶ。[初回CSV](examples/market.csv)を選ぶと欄に `market.csv` と表示される。「取込を開始」し、行2と行3の値・単位を確認して「採用」を押す（初回採用はメモ任意）。「マーケットデータを新規作成」で2行を選び、下書きを作る（作成目的は任意）。「構築」で2つの対象を構築する。「品質確認（QA）」で残差を確認して「評価用にロック」を押す。円の基準割引係数は約0.9900988761、信用調整後は約0.98となる。
3. **評価**。確定した取引の「この取引を評価」で、評価日2025-04-15、「締切までの最新の版を使う」、報告通貨未指定を選ぶ。手動確認で登録した版を使う場合、各情報締切には画面を開いた時点の初期値を使える。「条件を確認」でマーケットデータ版と確定レート（Fixing）0件を確認して計算を起動する。「PV結果」に **980,000.00 JPY**、Clean・Dirty各98.000000、償還CF 1件が出る。元ジョブIDとマーケットデータIDを控える。
4. **マーケットデータの訂正**。元の版の「履歴・利用」で訂正版を作成する理由を入力し、「訂正用に複製」を押す。[訂正CSV](examples/corrected.csv)を別取込で採用する。複製先の「入力」で112.522412817563 bpの行を選び、変更理由を入力して差し替え、再構築・品質確認・ロックを行う。元の版には、利用を停止する理由と後継マーケットデータIDを入力して「利用を停止」を押す。
5. **再現**。同じ取引から新たに条件を確認して起動すると、訂正版で **979,020.49 JPY**。元ジョブの「同一条件で再実行」は別の実行IDで **980,000.00 JPY**。結果の償還CFから構築物を開き、2つの版が同じ基準カーブと異なるスプレッドのCSV行を指すことを確認する。

設計の指定時刻（M1ロック15:45、M2ロック16:20など）を厳密に再現する自動試験は、専用DB・プロセスの `PYQUANT_CLOCK_FILE` にUTCオフセット付きISO日時を設定する。通常起動の記録時刻には実時計を使う。リースと生存通知には常にPostgreSQLの時計を使う。[合成入力と判定値](docs/design/acceptance.md)

## 自動検証

```bash
(cd frontend && npx --no-install playwright install --with-deps chromium)
.venv/bin/python -m pytest -q
npm run generate:api --prefix frontend
npm run build --prefix frontend
```

WSLでChromiumの起動が `libasound.so.2` の不足だけで失敗する場合、Ubuntu 26.04では `sudo apt install libasound2t64` で補える。管理者権限のないレビュー環境では、次のように同じライブラリを一時展開し、pytestの子プロセスに渡して試験できる。

```bash
browser_libs=$(mktemp -d)
(cd "$browser_libs" && apt-get download libasound2t64 && dpkg-deb -x libasound2t64_*.deb .)
LD_LIBRARY_PATH="$browser_libs/usr/lib/$(dpkg-architecture -qDEB_HOST_MULTIARCH)${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" .venv/bin/python -m pytest -q
```

pytestは一時ディレクトリ内に専用のPostgreSQL 18クラスタを起動し、試験ごとに空DBを作る。数値回帰、API・ワーカー結合、別DBへのdump/restore、Playwrightによる登録から訂正・再実行までの実ブラウザ試験を含む。Playwrightは空きポートのAPI・UIと対象wheelに一致するワーカーを使い、後決めIRSの試験ではFixing取込を含む4種を起動する。API・各ワーカーの接続プール上限は4。OpenAPI型を再生成した後、確認対象のコミットでは `git diff --exit-code -- frontend/src/api-schema.ts` が成功する。

## 保存と復元

`pg_dump -Fc` のDBバックアップ、当時のwheel、対応する `requirements.lock`、Git SHAを保管する。復元は元環境から独立した空DBへ行う。以下は所有者ロールとUTC設定を準備済みの復元専用DBで実行する例。API・ワーカーは準備完了後に起動する。

```bash
/usr/lib/postgresql/18/bin/pg_dump -Fc -f /tmp/pyquant-ui.dump "$PYQUANT_DSN"
export PYQUANT_DSN='host=127.0.0.1 port=5432 dbname=pyquant_restore_01 user=pyquant_restore_01'
/usr/lib/postgresql/18/bin/pg_restore --no-owner --no-acl --single-transaction --exit-on-error -d "$PYQUANT_DSN" /tmp/pyquant-ui.dump
# PYQUANT_WHEEL はバックアップ時に保存したwheelの絶対パス
python -m venv dist/restore-venv
export PYQUANT_PYTHON="$PWD/dist/restore-venv/bin/python"
"$PYQUANT_PYTHON" -m pip install --require-hashes -r "$(dirname "$PYQUANT_WHEEL")/requirements.lock"
"$PYQUANT_PYTHON" -m pip install --no-deps "$PYQUANT_WHEEL"
"$PYQUANT_PYTHON" -I -m pyquant.cli prepare-restored-db
PYQUANT_API_PORT=8003 PYQUANT_UI_PORT=5176 scripts/run-local --installed
```

`--installed` はPythonの隔離モードで導入済みwheelのAPI・マイグレーション・ワーカーを起動する。UIは起動した作業ツリーのものを使うため、版情報画面でUIとAPIそれぞれのSHAを確認できる。

復元準備はコピー元ワーカーの生存登録を失効させ、残っていた古いリースを回収する。履歴には元の試行と計算ロジック版が残る。復元用の作業ツリー、インストール済み依存版、保管wheel、依存ロックを照合したワーカーで再実行する。利用可能な評価版が一致しないときも、復元した元ジョブのPVと入力版は参照できる。

# 段階1の開発環境構築

Windows 11のブラウザから、WSL2上のUI・APIを開く。PostgreSQL、取込・構築・評価ワーカーも同じUbuntuで動かす。最初の到達点は、本人が確認用DBでJPY割引債を登録し、一覧から同じ取引版を開けること。市場構築やPVの完成を待たずにここで画面確認を行う。[技術構成](plan.md#環境技術構成)・[実装と確認の分担](implementation_policy.md)

初回の管理者操作とダウンロード（APT、systemd、DB・ロール作成、pyenvの更新とビルド、pip・npm・Playwrightの取得）は本人の通常のWSLターミナルで実行する。Codexは実装に合わせて依存ロックと実行手順を用意し、Antigravityは同じ候補SHAでレビュー・テストを行う。

## 1. 手元と作業環境を照合する

2026-11-29にCodexから読み取れた状態を示す。Windows側のサービスやGit履歴の見え方は、本人の通常のWSLターミナルでも確認する。

| 項目 | 観測した状態 | 構築時に行うこと |
|---|---|---|
| WSL・Ubuntu | WSL2カーネル、Ubuntu 26.04.1 LTS、x86_64 | 既存のUbuntuとLinux側の作業ディレクトリを使う。Windows PowerShellの `wsl -l -v` で対象ディストリビューションのVERSIONが2であることを確認 |
| Python | 通常の `python3` は3.14.4。pyenvには3.12.11があり、手元のインストール定義は3.12.14まで | 3.12系の初回検証候補は3.12.16。pyenvの定義を更新し、プロジェクト単位で選ぶ。[Python 3.12.16](https://www.python.org/downloads/release/python-31216/) |
| Node.js・npm | fnm経由でNode.js 24.20.0、npm 11.19.0 | 導入済みの24系LTSを初回候補とする。動作を確認したパッチを開発・レビュー・画面確認でそろえる。[Node.jsリリース一覧](https://nodejs.org/en/about/previous-releases) |
| PostgreSQL | サーバー・クライアント18.6、PGDGのAPT候補18.7。`18/main` は作業環境から接続確認できず | 通常のWSLでクラスタと使用状況を確認し、18.7を初回検証候補にする。導入日が異なる場合は公式の現行18.xを確認する。[PostgreSQLサポート表](https://www.postgresql.org/support/versioning/) |
| Git・プロジェクト | 設計文書あり。作業環境からはGitのHEADを解決できず、アプリ・依存ロック・マイグレーションは未作成 | 本人のWSLで既存履歴の有無を確認する。段階1の最初の実装に、依存を固定するファイルと起動・テスト手順を含める |

通常のWSLの対話シェルでプロジェクトルートへ移り、次を実行する。GitのルートとHEADが得られたらその履歴を使う。既存リポジトリが別の場所にあればそこを作業先にする。本当に新規のディレクトリであれば `git init -b main` で開始し、Codexが公開対象の設計文書と除外設定を確認して初回コミットを作り、作業ブランチに移る。新しいPCでWSLが未導入の場合のみ、管理者PowerShellで `wsl --list --online` からUbuntu LTSの名前を確認し、`wsl --install -d <表示名>` で導入する。[MicrosoftのWSL導入手順](https://learn.microsoft.com/en-us/windows/wsl/install)

```bash
git rev-parse --show-toplevel
git rev-parse --verify HEAD
git status --short --branch
pyenv versions --bare
node --version
npm --version
pg_lsclusters
apt-cache policy postgresql-18
```

## 2. WSL内でPythonとNode.jsを固定する

本人のWSLで、pyenvがPythonをビルドするためのコンパイラ・OpenSSL等の開発パッケージを用意する。既存環境では `pyenv update` が利用できる。別の導入方法ではその方法でpyenvとpython-buildを更新する。以下はプロジェクトルートで実行する初回候補の例。仮想環境は作業ツリーごとに作る。[pyenvのUbuntu用ビルド依存](https://github.com/pyenv/pyenv/wiki#suggested-build-environment)・[Pythonのvenv](https://docs.python.org/3.12/library/venv.html)

```bash
pyenv update
pyenv install -s 3.12.16
pyenv local 3.12.16
pyenv exec python -m venv .venv
.venv/bin/python -c 'import bz2, lzma, sqlite3, ssl, sys, venv; from zoneinfo import ZoneInfo; print(sys.version, ssl.OPENSSL_VERSION, ZoneInfo("Asia/Tokyo"))'
```

**対話シェルのNode.js**　本人のBashでは `~/.bashrc` で `$HOME/.local/share/fnm` をPATHに加え、`eval "$(fnm env --use-on-cd --shell bash)"` を有効にする。新規環境で該当版がなければ先に `fnm install 24.20.0` を実行する。初回はプロジェクトルートに版ファイルを作り、既にある作業ツリーではコミット済みのファイルを使う。[fnmの使い方](https://github.com/Schniz/fnm)

```bash
printf '%s\n' 24.20.0 > .node-version  # 初回のみ
fnm use
node --version
npm --version
```

**非対話シェルのNode.js**　Codex・Antigravityのスクリプトは各作業ツリーのルートで次を実行できる。fnmの絶対パスと版ファイルを渡すので、対話用の初期化を必要としない。フロントのディレクトリでnpmを実行する場合も、その作業ツリーの `.node-version` の絶対パスを `--using` に渡す。

```bash
"$HOME/.local/share/fnm/fnm" exec --using=.node-version -- node --version
"$HOME/.local/share/fnm/fnm" exec --using=.node-version -- npm --version
```

候補の期待値はPython 3.12.16、Node.js v24.20.0、npm 11.19.0。Codexは検証した `.python-version`、`.node-version` と使用したnpm版をコミットし、OS・パッケージの実測版を記録する。

## 3. PostgreSQL 18を準備し、接続を確かめる

本人が通常のWSLで管理者操作を行う。既存の18系クラスタにデータがあれば、パッケージ更新前に利用者・DB・バックアップを確認する。PGDG登録済みの環境では下の最初の2行を省略できる。APT候補を確認してからサーバーとクライアントのメジャーを指定して導入する。[PostgreSQL公式Ubuntu手順](https://www.postgresql.org/download/linux/ubuntu/)

```bash
sudo apt install postgresql-common
sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh
sudo apt update
apt-cache policy postgresql-18
sudo apt install postgresql-18 postgresql-client-18
pg_lsclusters
```

実機レビューではWSLの `systemd=true`、`postgresql.service` は有効、`18/main` の `start.conf` は `auto`。通常のWSLで `systemctl status postgresql@18-main --no-pager` を確認し、停止中なら `sudo systemctl start postgresql@18-main` で起動する。自動起動は `systemctl is-enabled postgresql.service` と `start.conf` の両方で確認し、親サービスが無効なら `sudo systemctl enable --now postgresql.service` を使う。次のWSL起動時にも対象クラスタがactiveであることを確認する。新規導入で18のクラスタが1件もない場合に限り `sudo pg_createcluster 18 main --start` で作成する。以下はポート5432の例。別ポートなら以降もその値を使う。

```bash
pg_isready -h 127.0.0.1 -p 5432
sudo -u postgres psql -X -p 5432 -d postgres -c 'SHOW server_version' -c 'SHOW data_directory' -c 'SHOW listen_addresses' -c 'SHOW max_connections'
sudo -u postgres psql -X -p 5432 -d postgres -c 'SELECT rule_number, type, database, user_name, address, netmask, auth_method, error FROM pg_hba_file_rules ORDER BY rule_number'
/usr/lib/postgresql/18/bin/pg_dump --version
/usr/lib/postgresql/18/bin/pg_restore --version
```

データ領域がLinuxファイルシステム上にあり、待受がループバックに限定されていることを確認する。HBAは適用順に読み、各アプリロールのIPv4接続で最初に一致する規則が `127.0.0.1/32` の `scram-sha-256`、設定エラーが0件であることを確かめる。変更後は設定を再読込し、下記のTCP経由でログインを試す。専用クラスタの待受を変更する場合は `sudo pg_conftool 18 main set listen_addresses localhost` を設定し、`sudo pg_ctlcluster 18 main restart` の後で再確認する。他用途と共用するクラスタの既存サービスに影響する場合は、別ポートのpyquant専用クラスタを用意する。

### DBとポートの割当案

1つのPostgreSQLクラスタに用途ごとのDBを作る。UIとAPIは `127.0.0.1` にバインドし、UIは同じ用途のAPIへプロキシする。各ワーカーは対になるAPIと同じDBを参照する。下表はローカルの初期値案で、使用中のポートは環境別設定で変更する。

| 用途 | DB名の例 | UI / APIポート | 使用タイミング |
|---|---|---|---|
| Codex開発 | `pyquant_dev` | 5173 / 8000 | 最初に作成。編集しながら起動 |
| 自動試験 | `pyquant_test_01` | ブラウザE2E時のみ実行ごとに空きポート | 最初のDB結合試験から使用。CodexとAntigravityの同時実行を含め、並行する実行ごとに別DBを割り当てる |
| Antigravityレビュー | `pyquant_ag` | 5174 / 8001 | 対象SHAで独立起動。自動試験には上の試験用DBを使う |
| 本人の画面確認 | `pyquant_ui` | 5175 / 8002 | 最初の取引画面から使用。自動試験を実行しても入力した取引を保持 |
| 復元試験 | `pyquant_restore_01` | 復元時に空きポート | 保存済みジョブができた時点で別の空DBに復元 |

**接続数**　実機の `max_connections` は100。段階1の初期値はAPI・各ワーカープロセスにつき最大4接続（プールの追加接続を含む）とする。例えばAPI 1・取込 1・構築 1・評価 1の構成を4環境で動かすと上限は64。並行試験、移行、バックアップ、管理接続とサーバーの予約枠も合算する。追加の並行実行前に `pg_stat_activity` の使用数と余力を確認し、プール上限・ワーカー数を調整する。[接続プールの要件](plan.md)

**DBの初期作成**　本人が最初に開発用と試験用を1つずつ作成する。以下は両方とも新規の場合。再利用時は `sudo -u postgres psql -p 5432 -d postgres` の `\du` と `\l` で専用ロールの権限とDB所有者を照合し、不足するロール・DBにだけ該当する作成コマンドを実行する。並行試験用の `pyquant_test_02` やレビュー・画面確認・復元用DBも、使用前に同名の専用ロールを所有者として同じ手順で用意する。

```bash
(
  set -e
  for db in pyquant_dev pyquant_test_01; do
    sudo -u postgres createuser -p 5432 --pwprompt --no-superuser --no-createdb --no-createrole "$db"
    sudo -u postgres createdb -p 5432 --owner="$db" "$db"
  done
)
```

**全DBのUTC設定**　実機のクラスタ既定はAsia/Tokyo。次のループを各DBの作成直後に実行し、既存DBを使う際も値を確認する。例は初回の2件。後から作る `pyquant_test_02`、`pyquant_ag`、`pyquant_ui`、`pyquant_restore_01` でも対象名を指定して実施する。

```bash
(
  set -e
  for db in pyquant_dev pyquant_test_01; do
    sudo -u postgres psql -X -p 5432 -d postgres -v ON_ERROR_STOP=1 -c "ALTER DATABASE \"$db\" SET timezone TO 'UTC'"
    env -u PGOPTIONS -u PGTZ psql -X -h 127.0.0.1 -p 5432 -U "$db" -d "$db" -c "SELECT current_database(), current_user, current_setting('TimeZone')"
  done
)
```

新規のTCP接続が対象DB・同名ロール・UTCを返すことを各DBで確認する。API・ワーカー・移行・試験のPsycopg 3接続にも `options="-c timezone=UTC"` を指定する。業務日と画面表示はAsia/Tokyoを使う。パスワードは `~/.pgpass`（モード600）に置ける。[PostgreSQLのパスワードファイル](https://www.postgresql.org/docs/18/libpq-pgpass.html)

**自動試験の初期化**　試験ロールにも `CREATEDB` は付与しない。各並行実行に事前作成済みの試験DBを1件専有させる。初期化前に `current_database()` と `current_user` が割当済みの試験DB・ロールと完全に一致することを照合し、不一致なら中止する。初期化はそのDBのアプリ用スキーマ（Alembicの履歴を含む）の再作成、同じマイグレーション、合成シードの順とする。取引の期間重複を防ぐ排他制約に使う `btree_gist` は、初回マイグレーションでDB所有者が `CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public` を実行する。試験スキーマを再作成しても拡張は保持される。[PostgreSQLのbtree_gist](https://www.postgresql.org/docs/18/btree-gist.html)

### 作業ツリー外の置き場

| 保存先 | 内容 |
|---|---|
| `~/pyquant-env/` | `dev.env`、`test_01.env`、`ag.env`、`ui.env`、`restore_01.env` などの環境別設定。各ファイルはモード600 |
| `~/pyquant-artifacts/` | ビルドごとのwheel、実行用ロック、SHA-256とソース版の記録 |
| `~/pyquant-backups/` | 取得回ごとのDBダンプ。対象のスキーマ版・ジョブID・実行物の識別子を併記 |
| `~/pyquant-review/<完全なSHA>.md` | Antigravityの試験、本人の画面確認、公開前の確認記録 |

本人のWSLで `install -d -m 700 ~/pyquant-env ~/pyquant-artifacts ~/pyquant-backups ~/pyquant-review` を実行する。初回コミットの `.gitignore` には `.venv/`、`node_modules/`、`.env`、`.env.*`、`*.env`、`build/`、`dist/`、`*.egg-info/`、`__pycache__/`、`.pytest_cache/`、`playwright-report/`、`test-results/` を含める。公開用設定のひな形を置く場合は `!.env.example` で追跡する。版ファイルとロックはコミット対象とする。

## 4. Codexが最初の実装で用意するもの

次のコマンドは対応するファイルを実装してから使用する。実装前の着手条件は、Git履歴を特定でき、プロジェクト用Python・Node.jsが動き、開発用と試験用のPostgreSQLにそれぞれ接続できること。ここでアプリの実装を開始できる。

| 順序 | 最初の実装に含める内容 | 確認方法 |
|---|---|---|
| 1. 依存の固定 | 段階1はFastAPIとPsycopg 3の `psycopg[binary]` を使う。`libpq-dev` は将来ドライバをローカルでコンパイルする場合に追加する。依存固定はpip-tools、移行はAlembic、試験はpytestを初期案とする。React・TypeScript・Tailwind CSSはViteとnpmで構成する | WSLの対象Pythonで実行用・開発用のハッシュ付きロックを生成・コミットし、用途ごとの空の仮想環境で導入を検証する。フロントはコミット済みの `package-lock.json` から `npm ci`。[Psycopgの導入方式](https://www.psycopg.org/psycopg3/docs/basic/install.html)・[pip-tools](https://pip-tools.pypa.io/en/stable/) |
| 2. DBとAPI | 対象DBにマイグレーションを適用し、FastAPIを起動。管理スクリプトが同じAPIの検証・公開処理を通じて、合成の参照データR1と構築・価格・実行設定B1・P1・E1を投入する | 空DBから再現し、JPY・合成ブック・カレンダー・公開版IDを取得。`GET /api/v1/system/version` でAPIの完全なGit SHAとdirtyを確認し、`/openapi.json` からフロントの型を生成する。[API設計](design/execution_api.md) |
| 3. 最初の画面・試験 | 割引債の登録・一覧・詳細を接続し、API試験と実PostgreSQL結合試験を実行する。ブラウザE2Eは下記のPlaywrightとChromiumで確認する | 画面に対象SHAが表示され、本人がJPY割引債の償還額100万円、取引ID・版を再読込後も確認できる。合成時計を使う受入試験には専用DBを割り当てる。[A01とブラウザ手順](design/acceptance.md#段階1のブラウザe2e手順) |
| 4. 市場・評価ワーカー | 取込・構築が使える段階で対応ワーカーを起動し、市場M1のロックまで確認。PV段階で対象SHAから作った実行物と依存ロックを保管し、両方のSHA-256を記録して評価ワーカーを起動する | 本人の画面でM1のPVが980,000.00 JPY、訂正市場M2が979,020.49 JPY、元条件再実行は980,000.00 JPY。段階完了時は `pg_dump -Fc` のダンプを別の空DBに `pg_restore` し、保管した評価版で再現する。[復元手順](design/data_model.md#初期投入マイグレーション復元) |

Codexは各操作を実装したコミットに、配置したディレクトリ、環境設定のひな形、マイグレーション・シード・API・各ワーカー・UI・試験の実行コマンドを添える。依存ロック、マイグレーション、合成データは公開対象とし、実際の環境設定、仮想環境、`node_modules`、DBダンプ、実行物、個人の確認記録は作業ツリー外又はGit除外対象に置く。

本人が受入例の2025年4月の締切で操作する回は、確認専用DBにも受入手順と同じ合成時計・シードを使う。R1等を4月9日までに公開した状態から取引登録、4月15日の市場ロック、条件確認へ進める。通常のPCの時計はそのまま使う。[合成入力と時系列](design/acceptance.md#合成入力)

### ブラウザE2Eの初回準備

本人の通常のWSLで、フロントのディレクトリに移り、`npm ci` の後に `npx playwright install --with-deps chromium` を実行する。Ubuntuパッケージの取得で失敗した場合は、同じロックのCLIで `npx playwright install-deps chromium`（OS依存の導入時に昇格）と `npx playwright install chromium`（通常ユーザーのブラウザ取得）を分けて確認する。同じWSLユーザーの作業ツリーは既定の `~/.cache/ms-playwright/` を共有できる。Playwrightを更新したときは対応するChromiumを取得する。日本語のスクリーンショットで文字が四角く表示される場合は `sudo apt install fonts-noto-cjk` の後でブラウザを起動し直す。[PlaywrightのブラウザとOS依存](https://playwright.dev/docs/browsers)

### 評価版L1のビルドとA10の復元

`requirements.lock` は実行用依存一式で、このファイルのSHA-256を計算ロジック版に記録する。`requirements-dev.lock` は実行用と同じ依存バージョンに、pytest・build・ビルドバックエンド等を加えた開発・試験用の完全なロックとする。それぞれの環境で `.venv/bin/python -m pip install --require-hashes -r <用途別のロック>` を実行する。

候補のクリーンな作業ツリーで版情報を取得し、開発用ロックの環境でwheelを作る。次の例はツリー外に用意した空のビルド別ディレクトリへ保存する。ビルド処理はセマンティック版・完全なGit SHA・dirtyを取得し、wheelと実行用ロックの実バイト列のSHA-256と保管先を外部の版記録とDBに対応付ける。[計算ロジック版の生成・保管・照合](design/overview.md#計算ロジック版の生成保管照合)・[wheelのビルド](https://build.pypa.io/en/stable/reference/cli.html)

```bash
(
  set -e
  artifact_dir=$(mktemp -d "$HOME/pyquant-artifacts/build.XXXXXXXX")
  .venv/bin/python -m build --wheel --no-isolation --outdir "$artifact_dir"
  cp requirements.lock "$artifact_dir/"
  cd "$artifact_dir"
  sha256sum -- *.whl requirements.lock > SHA256SUMS
  sha256sum --check SHA256SUMS
)
```

A10では、J1を含む本人確認用DBと、別名・別所有者の空の復元先DBを用意する。復元先には手順3のUTC設定を適用する。ダンプには取得元のスキーマ版と対象ジョブの評価版・構築版の保管先を控える。以下は `.pgpass` 設定済みで、確認用DBを `pyquant_ui` とした例。[pg_restoreのオプション](https://www.postgresql.org/docs/18/app-pgrestore.html)

```bash
(
  set -e
  backup_dir=$(mktemp -d "$HOME/pyquant-backups/a10.XXXXXXXX")
  /usr/lib/postgresql/18/bin/pg_dump -Fc -h 127.0.0.1 -p 5432 -U pyquant_ui -d pyquant_ui -f "$backup_dir/source.dump"
  /usr/lib/postgresql/18/bin/pg_restore --no-owner --no-privileges --single-transaction --exit-on-error \
    -h 127.0.0.1 -p 5432 -U pyquant_restore_01 -d pyquant_restore_01 "$backup_dir/source.dump"
  env -u PGOPTIONS -u PGTZ psql -X -h 127.0.0.1 -p 5432 -U pyquant_restore_01 -d pyquant_restore_01 \
    -c "SELECT current_database(), current_user, current_setting('TimeZone')"
)
```

復元先の接続が `pyquant_restore_01`・同名ロール・UTCを返し、復元されたアプリの表を同ロールが所有することを確かめる。復元DBのL1と保管したwheel・実行用ロックの両ハッシュを照合し、そのロックを新しい実行環境に導入する。照合済みwheelを `python -m pip install --no-deps <保管したwheel>` で導入し、復元DB専用のワーカーを起動する。J1の同一条件再実行でM1・980,000.00 JPY・市場構築試行の増分0件を照合する。[受入ケースA10](design/acceptance.md#段階1の受入ケース)

## 5. 同じコミットでレビューと画面確認を行う

Codexがテスト済みの変更を作業ブランチへローカルコミットしたら、その完全なSHAを渡す。初回は次の例で独立した作業ツリーを作る。各ツリーで同じロックから依存を導入し、表の専用DB・ポートを選ぶ。

```bash
candidate_sha=$(git rev-parse --verify HEAD)
git worktree add --detach ../pyquant-ag "$candidate_sha"
git worktree add --detach ../pyquant-browser "$candidate_sha"
```

2回目以降は旧API・ワーカー・UIを停止し、各ツリーで `git status --porcelain=v1 --untracked-files=all` の出力が空であることを確認する。編集元で `candidate_sha` を新しい候補の完全なSHAに設定し、`git -C ../pyquant-ag switch --detach "$candidate_sha"` と `git -C ../pyquant-browser switch --detach "$candidate_sha"` で切り替える。ランタイムや依存ロックの変更を反映し、候補のアプリをビルド・起動する。確認完了後、不要になったツリーは編集元の `git worktree remove ../pyquant-ag` 等で片付ける。

Antigravityは候補SHAで対象の試験を再実行する。ビルド・試験後も上記のGit状態が空で、UI・APIの完全なSHAが候補に一致し、両方が `dirty=false` であることを照合する。本人はWindowsブラウザで `http://localhost:5175` を開く。つながらなければ同じポートの `http://127.0.0.1:5175` でも確認する。WSL側の `curl --fail http://127.0.0.1:5175/` が失敗すればUIの起動・待受・ポートを確認し、WSL側だけ成功すればWindows側のlocalhost転送・名前解決を確認する。[WSLのlocalhost接続](https://learn.microsoft.com/en-us/windows/wsl/networking)

結果は作業ツリー外の `~/pyquant-review/<完全なSHA>.md` に記録する。修正はCodexが追加コミットし、GitHubへのpushは公開範囲の履歴と確認結果を照合した本人が行う。[実装方針](implementation_policy.md#ローカルコミットとgithub公開)

# pyquant

WSL2上でJPY割引債の取引版・市場版・評価ジョブを管理するローカルアプリ。Python 3.12、Node.js 24、PostgreSQL 18を使用する。[環境準備](docs/environment_setup.md)・[段階1の受入条件](docs/design/acceptance.md)

## 起動と最初の画面確認

プロジェクトルートで、準備済みの専用DBを指定する。下記は本人確認用の例。各ターミナルで同じ環境設定を読み込む。パスワードはWSLユーザーのパスワードファイルから取得する。

```bash
export PYQUANT_DSN='host=127.0.0.1 port=5432 dbname=pyquant_ui user=pyquant_ui'
export PYTHONPATH="$PWD/src"
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
npm ci --prefix frontend
.venv/bin/python -m pyquant.cli migrate
.venv/bin/python -m uvicorn pyquant.app:app --host 127.0.0.1 --port 8002
```

別ターミナルで初期版を公開し、UIを起動する。初期投入は同一操作IDで再送できる。

```bash
PYTHONPATH=src .venv/bin/python -m pyquant.cli seed --api http://127.0.0.1:8002
PYQUANT_API_URL=http://127.0.0.1:8002 npm run dev --prefix frontend -- --port 5175
```

Windowsで `http://localhost:5175` を開く。「割引債を登録」から合成ブックとJPYを選び、購入代金975,000、償還額1,000,000で下書き保存する。契約日程を確認し、理由を入力してコミットする。一覧から同じ取引IDを開き直し、COMMITTED、同じ取引版ID、2件の契約受払を確認する。「版情報」でUIとAPIの完全なGit SHAを照合する。

## 自動検証

```bash
.venv/bin/python -m pytest -q
npm run build --prefix frontend
```

DB結合試験は一時ディレクトリ内のPostgreSQL 18に専用DBを生成する。API・ワーカーの接続ごとのプール上限は4。マイグレーションは配布物内の番号順SQLを単一トランザクションで適用し、適用済みファイルのSHA-256を検証する。

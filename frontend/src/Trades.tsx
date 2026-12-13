import { IrsTrade } from "./IrsTrade";
import type { Reply } from "./common";
import { useEffect, useState } from "react";
import {
  api,
  ApiError,
  codeLabel,
  contractAmount,
  dateTime,
  Facts,
  VersionLink,
  ErrorBox,
  Field,
  Grid,
  money,
  Pager,
  query,
  Row,
  ReasonAction,
  Select,
  Status,
  useLoad,
} from "./common";

const tradeUrl = (r: Row) =>
  "/trades/" + r.trade_id + "/versions/" + r.trade_version_id;
export function Trades() {
  const p = new URLSearchParams(location.search);
  const sort = p.get("sort") || "trade_id",
    book = p.get("book_key") || "";
  const { data, error } = useLoad(
    "/trades?" +
      new URLSearchParams({
        sort,
        book_key: book,
        page_number: p.get("page") || "1",
      }),
  );
  const refs = useLoad("/reference-sets").data;
  return (
    <>
      <header>
        <h1>取引一覧</h1>
        <a href="/trades/new-irs">後決めIRSを登録</a>
        {refs?.items.some(
          (r: Row) => r.state === "PUBLISHED" && r.set_key === "JPY_TERM",
        ) && <a href="/trades/new-irs?set_key=JPY_TERM">前決めIRSを登録</a>}
        <a className="primary" href="/trades/new">
          割引債を登録
        </a>
      </header>
      <div className="panel">
        <div className="filter">
          <Field
            label="取引ブック"
            empty="すべてのブック"
            value={book}
            choices={
              refs?.items.find((r: Row) => r.state === "PUBLISHED")?.rules
                .books || []
            }
            onChange={(v) => query("book_key", v)}
          />
          {book && <a href="/trades">絞り込みを解除</a>}
        </div>
        <ErrorBox message={error} />
        <Grid
          items={data?.items || []}
          onSort={(k) => query("sort", sort === k ? "-" + k : k)}
          columns={[
            {
              key: "trade_id",
              label: "取引ID",
              render: (r) => <a href={tradeUrl(r)}>{r.trade_id}</a>,
            },
            { key: "book_key", label: "取引ブック", sort: "book_key" },
            {
              key: "notional",
              label: "額面金額（JPY）",
              sort: "notional",
              render: (r) => money(r.notional),
            },
            { key: "maturity_date", label: "償還日", sort: "maturity_date" },
            {
              key: "version_state",
              label: "登録状態",
              render: (r) => <Status value={r.version_state} />,
            },
          ]}
        />
        {data && <Pager data={data} />}
      </div>
    </>
  );
}
const initial: Row = {
  product: "DISCOUNT_BOND",
  side: "BUY",
  cf_ccy: "JPY",
  collateral_ccy: "JPY",
  book_key: "SYN-BOOK-1",
  issuer_key: "SYN-ISSUER",
  payment_rule: "MODIFIED_FOLLOWING",
  trade_date: "2025-04-10",
  settlement_date: "2025-04-14",
  maturity_date: "2026-04-15",
  effective_from: "2025-04-10T00:00:00+09:00",
  notional: "1000000",
  redemption_amount: "1000000",
  purchase_amount: "975000",
};
const labels: Record<string, string> = {
  side: "売買",
  book_key: "取引ブック",
  issuer_key: "発行体",
  cf_ccy: "受払通貨",
  collateral_ccy: "担保通貨",
  payment_rule: "支払日の休日調整",
  trade_date: "約定日",
  settlement_date: "受渡日",
  maturity_date: "償還日",
  effective_from: "取引条件の適用開始日時",
  notional: "額面金額",
  redemption_amount: "償還金額",
  purchase_amount: "売買代金",
};
const hints: Record<string, string> = {
  book_key: "この取引を集計する管理単位を選びます。",
  issuer_key: "債券を発行した組織を選びます。",
  cf_ccy: "売買代金と償還金を受け払う通貨です。",
  collateral_ccy: "割引計算に使う担保の通貨です。",
  trade_date: "売買が成立した日です。",
  settlement_date: "売買代金を受け渡す契約上の日付です。",
  maturity_date: "発行体が償還金を支払う契約上の日付です。",
  effective_from:
    "日時には時差も入力します。日本時間の例は 2025-04-10T00:00:00+09:00 です。",
  notional: "債券の券面上の元本を正の金額で入力します。",
  redemption_amount: "満期に支払われる総額を正の金額で入力します。",
  purchase_amount:
    "受渡日の取引代金を正の金額で入力します。受払の向きは売買から決まります。",
};
const amountKeys = ["notional", "redemption_amount", "purchase_amount"];
export function TradeForm() {
  const fresh = location.pathname === "/trades/new",
    path = location.pathname;
  const [t, setT] = useState<Row | null>(null),
    [f, setF] = useState<Row>(initial),
    [err, setErr] = useState(""),
    [payments, setPayments] = useState<Row[]>([]),
    [issue, setIssue] = useState(""),
    [latest, setLatest] = useState<Reply<"getTradeVersion"> | null>(null),
    [busy, setBusy] = useState(false);
  const refs =
    useLoad("/reference-sets").data?.items.filter(
      (r: Row) => r.state === "PUBLISHED",
    ) || [];
  const ref = f.ref_id ? refs.find((r: Row) => r.ref_id === f.ref_id) : refs[0];
  function fill(r: Reply<"getTradeVersion">) {
    setT(r);
    setF(
      Object.fromEntries(
        Object.keys(initial)
          .concat("ref_id")
          .map((k) => [k, r[k] ?? ""]),
      ),
    );
    setPayments(r.payments || []);
  }
  useEffect(() => {
    if (!fresh)
      api<Reply<"getTradeVersion">>(path)
        .then(fill)
        .catch((e) => setErr(e.message));
  }, [path, fresh]);
  const locked = !!t && t.version_state !== "DRAFT";
  async function act(action: string, reason?: string) {
    setBusy(true);
    setErr("");
    setIssue("");
    try {
      if (action === "save") {
        const values = Object.fromEntries(
          Object.entries(f).map(([k, v]) => [k, v === "" ? null : v]),
        );
        values.ref_id = ref?.ref_id;
        if (fresh) {
          const r = await api("/trades", "POST", values);
          location.href = tradeUrl(r);
        } else {
          delete values.product;
          fill(
            await api(path, "PATCH", {
              ...values,
              draft_token: t?.draft_token,
            }),
          );
        }
      } else if (action === "preview") {
        const r = await api(path + "/preview", "POST");
        setPayments(r.payments);
      } else
        fill(
          await api(path + "/" + action, "POST", {
            draft_token: t?.draft_token,
            reason,
          }),
        );
      return true;
    } catch (e) {
      const ex = e as ApiError;
      const field = ex.info?.issues?.[0]?.field || "";
      setErr(
        labels[field] ? ex.message.replace(field, labels[field]) : ex.message,
      );
      setIssue(field);
      if (ex.info?.conflict) {
        setPayments([]);
        try {
          setLatest(await api<Reply<"getTradeVersion">>(path));
        } catch {
          setErr("取引版の再読込が必要です");
        }
      }
      return false;
    } finally {
      setBusy(false);
    }
  }
  const choices: Row = {
    side: ["BUY", "SELL"],
    book_key: ref?.rules.books,
    issuer_key: ref?.rules.issuers,
    cf_ccy: ref?.rules.currencies,
    collateral_ccy: ref?.rules.currencies,
    payment_rule: ref?.rules.payment_rules,
  };
  const changed =
    !!t &&
    Object.keys(labels)
      .concat("ref_id")
      .some((k) => String(f[k] ?? "") !== String(t[k] ?? ""));
  const fieldLabel = (k: string) =>
    amountKeys.includes(k) && f.cf_ccy
      ? labels[k] + "（" + f.cf_ccy + "）"
      : labels[k];
  function savedValue(k: string) {
    const v = t?.[k];
    if (v == null) return "—";
    if (amountKeys.includes(k)) return contractAmount(String(v));
    if (k === "effective_from") return dateTime(v);
    return ["side", "payment_rule"].includes(k) ? codeLabel(v) : String(v);
  }
  if (t?.product === "IRS") return <IrsTrade record={t} />;
  if (!fresh && !t)
    return (
      <>
        <h1>割引債の詳細</h1>
        {err ? <ErrorBox message={err} /> : <p>取引を読み込み中です。</p>}
      </>
    );
  return (
    <>
      <header>
        <div>
          <a href="/trades">取引一覧</a>
          <h1>{fresh ? "割引債の登録" : "割引債の詳細"}</h1>
        </div>
        {t && <Status value={t.version_state} />}
      </header>
      <div className="panel">
        {t && (
          <p className="id">
            取引 {t.trade_id}
            <br />版 {t.trade_version_id}
          </p>
        )}
        {locked ? (
          <Facts
            fields={Object.keys(labels).map((k) => [
              fieldLabel(k),
              savedValue(k),
            ])}
          />
        ) : (
          <fieldset disabled={busy}>
            <div className="fields">
              <Select
                label="契約に使う参照データ版"
                hint="通貨・休日カレンダー・取引ブックなど、契約に適用する規則の組を選びます。"
                items={refs}
                id="ref_id"
                empty=""
                display={(r) => r.set_key + " v" + r.version_no}
                value={ref?.ref_id || ""}
                onChange={(ref_id) => {
                  setF({ ...f, ref_id });
                  setPayments([]);
                }}
              />
              {Object.keys(labels).map((k) => (
                <div key={k}>
                  <Field
                    label={fieldLabel(k)}
                    hint={hints[k]}
                    choiceLabel={
                      ["side", "payment_rule"].includes(k)
                        ? codeLabel
                        : undefined
                    }
                    choices={choices[k]}
                    value={String(f[k] ?? "")}
                    type={k.endsWith("_date") ? "date" : "text"}
                    onChange={(v) => {
                      setF({ ...f, [k]: v });
                      setPayments([]);
                    }}
                  />
                  {issue === k && <small role="alert">{err}</small>}
                </div>
              ))}
            </div>
          </fieldset>
        )}
        <ErrorBox message={err} />
        {latest && (
          <section className="component">
            <h2>先行変更がある取引版</h2>
            <p>
              現在の状態 {codeLabel(latest.version_state)}
              。入力と保存済みの内容を照合してください。
            </p>
            {Object.keys(labels)
              .filter((k) => String(latest[k] ?? "") !== String(f[k] ?? ""))
              .map((k) => (
                <p key={k}>
                  {labels[k]}　入力 {String(f[k] ?? "—")} ／ 保存済み{" "}
                  {String(latest[k] ?? "—")}
                </p>
              ))}
            <button
              onClick={() => {
                fill(latest);
                setLatest(null);
                setErr("");
              }}
            >
              保存済みの版を読み込む
            </button>
          </section>
        )}
        {!locked && (
          <div className="actions">
            <button disabled={busy || !ref} onClick={() => act("save")}>
              下書き保存
            </button>
            {!fresh && (
              <button disabled={busy || changed} onClick={() => act("preview")}>
                受払日程を確認
              </button>
            )}
          </div>
        )}
        {payments.length > 0 && (
          <>
            <h2>受払日程</h2>
            <Grid
              items={payments}
              columns={[
                {
                  key: "event_key",
                  label: "受払内容",
                  render: (r) => codeLabel(r.event_key),
                },
                { key: "payment_date", label: "受払日" },
                {
                  key: "amount",
                  label: "金額",
                  render: (r) => money(r.amount) + " " + r.ccy,
                },
              ]}
            />
          </>
        )}
        {t && !locked && (
          <>
            <ReasonAction
              label={
                t.version_no === 1 ? "取引確定のメモ" : "変更を確定する理由"
              }
              hint="受払日程を確認し、照合した資料や内容を取引履歴に残します。"
              button="取引を確定"
              required={t.version_no !== 1}
              primary
              busy={busy}
              disabled={changed || !payments.length}
              onConfirm={(reason) => act("commit", reason)}
            />
            <details>
              <summary>下書きを破棄</summary>
              <ReasonAction
                label="取引の下書きを破棄する理由"
                hint="重複登録など、確定せずに破棄する事情を取引履歴に残します。"
                button="下書きを破棄する"
                busy={busy}
                onConfirm={(reason) => act("discard", reason)}
              />
            </details>
          </>
        )}
        {locked && t && (
          <>
            <Facts
              fields={[
                [
                  "契約に使う参照データ版",
                  t.ref_id && (
                    <VersionLink kind="reference" id={t.ref_id}>
                      {ref?.ref_id === t.ref_id
                        ? ref.set_key + " v" + ref.version_no
                        : t.ref_id}
                    </VersionLink>
                  ),
                ],
                ["確定日時", dateTime(t.committed_at)],
                ["契約の状態", t.contract_state && codeLabel(t.contract_state)],
              ]}
            />
            <details>
              <summary>履歴・利用ジョブ</summary>
              {t.history.map((h: Row, i: number) => (
                <p key={i}>
                  {dateTime(h.recorded_at)}　{codeLabel(h.event)}　{h.reason}
                </p>
              ))}
              {t.job_ids.map((j: string) => (
                <p key={j}>
                  <a href={"/jobs/" + j}>{j}</a>
                </p>
              ))}
            </details>
          </>
        )}
        {t?.version_state === "COMMITTED" && (
          <a
            className="primary"
            href={"/calculations/pv?trade_id=" + t.trade_id}
          >
            この取引を評価
          </a>
        )}
      </div>
    </>
  );
}

import type { Reply } from "./common";
import { useEffect, useState } from "react";
import {
  api,
  ApiError,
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
        <a className="primary" href="/trades/new">
          割引債を登録
        </a>
      </header>
      <div className="panel">
        <div className="filter">
          <Field
            label="ブック"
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
            { key: "book_key", label: "ブック", sort: "book_key" },
            {
              key: "notional",
              label: "名目（JPY）",
              sort: "notional",
              render: (r) => money(r.notional),
            },
            { key: "maturity_date", label: "償還日", sort: "maturity_date" },
            {
              key: "version_state",
              label: "版状態",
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
  book_key: "ブック",
  issuer_key: "発行体",
  cf_ccy: "CF通貨",
  collateral_ccy: "担保通貨",
  payment_rule: "支払規約",
  trade_date: "約定日",
  settlement_date: "受渡日",
  maturity_date: "償還日",
  effective_from: "発効時刻",
  notional: "名目",
  redemption_amount: "償還額",
  purchase_amount: "購入代金",
};
export function TradeForm() {
  const fresh = location.pathname === "/trades/new",
    path = location.pathname;
  const [t, setT] = useState<Row | null>(null),
    [f, setF] = useState<Row>(initial),
    [err, setErr] = useState(""),
    [why, setWhy] = useState(""),
    [payments, setPayments] = useState<Row[]>([]),
    [issue, setIssue] = useState(""),
    [latest, setLatest] = useState<Reply<"getTradeVersion"> | null>(null),
    [busy, setBusy] = useState(false);
  const refs =
    useLoad("/reference-sets").data?.items.filter(
      (r: Row) => r.state === "PUBLISHED",
    ) || [];
  const ref = refs.find((r: Row) => r.ref_id === f.ref_id) || refs[0];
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
  async function act(action: string) {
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
            reason: why,
          }),
        );
    } catch (e) {
      const ex = e as ApiError;
      setErr(ex.message);
      setIssue(ex.info?.issues?.[0]?.field || "");
      if (ex.info?.conflict) {
        setPayments([]);
        try {
          setLatest(await api<Reply<"getTradeVersion">>(path));
        } catch {
          setErr("取引版の再読込が必要です");
        }
      }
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
        <fieldset disabled={locked || busy}>
          <div className="fields">
            <label className="field">
              参照版
              <select
                value={ref?.ref_id || ""}
                onChange={(e) => setF({ ...f, ref_id: e.target.value })}
              >
                {refs.map((r: Row) => (
                  <option key={r.ref_id} value={r.ref_id}>
                    {r.set_key} v{r.version_no}
                  </option>
                ))}
              </select>
            </label>
            {Object.keys(labels).map((k) => (
              <div key={k}>
                <Field
                  label={labels[k]}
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
        <ErrorBox message={err} />
        {latest && (
          <section className="component">
            <h2>先行変更がある取引版</h2>
            <p>
              現在の状態 {latest.version_state}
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
                契約日程を確認
              </button>
            )}
          </div>
        )}
        {payments.length > 0 && (
          <>
            <h2>契約日程</h2>
            <Grid
              items={payments}
              columns={[
                { key: "event_key", label: "受払" },
                { key: "payment_date", label: "計上日" },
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
          <div className="actions">
            <Field label="理由" value={why} onChange={setWhy} />
            <button
              className="primary"
              disabled={busy || changed || !why || !payments.length}
              onClick={() => act("commit")}
            >
              コミット
            </button>
            <button disabled={busy || !why} onClick={() => act("discard")}>
              下書き破棄
            </button>
          </div>
        )}
        {locked && t && (
          <>
            <Facts
              fields={[
                [
                  "登録時の参照版",
                  <VersionLink kind="reference" id={t.ref_id} />,
                ],
                ["コミット時刻", dateTime(t.committed_at)],
                ["業務状態", t.contract_state],
              ]}
            />
            <details>
              <summary>履歴・利用ジョブ</summary>
              {t.history.map((h: Row, i: number) => (
                <p key={i}>
                  {dateTime(h.recorded_at)}　{h.event}　{h.reason}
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

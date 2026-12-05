import { useState } from "react";
import {
  api,
  ApiError,
  ErrorBox,
  Field,
  Grid,
  Row,
  Select,
  useLoad,
  useTask,
} from "./common";

const initial = {
  book_key: "SYN-BOOK-1",
  cf_ccy: "JPY",
  collateral_ccy: "JPY",
  notional: "1000000",
  trade_date: "2025-04-18",
  effective_from: "2025-04-18T00:00:00+09:00",
};
const schedule = {
  start: "2025-04-18",
  end: "2025-04-22",
  frequency: "TERM",
  rule_key: "SYN-365-P1",
};
const legs = {
  fixed_leg: { direction: "PAY", rate: "0.0365", schedule },
  float_leg: {
    direction: "RECEIVE",
    index_id: "SYN-ON",
    tenor: "ON",
    spread: "0",
    schedule,
  },
};
export function IrsTrade({ record }: { record?: Row }) {
  const [t, setT] = useState(record),
    [form, setForm] = useState<Row>(
      Object.fromEntries(
        Object.entries(initial).map(([k, v]) => [
          k,
          record ? (record[k] ?? "") : v,
        ]),
      ),
    ),
    [terms, setTerms] = useState<Row>(record?.terms || legs),
    [rid, setRid] = useState(record?.ref_id || ""),
    [preview, setPreview] = useState<Row[]>(record?.payments || []),
    [edited, setEdited] = useState(false),
    [why, setWhy] = useState(""),
    [field, setField] = useState("");
  const refs = useLoad("/reference-sets"),
    task = useTask();
  const choices: Row[] =
    refs.data?.items.filter(
      (r: Row) => r.state === "PUBLISHED" && r.rules.index_conventions,
    ) || [];
  const ref = choices.find((r) => r.ref_id === rid) || choices[0];
  const open = !t || t.version_state === "DRAFT";
  const url = location.pathname;
  const common: Record<string, string> = {
    book_key: "取引ブック",
    cf_ccy: "受払通貨",
    collateral_ccy: "担保通貨",
    notional: "名目金額",
    trade_date: "約定日",
    effective_from: "適用開始日時",
  };
  function change() {
    setEdited(true);
    setPreview([]);
    setField("");
  }
  async function act(action: string) {
    try {
      setField("");
      if (action === "save") {
        const body = {
          ...Object.fromEntries(
            Object.entries(form).map(([k, v]) => [k, v === "" ? null : v]),
          ),
          terms,
          ref_id: ref?.ref_id,
        };
        if (!t) {
          const r = await api("/trades", "POST", { ...body, product: "IRS" });
          location.href =
            "/trades/" + r.trade_id + "/versions/" + r.trade_version_id;
          return;
        }
        setT(await api(url, "PATCH", { ...body, draft_token: t.draft_token }));
        setEdited(false);
      } else if (action === "preview") {
        setPreview((await api(url + "/preview", "POST")).payments);
      } else {
        const r = await api(url + "/" + action, "POST", {
          draft_token: t!.draft_token,
          reason: why,
        });
        setT(r);
        setPreview(r.payments);
      }
    } catch (e) {
      setField((e as ApiError).info?.issues?.[0]?.field || "");
      throw e;
    }
  }
  return (
    <>
      <header>
        <div>
          <a href="/trades">取引一覧</a>
          <h1>後決めIRSの{t ? "詳細" : "登録"}</h1>
        </div>
        {t && <span>{t.version_state}</span>}
      </header>
      <section className="panel">
        <fieldset disabled={!open || task.busy}>
          <div className="fields">
            <Select
              label="参照データ版"
              id="ref_id"
              items={choices}
              display={(r) => r.set_key + " v" + r.version_no}
              value={ref?.ref_id || ""}
              onChange={(v) => {
                setRid(v);
                change();
              }}
            />
            {Object.entries(common).map(([k, label]) => (
              <Field
                key={k}
                label={label}
                type={k === "trade_date" ? "date" : "text"}
                value={form[k]}
                choices={
                  k === "book_key"
                    ? ref?.rules.books
                    : k.endsWith("ccy")
                      ? ref?.rules.currencies
                      : undefined
                }
                onChange={(v) => {
                  setForm({ ...form, [k]: v });
                  change();
                }}
              />
            ))}
          </div>
          {["fixed_leg", "float_leg"].map((key) => {
            const leg = terms[key] || {},
              period = leg.schedule || {},
              fixed = key === "fixed_leg",
              name = fixed ? "固定脚" : "変動脚";
            function edit(k: string, v: string, inSchedule = false) {
              setTerms({
                ...terms,
                [key]:
                  inSchedule && k === "frequency" && v === "TERM"
                    ? {
                        ...leg,
                        schedule: {
                          ...period,
                          frequency: v,
                          roll_day: null,
                          stub: null,
                        },
                      }
                    : inSchedule
                      ? { ...leg, schedule: { ...period, [k]: v || null } }
                      : { ...leg, [k]: v || null },
              });
              change();
            }
            return (
              <section key={key}>
                <h2>{name}</h2>
                <div className="fields">
                  {Object.entries(
                    fixed
                      ? { direction: "受払", rate: "年率（小数）" }
                      : {
                          direction: "受払",
                          index_id: "指数",
                          tenor: "テナー",
                          spread: "スプレッド（小数）",
                        },
                  ).map(([k, l]) => (
                    <Field
                      key={k}
                      label={name + l}
                      value={leg[k] || ""}
                      choices={
                        k === "direction" ? ["PAY", "RECEIVE"] : undefined
                      }
                      onChange={(v) => edit(k, v)}
                    />
                  ))}
                  {Object.entries({
                    start: "開始日",
                    end: "終了日",
                    frequency: "頻度",
                    rule_key: "規約",
                    ...(period.frequency !== "TERM"
                      ? { stub: "スタブ", roll_day: "ロール日（1〜31・EOM）" }
                      : {}),
                  }).map(([k, l]) => (
                    <Field
                      key={k}
                      label={name + l}
                      value={period[k] || ""}
                      type={["start", "end"].includes(k) ? "date" : "text"}
                      choices={
                        k === "stub"
                          ? [
                              "SHORT_FINAL",
                              "LONG_FINAL",
                              "SHORT_INITIAL",
                              "LONG_INITIAL",
                            ]
                          : k === "rule_key"
                            ? Object.keys(ref?.rules.coupon_rules || {})
                            : k === "frequency"
                              ? ["TERM", "1M", "3M", "6M", "1Y"]
                              : undefined
                      }
                      onChange={(v) => edit(k, v, true)}
                    />
                  ))}
                </div>
              </section>
            );
          })}
          {open && (
            <div className="actions">
              <button onClick={() => task.run(() => act("save"))}>
                下書きを保存
              </button>
              {t && (
                <>
                  <button
                    disabled={edited}
                    onClick={() => task.run(() => act("preview"))}
                  >
                    契約日程をプレビュー
                  </button>
                  <button
                    disabled={edited}
                    onClick={() => task.run(() => act("commit"))}
                  >
                    取引をコミット
                  </button>
                  <Field label="破棄理由" value={why} onChange={setWhy} />
                  <button
                    disabled={!why.trim()}
                    onClick={() => task.run(() => act("discard"))}
                  >
                    下書きを破棄
                  </button>
                </>
              )}
            </div>
          )}
        </fieldset>
        <ErrorBox
          message={[field, task.error || refs.error].filter(Boolean).join("　")}
        />
      </section>
      {preview.length > 0 && (
        <section className="panel">
          <h2>契約受払・観測</h2>
          <Grid
            items={preview}
            columns={[
              { key: "leg", label: "脚" },
              { key: "start_date", label: "期間開始" },
              { key: "end_date", label: "期間終了" },
              { key: "payment_date", label: "支払日" },
              {
                key: "amount",
                label: "契約額",
                render: (r) => r.amount ?? "未定（後決め複利）",
              },
              {
                key: "observations",
                label: "観測対象日",
                render: (r) =>
                  r.observations
                    ?.map((o: Row) => o.observation_date)
                    .join("、"),
              },
            ]}
          />
        </section>
      )}
      {t?.version_state === "COMMITTED" && (
        <a href={"/calculations/pv?trade_id=" + t.trade_id}>
          この取引でPVを計算
        </a>
      )}
    </>
  );
}

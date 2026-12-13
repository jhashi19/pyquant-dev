import { useState } from "react";
import type { components } from "./api-schema";

import {
  api,
  ApiError,
  ErrorBox,
  dateTime,
  indexPeriod,
  Field,
  Grid,
  Row,
  Select,
  useLoad,
  useTask,
} from "./common";

type IrsTerms = components["schemas"]["IrsInput"];
type Payment = components["schemas"]["ContractPayment"];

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
const termInitial = {
  ...initial,
  trade_date: "2024-12-27",
  effective_from: "2024-12-27T00:00:00+09:00",
};
const termSchedule = {
  start: "2025-01-02",
  end: "2025-04-02",
  frequency: "TERM",
  rule_key: "SYN-360-P0",
};
const termLegs = {
  fixed_leg: { direction: "PAY", rate: "0.03", schedule: termSchedule },
  float_leg: {
    direction: "RECEIVE",
    index_id: "SYN-TERM",
    tenor: "3M",
    spread: "0",
    schedule: termSchedule,
  },
};

export function IrsTrade({ record }: { record?: Row }) {
  const preferred =
    new URLSearchParams(location.search).get("set_key") || "STANDARD";
  const [t, setT] = useState(record),
    [form, setForm] = useState<Row | undefined>(
      () =>
        record &&
        Object.fromEntries(
          Object.keys(initial).map((k) => [k, record[k] ?? ""]),
        ),
    ),
    [draftTerms, setTerms] = useState<IrsTerms | undefined>(record?.terms),
    [rid, setRid] = useState(record?.ref_id || ""),
    [preview, setPreview] = useState<Payment[]>(record?.payments || []),
    [edited, setEdited] = useState(false),
    [why, setWhy] = useState(""),
    [field, setField] = useState("");
  const refs = useLoad("/reference-sets"),
    task = useTask();
  const choices: Row[] =
    refs.data?.items.filter(
      (r: Row) => r.state === "PUBLISHED" && r.rules.index_conventions,
    ) || [];
  const ref =
    choices.find((r) => r.ref_id === rid) ||
    choices.find((r) => r.set_key === preferred) ||
    (preferred === "STANDARD" ? choices[0] : undefined);
  const term = (ref?.set_key || preferred) === "JPY_TERM";
  const terms: IrsTerms = draftTerms || (term ? termLegs : legs);
  const fields: Row = form ?? (term ? termInitial : initial);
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
            Object.entries(fields).map(([k, v]) => [k, v === "" ? null : v]),
          ),
          terms,
          ref_id: ref?.ref_id,
        };
        if (!t) {
          const input: components["schemas"]["NewIrs"] = {
            ...body,
            product: "IRS",
          };
          const r = await api("/trades", "POST", input);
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
          <h1>
            {term ? "前決め" : "後決め"}IRSの{t ? "詳細" : "登録"}
          </h1>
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
                const next = choices.find((r) => r.ref_id === v);
                if (!next) return;
                setRid(v);
                const nextTerm = next.set_key === "JPY_TERM";
                if (!t && !edited) return;
                if (term !== nextTerm) {
                  const rule_key = nextTerm ? "SYN-360-P0" : "SYN-365-P1";
                  const scheduleFor = (leg?: Row | null) => ({
                    ...leg?.schedule,
                    rule_key,
                  });
                  setTerms({
                    fixed_leg: {
                      ...terms.fixed_leg,
                      schedule: scheduleFor(terms.fixed_leg),
                    },
                    float_leg: {
                      ...terms.float_leg,
                      schedule: scheduleFor(terms.float_leg),
                      index_id: nextTerm ? "SYN-TERM" : "SYN-ON",
                      tenor: nextTerm ? "3M" : "ON",
                      stub_rate_rule: null,
                    },
                  });
                }
                change();
              }}
            />
            {Object.entries(common).map(([k, label]) => (
              <Field
                key={k}
                label={label}
                type={k === "trade_date" ? "date" : "text"}
                value={fields[k]}
                choices={
                  k === "book_key"
                    ? ref?.rules.books
                    : k.endsWith("ccy")
                      ? ref?.rules.currencies
                      : undefined
                }
                onChange={(v) => {
                  setForm({ ...fields, [k]: v });
                  change();
                }}
              />
            ))}
          </div>
          {["fixed_leg", "float_leg"].map((key) => {
            const leg: Row = terms[key] || {},
              period = leg.schedule || {},
              fixed = key === "fixed_leg",
              name = fixed ? "固定脚" : "変動脚";
            function edit(k: string, v: string, inSchedule = false) {
              setForm(fields);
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
                        k === "direction"
                          ? ["PAY", "RECEIVE"]
                          : k === "index_id"
                            ? [term ? "SYN-TERM" : "SYN-ON"]
                            : k === "tenor"
                              ? [term ? "3M" : "ON"]
                              : undefined
                      }
                      onChange={(v) => edit(k, v)}
                    />
                  ))}
                  {!fixed && term && (
                    <Field
                      label="端数期に使用する金利"
                      choices={["REGULAR_TENOR"]}
                      choiceLabel={() => "通常の3か月金利"}
                      empty="未指定（通常期のみ）"
                      value={leg.stub_rate_rule || ""}
                      onChange={(v) => edit("stub_rate_rule", v)}
                      hint={
                        field === "terms.float_leg.stub_rate_rule"
                          ? "端数期に使用する金利を指定してください"
                          : undefined
                      }
                    />
                  )}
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
                              ? !fixed && term
                                ? ["TERM", "3M"]
                                : ["TERM", "1M", "3M", "6M", "1Y"]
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
              <button
                disabled={!ref}
                onClick={() => task.run(() => act("save"))}
              >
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
                render: (r) =>
                  r.amount ?? (term ? "評価時に決定" : "未定（後決め複利）"),
              },
              {
                key: "observations",
                label: "観測対象日",
                render: (r) =>
                  term
                    ? r.observations?.map(
                        (o: components["schemas"]["ContractObservation"]) => (
                          <div key={o.observation_date}>
                            {o.observation_date} ／ 公表期限{" "}
                            {dateTime(o.due_at)}
                            {indexPeriod(o)}
                            利息期間 {o.applied_from} 〜 {o.applied_to}
                          </div>
                        ),
                      )
                    : r.observations
                        ?.map((o: Row) => o.observation_date)
                        .join("、"),
              },
            ]}
          />
        </section>
      )}
      {t?.version_state === "COMMITTED" && (
        <a
          href={
            "/calculations/pv?" +
            new URLSearchParams({
              trade_id: t.trade_id,
              ref_id: t.ref_id,
              set_key: ref?.set_key || preferred,
            })
          }
        >
          この取引でPVを計算
        </a>
      )}
    </>
  );
}

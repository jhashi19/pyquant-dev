import { Requirements } from "./Fixings";
import { useEffect, useState } from "react";
import type { operations } from "./api-schema";
import {
  api,
  type Reply,
  ApiError,
  codeLabel,
  reasonText,
  dateTime,
  indexPeriod,
  ErrorBox,
  Facts,
  Field,
  Grid,
  localDate,
  money,
  Pager,
  query,
  Row,
  ReasonAction,
  RunLink,
  Select,
  Status,
  useLoad,
  useRecord,
  useTask,
  VersionLink,
} from "./common";
import { settingName } from "./Markets";

const pv = "/calculations/pv",
  contexts = pv + "/contexts/";
const q = new URLSearchParams(location.search);
const final = [
  "COMPLETED",
  "COMPLETED_WITH_ERRORS",
  "FAILED",
  "REJECTED",
  "CANCELLED",
];

export function PvForm() {
  const [saved] = useState<Row>(() =>
    q.get("resume") === "1"
      ? JSON.parse(sessionStorage.getItem("pv-fixing-conditions") || "{}")
      : {},
  );
  const [shown, setShown] = useState<{ key: string; report: Row } | null>(null);

  const trades = useLoad("/trades?version_state=COMMITTED&page_size=500"),
    settings = useLoad("/settings?state=PUBLISHED"),
    markets = useLoad("/markets?usable=true&page_size=500");
  const [selected, setSelected] = useState<string[]>(
    saved.trade_ids || (q.get("trade_id") ? [q.get("trade_id")!] : []),
  );
  const [mode, setMode] = useState(
      saved.market?.mode || (q.get("market_id") ? "EXPLICIT" : "LATEST"),
    ),
    [mid, setMid] = useState(
      saved.market?.market_id || q.get("market_id") || "",
    ),
    [rid, setRid] = useState(saved.ref_id || q.get("ref_id") || ""),
    [chosenSet, setChosenSet] = useState(q.get("set_key") || "");
  const allRefs = useLoad<Reply<"listRefSets">>("/reference-sets");
  const published =
    allRefs.data?.items.filter((r) => r.state === "PUBLISHED") ?? [];
  const sets = [...new Set(published.map((r) => r.set_key))];
  const setKey =
    chosenSet ||
    published.find((r) => r.ref_id === rid)?.set_key ||
    (sets.includes("STANDARD") ? "STANDARD" : sets[0] || "STANDARD");
  const [p, setP] = useState(saved.pricing_setting_id || ""),
    [ex, setEx] = useState(saved.execution_setting_id || ""),
    [report, setReport] = useState(saved.report_ccy || ""),
    [scope, setScope] = useState(saved.market?.scope || "");
  const [date, setDate] = useState(saved.valuation_date || localDate),
    [times, setTimes] = useState<Record<string, string>>(() => {
      const current = new Date().toISOString();
      return Object.fromEntries(
        [
          "trade_as_of",
          "trade_record_cutoff",
          "market_cutoff",
          "fixing_cutoff",
          "ref_as_of",
        ].map((k) => [k, saved[k] || current]),
      );
    });
  const refs = useLoad<Reply<"listRefSets">>(
    "/reference-sets?" +
      new URLSearchParams({ ref_as_of: times.ref_as_of, set_key: setKey }),
  );
  const options = refs.data?.items ?? [];
  const selectedRef = options.find((r) => r.ref_id === rid);
  const refId = selectedRef?.ref_id || options[0]?.ref_id;
  const eligible = !!refId;
  const explicitRef =
    selectedRef?.ref_id || (setKey === "STANDARD" ? null : refId);
  const usable =
    markets.data?.items.filter((m: Row) => m.ref_id === refId) ?? [];
  const marketId = usable.some((m: Row) => m.market_id === mid) ? mid : "";
  const ref = useLoad<Reply<"getRefSet">>(
    eligible ? "/reference-sets/" + refId : null,
  );
  const scopes = ref.data?.scopes.map((r) => r.scope) ?? [];
  const currentScope = scopes.includes(scope) ? scope : (scopes[0] ?? "");
  const task = useTask();
  const available =
    settings.data?.items.filter((s: Row) => s.ref_id === refId) ?? [];
  const prices = available.filter((s: Row) => s.kind === "PRICING"),
    execs = available.filter((s: Row) => s.kind === "EXECUTION");
  const pricing =
      prices.find((s: Row) => s.setting_id === p)?.setting_id ||
      prices[0]?.setting_id ||
      "",
    execution =
      execs.find((s: Row) => s.setting_id === ex)?.setting_id ||
      execs[0]?.setting_id ||
      "";
  const canSubmit =
    eligible &&
    selected.length > 0 &&
    !!pricing &&
    !!execution &&
    (mode === "LATEST" ? !!currentScope : !!marketId);
  const cutoffs: Record<string, [string, string]> = {
    trade_as_of: [
      "取引条件の基準日時",
      "この日時に有効だった契約条件を選びます。",
    ],
    trade_record_cutoff: [
      "取引記録締切",
      "この日時までに登録が確定した取引版を使用します。",
    ],
    market_cutoff: [
      "マーケットデータの情報締切",
      "最新版の自動選択では、この日時までに観測・ロックされたデータを使用します。",
    ],
    fixing_cutoff: [
      "確定レート（Fixing）の締切",
      "この日時までに利用可能だった確定レートを使用します。",
    ],
    ref_as_of: [
      "参照データ基準時点",
      "この日時に利用できた通貨やカレンダーの定義を選びます。",
    ],
  };
  const input: operations["confirmPv"]["requestBody"]["content"]["application/json"] =
    {
      valuation_date: date,
      trade_ids: selected,
      trade_as_of: times.trade_as_of,
      trade_record_cutoff: times.trade_record_cutoff,
      market_cutoff: times.market_cutoff,
      fixing_cutoff: times.fixing_cutoff,
      ref_as_of: times.ref_as_of,
      market:
        mode === "LATEST"
          ? { mode: "LATEST", scope: currentScope }
          : { mode: "EXPLICIT", market_id: marketId },
      ref_id: explicitRef,
      pricing_setting_id: pricing,
      execution_setting_id: execution,
      report_ccy: report || null,
    };
  const conditionKey = JSON.stringify(input);
  async function inspect(conditions = input) {
    sessionStorage.setItem("pv-fixing-conditions", JSON.stringify(conditions));
    const report = await api("/fixing-requirements/preview", "POST", {
      purpose: "PV",
      conditions,
    });
    setShown({ key: JSON.stringify(conditions), report });
  }
  useEffect(() => {
    if (saved.trade_ids) void task.run(() => inspect(saved as typeof input));
  }, [saved]);
  async function confirm() {
    sessionStorage.setItem("pv-fixing-conditions", conditionKey);
    try {
      const r = await api<Reply<"confirmPv">>("/contexts/pv", "POST", input);
      location.href = contexts + r.context_id;
    } catch (e) {
      if ((e as ApiError).info?.code === "MISSING_FIXING") await inspect();
      throw e;
    }
  }
  return (
    <>
      <header>
        <h1>現在価値（PV）の計算条件</h1>
      </header>
      <section className="panel">
        <h2>対象の取引</h2>
        {trades.data?.items.length === 0 && (
          <p>
            評価できる確定済みの取引がありません。
            <a href="/trades">取引一覧へ</a>
          </p>
        )}
        {trades.data?.items.map((t: Row) => (
          <label className="choice" key={t.trade_id}>
            <input
              type="checkbox"
              checked={selected.includes(t.trade_id)}
              onChange={(e) =>
                setSelected(
                  e.target.checked
                    ? [...selected, t.trade_id]
                    : selected.filter((x) => x !== t.trade_id),
                )
              }
            />
            {t.trade_id}　{t.book_key}　{money(t.notional)} JPY
          </label>
        ))}
        <h2>評価条件</h2>
        <div className="fields">
          <Field label="評価日" type="date" value={date} onChange={setDate} />
          <Field
            label="参照セット"
            choices={sets}
            value={setKey}
            empty=""
            onChange={(v) => {
              if (!v) return;
              setChosenSet(v);
              setRid("");
              setScope("");
              setMid("");
              setP("");
              setEx("");
              setShown(null);
            }}
          />
          <label className="field">
            マーケットデータの選び方
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="LATEST">締切までの最新の版を使う</option>
              <option value="EXPLICIT">版を指定する</option>
            </select>
          </label>
          {mode === "LATEST" ? (
            <Field
              label="マーケットデータの対象範囲"
              choices={scopes}
              value={currentScope}
              onChange={setScope}
            />
          ) : (
            <Select
              label="マーケットデータ版"
              items={usable}
              id="market_id"
              display={(r) =>
                r.market_date +
                " · " +
                r.scope +
                " · ロック " +
                dateTime(r.locked_at) +
                " · " +
                r.market_id
              }
              value={marketId}
              onChange={setMid}
            />
          )}
          <Select
            label="参照データ版"
            items={options}
            id="ref_id"
            display={(r) => r.set_key + " v" + r.version_no}
            value={explicitRef || ""}
            onChange={(v) => {
              setRid(v);
              setScope("");
              setMid("");
              setShown(null);
            }}
            empty={setKey === "STANDARD" ? "基準時点に合わせて自動選択" : ""}
          />
          <Select
            label="価格計算設定"
            items={prices}
            id="setting_id"
            display={settingName}
            value={pricing}
            onChange={setP}
          />
          <Select
            label="実行設定"
            items={execs}
            id="setting_id"
            display={settingName}
            value={execution}
            onChange={setEx}
          />
          <Select
            label="報告通貨"
            items={[{ ccy: "JPY" }]}
            id="ccy"
            display={(r) => r.ccy}
            value={report}
            onChange={setReport}
            empty="未指定（原通貨別）"
          />
          {Object.entries(cutoffs).map(([k, [label, hint]]) => (
            <Field
              key={k}
              label={label}
              hint={hint}
              value={times[k]}
              onChange={(value) => {
                setTimes({ ...times, [k]: value });
                if (k === "ref_as_of") {
                  setChosenSet(setKey);
                  setShown(null);
                }
              }}
            />
          ))}
        </div>
        <ErrorBox
          message={
            task.error ||
            trades.error ||
            refs.error ||
            ref.error ||
            settings.error ||
            markets.error
          }
        />
        {shown?.key === conditionKey && (
          <Requirements
            report={shown.report}
            returnTo="/calculations/pv?resume=1"
            onCutoff={(v) => {
              setTimes({ ...times, fixing_cutoff: v });
              void task.run(() => inspect({ ...input, fixing_cutoff: v }));
            }}
          />
        )}
        <div className="actions">
          <button
            disabled={task.busy || !canSubmit}
            onClick={() => task.run(() => inspect())}
          >
            必要な確定レートを照会
          </button>
          <button
            className="primary"
            disabled={task.busy || !canSubmit}
            onClick={() => task.run(confirm)}
          >
            条件を確認
          </button>
        </div>
      </section>
    </>
  );
}
async function submit(path: string, body: unknown, slot: string) {
  const key = sessionStorage.getItem(slot) || crypto.randomUUID();
  sessionStorage.setItem(slot, key);
  try {
    const r: Reply<"startPv", 202> = await api(path, "POST", body, key, true);
    sessionStorage.removeItem(slot);
    location.href = "/jobs/" + r.job_id;
  } catch (e) {
    const error = e as ApiError;
    if (error.info?.job_id) {
      sessionStorage.removeItem(slot);
      location.href = "/jobs/" + error.info.job_id;
      return;
    }
    throw e;
  }
}
export function Context({ id }: { id: string }) {
  const { data: c, error } = useLoad<Reply<"getContext">>("/contexts/" + id),
    task = useTask();
  const [details, setDetails] = useState<Row | null>(null);
  return (
    <>
      <header>
        <h1>計算に使用する条件の確認</h1>
        <a href={pv}>条件を再入力</a>
      </header>
      <ErrorBox message={error || task.error} />
      {c && (
        <section className="panel">
          <Facts
            fields={[
              ["計算条件ID", id],
              ["対象取引の集合ID", c.trade_set_id],
              ["評価日", c.valuation_date],
              [
                "マーケットデータ版",
                <a href={"/markets/" + c.market_id}>{c.market_id}</a>,
              ],
              ["マーケットデータの情報締切", dateTime(c.market_cutoff)],
              [
                "確定レート（Fixing）の集合",
                <VersionLink kind="fixing" id={c.fixing_set_id} />,
              ],
              ["評価用Fixing締切", dateTime(c.fixing_cutoff)],
              [
                "構築用Fixing集合",
                <VersionLink kind="fixing" id={c.market_fixing_set_id} />,
              ],
              ["構築用Fixing締切", dateTime(c.market_fixing_cutoff)],
              ["確定レート（Fixing）の件数", c.fixing_count],
              [
                "評価時参照データ版",
                <VersionLink kind="reference" id={c.ref_id} />,
              ],
              [
                "価格計算設定",
                <VersionLink kind="setting" id={c.pricing_setting_id} />,
              ],
              [
                "実行設定",
                <VersionLink kind="setting" id={c.execution_setting_id} />,
              ],
              [
                "構築設定",
                <VersionLink kind="setting" id={c.build_setting_id} />,
              ],
              [
                "評価ロジック",
                <VersionLink kind="logic" id={c.eval_logic_id} />,
              ],
              ["報告通貨", c.report_ccy || "未指定（原通貨別）"],
            ]}
          />
          <Grid
            items={c.members}
            columns={[
              { key: "trade_id", label: "取引ID" },
              {
                key: "trade_version_id",
                label: "取引版",
                render: (r) => (
                  <a
                    href={
                      "/trades/" +
                      r.trade_id +
                      "/versions/" +
                      r.trade_version_id
                    }
                  >
                    {r.trade_version_id}
                  </a>
                ),
              },
              { key: "collateral_ccy", label: "担保通貨" },
            ]}
          />
          <details>
            <summary>依頼時の条件</summary>
            <pre>{JSON.stringify(c.requested, null, 2)}</pre>
          </details>
          <button
            onClick={() =>
              task.run(async () =>
                setDetails(
                  await api("/fixing-requirements/preview", "POST", {
                    purpose: "CONTEXT",
                    context_id: id,
                  }),
                ),
              )
            }
          >
            固定済みの観測内訳
          </button>
          {details && <Requirements report={details} />}
          {c.submitted_job_id ? (
            <a href={"/jobs/" + c.submitted_job_id}>受付済みジョブを開く</a>
          ) : (
            <button
              className="primary"
              disabled={task.busy}
              onClick={() =>
                task.run(() =>
                  submit("/jobs/pv", { context_id: id }, "start-" + id),
                )
              }
            >
              PV計算を起動
            </button>
          )}
        </section>
      )}
    </>
  );
}
export function JobList() {
  const p = new URLSearchParams(location.search),
    kind = p.get("kind") || "",
    state = p.get("display_state") || "";
  p.set("page_number", p.get("page") || "1");
  p.delete("page");
  const { data, error } = useLoad("/runs?" + p);
  return (
    <>
      <header>
        <h1>ジョブ一覧</h1>
        <a href={pv}>PV計算条件へ</a>
      </header>
      <section className="panel">
        <div className="filter">
          <Field
            label="種別"
            choices={["EVALUATION", "BUILD", "IMPORT", "FIXING_IMPORT"]}
            choiceLabel={codeLabel}
            empty="すべての種別"
            value={kind}
            onChange={(v) => query("kind", v)}
          />
          <Field
            label="表示状態"
            choiceLabel={codeLabel}
            empty="すべての状態"
            choices={[
              "WAITING",
              "IN_PROGRESS",
              "CANCELLING",
              "CANCELLED",
              "REJECTED",
              "DONE",
              "PARTIAL",
              "FAILED",
            ]}
            value={state}
            onChange={(v) => query("display_state", v)}
          />
          <a href="/jobs">条件を解除</a>
        </div>
        <ErrorBox message={error} />
        <Grid
          items={data?.items || []}
          columns={[
            {
              key: "run_id",
              label: "実行ID",
              render: (r) => <RunLink row={r} />,
            },
            { key: "kind", label: "種別", render: (r) => codeLabel(r.kind) },
            {
              key: "native_status",
              label: "状態",
              render: (r) => <Status value={r.native_status} />,
            },
            {
              key: "requested_at",
              label: "受付時刻",
              render: (r) => dateTime(r.requested_at),
            },
            {
              key: "count_unit",
              label: "件数の単位",
              render: (r) => codeLabel(r.count_unit),
            },
            { key: "success_count", label: "成功" },
            { key: "failed_count", label: "失敗" },
            { key: "target_count", label: "対象" },
          ]}
        />
        {data && <Pager data={data} />}
      </section>
    </>
  );
}
export function JobDetail({ id }: { id: string }) {
  const path = "/jobs/" + id,
    {
      data: j,
      error,
      reload,
      lastFetchedAt,
    } = useRecord<Reply<"getJob">>(path, (r) => !final.includes(r.status)),
    task = useTask(),
    [dialog, setDialog] = useState("");
  const enabled = (name: string) => j?.actions.find((a) => a.name === name);
  const replayReason = reasonText(enabled("replay")?.reason_code);
  const closeDialog = <button onClick={() => setDialog("")}>閉じる</button>;
  const logic = useLoad<Reply<"getLogicVersion">>(
    dialog === "replay" && j ? "/logic-versions/" + j.logic_id : null,
  );
  const [attempt, setAttempt] = useState<Row | null>(null);
  return (
    <>
      <header>
        <div>
          <a href="/jobs">ジョブ一覧</a>
          <h1>評価ジョブ</h1>
        </div>
        {j && <Status value={j.status} />}
      </header>
      <div className="actions">
        <span>最終取得 {dateTime(lastFetchedAt)}</span>
        <button onClick={reload}>再取得</button>
      </div>
      <ErrorBox message={error || task.error || logic.error} />
      {j && (
        <section className="panel">
          <Facts
            fields={[
              ["ジョブID", id],
              [
                "マーケットデータ版",
                <a href={"/markets/" + j.market_id}>{j.market_id}</a>,
              ],
              [
                "使用した計算条件",
                <a href={contexts + j.context_id}>{j.context_id}</a>,
              ],
              ["評価ロジック", <VersionLink kind="logic" id={j.logic_id} />],
              [
                "元ジョブ",
                j.source_job_id && (
                  <a href={"/jobs/" + j.source_job_id}>{j.source_job_id}</a>
                ),
              ],
              [
                "成功 / 対象",
                j.coverage.success + " / " + j.coverage.target + " 取引",
              ],
              ["処理済み", j.progress.completed + " / " + j.progress.target],
              ["失敗件数", j.coverage.failed],
              ["計算の終了・受付拒否理由", reasonText(j.reason, j.status)],
              ["マーケットデータの停止理由", j.stop_reason],
              ["受付時刻", dateTime(j.requested_at)],
            ]}
          />
          <div className="actions">
            {final.includes(j.status) && (
              <a className="primary" href={path + "/pv"}>
                PV結果
              </a>
            )}
            <button
              disabled={!enabled("replay")?.enabled}
              aria-describedby={replayReason ? "replay-reason" : undefined}
              onClick={() => setDialog("replay")}
            >
              同一条件で再実行
            </button>
            <button
              disabled={!enabled("cancel")?.enabled}
              onClick={() => setDialog("cancel")}
            >
              計算を取り消す
            </button>
            {j.status === "REJECTED" && <a href={pv}>条件を再確認</a>}
          </div>
          {replayReason && (
            <p id="replay-reason">再実行できない理由　{replayReason}</p>
          )}
          {dialog && (
            <div role="dialog" className="component">
              <h2>
                {dialog === "cancel"
                  ? "取消の確認"
                  : "同一条件で再実行しますか"}
              </h2>
              {dialog === "replay" && (
                <Facts
                  fields={[
                    ["元ジョブ", id],
                    ["マーケットデータ版", j.market_id],
                    ["マーケットデータの停止理由", j.stop_reason ?? "利用可能"],
                    ["評価ロジック", j.logic_id],
                    ["実行物 SHA-256", logic.data?.artifact_sha256],
                    ["依存ロック SHA-256", logic.data?.lock_sha256],
                  ]}
                />
              )}
              {dialog === "cancel" && (
                <ReasonAction
                  label="計算を取り消す理由"
                  hint="条件の指定誤りなど、この計算を中止する事情をジョブ履歴に残します。"
                  button="取消を実行"
                  busy={task.busy}
                  onConfirm={(reason) =>
                    task.run(async () => {
                      await api(path + "/cancel", "POST", { reason });
                      setDialog("");
                      reload();
                    })
                  }
                >
                  {closeDialog}
                </ReasonAction>
              )}
              {dialog === "replay" && (
                <div className="actions">
                  <button
                    disabled={task.busy || !logic.data}
                    onClick={() =>
                      task.run(() =>
                        submit(path + "/replays", undefined, "replay-" + id),
                      )
                    }
                  >
                    この条件で再実行
                  </button>
                  {closeDialog}
                </div>
              )}
            </div>
          )}
          <h2>実行試行</h2>
          <Grid
            items={j.attempts}
            columns={[
              {
                key: "attempt_id",
                label: "試行ID",
                render: (r) => (
                  <button
                    onClick={() =>
                      task.run(async () =>
                        setAttempt(
                          await api(
                            path + "/attempts/" + r.attempt_id + "/diagnostics",
                          ),
                        ),
                      )
                    }
                  >
                    {r.attempt_id}
                  </button>
                ),
              },
              { key: "attempt_no", label: "回" },
              {
                key: "reason",
                label: "終了理由",
                render: (a) =>
                  reasonText(
                    a.reason,
                    a.reason === j.reason ? j.status : undefined,
                  ) ?? "—",
              },
            ]}
          />
          {attempt && (
            <details open>
              <summary>試行の診断</summary>
              <pre>{JSON.stringify(attempt, null, 2)}</pre>
            </details>
          )}
          <details>
            <summary>状態履歴</summary>
            {j.history.map((h: Row, i: number) => (
              <p key={i}>
                {dateTime(h.recorded_at)}　{codeLabel(h.event)}　
                {reasonText(h.reason, h.event)}
              </p>
            ))}
          </details>
        </section>
      )}
    </>
  );
}
export function Results({ id }: { id: string }) {
  const path = "/jobs/" + id,
    { data: r, error } = useLoad<Reply<"getPvResults">>(path + "/pv"),
    job = useLoad<Reply<"getJob">>(path);
  return (
    <>
      <header>
        <div>
          <a href={path}>評価ジョブ詳細</a>
          <h1>PV結果</h1>
        </div>
      </header>
      <ErrorBox message={error || job.error} />
      {r && (
        <>
          <section className="panel">
            <Facts
              fields={[
                ["実行ID", id],
                ["結果区分", codeLabel(r.kind)],
                [
                  "成功 / 対象",
                  r.coverage.success + " / " + r.coverage.target + " 取引",
                ],
                ["報告通貨", r.report_ccy || "未指定（原通貨別）"],
                [
                  "計算の終了理由",
                  job.data ? reasonText(r.reason, job.data.status) : r.reason,
                ],
              ]}
            />
          </section>
          {Object.entries(r.totals_by_ccy).map(([ccy, value]) => (
            <p key={ccy}>
              成功分の通貨別合計　{money(Number(value))} {ccy}
            </p>
          ))}
          {r.report_total != null && (
            <p>
              報告通貨合計　{money(r.report_total)} {r.report_ccy}
            </p>
          )}
          {r.items.map((u) => (
            <section className="panel" key={u.trade_id + u.result_ccy}>
              <header>
                <div>
                  <a
                    href={
                      "/trades/" +
                      u.trade_id +
                      "/versions/" +
                      u.trade_version_id
                    }
                  >
                    {u.trade_version_id}
                  </a>
                  <h2>
                    {money(u.pv)} {u.result_ccy}
                  </h2>
                </div>
                <Status value={u.status} />
              </header>
              {u.bond_price && (
                <Facts
                  fields={[
                    ["経過利息を除く価格（Clean）", Number(u.clean).toFixed(6)],
                    ["経過利息を含む価格（Dirty）", Number(u.dirty).toFixed(6)],
                    ["経過利息", Number(u.accrued).toFixed(6)],
                    ["額面単位", 100],
                    ["価格表示用受渡日", u.settlement_date],
                    ["担保通貨", u.collateral_ccy],
                  ]}
                />
              )}
              <ErrorBox message={reasonText(u.diagnostic_code) ?? ""} />
              <h2>キャッシュフロー</h2>
              <Grid
                items={u.cashflows}
                columns={[
                  {
                    key: "event_key",
                    label: "受払内容",
                    render: (c) => codeLabel(c.event_key),
                  },
                  { key: "payment_date", label: "受払日" },
                  {
                    key: "amount",
                    label: "金額",
                    render: (c) => money(c.amount) + " " + c.ccy,
                  },
                  { key: "discount_factor", label: "割引係数" },
                  {
                    key: "discounted_amount",
                    label: "割引後金額",
                    render: (c) => money(c.discounted_amount),
                  },
                  {
                    key: "discount_artifact_id",
                    label: "構築物・入力来歴",
                    render: (c) =>
                      job.data && (
                        <a
                          href={
                            "/markets/" +
                            job.data.market_id +
                            "#artifact-" +
                            c.discount_artifact_id
                          }
                        >
                          {c.discount_artifact_id}
                        </a>
                      ),
                  },
                ]}
              />
              {u.cashflows
                .filter((c) => c.observations?.length)
                .map((c) => (
                  <div key={c.event_key + c.payment_no}>
                    <h3>変動脚 第{c.period}期の観測</h3>
                    <Grid
                      items={c.observations || []}
                      columns={[
                        { key: "observation_date", label: "対象日" },
                        ...(c.observations?.some((o) => o.tenor === "3M")
                          ? [
                              {
                                key: "index_value_date",
                                label: "指数・テナーと期間",
                                render: (o: Row) => (
                                  <>
                                    {o.index_id} ／ {o.tenor}
                                    {indexPeriod(o)}
                                  </>
                                ),
                              },
                            ]
                          : []),
                        { key: "from_date", label: "適用開始" },
                        { key: "to_date", label: "適用終了" },
                        { key: "days", label: "暦日数" },
                        {
                          key: "forecast_from_date",
                          label: "予測曲線の参照区間",
                          render: (o) =>
                            o.forecast_artifact_id
                              ? o.forecast_from_date +
                                " 〜 " +
                                o.forecast_to_date
                              : "—",
                        },
                        { key: "rate", label: "年率（小数）" },
                        {
                          key: "status",
                          label: "使用した入力",
                          render: (o) =>
                            o.fixing_version_id ? (
                              <a
                                href={"/fixing-versions/" + o.fixing_version_id}
                              >
                                使用した実績版
                              </a>
                            ) : (
                              <a
                                href={
                                  "/markets/" +
                                  job.data?.market_id +
                                  "#artifact-" +
                                  o.forecast_artifact_id
                                }
                              >
                                使用した予測曲線
                              </a>
                            ),
                        },
                      ]}
                    />
                  </div>
                ))}
            </section>
          ))}
        </>
      )}
    </>
  );
}

import { Requirements } from "./Fixings";
import { useEffect, useState } from "react";
import {
  api,
  type Reply,
  ApiError,
  codeLabel,
  reasonText,
  dateTime,
  ErrorBox,
  Facts,
  Field,
  Grid,
  localDate,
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

const base = "/markets";
const imports = base + "/imports";

const inputTime = localDate + "T15:00:00+09:00";
const pending = (r: Row) => ["QUEUED", "RUNNING"].includes(r.status);
const refName = (r: Row) => r.set_key + " v" + r.version_no;
export const settingName = (r: Row) => r.setting_key + " v" + r.version_no;
const params = new URLSearchParams(location.search);

function RawLink({ row }: { row: Row }) {
  return (
    <a href={imports + "/" + row.import_id + "#row-" + row.row_no}>
      {row.import_id} / 行{row.row_no}
    </a>
  );
}
export function MarketList() {
  const sort = params.get("sort") || "-locked_at",
    id = params.get("market_id") || "";
  const [search, setSearch] = useState(id);
  const p = new URLSearchParams({
    sort,
    page_number: params.get("page") || "1",
  });
  if (id) p.set("market_id", id);
  const { data, error } = useLoad(base + "?" + p);
  return (
    <>
      <header>
        <h1>マーケットデータ一覧</h1>
        <div className="actions">
          <a href={imports}>CSV取込・取込履歴</a>
          <a className="primary" href={base + "/new"}>
            マーケットデータを新規作成
          </a>
        </div>
      </header>
      <section className="panel">
        <form
          className="filter"
          onSubmit={(e) => {
            e.preventDefault();
            query("market_id", search);
          }}
        >
          <Field
            label="マーケットデータID"
            value={search}
            onChange={setSearch}
          />
          <button>検索</button>
          {id && <a href={base}>条件を解除</a>}
        </form>
        <ErrorBox message={error} />
        <Grid
          onSort={(k) => query("sort", sort === k ? "-" + k : k)}
          items={data?.items || []}
          columns={[
            {
              key: "market_id",
              label: "マーケットデータID",
              render: (r) => (
                <a href={base + "/" + r.market_id}>{r.market_id}</a>
              ),
            },
            {
              key: "scope",
              label: "マーケットデータの対象範囲",
              sort: "scope",
            },
            { key: "market_date", label: "データ基準日", sort: "market_date" },
            {
              key: "observation_cutoff",
              label: "観測締切",
              render: (r) => dateTime(r.observation_cutoff),
            },
            {
              key: "locked_at",
              label: "ロック日時",
              sort: "locked_at",
              render: (r) => dateTime(r.locked_at),
            },
            {
              key: "state",
              label: "状態",
              render: (r) => (
                <Status value={r.state} stopped={!!r.stopped_at} />
              ),
            },
          ]}
        />
        {data && <Pager data={data} />}
      </section>
    </>
  );
}

export function ImportList() {
  const versions = useLoad("/settings?kind=BUILD&state=PUBLISHED");
  const [file, setFile] = useState<File | null>(null),
    [date, setDate] = useState(localDate),
    [sid, setSid] = useState("");
  const { data, error } = useLoad(
    "/runs?kind=IMPORT&page_number=" + (params.get("page") || "1"),
  );
  const task = useTask(),
    selected = sid || versions.data?.items[0]?.setting_id || "";
  async function upload() {
    if (!file) return;
    const form = new FormData();
    form.set("file", file);
    form.set("market_date", date);
    form.set("build_setting_id", selected);
    const r = await api("/imports", "POST", form);
    location.href = imports + "/" + r.import_id;
  }
  return (
    <>
      <header>
        <h1>マーケットデータのCSV取込</h1>
        <a href={base}>マーケットデータ一覧</a>
      </header>
      <section className="panel">
        <div className="fields">
          <Field
            label="データ基準日"
            value={date}
            onChange={setDate}
            type="date"
          />
          <Select
            label="構築設定"
            items={versions.data?.items || []}
            id="setting_id"
            display={settingName}
            value={selected}
            onChange={setSid}
          />
          <label className="field">
            CSVファイル
            <input
              type="file"
              accept=".csv,text/csv"
              className={file ? "file-selected" : undefined}
              aria-label="CSVファイル"
              aria-describedby={file ? "csv-reselect" : undefined}
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
            {file && (
              <small id="csv-reselect" className="hint">
                ファイル名をクリックするか、欄にフォーカスしてEnterを押すと選び直せます。
              </small>
            )}
          </label>
        </div>
        <ErrorBox message={task.error || versions.error} />
        <button
          className="primary"
          disabled={!file || !selected || task.busy}
          onClick={() => task.run(upload)}
        >
          取込を開始
        </button>
      </section>
      <section className="panel">
        <h2>取込履歴</h2>
        <ErrorBox message={error} />
        <Grid
          items={data?.items || []}
          columns={[
            {
              key: "run_id",
              label: "取込ID",
              render: (r) => <RunLink row={r} />,
            },
            {
              key: "status",
              label: "状態",
              render: (r) => codeLabel(r.status),
            },
            { key: "target_count", label: "対象行数" },
          ]}
        />
        {data && <Pager data={data} />}
      </section>
    </>
  );
}
function ImportRow({ r, reload }: { r: Row; reload: () => void }) {
  const task = useTask(),
    [why, setWhy] = useState(""),
    last = r.decisions[0];
  async function decide(decision: string) {
    await api("/quotes/" + r.quote_version_id + "/decisions", "POST", {
      decision,
      reason: why.trim(),
      previous_decision_id: last?.decision_id || null,
    });
    setWhy("");
    reload();
  }
  return (
    <section className="panel" id={"row-" + r.row_no}>
      <header>
        <h2>
          行{r.row_no}　{r.quote_key || "入力エラー"}
        </h2>
        {last && <Status value={last.decision} />}
      </header>
      <code>{r.raw_line}</code>
      {r.issue ? (
        <ErrorBox
          message={[r.issue.field, r.issue.raw_value, r.issue.message].join(
            " · ",
          )}
        />
      ) : (
        <>
          <Facts
            fields={[
              ["CSV記載値", r.raw_value + " " + r.raw_unit],
              ["正規化値（小数）", r.normalized_value],
              ["観測時刻", dateTime(r.observed_at)],
              ["相場データ版ID", r.quote_version_id],
            ]}
          />
          <div className="actions reason-action">
            <Field
              label={
                "行" +
                r.row_no +
                "の採否理由" +
                (last ? "（必須）" : "（初回採用は任意）")
              }
              hint={
                last
                  ? "以前の判断を更新する根拠を履歴に残します。"
                  : "値や単位を確認して採用します。除外するときはその理由を記入してください。"
              }
              required={!!last}
              value={why}
              onChange={setWhy}
            />
            {["ADOPT", "EXCLUDE"].map((d, i) => (
              <button
                key={d}
                disabled={
                  task.busy || ((d === "EXCLUDE" || !!last) && !why.trim())
                }
                onClick={() => task.run(() => decide(d))}
              >
                {i ? "除外" : "採用"}
              </button>
            ))}
          </div>
          {r.decisions.map((d: Row) => (
            <p key={d.decision_id}>
              {codeLabel(d.decision)} · {d.reason && d.reason + " · "}
              {d.decision_id}
            </p>
          ))}
        </>
      )}
      <ErrorBox message={task.error} />
    </section>
  );
}
export function ImportDetail({ id }: { id: string }) {
  const { data, error, reload } = useRecord("/imports/" + id, pending);
  return (
    <>
      <header>
        <div>
          <a href={imports}>取込履歴</a>
          <h1>取込詳細</h1>
        </div>
        <a href={base + "/new"}>マーケットデータを新規作成</a>
      </header>
      <ErrorBox message={error} />
      {data && (
        <>
          <section className="panel">
            <Status value={data.status} />
            <Facts
              fields={[
                ["取込ID", id],
                ["ファイル", data.filename],
                ["データ基準日", data.market_date],
                ["成功 / 対象", data.success_count + " / " + data.target_count],
                ["失敗理由", reasonText(data.reason)],
              ]}
            />
          </section>
          {data.rows.map((r: Row) => (
            <ImportRow key={r.row_no} r={r} reload={reload} />
          ))}
        </>
      )}
    </>
  );
}

function QuoteChoices({
  date,
  cutoff,
  selected,
  setSelected,
}: {
  date: string;
  cutoff: string;
  selected: string[];
  setSelected: (s: string[]) => void;
}) {
  const p = new URLSearchParams({
    market_date: date,
    decision: "ADOPT",
    observation_cutoff: cutoff,
    page_size: "500",
  });
  const { data, error } = useLoad("/quotes?" + p);
  return (
    <>
      <h2>使用する相場データを選択</h2>
      <ErrorBox message={error} />
      {data?.items.map((q: Row) => (
        <div className="choice" key={q.decision_id}>
          <label>
            <input
              type="checkbox"
              checked={selected.includes(q.decision_id)}
              onChange={(e) =>
                setSelected(
                  e.target.checked
                    ? [
                        ...selected.filter(
                          (id) =>
                            !data.items.some(
                              (x: Row) =>
                                x.decision_id === id &&
                                x.quote_key === q.quote_key,
                            ),
                        ),
                        q.decision_id,
                      ]
                    : selected.filter((i) => i !== q.decision_id),
                )
              }
            />
            {q.quote_key}　{q.raw_value} {q.raw_unit}
          </label>
          　<RawLink row={q} />
        </div>
      ))}
      {data && !data.total && (
        <p>
          この基準日・観測締切で採用済みの相場データはありません。
          <a href={imports}>CSV取込・取込履歴へ</a>
        </p>
      )}
    </>
  );
}
export function NewMarket() {
  const refs = useLoad("/reference-sets"),
    settings = useLoad("/settings?kind=BUILD&state=PUBLISHED");
  const [rid, setRid] = useState(""),
    [sid, setSid] = useState(""),
    [scope, setScope] = useState(""),
    [date, setDate] = useState(localDate);
  const [obs, setObs] = useState(inputTime),
    [fix, setFix] = useState(inputTime),
    [selected, setSelected] = useState<string[]>([]);
  const refList =
      refs.data?.items.filter((r: Row) => r.state === "PUBLISHED") || [],
    ref = refList.find((r: Row) => r.ref_id === rid) || refList[0];
  const choices =
      settings.data?.items.filter((s: Row) => s.ref_id === ref?.ref_id) || [],
    build = choices.find((s: Row) => s.setting_id === sid) || choices[0];
  const scopes = build?.rules?.scope
      ? [build.rules.scope]
      : ref?.rules.scopes.map((r: Row) => r.scope) || [],
    currentScope = scopes.includes(scope) ? scope : scopes[0] || "";
  const task = useTask();
  async function create(reason: string) {
    const r = await api(base, "POST", {
      market_date: date,
      scope: currentScope,
      observation_cutoff: obs,
      fixing_cutoff: fix,
      build_setting_id: build.setting_id,
      ref_id: ref.ref_id,
      decision_ids: selected,
      reason,
    });
    location.href = base + "/" + r.market_id;
  }
  return (
    <>
      <header>
        <h1>マーケットデータの新規作成</h1>
        <a href={imports}>CSV取込・取込履歴</a>
      </header>
      <section className="panel">
        <div className="fields">
          <Select
            label="参照データ版"
            hint="通貨・カレンダー・対象範囲の定義を選びます。"
            items={refList}
            id="ref_id"
            display={refName}
            value={ref?.ref_id || ""}
            onChange={(v) => {
              setRid(v);
              setSid("");
              setSelected([]);
            }}
          />
          <Field
            label="マーケットデータの対象範囲"
            choices={scopes}
            value={currentScope}
            onChange={setScope}
          />
          <Select
            label="構築設定"
            items={choices}
            id="setting_id"
            display={settingName}
            value={build?.setting_id || ""}
            onChange={(v) => {
              setSid(v);
              setSelected([]);
            }}
          />
          <Field
            label="データ基準日"
            type="date"
            value={date}
            onChange={(v) => {
              setDate(v);
              setSelected([]);
            }}
          />
          <Field
            label="観測締切"
            hint="この日時までに観測した相場を使用します。"
            value={obs}
            onChange={(v) => {
              setObs(v);
              setSelected([]);
            }}
          />
          <Field
            label="確定レート（Fixing）の締切"
            hint="カーブ構築に使用できる確定レートの情報締切です。"
            value={fix}
            onChange={setFix}
          />
        </div>
        <QuoteChoices
          date={date}
          cutoff={obs}
          selected={selected}
          setSelected={setSelected}
        />
        <ReasonAction
          label="マーケットデータの作成目的"
          required={false}
          hint="どの日の評価や検証に使うデータかを作成履歴に残します。"
          button="下書きを作成"
          primary
          busy={task.busy}
          disabled={!build}
          onConfirm={(reason) => task.run(() => create(reason))}
        />
        <ErrorBox message={task.error || refs.error || settings.error} />
      </section>
    </>
  );
}

export function ComponentTable({ m }: { m: Reply<"getMarket"> }) {
  return (
    <>
      {m.components.map((a) => (
        <article
          key={a.component_key}
          className="component"
          id={"artifact-" + a.artifact_id}
        >
          <strong>{codeLabel(a.component_key)}</strong>　
          <Status value={a.state} />
          {a.state === "BUILT" ? (
            <>
              <Facts
                fields={[
                  ["構築物ID", a.artifact_id],
                  ...(a.component_key === "ISSUER_Z"
                    ? [
                        ["年率Zスプレッド（小数）", a.annual_spread] as [
                          string,
                          React.ReactNode,
                        ],
                      ]
                    : []),
                  [
                    a.component_key.endsWith("_FORECAST")
                      ? "予測係数"
                      : "割引係数",
                    "adjusted_df" in a.nodes[0]
                      ? a.nodes[0].adjusted_df
                      : a.nodes[0].df,
                  ],
                  [
                    "構築試行",
                    <a
                      href={
                        base +
                        "/" +
                        m.market_id +
                        "/builds/" +
                        a.build_attempt_id
                      }
                    >
                      {a.build_attempt_id}
                    </a>,
                  ],
                  [
                    "構築ロジック",
                    <VersionLink kind="logic" id={a.build_logic_id} />,
                  ],
                  ["確定レート（Fixing）の件数", a.fixing_count],
                  ...(a.parent_artifact_id
                    ? [
                        [
                          "基準割引カーブ",
                          <a href={"#artifact-" + a.parent_artifact_id}>
                            {a.parent_artifact_id}
                          </a>,
                        ] as [string, React.ReactNode],
                      ]
                    : []),
                ]}
              />
              {a.inputs.map((q: Row) => (
                <p key={q.quote_version_id}>
                  入力 {q.quote_key}　<RawLink row={q} />　
                  <code>{q.raw_line}</code>
                </p>
              ))}
            </>
          ) : (
            <p>必要な構成が未構築です。</p>
          )}
        </article>
      ))}
    </>
  );
}
export function MarketDetail({ id }: { id: string }) {
  const path = base + "/" + id;
  const {
    data: m,
    error,
    reload,
  } = useRecord<Reply<"getMarket">>(path, (r) => r.state === "BUILDING");
  const task = useTask(),
    [tab, setTab] = useState(
      location.hash.startsWith("#artifact") || location.hash === "#build"
        ? "構築"
        : "入力",
    ),
    [succ, setSucc] = useState("");
  const [selected, setSelected] = useState<string[]>([]),
    [removed, setRemoved] = useState<string[]>([]),
    [selection, setKeys] = useState<string[] | null>(null),
    [newCutoff, setNewCutoff] = useState(params.get("fixing_cutoff") || ""),
    [why, setWhy] = useState(""),
    [preview, setPreview] = useState<{ cutoff: string; report: Row } | null>(
      null,
    );
  const ids = m?.components.map((c) => c.component_key) || [],
    keys = selection ?? ids;
  const cutoff = newCutoff || m?.fixing_cutoff || "";
  const report = preview?.cutoff === cutoff ? preview.report : null;
  async function inspect(v: string) {
    const result = await api("/fixing-requirements/preview", "POST", {
      purpose: "BUILD",
      market_id: id,
      fixing_cutoff: v,
    });
    setPreview({ cutoff: v, report: result });
  }

  function selectCutoff(value: string) {
    setNewCutoff(value);
    void task.run(() => inspect(value));
  }
  useEffect(() => {
    const initial = params.get("fixing_cutoff");
    if (initial && location.hash === "#build")
      void task.run(() => inspect(initial));
  }, [id]);

  const enabled = (name: string) =>
    m?.actions.find((a) => a.name === name)?.enabled;
  async function act(route: string, payload: Row = {}, method = "POST") {
    let data;
    try {
      data = await api(path + "/" + route, method, {
        expected_revision: m!.revision,
        ...payload,
      });
    } catch (e) {
      const current = (e as ApiError).info?.conflict;
      if (current) {
        reload();
        throw new Error(
          "マーケットデータの現行状態 " +
            codeLabel(current.current_state) +
            "、改訂 " +
            current.current_revision +
            "。差替候補を保持しました。最新の入力を確認してください。",
        );
      }
      throw e;
    }
    if (route === "clones") {
      location.href = base + "/" + data.market_id;
      return;
    }
    if (route === "builds") setTab("構築");
    if (route === "quotes") {
      setSelected([]);
      setRemoved([]);
    }
    reload();
  }
  const button = (
    label: string,
    name: string,
    route: string,
    payload: Row,
    disabled = false,
  ) => (
    <button
      disabled={task.busy || !enabled(name) || disabled}
      onClick={() => task.run(() => act(route, payload))}
    >
      {label}
    </button>
  );
  return (
    <>
      <header>
        <div>
          <a href={base}>マーケットデータ一覧</a>
          <h1>マーケットデータの詳細</h1>
        </div>
        <a href={imports}>CSV取込・取込履歴</a>
      </header>
      <ErrorBox message={error || task.error} />
      {m && (
        <>
          <section className="panel">
            <Status value={m.state} stopped={!!m.stopped_at} />
            <Facts
              fields={[
                ["マーケットデータID", id],
                ["データ基準日・対象範囲", m.market_date + " · " + m.scope],
                ["改訂", m.revision],
                [
                  "参照データ版",
                  <VersionLink kind="reference" id={m.ref_id} />,
                ],
                [
                  "構築設定",
                  <VersionLink kind="setting" id={m.build_setting_id} />,
                ],
                ["ロック日時", dateTime(m.locked_at)],
                ["停止理由", m.stop_reason],
                [
                  "後継マーケットデータ",
                  m.successor_market_id && (
                    <a href={base + "/" + m.successor_market_id}>
                      {m.successor_market_id}
                    </a>
                  ),
                ],
              ]}
            />
            <div className="tabs">
              {["入力", "構築", "QA", "履歴・利用"].map((s) => (
                <button
                  key={s}
                  aria-pressed={s === tab}
                  onClick={() => setTab(s)}
                >
                  {s === "QA" ? "品質確認（QA）" : s}
                </button>
              ))}
            </div>
          </section>
          <section className="panel">
            {tab === "入力" && (
              <>
                <h2>使用中の相場データ</h2>
                <Grid
                  items={m.quotes}
                  columns={[
                    { key: "quote_key", label: "相場データ名" },
                    { key: "raw_value", label: "CSV記載値" },
                    { key: "raw_unit", label: "単位" },
                    { key: "quote_version_id", label: "相場データ版ID" },
                    {
                      key: "import_id",
                      label: "取込 / 原行",
                      render: (r) => <RawLink row={r} />,
                    },
                  ]}
                />
                {enabled("replaceMarketQuotes") && (
                  <>
                    <QuoteChoices
                      date={m.market_date}
                      cutoff={m.observation_cutoff}
                      selected={selected}
                      setSelected={setSelected}
                    />
                    {m.quotes.map((q: Row) => (
                      <label className="choice" key={q.quote_key}>
                        <input
                          type="checkbox"
                          checked={removed.includes(q.quote_key)}
                          onChange={(e) =>
                            setRemoved(
                              e.target.checked
                                ? [...removed, q.quote_key]
                                : removed.filter((k) => k !== q.quote_key),
                            )
                          }
                        />
                        {q.quote_key} を削除
                      </label>
                    ))}
                  </>
                )}
                {enabled("replaceMarketQuotes") && (
                  <ReasonAction
                    label="相場データを変更する理由"
                    hint="誤値の訂正など、どの入力をなぜ差し替え・削除するかを履歴に残します。"
                    button="入力を差し替える"
                    busy={task.busy}
                    disabled={!(selected.length + removed.length)}
                    onConfirm={(reason) =>
                      task.run(() =>
                        act(
                          "quotes",
                          {
                            reason,
                            replace_decision_ids: selected,
                            remove_quote_keys: removed,
                          },
                          "PATCH",
                        ),
                      )
                    }
                  />
                )}
              </>
            )}
            {tab === "構築" && (
              <>
                {ids.includes("JPY_DISCOUNT") && !ids.includes("ISSUER_Z") && (
                  <section>
                    <h2>構築用の確定レート</h2>
                    <p>
                      締切 {dateTime(m.fixing_cutoff)}　
                      <VersionLink kind="fixing" id={m.fixing_set_id}>
                        採用済みの集合
                      </VersionLink>
                    </p>
                    {!!m.refresh_required_components.length && (
                      <p>
                        集合の再解決が必要　
                        {m.refresh_required_components
                          .map(codeLabel)
                          .join("、")}
                      </p>
                    )}
                    {!report && m.missing_fixings.length > 0 && (
                      <Requirements
                        report={{
                          items: m.missing_fixings,
                          ...m.fixing_counts,
                        }}
                        returnTo={path + "#build"}
                        onCutoff={
                          m.state === "DRAFT" ? selectCutoff : undefined
                        }
                      />
                    )}
                    {m.state === "DRAFT" && (
                      <>
                        <Field
                          label="構築用Fixingの新しい締切"
                          value={cutoff}
                          onChange={(v) => {
                            setNewCutoff(v);
                            setPreview(null);
                          }}
                        />
                        <button
                          disabled={task.busy}
                          onClick={() => task.run(() => inspect(cutoff))}
                        >
                          構築用の観測を照会
                        </button>
                        {report && (
                          <Requirements
                            report={report}
                            returnTo={
                              path +
                              "?fixing_cutoff=" +
                              encodeURIComponent(cutoff) +
                              "#build"
                            }
                            onCutoff={selectCutoff}
                          />
                        )}
                        <Field
                          label="集合更新の理由"
                          value={why}
                          onChange={setWhy}
                        />
                        <button
                          disabled={task.busy}
                          onClick={() =>
                            task.run(async () => {
                              await act("fixing-set", {
                                fixing_cutoff: cutoff,
                                reason: why,
                              });
                              setPreview(null);
                            })
                          }
                        >
                          構築用集合を更新
                        </button>
                      </>
                    )}
                  </section>
                )}
                <h2>構築物</h2>
                <ComponentTable m={m} />
                <div className="actions">
                  {enabled("startBuild") &&
                    ids.map((k) => (
                      <label key={k}>
                        <input
                          type="checkbox"
                          checked={keys.includes(k)}
                          onChange={(e) =>
                            setKeys(
                              e.target.checked
                                ? [...keys, k]
                                : keys.filter((x) => x !== k),
                            )
                          }
                        />
                        {codeLabel(k)}
                      </label>
                    ))}
                  {button(
                    "構築を開始",
                    "startBuild",
                    "builds",
                    { component_keys: keys },
                    !keys.length,
                  )}
                </div>
                <h2>構築履歴</h2>
                {m.build_attempts.map((b: Row) => (
                  <p key={b.build_attempt_id}>
                    <a href={path + "/builds/" + b.build_attempt_id}>
                      {b.build_attempt_id}
                    </a>
                    　{codeLabel(b.status)}　{reasonText(b.reason)}
                  </p>
                ))}
              </>
            )}
            {tab === "QA" && (
              <>
                <h2>構築結果の品質確認</h2>
                {button("品質チェックを実行", "runMarketQa", "qa", {})}
                {m.qa_runs.map((q: Row) => (
                  <div key={q.qa_id}>
                    <h3>{q.qa_id}</h3>
                    <Grid
                      items={q.checks}
                      columns={[
                        { key: "check_no", label: "項目" },
                        { key: "input_value", label: "入力値（bp）" },
                        { key: "model_value", label: "再評価値（bp）" },
                        { key: "residual", label: "残差（bp）" },
                        { key: "tolerance", label: "閾値（bp）" },
                        {
                          key: "passed",
                          label: "判定",
                          render: (r) => (r.passed ? "合格" : "不合格"),
                        },
                      ]}
                    />
                    {q.checks
                      .filter((c: Row) => c.severity === "WARNING" && !c.passed)
                      .map((c: Row) =>
                        c.ack_reason?.trim() ? (
                          <p key={c.check_no}>
                            項目{c.check_no}の警告許容理由　{c.ack_reason}
                          </p>
                        ) : (
                          m.state === "QA_PENDING" &&
                          q.qa_id === m.qa_id && (
                            <ReasonAction
                              key={c.check_no}
                              label={
                                "項目" + c.check_no + "の警告を許容する理由"
                              }
                              hint="許容できる根拠を、この品質チェックの項目に記録します。"
                              button="警告を許容"
                              busy={task.busy}
                              onConfirm={(reason) =>
                                task.run(() =>
                                  act("qa/" + q.qa_id + "/acknowledgements", {
                                    check_no: c.check_no,
                                    reason,
                                  }),
                                )
                              }
                            />
                          )
                        ),
                      )}
                  </div>
                ))}
                {enabled("lockMarket") ? (
                  <ReasonAction
                    label="ロック時のメモ"
                    hint="品質チェックの結果は自動で記録されます。補足があれば入力してください。"
                    required={false}
                    button="評価用にロック"
                    busy={task.busy}
                    onConfirm={(reason) =>
                      task.run(() => act("lock", { qa_id: m.qa_id, reason }))
                    }
                  />
                ) : (
                  <button disabled>評価用にロック</button>
                )}
              </>
            )}
            {tab === "履歴・利用" && (
              <>
                <h2>履歴</h2>
                {m.history.map((h: Row, i: number) => (
                  <p key={i}>
                    {dateTime(h.recorded_at)}　{codeLabel(h.event)}　
                    {h.event === "BUILD_FAILED"
                      ? reasonText(h.reason)
                      : h.reason}
                  </p>
                ))}
                {m.fixing_revisions.map((change) => (
                  <p key={change.revision}>
                    改訂 {change.revision}　
                    <VersionLink kind="fixing" id={change.old_set_id}>
                      {dateTime(change.old_cutoff)} の旧集合
                    </VersionLink>{" "}
                    →{" "}
                    <VersionLink kind="fixing" id={change.new_set_id}>
                      {dateTime(change.new_cutoff)} の新集合
                    </VersionLink>
                    　{change.reason}
                  </p>
                ))}
                <h2>利用ジョブ</h2>
                {m.job_ids.map((j: string) => (
                  <p key={j}>
                    <a href={"/jobs/" + j}>{j}</a>
                  </p>
                ))}
                {enabled("cloneMarket") && (
                  <ReasonAction
                    label="訂正版を作成する理由"
                    hint="どの入力や条件を訂正するために複製するかを、新しい版の履歴に残します。"
                    button="訂正用に複製"
                    busy={task.busy}
                    onConfirm={(reason) =>
                      task.run(() => act("clones", { reason }))
                    }
                  />
                )}
                {enabled("stopMarket") && (
                  <section>
                    <Field
                      label="後継マーケットデータID（任意）"
                      hint="代わりに使うロック済みの版があれば、そのIDを指定します。"
                      value={succ}
                      onChange={setSucc}
                    />
                    <ReasonAction
                      label="利用を停止する理由"
                      hint="この版を今後の評価から外す理由を、過去の評価結果からも確認できるようにします。"
                      button="利用を停止"
                      busy={task.busy}
                      onConfirm={(reason) =>
                        task.run(() =>
                          act("stop", {
                            reason,
                            successor_market_id: succ || null,
                          }),
                        )
                      }
                    />
                  </section>
                )}
                {enabled("returnMarketDraft") && (
                  <ReasonAction
                    label="下書きに戻す理由"
                    hint="再構築の前に見直す入力や品質チェックの項目を履歴に残します。"
                    button="下書きに戻す"
                    busy={task.busy}
                    onConfirm={(reason) =>
                      task.run(() => act("return-to-draft", { reason }))
                    }
                  />
                )}
                {enabled("discardMarket") && (
                  <ReasonAction
                    label="マーケットデータの下書きを破棄する理由"
                    hint="この版の作業を取りやめる事情を履歴に残します。"
                    button="下書きを破棄する"
                    busy={task.busy}
                    onConfirm={(reason) =>
                      task.run(() => act("discard", { reason }))
                    }
                  />
                )}
              </>
            )}
          </section>
          {m.state === "LOCKED" && !m.stopped_at && (
            <a
              href={
                "/calculations/pv?" +
                new URLSearchParams({ market_id: id, ref_id: m.ref_id })
              }
            >
              このマーケットデータで評価
            </a>
          )}
        </>
      )}
    </>
  );
}
export function BuildDetail({ mid, id }: { mid: string; id: string }) {
  const { data: b, error } = useRecord("/builds/" + id, pending);
  return (
    <>
      <header>
        <h1>構築試行</h1>
        <a href={base + "/" + mid + "#build"}>マーケットデータの詳細へ</a>
      </header>
      <ErrorBox message={error} />
      {b && (
        <section className="panel">
          <Status value={b.status} />
          <Facts
            fields={[
              ["試行ID", id],
              [
                "構築対象のマーケットデータ",
                <a href={base + "/" + b.market_id}>{b.market_id}</a>,
              ],
              ["構築対象", b.component_keys.map(codeLabel).join("、")],
              [
                "構築ロジック",
                <VersionLink kind="logic" id={b.build_logic_id} />,
              ],
              [
                "確定レート（Fixing）の集合",
                <VersionLink kind="fixing" id={b.fixing_set_id} />,
              ],
              ["構築の終了理由", reasonText(b.reason)],
            ]}
          />
          <h2>この試行の入力</h2>
          {b.inputs.map((q: Row) => (
            <p key={q.quote_key}>
              {q.quote_key}　<RawLink row={q} />　<code>{q.raw_line}</code>
            </p>
          ))}
          <h2>生成した構築物</h2>
          {b.artifacts.map((a: Row) => (
            <article key={a.artifact_id}>
              <h3>{codeLabel(a.component_key)}</h3>
              <Facts
                fields={[
                  ["構築物ID", a.artifact_id],
                  a.component_key === "ISSUER_Z"
                    ? ["年率Zスプレッド（小数）", a.annual_spread]
                    : [
                        a.component_key.endsWith("_FORECAST")
                          ? "終点の予測係数（無単位）"
                          : "終点の割引係数（無単位）",
                        a.terminal_df,
                      ],
                ]}
              />
            </article>
          ))}
        </section>
      )}
    </>
  );
}

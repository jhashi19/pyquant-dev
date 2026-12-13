import { useState } from "react";
import {
  api,
  dateTime,
  indexPeriod,
  ErrorBox,
  Facts,
  Field,
  Grid,
  Pager,
  Row,
  Select,
  useLoad,
  useRecord,
  useTask,
} from "./common";

const params = new URLSearchParams(location.search);
const requestedBack = params.get("return") || "";
const back = /^\/markets\/[a-f0-9-]{36}$/.test(requestedBack)
  ? requestedBack + "#build"
  : requestedBack;
const safeBack =
  back === "/calculations/pv?resume=1" ||
  /^\/markets\/[a-f0-9-]{36}(?:\?fixing_cutoff=[\w.%:+-]+)?#build$/.test(back)
    ? back
    : "";
const backLabel = safeBack.startsWith("/markets/")
  ? "市場の構築に戻る"
  : "元の計算条件に戻る";
function link(path: string, values: Record<string, string> = {}) {
  const q = new URLSearchParams(values);
  if (safeBack) q.set("return", safeBack);
  return path + (q.size ? "?" + q : "");
}
const versionUrl = (id: string, returnTo?: string) =>
  link("/fixing-versions/" + id, returnTo ? { return: returnTo } : {});
const originUrl = (r: Row) =>
  link("/fixing-imports/" + r.import_id) + "#row-" + r.row_no;
function Navigation() {
  return (
    <p>
      <a href={link("/fixings")}>確定レート一覧</a>　
      {safeBack && <a href={safeBack}>{backLabel}</a>}
    </p>
  );
}

export function Requirements({
  report,
  onCutoff,
  returnTo,
}: {
  report: Row;
  onCutoff?: (v: string) => void;
  returnTo?: string;
}) {
  const items: Row[] = report.items;
  return (
    <section>
      <h3>
        必要な観測 {report.required_keys}件 ／ 実績 {report.actual_keys}件 ／
        予測 {report.forecast_keys}件 ／ 不足 {report.missing_keys}件
      </h3>
      <Grid
        items={items}
        columns={[
          {
            key: "index_id",
            label: "指数・テナー",
            render: (r) => r.index_id + " / " + r.tenor,
          },
          { key: "observation_date", label: "金利の対象日" },
          {
            key: "uses",
            label: "適用区間・用途",
            render: (r) =>
              r.uses.map((u: Row, i: number) => (
                <div key={i}>
                  {indexPeriod(u)}
                  {u.index_value_date && "利息期間 "}
                  {u.from_date} 〜 {u.to_date}（{u.days}日）{" "}
                  {u.component_key ||
                    u.leg + " 第" + u.period + "期 " + u.trade_version_id}
                </div>
              )),
          },
          {
            key: "due_at",
            label: "公表期限",
            render: (r) => dateTime(r.due_at),
          },
          {
            key: "status",
            label: "この計算で使う値",
            render: (r) =>
              r.fixing_version_id ? (
                <a href={versionUrl(r.fixing_version_id, returnTo)}>実績版</a>
              ) : r.status === "FORECAST" ? (
                "予測曲線を使用"
              ) : (
                "必須実績が不足"
              ),
          },
          {
            key: "action",
            label: "操作",
            render: (r) =>
              r.status === "MISSING" && (
                <>
                  <a
                    href={link("/fixings", {
                      index_id: r.index_id,
                      tenor: r.tenor,
                      date: r.observation_date,
                      ...(returnTo ? { return: returnTo } : {}),
                    })}
                  >
                    登録候補を確認
                  </a>
                  {r.later_confirmed_at && (
                    <p>
                      締切後の {dateTime(r.later_confirmed_at)} に
                      <a
                        href={versionUrl(
                          r.later_confirmed_version_id,
                          returnTo,
                        )}
                      >
                        確定した版
                      </a>
                      があります。
                      {onCutoff && (
                        <button onClick={() => onCutoff(r.later_confirmed_at)}>
                          この版を使う条件に変更
                        </button>
                      )}
                    </p>
                  )}
                </>
              ),
          },
        ]}
      />
    </section>
  );
}

function Candidates({ items }: { items: Row[] }) {
  const [reason, setReason] = useState("");
  const task = useTask();
  async function draft(r: Row) {
    const d = await api("/fixing-versions", "POST", {
      import_id: r.import_id,
      row_no: r.row_no,
      previous_version_id: r.current_version_id,
      reason,
    });
    location.href = versionUrl(d.fixing_version_id);
  }
  return (
    <>
      <Field
        label="CSV候補の訂正理由（初回は任意）"
        value={reason}
        onChange={setReason}
      />
      <Grid
        items={items}
        columns={[
          {
            key: "row_no",
            label: "CSV原行",
            render: (r) => <a href={originUrl(r)}>行{r.row_no}</a>,
          },
          { key: "index_id", label: "指数" },
          { key: "observation_date", label: "対象日" },
          { key: "raw_line", label: "原文" },
          { key: "normalized_value", label: "正規化値" },
          {
            key: "issues",
            label: "行診断",
            render: (r) =>
              r.issues.map((i: Row) => i.field + " " + i.message).join("、"),
          },
          {
            key: "selectable",
            label: "下書き",
            render: (r) =>
              r.occupying_version_id ? (
                <a href={versionUrl(r.occupying_version_id)}>使用中の版</a>
              ) : (
                <button
                  disabled={
                    !r.selectable ||
                    task.busy ||
                    (!!r.current_version_id && !reason.trim())
                  }
                  onClick={() => task.run(() => draft(r))}
                >
                  原行から下書きを作成
                </button>
              ),
          },
        ]}
      />
      <ErrorBox message={task.error} />
    </>
  );
}

export function FixingHome() {
  const [index, setIndex] = useState(params.get("index_id") || ""),
    [tenor, setTenor] = useState(params.get("tenor") || ""),
    [day, setDay] = useState(params.get("date") || ""),
    [cutoff, setCutoff] = useState(params.get("as_of") || ""),
    [state, setState] = useState(params.get("state") || "");
  const filter = new URLSearchParams();
  if (params.get("index_id")) filter.set("index_id", params.get("index_id")!);
  if (params.get("tenor")) filter.set("tenor", params.get("tenor")!);
  if (params.get("date")) {
    filter.set("observation_date_from", params.get("date")!);
    filter.set("observation_date_to", params.get("date")!);
  }
  const candidates = useLoad(
    "/fixing-candidates?" +
      filter +
      "&page_number=" +
      (params.get("candidate_page") || "1"),
  );
  if (params.get("as_of")) filter.set("as_of", params.get("as_of")!);
  if (params.get("state")) filter.set("state", params.get("state")!);
  filter.set("page_number", params.get("page") || "1");
  const versions = useLoad("/fixings?" + filter);
  const refs = useLoad("/reference-sets"),
    task = useTask();
  const published: Row[] =
    refs.data?.items.filter(
      (r: Row) => r.state === "PUBLISHED" && r.rules.index_conventions,
    ) || [];
  const [rid, setRid] = useState(""),
    [file, setFile] = useState<File>();
  const refId =
    rid ||
    published.find(
      (r) => r.rules.index_conventions[params.get("index_id") || ""],
    )?.ref_id ||
    published[0]?.ref_id ||
    "";
  async function upload() {
    const body = new FormData();
    body.append("file", file!);
    body.append("ref_id", refId);
    const result = await api("/fixing-imports", "POST", body);
    location.href = link("/fixing-imports/" + result.import_id);
  }
  return (
    <>
      <header>
        <h1>確定レート（Fixing）</h1>
        {safeBack && <a href={safeBack}>{backLabel}</a>}
      </header>
      <section className="panel">
        <div className="fields">
          <Field label="指数" value={index} onChange={setIndex} />
          <Field label="テナー" value={tenor} onChange={setTenor} />
          <Field label="観測対象日" type="date" value={day} onChange={setDay} />
          <Field
            label="照会時点（時差付き）"
            value={cutoff}
            onChange={setCutoff}
          />
          <Field
            label="版状態"
            choices={["DRAFT", "CONFIRMED", "SUPERSEDED", "DISCARDED"]}
            value={state}
            onChange={setState}
          />
        </div>
        <div className="actions">
          <a
            href={link("/fixings", {
              index_id: index,
              tenor,
              date: day,
              as_of: cutoff,
              state,
            })}
          >
            条件で照会
          </a>
          <a
            href={link("/fixings/manual", {
              index_id: index,
              tenor,
              date: day,
            })}
          >
            手入力で登録
          </a>
        </div>
        <h2>版履歴</h2>
        <Grid
          items={versions.data?.items || []}
          columns={[
            {
              key: "version_no",
              label: "版",
              render: (r) => (
                <a href={versionUrl(r.fixing_version_id)}>第{r.version_no}版</a>
              ),
            },
            { key: "index_id", label: "指数" },
            { key: "observation_date", label: "観測対象日" },
            { key: "state", label: "状態" },
            { key: "normalized_value", label: "正規化値" },
            {
              key: "confirmed_at",
              label: "確定日時",
              render: (r) => dateTime(r.confirmed_at),
            },
          ]}
        />
        {versions.data && <Pager data={versions.data} />}
      </section>
      <section className="panel">
        <h2>確定レートCSV取込</h2>
        <Select
          label="取込参照版"
          id="ref_id"
          items={published}
          value={refId}
          onChange={setRid}
          display={(r) => r.set_key + " v" + r.version_no}
        />
        <label>
          Fixing CSV
          <input
            type="file"
            accept=".csv"
            onChange={(e) => setFile(e.target.files?.[0])}
          />
        </label>
        <button
          disabled={!file || !refId || task.busy}
          onClick={() => task.run(upload)}
        >
          CSVを取り込む
        </button>
        　<a href="/jobs?kind=FIXING_IMPORT">取込履歴</a>
        <h2>登録候補</h2>
        <Candidates items={candidates.data?.items || []} />
        {candidates.data && (
          <Pager data={candidates.data} parameter="candidate_page" />
        )}
      </section>
      <ErrorBox
        message={versions.error || candidates.error || refs.error || task.error}
      />
    </>
  );
}

export function FixingImport({ id }: { id: string }) {
  const { data, error } = useRecord("/fixing-imports/" + id, (r) =>
    ["QUEUED", "RUNNING"].includes(r.status),
  );
  const line = location.hash.match(/^#row-(\d+)$/)?.[1];
  const raw = data?.rows.find((r: Row) => String(r.row_no) === line);
  return (
    <>
      <Navigation />
      <h1>確定レート取込詳細</h1>
      <ErrorBox message={error} />
      {data && (
        <section className="panel">
          <h2>{data.filename}</h2>
          <p>
            {data.status}　正常 {data.success_count}行 ／ エラー{" "}
            {data.failed_count}行 ／ 確定 {data.confirmed_count}件
          </p>
          {raw && (
            <p id={"row-" + line}>
              CSV原行 {line}　<code>{raw.raw_line}</code>
            </p>
          )}
          <Candidates items={data.rows} />
        </section>
      )}
    </>
  );
}

export function ManualFixing() {
  const prev = params.get("previous") || null;
  const refs = useLoad("/reference-sets"),
    task = useTask();
  const candidates: Row[] =
    refs.data?.items.filter(
      (r: Row) => r.state === "PUBLISHED" && r.rules.index_conventions,
    ) || [];
  const [rid, setRid] = useState(params.get("ref_id") || ""),
    [f, setF] = useState({
      index_id: params.get("index_id") || "SYN-ON",
      tenor: params.get("tenor") || "ON",
      observation_date: params.get("date") || "",
      value: "",
      unit: "%",
      published_at: "",
      source: "SYNTHETIC",
      reason: "",
    });
  const ref =
    rid ||
    candidates.find(
      (r) => r.rules.index_conventions[f.index_id]?.tenor === f.tenor,
    )?.ref_id ||
    candidates[0]?.ref_id ||
    "";
  const labels = {
    index_id: "指数",
    tenor: "テナー",
    observation_date: "観測対象日",
    value: "公表値",
    unit: "単位",
    published_at: "実公表日時（時差付き）",
    source: "出所",
    reason: "訂正理由",
  };
  async function save() {
    const d = await api("/fixing-versions", "POST", {
      ...f,
      ref_id: ref,
      previous_version_id: prev,
    });
    location.href = versionUrl(d.fixing_version_id);
  }
  return (
    <>
      <Navigation />
      <h1>{prev ? "確定レートの訂正" : "確定レートの手入力"}</h1>
      <section className="panel">
        <div className="fields">
          <Select
            label="参照データ版"
            items={candidates}
            id="ref_id"
            display={(r) => r.set_key + " v" + r.version_no}
            value={ref}
            onChange={setRid}
          />
          {(Object.keys(labels) as (keyof typeof labels)[])
            .filter((k) => k !== "reason" || prev)
            .map((k) => (
              <Field
                key={k}
                label={labels[k]}
                value={f[k]}
                type={k === "observation_date" ? "date" : "text"}
                choices={k === "unit" ? ["%", "bp", "decimal"] : undefined}
                onChange={(v) => setF({ ...f, [k]: v })}
              />
            ))}
        </div>
        <button disabled={task.busy || !ref} onClick={() => task.run(save)}>
          手入力の下書きを保存
        </button>
        <ErrorBox message={task.error || refs.error} />
      </section>
    </>
  );
}

export function FixingVersion({ id }: { id: string }) {
  const {
      data: r,
      error,
      reload,
    } = useRecord("/fixing-versions/" + id, () => false),
    task = useTask(),
    [why, setWhy] = useState("");
  async function transition(confirm: boolean) {
    try {
      await api(
        "/fixing-versions/" + id + (confirm ? "/confirm" : "/discard"),
        "POST",
        {
          draft_token: r!.draft_token,
          reason: why,
          ...(confirm
            ? { expected_current_version_id: r!.previous_version_id }
            : {}),
        },
      );
      setWhy("");
    } finally {
      reload();
    }
  }
  return (
    <>
      <Navigation />
      <h1>確定レート版詳細</h1>
      <ErrorBox message={task.error || error} />
      {r && (
        <section className="panel">
          <h2>
            {r.index_id} ／ {r.tenor} ／ {r.observation_date}　第{r.version_no}
            版
          </h2>
          <Facts
            fields={[
              ["状態", r.state],
              ["公表値", r.raw_value + " " + r.raw_unit],
              ["正規化値", r.normalized_value],
              ["公表日時", dateTime(r.published_at)],
              ["記録日時", dateTime(r.recorded_at)],
              ["確定日時", dateTime(r.confirmed_at)],
              ["出所", r.source],
              ["訂正理由", r.reason],
              ["破棄理由", r.discard_reason],
              [
                "入力元",
                r.import_id ? (
                  <a href={originUrl(r)}>CSVの行{r.row_no}</a>
                ) : (
                  "手入力"
                ),
              ],
            ]}
          />
          {r.raw_line && <code>{r.raw_line}</code>}
          {r.state === "DRAFT" && (
            <>
              <Field label="確定メモ・破棄理由" value={why} onChange={setWhy} />
              <div className="actions">
                <button
                  disabled={task.busy}
                  onClick={() => task.run(() => transition(true))}
                >
                  この版を確定
                </button>
                <button
                  disabled={task.busy || !why.trim()}
                  onClick={() => task.run(() => transition(false))}
                >
                  理由を記録して破棄
                </button>
              </div>
            </>
          )}
          {r.state === "CONFIRMED" && (
            <a
              href={link("/fixings/manual", {
                previous: id,
                index_id: r.index_id,
                tenor: r.tenor,
                date: r.observation_date,
                ref_id: r.ref_id,
              })}
            >
              訂正版を作成
            </a>
          )}
          <h3>同じ観測の版履歴</h3>
          {r.version_history.map((v: Row) => (
            <p key={v.fixing_version_id}>
              <a href={versionUrl(v.fixing_version_id)}>第{v.version_no}版</a>　
              {v.state}　{dateTime(v.confirmed_at)}
            </p>
          ))}
          <details>
            <summary>この版の操作履歴</summary>
            {r.history.map((event: Row, i: number) => (
              <p key={i}>
                {dateTime(event.recorded_at)}　{event.event}　{event.reason}
              </p>
            ))}
          </details>
          {r.fixing_set_ids.map((sid: string) => (
            <p key={sid}>
              <a href={"/fixing-sets/" + sid}>使用集合 {sid}</a>
            </p>
          ))}
        </section>
      )}
    </>
  );
}

export function FixingSet({ id }: { id: string }) {
  const { data, error } = useLoad("/fixing-sets/" + id);
  return (
    <>
      <h1>確定レート（Fixing）の集合</h1>
      <ErrorBox message={error} />
      {data && (
        <section className="panel">
          <p>
            締切 {dateTime(data.cutoff)} ／ 確定 {data.count}件
          </p>
          <Grid
            items={data.members}
            columns={[
              { key: "index_id", label: "指数" },
              { key: "observation_date", label: "観測対象日" },
              { key: "normalized_value", label: "正規化値" },
              {
                key: "fixing_version_id",
                label: "確定版",
                render: (r) => (
                  <a href={versionUrl(r.fixing_version_id)}>
                    {r.fixing_version_id}
                  </a>
                ),
              },
              {
                key: "row_no",
                label: "原行",
                render: (r) =>
                  r.import_id ? (
                    <a href={originUrl(r)}>行{r.row_no}</a>
                  ) : (
                    "手入力"
                  ),
              },
            ]}
          />
        </section>
      )}
    </>
  );
}

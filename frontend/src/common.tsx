import type { operations } from "./api-schema";
export type Reply<
  O extends keyof operations,
  S extends keyof operations[O]["responses"] = 200 &
    keyof operations[O]["responses"],
> = operations[O]["responses"][S] extends {
  content: { "application/json": infer T };
}
  ? T
  : never;
import React, { useState, useEffect, useId } from "react";
export type Row = Record<string, any>;
export class ApiError extends Error {
  constructor(public info: Partial<Reply<"startPv", 409>>) {
    super(info.message || "通信に失敗しました");
  }
}
async function digest(data: BufferSource) {
  const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join(
    "",
  );
}

async function operationSlot(method: string, path: string, body: unknown) {
  let content = body;
  if (body instanceof FormData) {
    const entries = [];
    for (const [name, value] of body.entries()) {
      entries.push([
        name,
        typeof value === "string"
          ? value
          : [value.name, await digest(await value.arrayBuffer())],
      ]);
    }
    content = entries;
  }
  const data = new TextEncoder().encode(
    JSON.stringify([method, path, content]),
  );
  return "operation-" + (await digest(data));
}

export async function api<T = any>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
  job = false,
): Promise<T> {
  const headers: Record<string, string> = {};
  let slot: string | undefined;
  if (method !== "GET") {
    if (!key) {
      slot = await operationSlot(method, path, body);
      key = sessionStorage.getItem(slot) || crypto.randomUUID();
      sessionStorage.setItem(slot, key);
    }
    headers[job ? "Idempotency-Key" : "X-Operation-Id"] = key;
  }
  const form = body instanceof FormData;
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  const resp = await fetch("/api/v1" + path, {
    method,
    headers,
    body: form ? body : JSON.stringify(body),
  });
  const data = await resp.json();
  if (slot && resp.status < 500) sessionStorage.removeItem(slot);
  if (!resp.ok) throw new ApiError(data);
  return data;
}
export function useLoad<T = any>(path: string | null, refresh = 0) {
  const [result, setResult] = useState<{
    path: string;
    data: T;
    at: string;
  } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setError("");
    if (path)
      api(path)
        .then((data) => {
          if (active) setResult({ path, data, at: new Date().toISOString() });
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    return () => {
      active = false;
    };
  }, [path, refresh]);
  const current = result?.path === path ? result : null;
  return { data: current?.data ?? null, error, lastFetchedAt: current?.at };
}
export const money = (n: number | string | null | undefined) =>
  n == null
    ? "—"
    : Number(n).toLocaleString("ja-JP", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
// Contract amounts arrive as decimal strings. Preserve every supplied digit.
export function contractAmount(value: string) {
  const parts = /^(-?\d+)(?:\.(\d+))?$/.exec(value);
  if (!parts) return value;
  return (
    BigInt(parts[1]).toLocaleString("ja-JP") +
    "." +
    (parts[2] ?? "").padEnd(2, "0")
  );
}
const codeLabels: Record<string, string> = {
  FIXING_IMPORT: "確定レート取込",
  SYN_ON_FORECAST: "SYN-ON 予測曲線",
  SYN_TERM_3M_FORECAST: "SYN-TERM 3M 予測曲線",
  FIXED_COUPON: "固定脚利息",
  FLOAT_COUPON: "変動脚利息",
  BUY: "買い",
  SELL: "売り",
  MODIFIED_FOLLOWING: "翌営業日（月をまたぐ場合は前営業日）",
  BUY_SETTLE: "売買代金の受渡",
  REDEEM: "償還",
  ACTIVE: "有効",
  DRAFT: "下書き",
  COMMITTED: "確定済み",
  SUPERSEDED: "新版に更新済み",
  DISCARDED: "破棄済み",
  UPDATED: "下書き更新",
  ADOPT: "採用済み",
  EXCLUDE: "除外済み",
  BUILDING: "構築中",
  BUILT: "構築済み",
  MISSING: "未構築",
  QA_PENDING: "品質確認待ち",
  QA_FAILED: "品質確認不合格",
  BUILD_FAILED: "構築失敗",
  LOCKED: "ロック済み",
  CLONED: "訂正用に複製",
  STOPPED: "利用停止",
  QUOTES_REPLACED: "入力データ差し替え",
  JPY_DISCOUNT: "円の基準割引カーブ",
  ISSUER_Z: "発行体の信用スプレッド",
  RECEIVED: "受付済み",
  VALIDATING: "検証中",
  QUEUED: "実行待ち",
  RUNNING: "実行中",
  CANCEL_REQUESTED: "取消要求済み",
  CANCELLED: "取消済み",
  REJECTED: "受付拒否",
  COMPLETED: "完了",
  SUCCEEDED: "成功",
  COMPLETED_WITH_ERRORS: "一部失敗",
  SUCCESS: "成功",
  FAILED: "失敗",
  WAITING: "待機中",
  IN_PROGRESS: "実行中",
  CANCELLING: "取消処理中",
  DONE: "完了",
  PARTIAL: "一部失敗",
  EVALUATION: "取引評価",
  BUILD: "カーブ構築",
  IMPORT: "CSV取込",
  TRADE: "取引",
  ROW: "CSV行",
  COMPONENT: "構築対象",
  PUBLISHED: "公開済み",
  VALIDATED: "検証済み",
  DEPRECATED: "利用終了",
  OFFICIAL: "確定結果",
  UNIT_ERRORS: "全取引で計算失敗",
  NO_RESULT: "結果なし",
};
export const codeLabel = (value: string) =>
  Object.hasOwn(codeLabels, value) ? codeLabels[value] : value;
const diagnosticLabels: Record<string, string> = {
  EVAL_LOGIC_UNAVAILABLE:
    "この計算条件に対応する版の評価ワーカーを確認してください",
  MARKET_STOPPED:
    "選んだマーケットデータは利用停止中です。利用可能な版で条件を再確認してください",
  SOURCE_JOB_NOT_REPLAYABLE:
    "再実行できるのは、受付後に完了・失敗・取消となった計算です",
  ALL_UNITS_FAILED:
    "すべての取引で計算に失敗しました。PV結果の取引別診断を確認してください",
  MISSING_QUOTE: "構築に必要な相場データが不足しています",
  MISSING_CURVE: "必要なカーブがありません。構築対象を確認してください",
  MISSING_DISCOUNT_FACTOR: "受払日に適用する割引係数がありません",
  UNSETTLED_BOND: "受渡前の債券です。評価日と受渡日を確認してください",
  CURVE_OUT_OF_RANGE: "対象日がカーブの範囲外です",
  CALENDAR_OUT_OF_RANGE: "対象日が休日カレンダーの収録範囲外です",
  NON_FINITE_RESULT: "計算値が数値の範囲外です",
  ROW_ERRORS: "取込に失敗したCSV行があります。各行のエラーを確認してください",
  WORKER_ERROR: "ワーカーでエラーが発生しました。試行の診断を確認してください",
  LEASE_EXPIRED: "評価ワーカーとの通信が期限内に確認できませんでした",
  IMPORT_LEASE_EXPIRED: "取込ワーカーとの通信が期限内に確認できませんでした",
  BUILD_LEASE_EXPIRED: "構築ワーカーとの通信が期限内に確認できませんでした",
  STALE_BUILD: "構築対象が更新されました。入力を確認してください",
  INVALID_OIS: "OISの入力日付と金利を確認してください",
  CURVE_DOMAIN: "カーブの計算値が探索範囲を外れました",
  NO_BRACKET: "カーブの解を含む探索区間が見つかりません",
  NO_CONVERGENCE: "カーブの計算が収束しませんでした",
};
export function reasonText(value?: string | null, status?: string) {
  if (!value || status === "CANCEL_REQUESTED" || status === "CANCELLED")
    return value;
  const [code, ...detail] = value.split(": ");
  if (!/^[A-Z][A-Z_0-9]*$/.test(code)) return value;
  // Worker errors can include the original Japanese diagnostic and input value.
  const label =
    detail.join(": ") ||
    (Object.hasOwn(diagnosticLabels, code)
      ? diagnosticLabels[code]
      : codeLabel(code));
  return label === value ? value : label + "（" + code + "）";
}
export function Status({
  value,
  stopped = false,
}: {
  value: string;
  stopped?: boolean;
}) {
  return (
    <span className="status" title={value}>
      {codeLabel(value)}
      {stopped && " · 利用停止"}
    </span>
  );
}
export function ErrorBox({ message }: { message: string }) {
  return message ? (
    <p role="alert" className="error">
      {message}
    </p>
  ) : null;
}
export type Column = {
  key: string;
  label: string;
  render?: (row: Row) => React.ReactNode;
  sort?: string;
};
export function Grid({
  columns,
  items,
  onSort,
}: {
  columns: Column[];
  items: Row[];
  onSort?: (field: string) => void;
}) {
  const storageKey =
    "columns:" + location.pathname + ":" + columns.map((c) => c.key).join(",");
  const [hidden, setHidden] = useState<string[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(storageKey) || "[]");
    } catch {
      return [];
    }
  });
  useEffect(() => {
    localStorage.setItem(storageKey, JSON.stringify(hidden));
  }, [hidden, storageKey]);
  const sort =
    new URLSearchParams(location.search).get("sort") ||
    (location.pathname === "/markets" ? "-locked_at" : "trade_id");
  const cols = columns.filter((c) => !hidden.includes(c.key));
  return (
    <>
      <details className="cols">
        <summary>表示列</summary>
        {columns.slice(1).map((c) => (
          <label key={c.key}>
            <input
              type="checkbox"
              checked={!hidden.includes(c.key)}
              onChange={() =>
                setHidden(
                  hidden.includes(c.key)
                    ? hidden.filter((h) => h !== c.key)
                    : [...hidden, c.key],
                )
              }
            />
            {c.label}
          </label>
        ))}
      </details>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {cols.map((c) => (
                <th
                  key={c.key}
                  aria-sort={
                    c.sort === sort
                      ? "ascending"
                      : c.sort && "-" + c.sort === sort
                        ? "descending"
                        : undefined
                  }
                >
                  {c.sort && onSort ? (
                    <button className="sort" onClick={() => onSort(c.sort!)}>
                      {c.label} ↕
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((r, i) => (
              <tr key={String(r[cols[0].key] ?? "") + ":" + i}>
                {cols.map((c) => (
                  <td key={c.key}>
                    {c.render ? c.render(r) : String(r[c.key] ?? "—")}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!items.length && (
          <div className="empty">該当するデータはありません</div>
        )}
      </div>
    </>
  );
}
export function Field({
  label,
  value,
  onChange,
  type = "text",
  choices,
  choiceLabel = (v) => v,
  hint,
  required,
  empty = "選択してください",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
  choices?: string[];
  choiceLabel?: (v: string) => string;
  hint?: string;
  required?: boolean;
  empty?: string;
}) {
  const hintId = useId();
  return (
    <label className="field">
      {label}
      {hint && (
        <small className="hint" id={hintId}>
          {hint}
        </small>
      )}
      {choices ? (
        <select
          aria-label={label}
          aria-describedby={hint ? hintId : undefined}
          required={required}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">{empty}</option>
          {choices.map((x) => (
            <option key={x} value={x}>
              {choiceLabel(x)}
            </option>
          ))}
        </select>
      ) : (
        <input
          aria-label={label}
          aria-describedby={hint ? hintId : undefined}
          required={required}
          type={type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </label>
  );
}
export function ReasonAction({
  label,
  hint,
  button,
  busy,
  disabled,
  primary,
  required = true,
  children,
  onConfirm,
}: {
  label: string;
  hint: string;
  button: string;
  busy: boolean;
  disabled?: boolean;
  primary?: boolean;
  required?: boolean;
  children?: React.ReactNode;
  onConfirm: (reason: string) => Promise<boolean>;
}) {
  const [reason, setReason] = useState("");
  return (
    <div className="actions reason-action">
      <Field
        label={label + (required ? "（必須）" : "（任意）")}
        hint={hint}
        required={required}
        value={reason}
        onChange={setReason}
      />
      <button
        className={primary ? "primary" : undefined}
        disabled={busy || disabled || (required && !reason.trim())}
        onClick={async () => {
          if (await onConfirm(reason.trim())) setReason("");
        }}
      >
        {button}
      </button>
      {children}
    </div>
  );
}
export function query(name: string, value: string) {
  const u = new URL(location.href);
  if (value) u.searchParams.set(name, value);
  else u.searchParams.delete(name);
  if (name !== "page") u.searchParams.delete("page");
  location.href = u.toString();
}
export function Pager({
  data,
  parameter = "page",
}: {
  data: Row;
  parameter?: string;
}) {
  const n = data.page;
  return (
    <div className="pager">
      {data.total} 件{" "}
      <button disabled={n <= 1} onClick={() => query(parameter, String(n - 1))}>
        前へ
      </button>
      <span>{n}</span>
      <button
        disabled={n * data.page_size >= data.total}
        onClick={() => query(parameter, String(n + 1))}
      >
        次へ
      </button>
    </div>
  );
}

export function Select({
  label,
  items,
  id,
  display,
  value,
  onChange,
  empty = "選択",
  hint,
}: {
  label: string;
  items: Row[];
  id: string;
  display: (r: Row) => string;
  value: string;
  onChange: (v: string) => void;
  empty?: string;
  hint?: string;
}) {
  const hintId = useId();
  return (
    <label className="field">
      {label}
      {hint && (
        <small className="hint" id={hintId}>
          {hint}
        </small>
      )}
      <select
        aria-label={label}
        aria-describedby={hint ? hintId : undefined}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {empty && <option value="">{empty}</option>}
        {items.map((r) => (
          <option key={r[id]} value={r[id]}>
            {display(r)}
          </option>
        ))}
      </select>
    </label>
  );
}

export function useTask() {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await fn();
      return true;
    } catch (e) {
      const ex = e as ApiError;
      setError([ex.message, ex.info?.code].filter(Boolean).join(" · "));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { error, busy, run };
}

export function useRecord<T = Row>(path: string, watch: (r: T) => boolean) {
  const [revision, setRevision] = useState(0);
  const record = useLoad<T>(path, revision);
  const polling = !!record.data && watch(record.data);
  useEffect(() => {
    if (!polling || record.error) return;
    const timer = setTimeout(() => setRevision((v) => v + 1), 2000);
    return () => clearTimeout(timer);
  }, [polling, record.lastFetchedAt, record.error]);
  return { ...record, reload: () => setRevision((v) => v + 1) };
}

export function Facts({ fields }: { fields: [string, React.ReactNode][] }) {
  return (
    <dl className="facts">
      {fields.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

export const dateTime = (s?: string | null) =>
  s
    ? new Date(s).toLocaleString("ja-JP", {
        timeZone: "Asia/Tokyo",
        hour12: false,
      }) + " JST"
    : "—";
export function indexPeriod(o: Row) {
  const a = o.index_value_date,
    b = o.index_maturity_date;
  if (!a || !b) return null;
  const days = (Date.parse(b) - Date.parse(a)) / 86400000;
  return (
    <div>
      指数期間 {a} 〜 {b}（{days}日）
    </div>
  );
}

export const localDate = "2025-04-15";
export function VersionLink({
  kind,
  id,
  children,
}: {
  kind: string;
  id: string;
  children?: React.ReactNode;
}) {
  const routes: Record<string, string> = {
    reference: "references",
    setting: "settings",
    logic: "logic-versions",
    fixing: "fixing-sets",
  };
  return <a href={"/" + routes[kind] + "/" + id}>{children ?? id}</a>;
}
export function RunLink({ row }: { row: Row }) {
  const dest =
    row.kind === "FIXING_IMPORT"
      ? "/fixing-imports/" + row.run_id
      : row.kind === "IMPORT"
        ? "/markets/imports/" + row.run_id
        : row.kind === "BUILD"
          ? "/markets/" + row.market_id + "/builds/" + row.run_id
          : "/jobs/" + row.run_id;
  return <a href={dest}>{row.run_id}</a>;
}

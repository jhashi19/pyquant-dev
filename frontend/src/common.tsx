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
import React, { useState, useEffect } from "react";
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
export function Status({ value }: { value: string }) {
  return <span className="status">{value}</span>;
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
              <tr key={String(r[cols[0].key] ?? i)}>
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
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
  choices?: string[];
}) {
  return (
    <label className="field">
      {label}
      {choices ? (
        <select
          aria-label={label}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">選択</option>
          {choices.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      ) : (
        <input
          type={type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </label>
  );
}
export function query(name: string, value: string) {
  const u = new URL(location.href);
  if (value) u.searchParams.set(name, value);
  else u.searchParams.delete(name);
  if (name !== "page") u.searchParams.delete("page");
  location.href = u.toString();
}
export function Pager({ data }: { data: Row }) {
  const n = data.page;
  return (
    <div className="pager">
      {data.total} 件{" "}
      <button disabled={n <= 1} onClick={() => query("page", String(n - 1))}>
        前へ
      </button>
      <span>{n}</span>
      <button
        disabled={n * data.page_size >= data.total}
        onClick={() => query("page", String(n + 1))}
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
}: {
  label: string;
  items: Row[];
  id: string;
  display: (r: Row) => string;
  value: string;
  onChange: (v: string) => void;
  empty?: string;
}) {
  return (
    <label className="field">
      {label}
      <select
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">{empty}</option>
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
    } catch (e) {
      const ex = e as ApiError;
      setError([ex.message, ex.info?.code].filter(Boolean).join(" · "));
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
export const localDate = "2025-04-15";
export function VersionLink({ kind, id }: { kind: string; id: string }) {
  const routes: Record<string, string> = {
    reference: "references",
    setting: "settings",
    logic: "logic-versions",
    fixing: "fixing-sets",
  };
  return <a href={"/" + routes[kind] + "/" + id}>{id}</a>;
}
export function RunLink({ row }: { row: Row }) {
  const dest =
    row.kind === "IMPORT"
      ? "/markets/imports/" + row.run_id
      : row.kind === "BUILD"
        ? "/markets/" + row.market_id + "/builds/" + row.run_id
        : "/jobs/" + row.run_id;
  return <a href={dest}>{row.run_id}</a>;
}

import {
  FixingHome,
  FixingImport,
  FixingVersion,
  FixingSet,
  ManualFixing,
} from "./Fixings";
import { IrsTrade } from "./IrsTrade";
import React from "react";
import { createRoot } from "react-dom/client";
import { Trades, TradeForm } from "./Trades";
import { dateTime, Facts, Grid, Status, useLoad, ErrorBox } from "./common";
import {
  MarketList,
  NewMarket,
  ImportList,
  ImportDetail,
  MarketDetail,
  BuildDetail,
} from "./Markets";
import { PvForm, Context, JobList, JobDetail, Results } from "./Jobs";
import "./style.css";

declare const __UI_VERSION__: { git_sha: string; dirty: boolean };
function Versions() {
  const { data, error } = useLoad("/system/version");
  return (
    <>
      <h1>版情報</h1>
      <div className="panel">
        <ErrorBox message={error} />
        <Grid
          columns={[
            { key: "component", label: "実行物" },
            { key: "git_sha", label: "Git SHA" },
            { key: "dirty", label: "未コミット変更" },
          ]}
          items={[
            { component: "UI", ...__UI_VERSION__ },
            ...(data ? [data] : []),
          ]}
        />
      </div>
    </>
  );
}
function Settings({ refSet }: { refSet: boolean }) {
  const path = location.pathname.split("/"),
    base = refSet ? "/reference-sets" : "/settings";
  const { data, error } = useLoad(base + (path[2] ? "/" + path[2] : ""));
  return (
    <>
      <h1>{refSet ? "参照データ" : "設定版"}</h1>
      <ErrorBox message={error} />
      <div className="panel">
        {path[2] ? (
          data && (
            <>
              <Facts
                fields={[
                  [
                    refSet ? "参照データ名" : "設定名",
                    refSet ? data.set_key : data.setting_key,
                  ],
                  ["版番号", data.version_no],
                  ["状態", <Status value={data.state} />],
                  ["この版の作成理由", data.reason],
                  ["公開日時", dateTime(data.published_at)],
                ]}
              />
              <details>
                <summary>定義と識別情報の詳細</summary>
                <pre>{JSON.stringify(data, null, 2)}</pre>
              </details>
            </>
          )
        ) : (
          <Grid
            items={data?.items || []}
            columns={[
              {
                key: refSet ? "ref_id" : "setting_id",
                label: "版ID",
                render: (r) => (
                  <a
                    href={
                      location.pathname +
                      "/" +
                      (r.ref_id && refSet ? r.ref_id : r.setting_id)
                    }
                  >
                    {refSet ? r.ref_id : r.setting_id}
                  </a>
                ),
              },
              {
                key: refSet ? "set_key" : "setting_key",
                label: refSet ? "参照データ名" : "設定名",
              },
              { key: "version_no", label: "版番号" },
              {
                key: "state",
                label: "状態",
                render: (r) => <Status value={r.state} />,
              },
            ]}
          />
        )}
      </div>
    </>
  );
}
function Details({ path, title }: { path: string; title: string }) {
  const { data, error } = useLoad(path);
  return (
    <>
      <h1>{title}</h1>
      <ErrorBox message={error} />
      <pre className="panel">{JSON.stringify(data, null, 2)}</pre>
    </>
  );
}
function App() {
  const path = location.pathname,
    parts = path.split("/");
  const links = [
    ["/trades", "取引"],
    ["/fixings", "確定レート"],
    ["/markets", "マーケットデータ"],
    ["/calculations/pv", "現在価値（PV）計算"],
    ["/jobs", "ジョブ履歴"],
    ["/jobs?kind=EVALUATION&display_state=DONE", "PV結果一覧"],
    ["/references", "参照データ"],
    ["/settings", "設定"],
  ];
  let content;
  if (path === "/version") content = <Versions />;
  else if (path.startsWith("/references") || path.startsWith("/settings"))
    content = <Settings refSet={path.startsWith("/references")} />;
  else if (path === "/" || path === "/trades") content = <Trades />;
  else if (path === "/trades/new-irs") content = <IrsTrade />;
  else if (path === "/fixings") content = <FixingHome />;
  else if (path === "/fixings/manual") content = <ManualFixing />;
  else if (parts[1] === "fixing-versions")
    content = <FixingVersion id={parts[2]} />;
  else if (parts[1] === "fixing-imports")
    content = <FixingImport id={parts[2]} />;
  else if (parts[1] === "fixing-sets") content = <FixingSet id={parts[2]} />;
  else if (path.startsWith("/trades/")) content = <TradeForm />;
  else if (path === "/markets") content = <MarketList />;
  else if (path === "/markets/new") content = <NewMarket />;
  else if (path === "/markets/imports") content = <ImportList />;
  else if (parts[1] === "markets" && parts[2] === "imports")
    content = <ImportDetail id={parts[3]} />;
  else if (parts[1] === "markets" && parts[3] === "builds")
    content = <BuildDetail mid={parts[2]} id={parts[4]} />;
  else if (parts[1] === "markets") content = <MarketDetail id={parts[2]} />;
  else if (path === "/calculations/pv") content = <PvForm />;
  else if (parts[3] === "contexts") content = <Context id={parts[4]} />;
  else if (path === "/jobs") content = <JobList />;
  else if (parts[1] === "jobs" && parts[3] === "pv")
    content = <Results id={parts[2]} />;
  else if (parts[1] === "jobs") content = <JobDetail id={parts[2]} />;
  else if (parts[1] === "logic-versions")
    content = (
      <Details
        path={path}
        title={
          parts[1] === "logic-versions"
            ? "計算ロジック版"
            : "確定レート（Fixing）の集合"
        }
      />
    );
  else content = <h1>画面が見つかりません</h1>;
  return (
    <>
      <nav>
        <a href="/" className="brand">
          pyquant
        </a>
        <div className="navlinks">
          {links.map(([dest, title]) => (
            <a
              className={
                path.startsWith(dest) || (path === "/" && dest === "/trades")
                  ? "active"
                  : ""
              }
              key={dest}
              href={dest}
            >
              {title}
            </a>
          ))}
        </div>
        <a className="version" href="/version">
          版情報
        </a>
      </nav>
      <main>{content}</main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);

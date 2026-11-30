import { test, expect, Page } from "@playwright/test";
import { writeFileSync, renameSync, existsSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

const url = process.env.PYQUANT_UI_URL!;
const clock = process.env.PYQUANT_CLOCK_FILE!;
const examples = resolve("../examples");
const at = (hour: string) => "2025-04-15T" + hour + ":00+09:00";
function time(value: string) {
  writeFileSync(clock + ".new", value);
  renameSync(clock + ".new", clock);
}
async function trade(page: Page, second = false) {
  await page.goto(url + "/trades/new");
  await expect(page.getByLabel("契約に使う参照データ版")).toContainText(
    "STANDARD",
  );
  if (second) {
    await page
      .getByRole("combobox", { name: "取引ブック", exact: true })
      .selectOption("SYN-BOOK-2");
    for (const [label, value] of [
      ["額面金額（JPY）", "500000.120001"],
      ["償還金額（JPY）", "500000"],
      ["売買代金（JPY）", "487500"],
    ])
      await page.getByLabel(label, { exact: true }).fill(value);
  }
  await page.getByRole("button", { name: "下書き保存" }).click();
  await page.waitForURL("**/versions/*");
  const path = new URL(page.url()).pathname;
  await page.getByRole("button", { name: "受払日程を確認" }).click();
  await expect(page.getByText("売買代金の受渡", { exact: true })).toBeVisible();
  const reason = page.getByRole("textbox", {
    name: "取引確定のメモ（任意）",
  });
  const commit = page.getByRole("button", { name: "取引を確定", exact: true });
  await expect(reason).toHaveAccessibleDescription(
    /照合した資料や内容を取引履歴に/,
  );
  await reason.fill("  ");
  await expect(commit).toBeEnabled();
  if (second) await reason.fill("受払日程を確認");
  const fieldBox = (await reason.boundingBox())!;
  const buttonBox = (await commit.boundingBox())!;
  expect(
    Math.abs(fieldBox.y + fieldBox.height - (buttonBox.y + buttonBox.height)),
  ).toBeLessThan(1);
  await commit.click();
  await expect(page.getByText("確定済み", { exact: true })).toBeVisible();
  await page.reload();
  await expect(
    page.getByText("翌営業日（月をまたぐ場合は前営業日）", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("combobox")).toHaveCount(0);
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(
    page.locator(".facts dt").filter({ hasText: "額面金額" }).locator("+ dd"),
  ).toHaveText(second ? "500,000.120001" : "1,000,000.00");
  return path;
}
async function upload(page: Page, file: string, count: number) {
  await page.goto(url + "/markets/imports");
  const picker = page.getByLabel("CSVファイル");
  await expect(
    page.getByRole("link", { name: "マーケットデータ", exact: true }),
  ).toBeVisible();
  await picker.setInputFiles(
    resolve(examples, file === "market.csv" ? "corrected.csv" : "market.csv"),
  );
  await picker.focus();
  const chooser = page.waitForEvent("filechooser");
  await picker.press("Enter");
  await (await chooser).setFiles(resolve(examples, file));
  await expect(picker).toHaveValue(new RegExp(file.replace(".", "\\.") + "$"));
  expect(
    await picker.evaluate(
      (el) => getComputedStyle(el, "::file-selector-button").display,
    ),
  ).toBe("none");
  await page.getByRole("button", { name: "取込を開始" }).click();
  await page.waitForURL("**/imports/*");
  for (let i = 2; i < 2 + count; i++) {
    const row = page.locator("#row-" + i);
    await expect(row.getByRole("button", { name: "除外" })).toBeDisabled();
    if (i === 3) await row.getByRole("textbox").fill("原行確認");
    await row.getByRole("button", { name: "採用", exact: true }).click();
    await expect(row.getByText("採用済み", { exact: true })).toBeVisible();
    await expect(
      row.getByRole("button", { name: "採用", exact: true }),
    ).toBeDisabled();
  }
  return new URL(page.url()).pathname;
}
async function buildAndLock(page: Page, hour: string) {
  await page.getByRole("button", { name: "構築", exact: true }).click();
  await page.getByRole("button", { name: "構築を開始" }).click();
  await expect(page.getByText("品質確認待ち", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "品質確認（QA）", exact: true })
    .click();
  await page.getByRole("button", { name: "品質チェックを実行" }).click();
  await expect(
    page.getByRole("columnheader", { name: "残差（bp）" }),
  ).toBeVisible();
  time(at(hour));
  await expect(page.getByLabel("ロック時のメモ（任意）")).toHaveValue("");
  await page.getByRole("button", { name: "評価用にロック" }).click();
  await expect(page.getByText("ロック済み", { exact: true })).toBeVisible();
}
async function context(page: Page, tid: string, cutoff: string) {
  await page.goto(url + "/calculations/pv?trade_id=" + tid);
  for (const k of [
    "取引条件の基準日時",
    "取引記録締切",
    "マーケットデータの情報締切",
    "確定レート（Fixing）の締切",
    "参照データ基準時点",
  ])
    await page
      .getByLabel(k, { exact: true })
      .fill(at(k === "マーケットデータの情報締切" ? cutoff : "16:00"));
  await page.getByRole("button", { name: "条件を確認" }).click();
  await page.waitForURL("**/contexts/*");
}
async function pv(
  page: Page,
  tid: string,
  cutoff: string,
  amount: string,
  lose = false,
) {
  await context(page, tid, cutoff);
  if (lose) {
    await page.route(
      "**/api/v1/jobs/pv",
      async (route) => {
        const resp = await route.fetch();
        expect(resp.status()).toBe(202);
        await route.abort();
      },
      { times: 1 },
    );
    await page.getByRole("button", { name: "PV計算を起動" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
  }
  await page.getByRole("button", { name: "PV計算を起動" }).click();
  await page.waitForURL("**/jobs/*");
  const job = new URL(page.url()).pathname;
  await page.getByRole("link", { name: "PV結果", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: amount + " JPY", exact: true }),
  ).toBeVisible();
  return job;
}

test("取引登録、市場の訂正、同一条件再実行と入力来歴", async ({ page }) => {
  test.setTimeout(110000);
  await page.goto(url + "/version");
  const sha = execFileSync("git", ["rev-parse", "HEAD"], {
    encoding: "utf8",
  }).trim();
  await expect(page.getByRole("cell", { name: sha, exact: true })).toHaveCount(
    2,
  );
  const dirty = Boolean(
    execFileSync("git", ["status", "--porcelain", "--untracked-files=all"], {
      encoding: "utf8",
    }).trim(),
  );
  await expect(
    page.getByRole("cell", { name: String(dirty), exact: true }),
  ).toHaveCount(2);
  time("2025-04-10T12:00:00+09:00");
  const t = await trade(page),
    tid = t.split("/")[2],
    t2 = await trade(page, true);
  await page.goto(url + "/trades");
  await page.getByRole("button", { name: /額面金額/ }).click();
  await expect(
    page.locator("tbody tr").first().getByRole("link"),
  ).toHaveAttribute("href", t2);
  await page
    .getByRole("combobox", { name: "取引ブック", exact: true })
    .selectOption("SYN-BOOK-2");
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.getByText("表示列", { exact: true }).click();
  await page.getByRole("checkbox", { name: "償還日" }).uncheck();
  await expect(page.getByRole("columnheader", { name: /償還日/ })).toHaveCount(
    0,
  );
  await page.getByRole("checkbox", { name: "償還日" }).check();
  await page.locator("tbody tr").getByRole("link").click();
  await expect(page).toHaveURL(url + t2);
  time(at("15:05"));
  const i1 = await upload(page, "market.csv", 2);
  await page.getByRole("link", { name: "マーケットデータを新規作成" }).click();
  await page.getByLabel(/JPY-OIS-SYN/).check();
  await page.getByLabel(/ISSUER-Z-SYN/).check();
  await expect(
    page.getByLabel("マーケットデータの作成目的（任意）"),
  ).toHaveValue("");
  await page.getByRole("button", { name: "下書きを作成" }).click();
  await expect(
    page.getByRole("heading", { name: "マーケットデータの詳細" }),
  ).toBeVisible();
  const m1 = new URL(page.url()).pathname;
  await buildAndLock(page, "15:45");
  await expect(
    page.getByRole("button", { name: "評価用にロック" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "構築", exact: true }).click();
  await page.locator('a[href*="/builds/"]').first().click();
  for (const [component, valueLabel] of [
    ["円の基準割引カーブ", "終点の割引係数（無単位）"],
    ["発行体の信用スプレッド", "年率Zスプレッド（小数）"],
  ]) {
    const artifact = page.locator("article").filter({ hasText: component });
    await expect(artifact.getByText(valueLabel)).toBeVisible();
  }
  time(at("16:05"));
  const j1 = await pv(page, tid, "16:00", "980,000.00", true);
  await expect(page.getByText("98.000000", { exact: true })).toHaveCount(2);
  await page.locator("tbody a").click();
  await expect(page.locator('a[href="' + i1 + '#row-3"]')).toBeVisible();
  await page.getByRole("button", { name: "履歴・利用" }).click();
  await page.getByLabel("訂正版を作成する理由（必須）").fill("スプレッド訂正");
  await expect(page.getByLabel("利用を停止する理由（必須）")).toHaveValue("");
  await expect(
    page.getByRole("button", { name: "利用を停止", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "訂正用に複製" }).click();
  await expect(page).not.toHaveURL(new RegExp(m1));
  await expect(page.getByText("下書き", { exact: true })).toBeVisible();
  const m2 = new URL(page.url()).pathname;
  const i2 = await upload(page, "corrected.csv", 1);
  await page.goto(url + m2);
  await page.getByLabel(/112.522412817563/).check();
  await page.getByLabel("相場データを変更する理由（必須）").fill("10 bp訂正");
  await page.getByRole("button", { name: "入力を差し替える" }).click();
  await expect(page.locator('tbody a[href="' + i2 + '#row-2"]')).toBeVisible();
  await buildAndLock(page, "16:20");
  await page.goto(url + "/calculations/pv?trade_id=" + tid);
  await page.getByLabel("マーケットデータの選び方").selectOption("EXPLICIT");
  const versions = page.getByLabel("マーケットデータ版", { exact: true });
  for (const [path, time] of [
    [m1, "15:45"],
    [m2, "16:20"],
  ]) {
    const id = path.split("/")[2];
    await expect(versions.locator('option[value="' + id + '"]')).toContainText(
      new RegExp("2025-04-15.*JPY_SYN.*" + time + ".*" + id),
    );
  }
  await versions.selectOption(m2.split("/")[2]);
  await page.getByRole("button", { name: "条件を確認" }).click();
  await expect(page.locator('main a[href="' + m2 + '"]')).toBeVisible();
  const held = await page.context().newPage();
  await context(held, tid, "16:00");
  await page.goto(url + m1);
  await page.getByRole("button", { name: "履歴・利用" }).click();
  await page.getByLabel("利用を停止する理由（必須）").fill("訂正版を公開");
  await page.getByLabel(/後継マーケットデータID/).fill(m2.split("/")[2]);
  time(at("16:25"));
  await page.getByRole("button", { name: "利用を停止", exact: true }).click();
  await expect(page.locator(".status")).toHaveText("ロック済み · 利用停止");
  await held.getByRole("button", { name: "PV計算を起動" }).click();
  await expect(held.getByText("受付拒否", { exact: true })).toBeVisible();
  await expect(held.getByText("訂正版を公開", { exact: true })).toBeVisible();
  await expect(held.getByRole("link", { name: "条件を再確認" })).toBeVisible();
  await held.close();
  time(at("16:30"));
  await pv(page, tid, "16:30", "979,020.49");
  time(at("16:35"));
  await page.goto(url + j1);
  await page.getByRole("button", { name: "同一条件で再実行" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText(j1.split("/")[2]);
  await expect(dialog).toContainText(m1.split("/")[2]);
  await expect(dialog).toContainText("訂正版を公開");
  await expect(
    dialog.locator("dd").filter({ hasText: /^[0-9a-f]{64}$/ }),
  ).toHaveCount(2);
  await page.route(
    "**/api/v1/jobs/*/replays",
    async (route) => {
      const response = await route.fetch();
      expect(response.status()).toBe(202);
      await route.abort();
    },
    { times: 1 },
  );
  const confirmReplay = page
    .getByRole("dialog")
    .getByRole("button", { name: "この条件で再実行" });
  await confirmReplay.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await confirmReplay.click();
  await expect(page).not.toHaveURL(url + j1);
  await page.getByRole("link", { name: "PV結果", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "980,000.00 JPY" }),
  ).toBeVisible();
  await page.goto(url + "/markets");
  await expect(
    page.locator("tbody tr").first().getByRole("link"),
  ).toHaveAttribute("href", m2);
  await page
    .getByLabel("マーケットデータID", { exact: true })
    .fill(m1.split("/")[2]);
  await page.getByRole("button", { name: "検索", exact: true }).click();
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await expect(page.locator("tbody tr").getByRole("link")).toHaveAttribute(
    "href",
    m1,
  );
});

test("入力不備の下書き・CSVと部分構築を確認する", async ({ page }) => {
  time("2025-04-10T12:00:00+09:00");
  await page.goto(url + "/trades/new");
  await page.getByLabel("償還金額（JPY）", { exact: true }).fill("");
  const save = page.getByRole("button", { name: "下書き保存" });
  const keys: string[] = [];
  const ids: string[] = [];
  await page.route(
    "**/api/v1/trades",
    async (route) => {
      const response = await route.fetch();
      expect(response.status()).toBe(201);
      keys.push(route.request().headers()["x-operation-id"]);
      ids.push((await response.json()).trade_id);
      if (keys.length === 1) await route.abort();
      else if (keys.length === 2)
        await route.fulfill({ status: 503, json: { message: "受付結果不明" } });
      else await route.fulfill({ response });
    },
    { times: 3 },
  );
  await save.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await save.click();
  await expect(page.getByRole("alert")).toHaveText("受付結果不明");
  await save.click();
  await page.waitForURL("**/versions/*");
  expect(keys).toHaveLength(3);
  expect(new Set(keys).size).toBe(1);
  expect(new Set(ids).size).toBe(1);
  await page.getByRole("button", { name: "受払日程を確認" }).click();
  await expect(page.locator("small[role='alert']")).toContainText("償還金額");
  await expect(
    page.getByRole("button", { name: "取引を確定", exact: true }),
  ).toBeDisabled();
  await page.getByText("下書きを破棄", { exact: true }).click();
  await page.getByLabel("取引の下書きを破棄する理由（必須）").fill("重複登録");
  await page.getByRole("button", { name: "下書きを破棄する" }).click();
  await expect(page.locator("header .status")).toHaveText("破棄済み");
  await expect(page.getByRole("combobox")).toHaveCount(0);
  time(at("15:05"));
  await page.goto(url + "/markets/imports");
  const invalid =
    "quote_id,value,unit,observed_at,source\nJPY-OIS-SYN,1.000000,%,2025-04-15T15:00:00+09:00,SYNTHETIC\nISSUER-Z-SYN,102.5,xyz,2025-04-15T15:00:00+09:00,SYNTHETIC\n";
  await page.getByLabel("CSVファイル").setInputFiles({
    name: "invalid.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(invalid),
  });
  await page.getByRole("button", { name: "取込を開始" }).click();
  await expect(page.locator("#row-3").getByRole("alert")).toContainText("xyz");
  await expect(
    page.locator("#row-3").getByRole("button", { name: "採用", exact: true }),
  ).toHaveCount(0);
  await page.locator("#row-2").getByRole("textbox").fill("有効行");
  await page
    .locator("#row-2")
    .getByRole("button", { name: "採用", exact: true })
    .click();
  await expect(
    page.locator("#row-2").getByText("採用済み", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "マーケットデータを新規作成" }).click();
  await page.getByLabel(/JPY-OIS-SYN/).check();
  await page.getByLabel("マーケットデータの作成目的（任意）").fill("部分構築");
  await page.getByRole("button", { name: "下書きを作成" }).click();
  await page.getByRole("button", { name: "構築", exact: true }).click();
  await page
    .getByRole("checkbox", { name: "発行体の信用スプレッド", exact: true })
    .uncheck();
  await page.getByRole("button", { name: "構築を開始" }).click();
  await expect(page.getByText("構築済み", { exact: true })).toBeVisible();
  await expect(page.getByText("未構築", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "品質確認（QA）", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "評価用にロック" }),
  ).toBeDisabled();
});

test("参照締切と明示参照版に従って市場範囲の候補を更新する", async ({
  page,
  request,
}) => {
  const endpoint = url + "/api/v1/reference-sets";
  const r1 = (await (await request.get(endpoint)).json()).items[0];
  time(at("16:20"));
  const post = async (path: string, data: unknown) => {
    const res = await request.post(path, {
      data,
      headers: { "X-Operation-Id": crypto.randomUUID() },
    });
    expect(res.ok()).toBe(true);
    return res.json();
  };
  const r2 = await post(endpoint, {
    set_key: r1.set_key,
    version_no: 2,
    valid_from: r1.valid_from,
    rules: { ...r1.rules, scopes: [{ scope: "JPY_ALT" }] },
    reason: "範囲候補の受入試験",
  });
  await post(endpoint + "/" + r2.ref_id + "/validate", {});
  await post(endpoint + "/" + r2.ref_id + "/publish", {});
  await page.goto(url + "/calculations/pv");
  const cutoff = page.getByLabel("参照データ基準時点");
  const scopes = page.getByRole("combobox", {
    name: "マーケットデータの対象範囲",
    exact: true,
  });
  const ref = page.getByRole("combobox", { name: "参照データ版", exact: true });
  await cutoff.fill(at("16:19"));
  await expect(scopes).toHaveValue("JPY_SYN");
  await expect(ref.locator('option[value="' + r2.ref_id + '"]')).toHaveCount(0);
  await cutoff.fill(at("16:20"));
  await expect(scopes).toHaveValue("JPY_ALT");
  await ref.selectOption(r1.ref_id);
  await expect(scopes).toHaveValue("JPY_SYN");
});

test("評価版切替後に開いていた条件から起動すると拒否理由を表示する", async ({
  page,
}) => {
  await page.goto(
    url + "/calculations/pv/contexts/" + process.env.PYQUANT_TEST_CONTEXT,
  );
  const start = page.getByRole("button", { name: "PV計算を起動" });
  await expect(start).toBeEnabled();
  const folder = process.env.PYQUANT_SWITCH_DIR!;
  writeFileSync(resolve(folder, "switch-requested"), "");
  await expect
    .poll(() => existsSync(resolve(folder, "switch-complete")), {
      timeout: 20000,
    })
    .toBe(true);
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/v1/jobs/pv") && r.request().method() === "POST",
  );
  await start.click();
  expect((await response).status()).toBe(409);
  await expect(
    page
      .locator("dd")
      .filter({
        hasText: /評価ワーカーを確認してください（EVAL_LOGIC_UNAVAILABLE）/,
      }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "条件を再確認" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "同一条件で再実行" }),
  ).toBeDisabled();
});

test("復元直後のPVは参照でき、一致するワーカーを待つ", async ({ page }) => {
  const path = "/jobs/" + process.env.PYQUANT_TEST_JOB;
  await page.clock.install();
  let reads = 0;
  page.on("request", (r) => {
    if (r.url().endsWith("/api/v1" + path)) reads++;
  });
  await page.goto(url + path);
  await expect(
    page.getByRole("button", { name: "同一条件で再実行" }),
  ).toBeDisabled();
  await expect(page.locator("header .status")).toHaveText("完了");
  expect(reads).toBe(1);
  await page.clock.runFor(6500);
  expect(reads).toBe(1);
  await page.route(
    "**/api/v1" + path,
    (r) => r.fulfill({ status: 503, json: { message: "再取得エラー" } }),
    { times: 1 },
  );
  await page.getByRole("button", { name: "再取得" }).click();
  await expect(page.getByRole("alert")).toHaveText("再取得エラー");
  await expect(page.locator("header .status")).toHaveText("完了");
  await page.getByRole("button", { name: "再取得" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(reads).toBe(3);
  await page.getByRole("link", { name: "PV結果", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "980,000.00 JPY" }),
  ).toBeVisible();
});

test("保管wheel配備後に元ジョブのPVを再現する", async ({ page }) => {
  const path = "/jobs/" + process.env.PYQUANT_TEST_JOB;
  await page.goto(url + path);
  await page.getByRole("button", { name: "同一条件で再実行" }).click();
  await expect(page.getByRole("dialog")).toContainText(
    process.env.PYQUANT_TEST_LOGIC!,
  );
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "この条件で再実行" })
    .click();
  await expect(page).not.toHaveURL(url + path);
  await expect(
    page.getByRole("link", {
      name: process.env.PYQUANT_TEST_JOB!,
      exact: true,
    }),
  ).toHaveAttribute("href", path);
  await page.getByRole("link", { name: "PV結果", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "980,000.00 JPY" }),
  ).toBeVisible();
});

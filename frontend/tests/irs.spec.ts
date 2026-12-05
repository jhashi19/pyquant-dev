import { expect, Page, test } from "@playwright/test";
import { renameSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const url = process.env.PYQUANT_UI_URL!;
const at = (hour: string) => "2025-04-21T" + hour + ":00+09:00";
function clock(value: string) {
  const file = process.env.PYQUANT_CLOCK_FILE!;
  writeFileSync(file + ".new", value);
  renameSync(file + ".new", file);
}
async function runPv(page: Page, amount: string) {
  await page.getByRole("button", { name: "条件を確認", exact: true }).click();
  await page.getByRole("button", { name: "PV計算を起動" }).click();
  await page.waitForURL("**/jobs/*");
  const job = page.url();
  await page.getByRole("link", { name: "PV結果", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: amount + " JPY", exact: true }),
  ).toBeVisible();
  return job;
}

async function replayJob(page: Page, job: string) {
  await page
    .getByRole("button", { name: "同一条件で再実行", exact: true })
    .click();
  await page
    .getByRole("button", { name: "この条件で再実行", exact: true })
    .click();
  await expect(page).not.toHaveURL(job);
}

test("後決めIRSと確定レートの不足、訂正、再実行", async ({ page }) => {
  test.setTimeout(120000);
  clock("2025-04-18T12:00:00+09:00");
  await page.goto(url + "/trades");
  await page.getByRole("link", { name: "後決めIRSを登録" }).click();
  await expect(page.getByLabel("参照データ版")).toContainText("STANDARD");
  await page.getByRole("button", { name: "下書きを保存" }).click();
  await page.waitForURL("**/versions/*");
  const tid = new URL(page.url()).pathname.split("/")[2];
  await page.getByRole("button", { name: "契約日程をプレビュー" }).click();
  await expect(
    page.getByRole("cell", { name: "2025-04-23", exact: true }),
  ).toHaveCount(2);
  await page.getByRole("button", { name: "取引をコミット" }).click();
  await expect(
    page.getByRole("link", { name: "この取引でPVを計算" }),
  ).toBeVisible();

  clock(at("09:30"));
  await page.goto(url + "/markets/imports");
  await page.getByLabel("データ基準日").fill("2025-04-21");
  await page
    .getByLabel("CSVファイル")
    .setInputFiles(resolve("../examples/irs_market.csv"));
  await page.getByRole("button", { name: "取込を開始" }).click();
  for (const n of [2, 3]) {
    const row = page.locator("#row-" + n);
    await row.getByRole("button", { name: "採用", exact: true }).click();
    await expect(row.getByText("採用済み", { exact: true })).toBeVisible();
  }
  await page.getByRole("link", { name: "マーケットデータを新規作成" }).click();
  await page.getByLabel("データ基準日").fill("2025-04-21");
  await page.getByLabel("観測締切", { exact: true }).fill(at("09:30"));
  await page
    .getByLabel("確定レート（Fixing）の締切", { exact: true })
    .fill(at("09:30"));
  await page.getByLabel(/JPY-OIS-SYN/).check();
  await page.getByLabel(/SYN-ON-1D/).check();
  await page.getByRole("button", { name: "下書きを作成" }).click();
  await page.waitForURL(/\/markets\/[a-f0-9-]{36}$/);
  const mid = new URL(page.url()).pathname.split("/")[2];
  await page.getByRole("button", { name: "構築", exact: true }).click();
  await page.getByRole("button", { name: "構築を開始" }).click();
  await expect(page.getByText("品質確認待ち", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "品質確認（QA）", exact: true })
    .click();
  await page.getByRole("button", { name: "品質チェックを実行" }).click();
  await page.getByRole("button", { name: "評価用にロック" }).click();
  await expect(page.getByText("ロック済み", { exact: true })).toBeVisible();

  clock(at("10:05"));
  await page.goto(
    url + "/calculations/pv?trade_id=" + tid + "&market_id=" + mid,
  );
  await page.getByLabel("評価日", { exact: true }).fill("2025-04-21");
  for (const label of [
    "取引条件の基準日時",
    "取引記録締切",
    "マーケットデータの情報締切",
    "参照データ基準時点",
    "確定レート（Fixing）の締切",
  ])
    await page.getByLabel(label, { exact: true }).fill(at("10:05"));
  await page.getByRole("button", { name: "条件を確認", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("MISSING_FIXING");
  await page.getByRole("link", { name: "登録候補を確認" }).click();
  await page
    .getByLabel("Fixing CSV")
    .setInputFiles(resolve("../examples/fixing.csv"));
  await page.getByRole("button", { name: "CSVを取り込む" }).click();
  await page.getByRole("button", { name: "原行から下書きを作成" }).click();
  await page.waitForURL(/\/fixing-versions\//);
  const first = page.url();
  clock(at("10:10"));
  await page.getByRole("button", { name: "この版を確定" }).click();
  await expect(page.getByRole("link", { name: "訂正版を作成" })).toBeVisible();
  await page.getByRole("link", { name: "元の計算条件に戻る" }).click();
  await expect(
    page.getByLabel("確定レート（Fixing）の締切", { exact: true }),
  ).toHaveValue(at("10:05"));
  await page.getByRole("button", { name: "この版を使う条件に変更" }).click();
  await expect(
    page.getByRole("heading", { name: /実績 1件.*予測 1件.*不足 0件/ }),
  ).toBeVisible();
  await page
    .getByLabel("確定レート（Fixing）の締切", { exact: true })
    .fill(at("12:00"));
  clock(at("12:00"));
  const j1 = await runPv(page, "100.06");
  await page.getByRole("link", { name: "使用した実績版" }).click();
  await page.getByRole("link", { name: "CSVの行2" }).click();
  await expect(page.locator("#row-2")).toContainText("3.65,%");
  await page.goto(j1 + "/pv");
  await page.getByRole("link", { name: "使用した予測曲線" }).click();
  await expect(
    page.locator("article" + new URL(page.url()).hash),
  ).toContainText("SYN-ON-1D");

  clock(at("12:45"));
  await page.goto(first);
  await page.getByRole("link", { name: "訂正版を作成" }).click();
  await page.getByLabel("公表値", { exact: true }).fill("7.30");
  await page.getByLabel("実公表日時（時差付き）").fill(at("12:30"));
  await page.getByLabel("訂正理由").fill("訂正公表");
  await page.getByRole("button", { name: "手入力の下書きを保存" }).click();
  await page.waitForURL(/\/fixing-versions\//);
  clock(at("13:00"));
  await page.getByRole("button", { name: "この版を確定" }).click();
  await expect(page.getByRole("link", { name: "訂正版を作成" })).toBeVisible();
  await page.getByRole("link", { name: "元の計算条件に戻る" }).click();
  await page
    .getByLabel("確定レート（Fixing）の締切", { exact: true })
    .fill(at("13:00"));
  const j2 = await runPv(page, "400.12");
  expect(j2).not.toBe(j1);
  await page.goto(j1);
  await replayJob(page, j1);
  await page.getByRole("link", { name: "PV結果", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "100.06 JPY", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "使用した実績版" }).click();
  await expect(page.getByRole("link", { name: "CSVの行2" })).toBeVisible();

  await page.goto(url + "/calculations/pv?resume=1");
  await page.getByLabel("評価日", { exact: true }).fill("2025-04-23");
  await runPv(page, "0.00");
  const cashflows = page
    .getByRole("table")
    .filter({ has: page.getByRole("columnheader", { name: "受払内容" }) });
  await expect(cashflows).toBeVisible();
  await expect(cashflows.locator("tbody tr")).toHaveCount(0);
});

test("復元したIRSの再実行と入力来歴", async ({ page }) => {
  const job = url + "/jobs/" + process.env.PYQUANT_TEST_JOB;
  await page.goto(job);
  await replayJob(page, job);
  await page.getByRole("link", { name: "PV結果", exact: true }).click();
  const result = page.url();
  await expect(
    page.getByRole("heading", { name: "100.06 JPY", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "使用した実績版" }).click();
  await expect(page.getByText("SUPERSEDED", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "CSVの行2" }).click();
  await expect(page.locator("#row-2")).toContainText("3.65,%");
  await page.goto(result);
  await page.getByRole("link", { name: "使用した予測曲線" }).click();
  const artifact = page.locator("article" + new URL(page.url()).hash);
  await expect(artifact).toContainText("SYN-ON-1D");
  await artifact.locator('a[href*="/builds/"]').click();
  await expect(
    page.getByRole("heading", { name: "構築試行", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: /行3$/ }).click();
  await expect(page.getByText("irs_market.csv", { exact: true })).toBeVisible();
  await expect(page.locator("#row-3")).toContainText("SYN-ON-1D,7.30,%");
});

test("市場構築の不足から戻ると締切後の版を選べる", async ({ page }) => {
  const market = url + "/markets/" + process.env.PYQUANT_TEST_MARKET;
  await page.goto(market + "#build");
  const missing = page.getByRole("heading", {
    name: /必要な観測 2件.*実績 0件.*予測 1件.*不足 1件/,
  });
  await expect(missing).toBeVisible();
  await page.getByRole("link", { name: "登録候補を確認" }).click();
  await page.getByRole("link", { name: "手入力で登録" }).click();
  clock(at("10:10"));
  await page.getByLabel("公表値", { exact: true }).fill("3.65");
  await page.getByLabel("実公表日時（時差付き）").fill(at("10:00"));
  await page.getByRole("button", { name: "手入力の下書きを保存" }).click();
  await page.getByRole("button", { name: "この版を確定" }).click();
  await expect(page.getByRole("link", { name: "訂正版を作成" })).toBeVisible();
  await page.getByRole("link", { name: "市場の構築に戻る" }).click();
  await expect(page).toHaveURL(market + "#build");
  await expect(missing).toBeVisible();
  const cutoff = page.getByLabel("構築用Fixingの新しい締切");
  await expect
    .poll(async () => Date.parse(await cutoff.inputValue()))
    .toBe(Date.parse(at("10:05")));
  const later = page.getByRole("button", { name: "この版を使う条件に変更" });
  await expect(later).toBeVisible();

  await cutoff.fill(at("10:06"));
  await page.getByRole("button", { name: "構築用の観測を照会" }).click();
  await page.getByRole("link", { name: "登録候補を確認" }).click();
  await page.getByRole("link", { name: "市場の構築に戻る" }).click();
  await expect(cutoff).toHaveValue(at("10:06"));
  await later.click();
  await expect(
    page.getByRole("heading", { name: /実績 1件.*予測 1件.*不足 0件/ }),
  ).toBeVisible();
  await page.getByRole("button", { name: "構築用集合を更新" }).click();
  await expect(
    page.getByText("集合の再解決が必要", { exact: false }),
  ).toHaveCount(0);
});

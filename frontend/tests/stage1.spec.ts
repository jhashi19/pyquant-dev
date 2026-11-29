import { test, expect, Page } from "@playwright/test";
import { writeFileSync, renameSync } from "node:fs";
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
  await expect(page.getByLabel("参照版")).toContainText("STANDARD");
  if (second) {
    await page
      .getByRole("combobox", { name: "ブック", exact: true })
      .selectOption("SYN-BOOK-2");
    for (const [label, value] of [
      ["名目", "500000"],
      ["償還額", "500000"],
      ["購入代金", "487500"],
    ])
      await page.getByLabel(label, { exact: true }).fill(value);
  }
  await page.getByRole("button", { name: "下書き保存" }).click();
  await page.waitForURL("**/versions/*");
  const path = new URL(page.url()).pathname;
  await page.getByRole("button", { name: "契約日程を確認" }).click();
  await expect(page.getByText("BUY_SETTLE", { exact: true })).toBeVisible();
  await page.getByLabel("理由", { exact: true }).fill("契約日程を確認");
  await page.getByRole("button", { name: "コミット", exact: true }).click();
  await expect(page.getByText("COMMITTED", { exact: true })).toBeVisible();
  return path;
}
async function upload(page: Page, file: string, count: number) {
  await page.goto(url + "/markets/imports");
  await page.getByLabel("CSVファイル").setInputFiles(resolve(examples, file));
  await page.getByRole("button", { name: "取込を開始" }).click();
  await page.waitForURL("**/imports/*");
  for (let i = 2; i < 2 + count; i++) {
    const row = page.locator("#row-" + i);
    await row.getByRole("textbox").fill("原行確認");
    await row.getByRole("button", { name: "採用", exact: true }).click();
    await expect(row.getByText("ADOPT", { exact: true })).toBeVisible();
  }
  return new URL(page.url()).pathname;
}
async function buildAndLock(page: Page, hour: string) {
  await page.getByRole("button", { name: "構築", exact: true }).click();
  await page.getByRole("button", { name: "構築を開始" }).click();
  await expect(page.getByText("QA_PENDING", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "QA", exact: true }).click();
  await page.getByRole("button", { name: "QAを実行" }).click();
  await expect(
    page.getByRole("columnheader", { name: "残差（bp）" }),
  ).toBeVisible();
  time(at(hour));
  await page.getByLabel("操作理由").fill("必須QA通過");
  await page.getByRole("button", { name: "市場をロック" }).click();
  await expect(page.getByText("LOCKED", { exact: true })).toBeVisible();
}
async function pv(
  page: Page,
  tid: string,
  cutoff: string,
  amount: string,
  lose = false,
) {
  await page.goto(url + "/calculations/pv?trade_id=" + tid);
  for (const k of [
    "取引発効時点",
    "取引記録締切",
    "市場情報締切",
    "Fixing締切",
    "参照データ基準時点",
  ])
    await page
      .getByLabel(k, { exact: true })
      .fill(at(k === "市場情報締切" ? cutoff : "16:00"));
  await page.getByRole("button", { name: "条件を確認" }).click();
  await page.waitForURL("**/contexts/*");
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
  await page.getByRole("button", { name: /名目/ }).click();
  await expect(
    page.locator("tbody tr").first().getByRole("link"),
  ).toHaveAttribute("href", t2);
  await page
    .getByRole("combobox", { name: "ブック", exact: true })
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
  await page.getByRole("link", { name: "市場を新規作成" }).click();
  await page.getByLabel(/JPY-OIS-SYN/).check();
  await page.getByLabel(/ISSUER-Z-SYN/).check();
  await page.getByLabel("作成理由").fill("合成市場");
  await page.getByRole("button", { name: "下書きを作成" }).click();
  await expect(page.getByRole("heading", { name: "市場詳細" })).toBeVisible();
  const m1 = new URL(page.url()).pathname;
  await buildAndLock(page, "15:45");
  await expect(
    page.getByRole("button", { name: "市場をロック" }),
  ).toBeDisabled();
  time(at("16:05"));
  const j1 = await pv(page, tid, "16:00", "980,000.00", true);
  await expect(page.getByText("98.000000", { exact: true })).toHaveCount(2);
  await page.locator("tbody a").click();
  await expect(page.locator('a[href="' + i1 + '#row-3"]')).toBeVisible();
  await page.getByRole("button", { name: "履歴・利用" }).click();
  await page.getByLabel("操作理由").fill("スプレッド訂正");
  await page.getByRole("button", { name: "訂正用に複製" }).click();
  await expect(page).not.toHaveURL(new RegExp(m1));
  await expect(page.getByText("DRAFT", { exact: true })).toBeVisible();
  const m2 = new URL(page.url()).pathname;
  const i2 = await upload(page, "corrected.csv", 1);
  await page.goto(url + m2);
  await page.getByLabel(/112.522412817563/).check();
  await page.getByLabel("操作理由").fill("10 bp訂正");
  await page.getByRole("button", { name: "入力を差し替える" }).click();
  await expect(page.locator('tbody a[href="' + i2 + '#row-2"]')).toBeVisible();
  await buildAndLock(page, "16:20");
  await page.goto(url + m1);
  await page.getByRole("button", { name: "履歴・利用" }).click();
  await page.getByLabel("操作理由").fill("訂正版を公開");
  await page.getByLabel(/後継市場ID/).fill(m2.split("/")[2]);
  time(at("16:25"));
  await page.getByRole("button", { name: "利用停止", exact: true }).click();
  await expect(page.locator(".status")).toHaveText("利用停止");
  time(at("16:30"));
  await pv(page, tid, "16:30", "979,020.49");
  time(at("16:35"));
  await page.goto(url + j1);
  await page.getByRole("button", { name: "同一条件で再実行" }).click();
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
    .getByRole("button", { name: "確定" });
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
  await page.getByLabel("市場ID", { exact: true }).fill(m1.split("/")[2]);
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
  await page.getByLabel("償還額", { exact: true }).fill("");
  const save = page.getByRole("button", { name: "下書き保存" });
  await page.route(
    "**/api/v1/trades",
    async (route) => {
      const response = await route.fetch();
      expect(response.status()).toBe(201);
      await route.abort();
    },
    { times: 1 },
  );
  await save.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await save.click();
  await page.waitForURL("**/versions/*");
  await page.getByRole("button", { name: "契約日程を確認" }).click();
  await expect(page.locator("small[role='alert']")).toContainText(
    "redemption_amount",
  );
  await expect(
    page.getByRole("button", { name: "コミット", exact: true }),
  ).toBeDisabled();
  time(at("15:05"));
  await page.goto(url + "/markets/imports");
  const invalid =
    "quote_id,value,unit,observed_at,source\nJPY-OIS-SYN,1.000000,%,2025-04-15T15:00:00+09:00,SYNTHETIC\nISSUER-Z-SYN,102.5,xyz,2025-04-15T15:00:00+09:00,SYNTHETIC\n";
  await page
    .getByLabel("CSVファイル")
    .setInputFiles({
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
    page.locator("#row-2").getByText("ADOPT", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "市場を新規作成" }).click();
  await page.getByLabel(/JPY-OIS-SYN/).check();
  await page.getByLabel("作成理由").fill("部分構築");
  await page.getByRole("button", { name: "下書きを作成" }).click();
  await page.getByRole("button", { name: "構築", exact: true }).click();
  await page.getByRole("checkbox", { name: "ISSUER_Z", exact: true }).uncheck();
  await page.getByRole("button", { name: "構築を開始" }).click();
  await expect(page.getByText("BUILT", { exact: true })).toBeVisible();
  await expect(page.getByText("MISSING", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "QA", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "市場をロック" }),
  ).toBeDisabled();
});

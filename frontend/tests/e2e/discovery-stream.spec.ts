import { test, expect } from "./public-site-fixture";

for (const width of [1280, 390]) {
  test(`research feature: actual structures, figures and mobile layout at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const errors: string[] = [], requests: string[] = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => requests.push(request.url()));
    await page.goto("/discovery");
    const main = page.locator("#discovery-feature");
    await expect(main.getByRole("heading", { level: 1 })).toHaveText("Strong-bond metallization");
    await expect(main.locator(".byline, #discovery-source-candidates")).toHaveCount(0);
    await expect(main.locator("#crystal-stage svg")).toBeVisible();
    await expect(main.locator('#crystal-stage [data-base="3"]')).not.toHaveCount(0);
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /DC-001_LiMgAlO2B2_S2_PBE_prim7\.cif$/);
    await main.locator("#tab-na").click();
    await expect(main.locator("#crystal-panel")).toHaveAttribute("aria-labelledby", "tab-na");
    await expect(main.locator("#pairing-value")).toHaveText("25.4-32.7");
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /DC-002_NaMgAlO2B2_O3_PBE_PAW_conv21\.cif$/);
    await expect(main.locator("#element-legend")).toContainText("Na");
    await expect(main.locator("#element-legend")).not.toContainText("Li");
    await main.locator("#structure-details summary").click();
    await main.locator("#structure-variant").selectOption("0");
    await expect(main.locator("#cell-description")).toContainText("21 independent atoms");
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /DC-002_NaMgAlO2B2_O3_PBE_PAW_conv21\.cif$/);
    await expect(main.locator('#crystal-stage [data-base="20"]')).not.toHaveCount(0);
    await main.getByRole("button", { name: "B network", exact: true }).click();
    await expect(main.locator('#crystal-stage [data-atom]:not([aria-label^="B site"])')).toHaveCount(0);
    await main.getByRole("button", { name: "Reset", exact: true }).click();
    await expect(main.locator('#crystal-stage [aria-label^="Na site"]')).not.toHaveCount(0);
    await main.locator("#tab-dc003").click();
    await expect(main.locator("#crystal-stage svg")).toBeVisible();
    await expect(main.locator("#pairing-value")).toHaveText("39.9-47.1");
    await expect(main.locator("#crystal-stage")).not.toContainText("polar");
    await expect(main.locator("#element-legend")).toContainText("C");
    await main.locator("#structure-variant").selectOption("1");
    await expect(main.locator("#cell-description")).toContainText("39 independent atoms");
    await expect(main.locator('#crystal-stage [data-base="38"]')).not.toHaveCount(0);
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /DC-003.*conv_hex\.cif$/);
    await expect(main.locator("#carbon")).toContainText("−69.77");
    await main.getByRole("button", {name: "B/C network", exact: true}).click();
    await expect(main.locator('#crystal-stage [data-atom]:not([aria-label^="B site"]):not([aria-label^="C site"])')).toHaveCount(0);
    await main.getByRole("button", {name: "Reset", exact: true}).click();
    await main.locator("#tab-dc003").focus();
    await page.keyboard.press("Home");
    await expect(main.locator("#tab-li")).toHaveAttribute("aria-selected", "true");
    await main.locator("#tab-na").click();
    await main.locator("#structure-variant").selectOption("1");
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /DC-002_NaMgAlO2B2_O3_PBEsol_ONCV_conv21\.cif$/);
    await main.locator("#tab-na").focus();
    await page.keyboard.press("ArrowLeft");
    await expect(main.locator("#tab-li")).toHaveAttribute("aria-selected", "true");
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /DC-001_LiMgAlO2B2_S2_PBE_prim7\.cif$/);
    await main.locator('#figure-1 .figure-open').click();
    await expect(main.locator("#figure-dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(main.locator("#figure-dialog")).not.toBeVisible();
    await expect(main.locator('.preview-note a')).toHaveAttribute("href", "https://zenodo.org/records/24893810");
    await expect(main.locator("#sodium")).toContainText("−31.24");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    expect(requests.filter(url => {
      const requestUrl = new URL(url);
      return requestUrl.origin === "https://api.jzis.org"
        && requestUrl.pathname.startsWith("/sclib/v1/discovery/");
    })).toEqual([]);
    expect(errors).toEqual([]);
  });
}

test("viewer listeners are cleaned up across client navigation", async ({ page }) => {
  await page.goto("/discovery");
  await expect(page.locator("#crystal-stage svg")).toBeVisible();
  await page.getByRole("link", { name: "Data & methodology", exact: true }).last().click();
  await expect(page).toHaveURL(/\/docs\/data$/);
  await page.getByRole("navigation", { name: "Research and documentation" }).getByRole("link", { name: "Discovery", exact: true }).click();
  await expect(page.locator("#crystal-stage svg")).toBeVisible();
  await page.locator("#tab-na").click();
  await page.locator("#structure-details summary").click();
  await page.locator("#toggle-repeat").click();
  await expect(page.locator("#toggle-repeat")).toHaveText("1 × 1 × 1");
});


test("candidate deep links and a failed variant do not replace other geometry", async ({ page }) => {
  await page.route("**/models/DC-002_NaMgAlO2B2_O3_PBE_PAW_conv21.json", route => route.fulfill({status: 503, body: "unavailable"}));
  await page.goto("/discovery?candidate=DC-002");
  await expect(page.locator("#tab-na")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#crystal-stage svg")).toHaveCount(0);
  await expect(page.locator("#cif-link")).toHaveAttribute("href", /DC-002_NaMgAlO2B2_O3_PBE_PAW_conv21\.cif$/);
  await page.locator("#structure-variant").selectOption("1");
  await expect(page.locator("#crystal-stage svg")).toBeVisible();
  await page.locator("#tab-li").click();
  await expect(page.locator("#crystal-stage svg")).toBeVisible();
  await page.locator("#tab-li").focus();
  await page.keyboard.press("End");
  await expect(page.locator("#tab-dc003")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#crystal-stage svg")).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator("#tab-li")).toHaveAttribute("aria-selected", "true");
});

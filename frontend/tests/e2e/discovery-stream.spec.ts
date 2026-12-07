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
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /LiMgAlO2B2_S2_PBE\.cif$/);
    await main.locator("#tab-na").click();
    await expect(main.locator("#crystal-panel")).toHaveAttribute("aria-labelledby", "tab-na");
    await expect(main.locator("#pairing-value")).toHaveText("25.4-32.7");
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /NaMgAlO2B2_O3_Niggli_PBEPAW_T389\.cif$/);
    await expect(main.locator("#element-legend")).toContainText("Na");
    await expect(main.locator("#element-legend")).not.toContainText("Li");
    await main.locator("#structure-details summary").click();
    await main.locator("#toggle-conventional").click();
    await expect(main.locator("#cell-description")).toContainText("21 atoms");
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /conv21_PBE_PAW_T389\.cif$/);
    await expect(main.locator('#crystal-stage [data-base="20"]')).not.toHaveCount(0);
    await main.getByRole("button", { name: "B layer", exact: true }).click();
    await expect(main.locator('#crystal-stage [data-atom]:not([aria-label^="B site"])')).toHaveCount(0);
    await main.getByRole("button", { name: "Reset", exact: true }).click();
    await expect(main.locator('#crystal-stage [aria-label^="Na site"]')).not.toHaveCount(0);
    await main.locator("#tab-na").focus();
    await page.keyboard.press("ArrowLeft");
    await expect(main.locator("#tab-li")).toHaveAttribute("aria-selected", "true");
    await expect(main.locator("#cif-link")).toHaveAttribute("href", /LiMgAlO2B2_S2_PBE\.cif$/);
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

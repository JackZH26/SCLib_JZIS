import { test, expect } from "./public-site-fixture";

// The previous public catalogue and tools are retired. Their data/model unit
// tests remain; the public contract now sends existing bookmarks to the feature.
for (const route of ["candidates", "structures", "structures/candidates", "structures/combinations", "host-references", "calculations"]) {
  test(`retired Discovery bookmark: ${route}`, async ({ page }) => {
    await page.goto(`/discovery/${route}?preview=legacy`);
    await expect(page).toHaveURL(/\/discovery$/);
    await expect(page.getByRole("heading", { name: "Strong-bond metallization" })).toBeVisible();
    await expect(page.locator("#discovery-source-candidates")).toHaveCount(0);
  });
}

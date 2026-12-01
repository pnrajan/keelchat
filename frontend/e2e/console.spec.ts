import { expect, test } from "@playwright/test";

// The console as a person uses it: open it, build the loaded template, start a session, get a reply, load another
// template. The model writes the replies, so assertions are on what the runtime shows (step and call counts, the
// policy pill), not on wording.

test("the console loads with the hiring template and the API online", async ({ page }) => {
  await page.goto("/console/");
  await expect(page).toHaveTitle(/keelchat/i);
  await expect(page.getByText("API online")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Policy YAML" })).toContainText("agent: hiring-agent");
});

test("build, start a session and get a first reply from the agent", async ({ page }) => {
  await page.goto("/console/");
  await page.getByRole("button", { name: "Build & try" }).click();
  await expect(page.getByText(/^policy [0-9a-f]{8,}$/)).toBeVisible(); // the nav pill names the compiled policy
  await page.getByRole("button", { name: "New session" }).first().click();
  const box = page.getByRole("textbox", { name: "Message" });
  await expect(box).toBeEnabled();
  await box.fill("hi");
  await box.press("Enter");
  // each reply's footer names the step that produced it and its model and tool counts
  await expect(page.locator(".meta").filter({ hasText: "greet_consent" })).toBeVisible();
  await box.fill("yes");
  await box.press("Enter");
  await expect(page.locator(".meta").filter({ hasText: "job_search" })).toBeVisible(); // consent given: the flow moved on
});

test("loading another template replaces the policy and builds", async ({ page, request }) => {
  // the analyst template names the `sales` dataset: a build checks it exists, as a tenant would have registered it
  const root = process.cwd().replace(/\/frontend$/, "");
  const reg = await request.put("/v1/tenants/default/datasets/sales", {
    data: {
      description: "Online store orders, January to June 2026",
      spec: {
        kind: "structured",
        tables: [
          { name: "orders", uri: `${root}/examples/data/orders.csv`, description: "One row per order", columns: { amount: "order total in USD" } },
          { name: "targets", uri: `${root}/examples/data/targets.parquet`, description: "Quarterly revenue target per region" },
        ],
      },
    },
  });
  expect(reg.ok(), await reg.text()).toBeTruthy();
  await page.goto("/console/");
  await page.getByRole("combobox", { name: "Open a template or a saved agent" }).selectOption({ label: "Sales analyst" });
  const yaml = page.getByRole("textbox", { name: "Policy YAML" });
  await expect(yaml).toContainText("agent: sales-analyst");
  await expect(yaml).toContainText("analytics");
  await page.getByRole("button", { name: "Build & try" }).click();
  await expect(page.getByText(/^policy [0-9a-f]{8,}$/)).toBeVisible();
});

test("the landing page is live and shows the demo recording", async ({ page }) => {
  await page.goto("https://pnrajan.github.io/keelchat/");
  await expect(page).toHaveTitle(/keelchat/i);
  const gif = page.locator('img[src*="make-a-bot.gif"]').first();
  await expect(gif).toBeVisible();
  await expect.poll(async () => gif.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
});

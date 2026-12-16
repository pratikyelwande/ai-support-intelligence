import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { randomUUID } from "node:crypto";

async function check(page: Page) {
  await page.evaluate(() => document.fonts.ready.then(() => true));
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  const audit = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(
    audit.violations.map((v) => [
      v.id,
      ...v.nodes.map((n) => [n.target, n.failureSummary]),
    ]),
  ).toEqual([]);
}
async function screenshot(page: Page, name: string) {
  if (process.env.SCREENSHOTS)
    await page.screenshot({
      path: process.env.SCREENSHOTS + "/" + name + ".png",
      fullPage: true,
    });
}
const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
const heading = (page: Page, name: string) =>
  page.getByRole("heading", { name, exact: true });

test("accessible entry, keyboard navigation and theme", async ({ page }) => {
  await page.goto("/");
  await expect(heading(page, "Welcome back")).toBeVisible();
  await screenshot(page, "login");
  await check(page);
  await button(page, "Sign in").click();
  await expect(page.getByRole("alert")).toHaveCount(2);
  await page.setViewportSize({ width: 375, height: 780 });
  await button(page, "Use dark mode").click();
  await page.getByText("Create an account").click();
  await expect(heading(page, "Create your account")).toBeVisible();
  await screenshot(page, "mobile");
  await check(page);
  await page.keyboard.press("Tab");
  await expect(page.locator(":focus")).toHaveCount(1);
});

test("customer, admin and agent use the real API", async ({ browser }) => {
  test.skip(
    !process.env.E2E_ADMIN_PASSWORD || !process.env.E2E_ADMIN_EMAIL,
    "Supply isolated test admin credentials",
  );
  const customer = await (
    await browser.newContext({ viewport: { width: 390, height: 844 } })
  ).newPage();
  const admin = await (await browser.newContext()).newPage();
  const staff = await (await browser.newContext()).newPage();
  const manual = process.env.E2E_MANUAL === "1";
  const suffix = randomUUID().slice(0, 8);
  const email = "agent" + suffix + "@example.org";
  const pwd = randomUUID();
  const subject = "Tracking request " + suffix;
  const login = async (page: Page, email: string, password: string) => {
    await page.goto("/login");
    await page.getByLabel("Email address").fill(email);
    await page.locator("input[autocomplete=current-password]").fill(password);
    await button(page, "Sign in").click();
    await expect(heading(page, "Overview")).toBeVisible();
  };
  await customer.goto("/register");
  await customer.getByLabel("Full name").fill("Alex Example");
  await customer
    .getByLabel("Email address")
    .fill("buyer" + suffix + "@example.org");
  await customer.locator("input[autocomplete=new-password]").fill(pwd);
  await button(customer, "Create account").click();
  await expect(heading(customer, "My tickets")).toBeVisible();
  await check(customer);
  await button(customer, "New ticket").click();
  await customer.getByLabel("Subject").fill(subject);
  await customer.getByLabel("Description").fill("Help me track my order");
  await button(customer, "Submit ticket").click();
  await expect(heading(customer, subject)).toBeVisible();
  await expect(heading(customer, "Intent review")).toHaveCount(0);
  await check(customer);
  await login(
    admin,
    process.env.E2E_ADMIN_EMAIL!,
    process.env.E2E_ADMIN_PASSWORD!,
  );
  await expect(
    admin.getByText(manual ? "Unclassified" : "Track order").first(),
  ).toBeVisible();
  await button(admin, "Collapse sidebar").click();
  await button(admin, "Expand sidebar").click();
  await screenshot(admin, "dashboard");
  await check(admin);
  await admin.getByRole("link", { name: "Model evaluation" }).click();
  await expect(admin.getByText("CPU p50 / p95")).toBeVisible();
  await screenshot(admin, "models");
  await admin.getByText("Confusion matrix").click();
  await expect(admin.locator(".matrix tbody tr")).toHaveCount(27);
  await admin.getByRole("link", { name: "Team & routing" }).click();
  await button(admin, "Add agent").click();
  const dialog = admin.getByRole("dialog");
  await dialog.getByLabel("Full name").fill("Rae Agent");
  await dialog.getByLabel("Email address").fill(email);
  await dialog.getByLabel("Password").fill(pwd);
  await dialog
    .getByLabel("Department")
    .selectOption({ label: manual ? "Support" : "Orders" });
  await button(admin, "Create agent").click();
  await expect(dialog).toHaveCount(0);
  await login(staff, email, pwd);
  await staff.getByRole("link", { name: "Ticket queue" }).click();
  const search = staff.getByLabel("Search tickets");
  await search.fill(subject);
  await search.press("Enter");
  await expect(staff).toHaveURL(/tickets[?]q=/);
  await staff.getByText(subject).click();
  await staff.getByRole("link", { name: "All tickets" }).click();
  await expect(search).toHaveValue(subject);
  await staff.getByText(subject).click();
  await button(staff, "Assign to me").click();
  if (manual) {
    await expect(staff.getByText(/Prediction unavailable/)).toBeVisible();
    await staff.getByLabel("Reviewed intent").selectOption("track_order");
  }
  await button(staff, "Confirm intent").click();
  await expect(staff.getByText(/Reviewed · Track order/)).toBeVisible();
  await staff.getByLabel("Draft a reply").fill("Private text");
  await button(staff, "Save draft").click();
  const draft = staff.getByLabel("Pending draft", { exact: false });
  await expect(draft).toBeVisible();
  await check(staff);
  await screenshot(staff, "ticket");
  await customer.reload();
  await expect(heading(customer, subject)).toBeVisible();
  await expect(customer.getByText("Private text")).toHaveCount(0);
  await draft.fill("Check the tracking link in your confirmation email.");
  await button(staff, "Approve & send").click();
  await button(staff, "Resolve ticket").click();
  await expect(staff.getByText("Resolved", { exact: true })).toBeVisible();
  await customer.reload();
  await expect(
    customer.getByText("Check the tracking link in your confirmation email."),
  ).toBeVisible();
  await customer.getByLabel("Rating").selectOption("5");
  await button(customer, "Submit feedback").click();
  await expect(customer.getByText("Feedback · 5/5")).toBeVisible();
  await customer.goto("/admin");
  await expect(heading(customer, "My tickets")).toBeVisible();
  await button(customer, "Sign out").click();
  await expect(heading(customer, "Welcome back")).toBeVisible();
  await Promise.all([
    customer.context().close(),
    staff.context().close(),
    admin.context().close(),
  ]);
});

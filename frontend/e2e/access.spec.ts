import { expect, test } from "@playwright/test";
import { apiAs, login, uiLogin, pw, shot, startExperiment, cmd, attach } from "./helpers";

test.describe("Access control", () => {
  test("VV-001 startup preflight runs real checks before sign-in", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("System preflight")).toBeVisible();
    await expect(page.getByText("PF-07")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("startup-continue")).toBeEnabled({ timeout: 30_000 });
    await shot(page, "01-startup-preflight");
  });

  test("VV-001 wrong password is rejected without revealing which field was wrong", async ({ page }) => {
    await page.goto("/");
    await page.getByTestId("startup-continue").click({ timeout: 30_000 });
    await page.fill("input[name=username]", "demo.visitor");
    await page.fill("input[name=password]", "definitely-not-the-password");
    await page.click("button[type=submit]");
    await expect(page.locator(".err, [role=alert]").first()).toBeVisible();
    await expect(page.locator(".topbar")).toHaveCount(0);
    await expect(page.locator("body")).not.toContainText(pw("demo.visitor"));
  });

  test("VV-001 valid sign-in reaches the Command Centre; sign-out ends the session", async ({ page }) => {
    await uiLogin(page, "demo.controller");
    await expect(page.getByRole("heading", { name: /Command Centre/i })).toBeVisible();
    await shot(page, "02-command-centre");
    const token = await page.evaluate(() => sessionStorage.getItem("prism.session"));
    expect(token).toBeTruthy();
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page.locator("input[name=username]")).toBeVisible();
    const r = await page.request.get("/api/auth/me", { headers: { Authorization: `Bearer ${token}` } });
    expect(r.status()).toBe(401);
  });

  test("VV-002 pilot: no controller navigation, guarded route, and no truth in the UI or API", async ({ page }) => {
    const ctl = await apiAs("demo.controller");
    const eid = await startExperiment(ctl, "e2e pilot truth isolation");
    await login(page, "demo.pilot");
    await expect(page.locator("nav")).not.toContainText("PRISM-CONTROL");
    await expect(page.locator("nav")).not.toContainText("Administration");
    await page.goto("/control");
    await expect(page.getByText(/does not have access to PRISM-CONTROL/)).toBeVisible();
    await attach(page, eid);
    await page.goto("/cockpit");
    await expect(page.locator(".topbar")).toContainText("LIVE", { timeout: 15_000 });
    await page.waitForTimeout(1500);
    const body = await page.locator("body").innerText();
    expect(body).not.toMatch(/REFERENCE TRUTH|Truth value|ground truth/i);
    const pil = await apiAs("demo.pilot");
    const snap = await (await pil.get(`/api/experiments/${eid}/snapshot`)).json();
    expect(snap.controller ?? null).toBeNull();
    expect(snap.environment?.configured ?? null).toBeNull();
    expect((await pil.get(`/api/experiments/${eid}/fault-results`)).status()).toBe(403);
    expect((await pil.post(`/api/experiments/${eid}/commands/pause`)).status()).toBe(403);
    await cmd(ctl, eid, "stop");
  });

  test("VV-002 visitor cannot reach audit or administration", async ({ page }) => {
    await login(page, "demo.visitor");
    await page.goto("/admin");
    await expect(page.getByText(/does not have access to Administration/)).toBeVisible();
    const v = await apiAs("demo.visitor");
    expect((await v.get("/api/audit/events")).status()).toBe(403);
    expect((await v.get("/api/admin/users")).status()).toBe(403);
  });
});

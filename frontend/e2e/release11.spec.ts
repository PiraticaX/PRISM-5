import { expect, test, type APIRequestContext } from "@playwright/test";
import { apiAs, attach, cmd, login, shot } from "./helpers";

/** Release 1.1 (terrain & resilience): dedicated pilot windows, Scenario Safety Controller,
 *  situation advisories with human-reviewed safety options, and route clearance review over fictional terrain. */

let eid = "";
let ctl: APIRequestContext;

test.beforeAll(async () => {
  ctl = await apiAs("demo.controller");
  const r = await ctl.post("/api/experiments", { data: { scenario_version_id: "SCN-TERRAIN-02-R1", title: "e2e release 1.1 terrain" } });
  expect(r.status(), await r.text()).toBe(200);
  eid = (await r.json()).id;
  for (const c of ["validate", "initialise", "start"]) await cmd(ctl, eid, c);
});

test.afterAll(async () => {
  if (eid) await ctl.post(`/api/experiments/${eid}/commands/stop`);
});

const WINDOWS = ["navigation", "terrain", "traffic", "weather", "systems", "link", "notices", "timing", "advisories"];

test("pilot opens every release-1.1 window with a live status bar and no controller data", async ({ page }) => {
  await login(page, "demo.pilot");
  await attach(page, eid);
  let i = 0;
  for (const w of WINDOWS) {
    await page.goto(`/window/${w}`);
    const sb = page.getByTestId(`wsb-${w}`);
    await expect(sb).toBeVisible({ timeout: 20_000 });
    await expect(sb).toContainText(/RUNNING|PAUSED/, { timeout: 20_000 });
    await page.waitForTimeout(1200);
    // TR-25: every interactive control in the window has an accessible name; statuses carry a text label beside the glyph
    const unnamed = await page.evaluate(() => [...document.querySelectorAll("button, select, input, [role=button]")]
      .filter((el) => !((el as HTMLElement).innerText?.trim() || el.getAttribute("aria-label") || el.getAttribute("title") || (el as HTMLInputElement).labels?.length))
      .map((el) => el.outerHTML.slice(0, 80)));
    expect(unnamed, `${w}: unnamed controls`).toEqual([]);
    const glyphOnly = await page.evaluate(() => [...document.querySelectorAll(".tag")].filter((t) => !(t as HTMLElement).innerText.replace(/[^A-Za-z0-9]/g, "")).length);
    expect(glyphOnly, `${w}: status tags without text`).toBe(0);
    await shot(page, `60-${String(++i).padStart(2, "0")}-window-${w}`);
  }
  const body = await page.locator("body").innerText();
  expect(body).not.toContain("safety_conditions");
  await page.goto("/safety-controller");
  await expect(page.getByRole("heading", { name: "Scenario Safety Controller" })).toHaveCount(0);   // restricted to truth.view roles
});

test("controller previews, applies and clears a bounded safety condition with observed post-conditions", async ({ page }) => {
  await login(page, "demo.controller");
  await attach(page, eid);
  await page.goto("/safety-controller");
  await page.getByLabel("Condition kind").selectOption("RF_LINK_DEGRADATION");
  await page.getByLabel("snr_loss_db").fill("20");
  await page.getByLabel("duration_s").fill("90");
  await page.getByTestId("sc-preview").click();
  await expect(page.getByTestId("sc-preview-result")).toContainText("WITHIN BOUNDS");
  await shot(page, "61-safety-controller-preview");
  await page.getByTestId("sc-apply").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByText(/SC-\d+/).first()).toBeVisible({ timeout: 15_000 });
  await expect.poll(async () => {
    const st = await (await ctl.get(`/api/experiments/${eid}/safety-controller`)).json();
    const s: string[] = st.active.flatMap((a: any) => a.post_conditions.map((c: any) => c.status));
    return s.length > 0 && s.every((x) => x === "OBSERVED");
  }, { timeout: 45_000 }).toBe(true);
  await expect(page.getByText("NOT_OBSERVED")).toHaveCount(0);
  await expect(page.locator(".tag", { hasText: /^\W*OBSERVED$/ }).first()).toBeVisible({ timeout: 10_000 });
  await shot(page, "62-safety-controller-active");
  // out-of-bounds input is rejected by the server, not repaired
  await page.getByLabel("snr_loss_db").fill("500");
  await page.getByTestId("sc-preview").click();
  await expect(page.getByTestId("sc-preview-result")).toContainText("REJECTED");
});

test("pilot reviews a safety option on a link-degraded advisory (no execute action exists)", async ({ page }) => {
  await login(page, "demo.pilot");
  await attach(page, eid);
  await page.goto("/window/advisories");
  const ext = page.getByTestId("advisory-extensions").filter({ hasText: "Generic laboratory data link" }).first();
  await expect(ext).toBeVisible({ timeout: 45_000 });
  await expect(ext).toContainText("Not commands");
  await expect(ext.getByRole("button", { name: /execute/i })).toHaveCount(0);
  await ext.getByRole("button", { name: "Considered" }).first().click();
  await expect(ext).toContainText("CONSIDERED", { timeout: 10_000 });
  await shot(page, "63-advisory-option-review");
  await ctl.post(`/api/experiments/${eid}/safety-controller/clear`, { data: {} });
});

test("engineer checks route clearance over fictional terrain", async ({ page }) => {
  await login(page, "demo.engineer");
  await page.goto("/navigation");
  await page.getByLabel("Route altitude").fill("1500");
  await page.getByTestId("route-safety-run").click();
  const res = page.getByTestId("route-safety-result");
  await expect(res).toContainText("CAUTION", { timeout: 15_000 });
  await expect(res).toContainText("FICTIONAL");
  await shot(page, "64-route-safety-caution");
});

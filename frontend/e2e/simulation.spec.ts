import { expect, test } from "@playwright/test";
import { apiAs, attach, login, shot, startExperiment } from "./helpers";

test.describe.configure({ mode: "serial" });

let eid = "";

test("flight commands from PRISM-CONTROL steer the simulated aircraft", async ({ page }) => {
  const ctl = await apiAs("demo.controller");
  eid = await startExperiment(ctl, "e2e flight and sensor data", { record: true });
  await login(page, "demo.controller");
  await attach(page, eid);
  await page.goto("/control");
  const fc = page.getByTestId("flight-command");
  await expect(fc).toContainText("FLIGHT PLAN", { timeout: 15_000 });
  await page.getByLabel("Autopilot altitude feet").fill("12000");
  await page.getByLabel("Autopilot heading degrees").fill("200");
  await page.getByTestId("fc-apply").click();
  await expect(fc).toContainText("COMMANDED TARGETS", { timeout: 10_000 });
  await expect(fc).toContainText("12000 ft");
  await expect(page.locator("body")).toContainText("Autopilot targets selected", { timeout: 10_000 }); // event log
  const snap = await (await ctl.get(`/api/experiments/${eid}/snapshot`)).json();
  expect(snap.autopilot).toMatchObject({ mode: "COMMAND", altitude_ft: 12000, heading_deg: 200 });
  await page.waitForTimeout(4000);
  await shot(page, "42-flight-command");
  await fc.getByRole("button", { name: "Turn right 30°" }).click();
  await expect(fc).toContainText("HDG 230", { timeout: 10_000 });
});

test("pilot can select autopilot targets in the cockpit; visitor cannot", async ({ browser }) => {
  const p = await browser.newPage();
  await login(p, "demo.pilot");
  await attach(p, eid);
  await p.goto("/cockpit");
  await expect(p.getByTestId("flight-command")).toBeVisible({ timeout: 15_000 });
  await expect(p.getByTestId("fc-resume")).toBeEnabled();
  await p.close();
  const v = await browser.newPage();
  await login(v, "demo.visitor");
  await attach(v, eid);
  await v.goto("/cockpit");
  await expect(v.locator(".pfd, svg").first()).toBeVisible({ timeout: 15_000 });
  await expect(v.getByTestId("flight-command")).toHaveCount(0);
  await v.close();
});

test("Data Inspector validates the run's synthetic sensor data and exports it", async ({ page }) => {
  await page.waitForTimeout(4000); // let the run accumulate data
  await login(page, "demo.controller");
  await page.goto(`/inspector?exp=${eid}`);
  await page.getByTestId("sd-validate").click();
  const rep = page.getByTestId("sd-report");
  await expect(rep).toContainText("Generator vs declared noise model", { timeout: 30_000 });
  await expect(rep).toContainText("Physical consistency (observations only)");
  await expect(rep).toContainText("ADC-1.IAS");
  await rep.scrollIntoViewIfNeeded();
  await shot(page, "43-sensor-data-validation");
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("sd-export").click()]);
  expect(dl.suggestedFilename()).toBe(`${eid}_sensor_data.csv`);
  const ctl = await apiAs("demo.controller");
  await ctl.post(`/api/experiments/${eid}/commands/stop`);
});

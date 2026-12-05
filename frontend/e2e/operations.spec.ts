import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { apiAs, attach, cmd, login, shot, startExperiment, waitState } from "./helpers";

test.describe.configure({ mode: "serial" });

let eid = "";

test("VV-006 dual-console state: controller sees live instruments and reference truth for a running experiment", async ({ page }) => {
  const ctl = await apiAs("demo.controller");
  eid = await startExperiment(ctl, "e2e live operations", { record: true });
  await login(page, "demo.controller");
  await attach(page, eid);
  await page.goto("/cockpit");
  await expect(page.locator(".topbar")).toContainText("LIVE", { timeout: 15_000 });
  await expect(page.locator(".statusbar")).toContainText(/DISPLAY \d+\.\d Hz/, { timeout: 10_000 });
  const sim1 = await page.locator(".topbar").innerText();
  await page.waitForTimeout(2500);
  expect(await page.locator(".topbar").innerText()).not.toEqual(sim1); // SIM clock advances from real frames
  await shot(page, "04-cockpit-live");
  await page.goto("/control");
  await expect(page.getByText("Observed vs reference truth (RESTRICTED)")).toBeVisible();
  await shot(page, "05-control-truth");
});

test("VV-009 fault injected from PRISM-CONTROL appears as a degraded / unavailable observation, never zero", async ({ page }) => {
  await login(page, "demo.controller");
  await attach(page, eid);
  await page.goto("/control");
  await page.getByLabel("Test case").selectOption("FT-AVAIL-01");
  await page.getByLabel(/^Target/).selectOption("ADC-2.IAS");
  await page.getByLabel("Duration (s, 1–60)").fill("20");
  await page.getByTestId("inject").click();
  await expect(page.locator("body")).toContainText("FT-AVAIL-01", { timeout: 10_000 });
  await page.goto("/sense");
  await expect(page.locator("body")).toContainText(/ADC-2\.IAS[\s\S]*MISSING/, { timeout: 15_000 });
  await shot(page, "06-sense-missing-source");
  const ctl = await apiAs("demo.controller");
  const snap = await (await ctl.get(`/api/experiments/${eid}/snapshot`)).json();
  const src = snap.sources.find((s: any) => s.id === "ADC-2.IAS");
  expect(src.status).toBe("MISSING");
  // the source row carries only the LAST accepted value with its age; it must be ageing, not refreshed
  expect(src.age_s).toBeGreaterThan(0.5);
  const ias = snap.instruments.IAS;
  expect(ias.sources ?? []).not.toContain("ADC-2.IAS");
  await expect(page.getByRole("columnheader", { name: "Last valid value" })).toBeVisible();
});

test("E-COP: pilot asks and receives typed statements from the deterministic engine", async ({ page }) => {
  await login(page, "demo.pilot");
  await attach(page, eid);
  await page.goto("/trust");
  await page.getByRole("tab", { name: "E-COP", exact: true }).click();
  await page.getByLabel("E-COP question").fill("How reliable is this information?");
  await page.getByRole("button", { name: "Ask" }).click();
  const a = page.getByTestId("ecop-answer");
  await expect(a).toBeVisible({ timeout: 15_000 });
  await expect(a).toContainText(/FACT|ESTIMATE|UNCERTAINTY|UNAVAILABLE/);
  await shot(page, "07-trust-ecop");
});

test("VV-006 detached PFD window opens bound to the same experiment", async ({ page }) => {
  await login(page, "demo.controller");
  await attach(page, eid);
  await page.goto("/cockpit");
  const [win] = await Promise.all([page.context().waitForEvent("page"), page.getByRole("button", { name: /Detach/ }).first().click()]);
  await win.waitForLoadState();
  expect(win.url()).toContain(`exp=${eid}`);
  await expect(win.locator("svg").first()).toBeVisible({ timeout: 15_000 });
  await win.close();
});

test("VV-019 recorded run replays: Play advances the replay position", async ({ page }) => {
  const ctl = await apiAs("demo.controller");
  await page.waitForTimeout(3000);
  await cmd(ctl, eid, "stop");
  await waitState(ctl, eid, ["COMPLETED", "FAILED"]);
  await login(page, "demo.controller");
  await page.goto("/replay");
  await page.getByLabel("Experiment").selectOption(eid);
  const pos = page.getByLabel("Replay position");
  await expect(pos).toBeVisible({ timeout: 15_000 });
  const v0 = Number(await pos.inputValue());
  await page.getByTestId("replay-play").click();
  await page.waitForTimeout(2500);
  expect(Number(await pos.inputValue())).toBeGreaterThan(v0);
  await shot(page, "08-replay");
});

test("VV-016 VV-017 VV-023 exported evidence package verifies VALID; a modified copy is detected as INVALID", async ({ page }) => {
  const eng = await apiAs("demo.engineer");
  const g = await eng.post("/api/reports/evidence-packages", { data: { experiment_id: eid } });
  expect(g.status(), await g.text()).toBe(200);
  const rid = (await g.json()).id;
  const zip = await (await eng.get(`/api/reports/${rid}/download`)).body();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "prism-e2e-"));
  const good = path.join(dir, "package.zip"), bad = path.join(dir, "package-modified.zip");
  fs.writeFileSync(good, zip);
  execFileSync("python3", [path.join(path.dirname(fileURLToPath(import.meta.url)), "tamper_zip.py"), good, bad]);
  await login(page, "demo.reviewer");
  await page.goto("/reports");
  await page.getByLabel("Evidence package file").setInputFiles(good);
  await page.getByTestId("verify-package").click();
  await expect(page.locator("body")).toContainText("PACKAGE VALID", { timeout: 20_000 });
  await shot(page, "09-evidence-valid");
  await page.getByLabel("Evidence package file").setInputFiles(bad);
  await page.getByTestId("verify-package").click();
  await expect(page.locator("body")).toContainText("PACKAGE INVALID", { timeout: 20_000 });
  await expect(page.locator("body")).toContainText("MODIFIED");
  await shot(page, "10-evidence-tampered");
  fs.rmSync(dir, { recursive: true, force: true });
});

test("VV-018 reviewer verifies the audit hash chain from the UI", async ({ page }) => {
  await login(page, "demo.reviewer");
  await page.goto("/audit");
  await page.getByTestId("verify-chain").click();
  await expect(page.getByTestId("chain-result")).toContainText("CHAIN INTACT", { timeout: 20_000 });
  await shot(page, "11-audit-chain");
});

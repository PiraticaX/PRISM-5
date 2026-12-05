import { expect, test } from "@playwright/test";
import { login } from "./helpers";

function lum(rgb: number[]) {
  const c = rgb.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
const parse = (s: string) => (s.match(/\d+(\.\d+)?/g) ?? []).slice(0, 3).map(Number);

test("VV-025 sign-in is fully keyboard operable", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("startup-continue").focus();
  await expect(page.getByTestId("startup-continue")).toBeEnabled({ timeout: 30_000 });
  await page.keyboard.press("Enter");
  await expect(page.locator("input[name=username]")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.locator("input[name=password]")).toBeFocused();
});

test("VV-025 every interactive control on every module has an accessible name; statuses carry text and glyph", async ({ page }) => {
  await login(page, "demo.reviewer");
  const routes = ["/", "/cockpit", "/sense", "/vital", "/trust", "/shield", "/data-lab", "/catalogue", "/inspector", "/fusion", "/navigation", "/qio", "/models", "/experiments", "/replay", "/audit", "/validation", "/reports", "/settings", "/docs"];
  const problems: string[] = [];
  for (const r of routes) {
    await page.goto(r);
    await page.waitForTimeout(800);
    const bad = await page.evaluate(() => {
      const out: string[] = [];
      document.querySelectorAll("button, [role=button], a[href], select, input:not([type=hidden]), textarea").forEach((el) => {
        const e = el as HTMLElement;
        if (e.offsetParent === null) return;
        const lab = e.getAttribute("aria-label") || e.getAttribute("title") || (e.textContent ?? "").trim() || (e.closest("label")?.textContent ?? "").trim() || (e as HTMLInputElement).placeholder;
        if (!lab) out.push(`${e.tagName.toLowerCase()}.${e.className}`);
      });
      document.querySelectorAll(".tag").forEach((t) => {
        const g = t.querySelector(".glyph"); const text = (t.textContent ?? "").replace(g?.textContent ?? "", "").trim();
        if (!text) out.push(`tag-without-text: ${t.outerHTML.slice(0, 80)}`);
        // coloured status tags must also carry a shape glyph so meaning never depends on colour alone
        if (!t.classList.contains("neutral") && !g) out.push(`status-tag-without-glyph: ${t.outerHTML.slice(0, 80)}`);
      });
      return out;
    });
    bad.forEach((b) => problems.push(`${r}: ${b}`));
  }
  expect(problems, problems.join("\n")).toEqual([]);
});

test("VV-025 body and muted text meet WCAG AA contrast on the application surfaces", async ({ page }) => {
  await login(page, "demo.reviewer");
  const c = await page.evaluate(() => {
    const st = getComputedStyle(document.documentElement);
    const v = (n: string) => st.getPropertyValue(n).trim();
    const probe = (color: string) => { const d = document.createElement("div"); d.style.color = color; document.body.appendChild(d); const r = getComputedStyle(d).color; d.remove(); return r; };
    return { bg: probe(v("--bg") || "#000"), panel: probe(v("--panel") || v("--surface") || "#111"), text: probe(v("--text") || "#fff"), muted: probe(v("--text-muted") || v("--muted") || "#aaa") };
  });
  for (const surf of [c.bg, c.panel]) {
    expect(ratio(parse(c.text), parse(surf))).toBeGreaterThanOrEqual(7);
    expect(ratio(parse(c.muted), parse(surf))).toBeGreaterThanOrEqual(4.5);
  }
});

test("VV-025 disabled actions explain why they are disabled", async ({ page }) => {
  await login(page, "demo.reviewer");
  await page.goto("/reports");
  const verify = page.getByTestId("verify-package");
  await expect(verify).toBeDisabled();
  expect(await verify.getAttribute("title")).toBe("Choose a package file");
});

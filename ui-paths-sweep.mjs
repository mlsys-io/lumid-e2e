// Kept from an older checkout (written 2026-09-21) and not run by CI. The app tabs changed since then, so its
// Experiments, Proposals and Workflows parts need updating before their results mean anything.
//
// Every UI path on Workflows, Experiments and the editor — clicked.
//
// Not "does the label exist" (that pass already ran and passed while the
// controls underneath were untested). Each check here operates a control and
// reads what changed.
//
// DESTRUCTIVE CONTROLS ARE OPENED, NOT FIRED. Pause stops a live loop;
// Conclude/Archive end an experiment; Remove agent and Delete conversation are
// unrecoverable. Those are asserted present and their menus opened, never
// committed — testing a destructive verb by firing it is how you learn it
// worked.
import { chromium } from "playwright";
import fs from "fs";

const PAT = fs.readFileSync(process.env.PAT_FILE
  || `${process.env.HOME}/.lumid/lumilake-demo.pat`, "utf8").trim();
const OUT = process.env.OUTDIR || "/tmp/sweep";
fs.mkdirSync(OUT, { recursive: true });

const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok, detail });
  console.log(`  ${ok ? "ok  " : "FAIL"}  ${name}${detail && !ok ? `\n          ${detail}` : ""}`);
};
const sec = (s) => console.log(`\n── ${s}`);

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1600, height: 1100 } });
await ctx.route("**/*", (r) =>
  r.continue({ headers: { ...r.request().headers(), authorization: `Bearer ${PAT}` } }));

const mainText = async (p) =>
  (await p.locator("main").first().innerText().catch(() => "")) || "";

const open = async (url, wait) => {
  const page = await ctx.newPage();
  const errs = [];
  page.on("pageerror", (e) => errs.push(String(e).slice(0, 110)));
  await page.goto(`https://lum.id${url}`, { waitUntil: "load", timeout: 90000 });
  await page.waitForTimeout(wait);
  return { page, errs };
};

// ═══ EXPERIMENTS SURFACE ═══════════════════════════════════════════
sec("Experiments surface");
{
  const { page, errs } = await open("/studio/apps/quant-research?surface=experiments", 14000);
  const t0 = await mainText(page);

  check("experiments: cards render with state chips",
    /collecting|no results yet/.test(t0) && /A\/B ARMS/.test(t0), t0.slice(0, 120));

  // expand
  await page.getByText("kol alpha", { exact: true }).first().click({ timeout: 9000 }).catch(() => {});
  await page.waitForTimeout(3500);
  const t1 = await mainText(page);
  check("experiments: clicking the title expands DECLARED ARMS",
    t1.includes("DECLARED ARMS") && t1.length > t0.length, "card did not expand");

  check("experiments: a passive arm offers no run button, and says why",
    /measured passively/.test(t1), "expected 'measured passively' on the baseline arm");

  check("experiments: a dispatchable arm offers a run control",
    /Run this arm|Run \d+ more/.test(t1), t1.slice(t1.indexOf("DECLARED ARMS"), 400));

  check("experiments: the arms table renders means and n",
    /EXPERIMENTS[\s\S]{0,200}mean[\s\S]{0,80}\bn\b/.test(t1), "no per-arm table");

  // Actions menu — OPENED, not fired.
  const card = page.locator("div").filter({ hasText: /kol alpha/ })
    .filter({ hasText: /fed by kol_strategy/ }).last();
  await card.getByText(/^Actions/).first().click({ timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(2000);
  const menu = await page.evaluate(() =>
    Array.from(document.querySelectorAll("body *"))
      .filter((e) => /^(Conclude|Archive)$/.test(e.textContent?.trim() || ""))
      .map((e) => e.textContent.trim()));
  check("experiments: Actions offers Conclude and Archive (opened, not fired)",
    menu.includes("Conclude") && menu.includes("Archive"), JSON.stringify([...new Set(menu)]));
  await page.keyboard.press("Escape");

  check("experiments: New experiment control present",
    t1.includes("New experiment"), "");
  check("experiments: no uncaught page errors", errs.length === 0, errs[0] || "");
  await page.screenshot({ path: `${OUT}/experiments.png`, fullPage: true }).catch(() => {});
  await page.close();
}

// ═══ PROPOSALS ═════════════════════════════════════════════════════
sec("Proposals surface");
{
  const { page, errs } = await open("/studio/apps/quant-research?surface=proposals", 13000);
  const t = await mainText(page);
  check("proposals: candidates render with verdicts",
    /will_collect|unchecked|will_be_invisible/.test(t), t.slice(0, 120));

  // first-run.md L120: "staged for you to accept or reject … accepting one is
  // what turns a proposal into arms on Experiments".
  const controls = await page.evaluate(() =>
    Array.from(document.querySelectorAll("main button, main a"))
      .map((e) => e.innerText?.trim() || "")
      .filter((x) => /accept|reject|decline|declare|pick/i.test(x)));
  check('proposals: the documented "accept or reject" control exists',
    controls.length > 0,
    `no accept/reject affordance on the surface; buttons=${JSON.stringify(
      await page.evaluate(() => [...new Set(Array.from(document.querySelectorAll("main button")).map((e) => e.innerText?.trim()).filter(Boolean))]))}`);
  check("proposals: no uncaught page errors", errs.length === 0, errs[0] || "");
  await page.close();
}

// ═══ WORKFLOWS SURFACE + ROW DETAIL ════════════════════════════════
sec("Workflows surface");
{
  const { page, errs } = await open("/studio/apps/quant-research?surface=workflows", 13000);
  const t0 = await mainText(page);
  check("workflows: one row per loop, with metric and dataset chips",
    /KOL strategy[\s\S]{0,120}real_tape/.test(t0), t0.slice(0, 160));

  check("workflows: the scheduled loops are disclosed separately",
    /\d+ scheduled/.test(t0), "no scheduled disclosure");

  await page.getByText("Backtest", { exact: true }).first().click({ timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(10000);
  const t1 = await mainText(page);

  check("workflows: opening a row shows METRIC & ARMS", /METRIC & ARMS/i.test(t1), t1.slice(0, 120));
  check("workflows: opening a row shows OUTPUTS", /OUTPUTS/i.test(t1), "");
  check("workflows: opening a row shows a RUN TREE", /RUN TREE/i.test(t1), "");
  check("workflows: the Data panel names the dataset and version",
    /Dataset\s+\w+[\s\S]{0,40}V\d+\.\d+\.\d+/.test(t1), "no dataset/version");

  // Agents tab
  await page.getByText("Agents", { exact: true }).first().click({ timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(3000);
  const t2 = await mainText(page);
  check("workflows: the Agents panel switches and renders",
    t2 !== t1 && t2.length > 40, "Agents tab did not change the panel");

  // Run-tree node → links the panels ("click a run to link the panels")
  await page.getByText(/^v\d+$/).first().click({ timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(4000);
  const t3 = await mainText(page);
  check("workflows: clicking a run in the tree links the panels",
    t3 !== t2, "clicking a run changed nothing");

  // These two live in the page HEADER, not in <main>. Scoping them to main
  // failed them both while the screenshots plainly showed them — a check that
  // looks in the wrong place reports absence with the same confidence as a
  // real one.
  const chrome = (await page.locator("body").innerText().catch(() => "")) || "";
  check("workflows: Plan next run is offered", /Plan next run/.test(chrome), "");
  check("workflows: Pause is offered (asserted, not clicked)", /Pause/.test(chrome), "");
  check("workflows: no uncaught page errors", errs.length === 0, errs[0] || "");
  await page.screenshot({ path: `${OUT}/workflow-row.png`, fullPage: true }).catch(() => {});
  await page.close();
}

// ═══ A LOOP WITH NO METRIC — the promote path ══════════════════════
sec("Workflow without a metric → Make it an experiment");
{
  const { page, errs } = await open("/studio/apps/quant-research?surface=workflows", 13000);
  await page.getByText("Analyze", { exact: true }).first().click({ timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(9000);
  const t = await mainText(page);
  check("promote: a metric-less loop says it is not an experiment",
    /no metric[\s\S]{0,80}not an experiment/i.test(t), t.slice(0, 200));

  await page.getByRole("button", { name: /Make it an experiment/i }).first()
    .click({ timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(3500);
  const t2 = await mainText(page);
  check("promote: the Measurement form opens (metric + scope)",
    t2 !== t && /metric/i.test(t2), "form did not open");
  await page.screenshot({ path: `${OUT}/promote-form.png`, fullPage: true }).catch(() => {});
  check("promote: no uncaught page errors", errs.length === 0, errs[0] || "");
  await page.close();
}

// ═══ EDITOR ════════════════════════════════════════════════════════
sec("Workflow editor");
{
  const { page, errs } = await open("/studio/workflows/new", 8000);
  const t0 = await mainText(page);
  check("editor: opens with a worked example", /\d+ nodes/.test(t0), t0.slice(0, 120));

  // YAML toggle — by ROLE (getByText hits a label and does nothing)
  await page.getByRole("button", { name: "YAML" }).first().click({ timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(3000);
  const yamlVisible = await page.evaluate(() =>
    !!document.querySelector("textarea, .cm-content, [contenteditable=true]"));
  check("editor: the YAML view opens an editable document", yamlVisible,
    "no editable surface after pressing YAML — the two views are documented as one document");
  await page.screenshot({ path: `${OUT}/editor-yaml.png` }).catch(() => {});

  // back to the canvas
  await page.getByRole("button", { name: /Design|Canvas|Graph/i }).first()
    .click({ timeout: 6000 }).catch(() => {});
  await page.waitForTimeout(2500);

  // node inspector + Parameters editing
  await page.getByText("Greeting", { exact: false }).first()
    .click({ timeout: 8000, force: true }).catch(() => {});
  await page.waitForTimeout(3000);
  const tabs = await page.evaluate(() =>
    [...new Set(Array.from(document.querySelectorAll("[role=tab], button"))
      .map((e) => e.innerText?.trim())
      .filter((x) => ["Parameters", "Run", "YAML"].includes(x)))]);
  check("editor: the inspector offers Parameters / Run / YAML",
    ["Parameters", "Run", "YAML"].every((x) => tabs.includes(x)), JSON.stringify(tabs));

  await page.getByRole("button", { name: "Parameters" }).first().click({ timeout: 6000 }).catch(() => {});
  await page.waitForTimeout(2000);
  const fields = await page.evaluate(() =>
    Array.from(document.querySelectorAll("input, textarea"))
      .filter((e) => e.offsetParent !== null).length);
  check("editor: Parameters exposes editable fields for the node", fields > 0,
    `${fields} visible inputs in the inspector`);

  check("editor: Undo/Redo/Add/zoom controls present",
    ["Add", "Undo", "Redo"].every((x) => t0.includes(x)), t0.slice(0, 120));
  check("editor: Save workflow is offered", /Save workflow/.test(t0), "");
  check("editor: no uncaught page errors", errs.length === 0, errs[0] || "");
  await page.screenshot({ path: `${OUT}/editor-params.png` }).catch(() => {});
  await page.close();
}

const failed = results.filter((r) => !r.ok);
console.log(`\n${failed.length ? "FAIL" : "PASS"} — ${results.length - failed.length}/${results.length} checks`);
failed.forEach((f) => console.log(`  - ${f.name}`));
fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 2));
await browser.close();
process.exit(failed.length ? 2 : 0);

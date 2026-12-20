import { test, expect, type Browser, type BrowserContext, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { gotoRedirect } from "../fixtures/nav";

// The onboarding tutorial (app `onboarding` v0.2, guide lumid-101) in Studio, as the tutorial's test
// account. Plan section 1:
//
//   - the wizard's "Learn Lumid" card starts the guide and the rail opens;
//   - each step's "Show me" rings a visible control;
//   - ticks come from live state (installed, runs, stored progress);
//   - progress survives a reload and shows in a second browser; a Claude Code tick shows up live;
//   - at phone width the rail is a bottom sheet;
//   - every app page renders without raw HTML comments, at 390 and 1500 px, light and dark;
//   - each example graph shows its four stages, Analyze marked as a measurement;
//   - a run shows its score, cost, time and a way to ask why;
//   - the Services page lists the app's grader;
//   - chapter 4's experiment shows its verdict.
//
// Opt-in and read-mostly. ONB_E2E=1 turns the spec on. It never starts a run or installs anything unless
// ONB_LIVE_RUNS=1. Its only writes without that flag are guide ticks, which it takes back. Without the flag the
// "Make my own copy" test never presses the confirm, and the fork call is blocked in the browser besides.
//
// Account: E2E_ONB_EMAIL / E2E_ONB_PASSWORD (falling back to the Claude Code harness account,
// E2E_CC_EMAIL / E2E_CC_PASSWORD). E2E_ONB_SUB, when set, must match the signed-in account. The spec
// refuses an admin account: the tutorial is for a newcomer, and an admin reads through ownership checks.
//
// Parts that need code that may not be deployed yet skip with the reason, found at run time:
//   the rail, anchors, wizard card, two-step Claude Code dialog   lumid-auth-ui #698
//   stored progress, stage list, reading the app's guide file      lumid-identity #363
//   an app's own grader on the Services page                        lumid-identity #364 (and owning the app)
//   "Make my own copy" (anchor app.fork, own-copy's do: fork)       lumid-auth-ui #698 (app guide dfe4452)
//   the app's v0.2 pages                                           the app's v0.2 install
// Known mismatches are pinned as test.fail(): when one starts passing, the fix shipped; drop the marker.
//
// The guide and the app summary come from fixtures/onboarding-app (copied from the app repo by
// `python3 -m cc.lib.onb_fixture <app repo>`; cc/tests/test_onb_contracts.py checks the copy).

const ENABLED = process.env.ONB_E2E === "1";
const LIVE_RUNS = process.env.ONB_LIVE_RUNS === "1";
// Pressing "Make my own copy" for real makes a fork that outlives the run (and flips is_owner for every later
// check), so it needs its own flag on top of ONB_LIVE_RUNS.
const LIVE_FORK = LIVE_RUNS && process.env.ONB_LIVE_FORK === "1";
const APP = process.env.ONB_APP || "onboarding";
const GUIDE = "lumid-101";
const EMAIL = process.env.E2E_ONB_EMAIL || process.env.E2E_CC_EMAIL || "";
const PASSWORD = process.env.E2E_ONB_PASSWORD || process.env.E2E_CC_PASSWORD || "";
// A minted lm_session for the test account, used instead of a password sign-in. The tutorial's test account
// signs in with Google only and must never get a password; the operator mints a short session for its sub.
const SESSION = process.env.E2E_ONB_SESSION || "";
const CAN_SIGN_IN = !!SESSION || (!!EMAIL && !!PASSWORD);
const EXPECT_SUB = process.env.E2E_ONB_SUB || "";

const FIXTURE = join(__dirname, "..", "fixtures", "onboarding-app");

// A show with only a `page` rings nothing: the step links to that page instead (app guide e685055).
type Show = { target?: string; workflow?: string; stage?: string; page?: string; experiment?: string };
type Step = { id: string; say: string; show?: Show; done_when: Record<string, unknown>; do?: Record<string, unknown>; cli?: string };
type Chapter = { id: string; title: string; steps: Step[] };
type GuideFile = { id: string; title: string; chapters: Chapter[] };
type AppSummary = {
	version: string;
	pages: { id: string; title: string; heading: string; hidden: boolean }[];
	workflows: Record<string, { title: string; stages: { id: string; module?: string }[] }>;
	experiments: Record<string, { workflow: string; versions: string[] }>;
	modules: { id: string; title: string }[];
	services: Record<string, string>;
};

const guide: GuideFile = JSON.parse(readFileSync(join(FIXTURE, "guide", `${GUIDE}.json`), "utf8"));
const app: AppSummary = JSON.parse(readFileSync(join(FIXTURE, "app.json"), "utf8"));
const STEPS = guide.chapters.flatMap((c) => c.steps.map((s) => ({ ...s, chapter: c.id })));
const EXAMPLES = Object.entries(app.workflows).filter(([, w]) => w.stages.length === 4).map(([id]) => id);
const STAGES = ["observe", "hypothesize", "act", "analyze"];

const ACTIVE_KEY = "lumid_guide_active_v1";
const RAIL = "[data-guide-rail]";
const POSITION = /^(Chapter [1-5] of 5 · step \d+ of \d+|All 5 chapters done)$/;

// Controls that are on their page whatever the account has done. Every other target depends on state
// (an app not yet installed, a run open, a verdict in), so "not on this page yet" is a fair answer there.
const MUST_RING = new Set(["workflow.run", "services.page", "experiments.tab", "claude_code.button", "workflow.canvas"]);

/** Where a target lives (lumid-auth-ui src/lib/guide.ts targetRoute). */
function targetRoute(s: Show): string | null {
	const a = encodeURIComponent(APP);
	const wf = s.workflow ? `?wf=${encodeURIComponent(s.workflow)}` : "";
	switch (s.target) {
		case "app.install": return "/studio/library/marketplace";
		case "app.credentials": return `/studio/a/${a}/manage`;
		case "experiments.tab": return "/studio/library/experiments";
		case "experiments.verdict":
		case "claude_code.button": return `/studio/apps/${a}`;
		case "workflow.run":
		case "workflow.canvas":
		case "workflow.stage":
		case "run.result":
		case "run.why": return `/studio/apps/${a}${wf}`;
		case "tokens.create": return "/studio/account/tokens";
		case "services.page": return "/studio/research-fleet/services";
		default: return null;
	}
}

// ── what the account looks like, read once ────────────────────────────────────

type Run = { run_id: string; workflow_slug: string; app?: string; state: string; duration_s?: number; git?: { ref?: string } };
type Probe = {
	installed: boolean;
	appStatus: string;
	pagesV02: boolean;    // ui/start.md renders from the installed copy (v0.2.28 keeps that one page)
	guideFile: boolean;   // Studio can read guide/lumid-101.yaml from the install (identity #363)
	progressApi: boolean; // /me/guides (identity #363)
	stagesApi: boolean;   // engine.stages on the workflow (identity #363)
	isOwner: boolean | null; // the account's install is its own copy (refs/resolve); null when unknown
	runs: Run[];
	progress: Record<string, { via: string }>;
	experiments: any[];
};

let session: Awaited<ReturnType<BrowserContext["storageState"]>> | null = null;
let probe: Probe | null = null;

// lum.id rate-limits a busy account (429) and a rolling service answers 5xx for a moment.
const TRANSIENT = (status: number) => status === 429 || status === 502 || status === 503 || status === 504;

async function api<T = any>(page: Page, method: "GET" | "PUT", url: string, data?: unknown) {
	for (let attempt = 0; ; attempt++) {
		const r = method === "GET" ? await page.request.get(url) : await page.request.put(url, { data });
		if (TRANSIENT(r.status()) && attempt < 4) {
			const wait = Number(r.headers()["retry-after"]) || 2 ** (attempt + 1);
			await page.waitForTimeout(Math.min(wait, 30) * 1_000);
			continue;
		}
		const body = await r.json().catch(() => ({}));
		return { status: r.status(), body: (body?.data ?? body) as T };
	}
}

async function readProbe(page: Page): Promise<Probe> {
	const a = encodeURIComponent(APP);
	// The probe decides what is "not deployed yet" (a 404, a missing field) and skips those tests. A rate limit or
	// an outage is not that: it fails the run instead of turning into dozens of quiet skips (12-20, 31 skipped on 429s).
	const got: Record<string, number> = {};
	const read = async (name: string, url: string) => { const r = await api(page, "GET", url); got[name] = r.status; return r; };
	const apps = await read("apps", "/api/v1/me/apps");
	const mine = (apps.body?.apps ?? apps.body ?? []).find?.((x: any) => x?.name === APP);
	const since = new Date(Date.now() - 30 * 86_400_000).toISOString();
	const runs = await read("runs", `/api/v1/me/runs?limit=500&since=${encodeURIComponent(since)}`);
	const ui = await read("ui", `/api/v1/me/apps/${a}/ui/start`);
	const file = await read("guide file", `/api/v1/me/apps/${a}/files?path=${encodeURIComponent(`guide/${GUIDE}.yaml`)}`);
	const prog = await read("progress", `/api/v1/me/guides/${a}/${GUIDE}`);
	const wf = await read("workflow", `/api/v1/me/workflows/${encodeURIComponent(`${APP}:solve_case`)}`);
	const exps = await read("experiments", `/api/v1/me/apps/${a}/experiments`);
	const ref = await read("refs", `/api/v1/me/refs/resolve?ref=${encodeURIComponent(`app:${APP}`)}`);
	const bad = Object.entries(got).filter(([, s]) => TRANSIENT(s) || s >= 500);
	if (bad.length) throw new Error(`lum.id was not answering while the spec read the account: ${bad.map(([n, s]) => `${n} ${s}`).join(", ")}`);
	return {
		installed: !!mine,
		appStatus: String(mine?.status ?? ""),
		pagesV02: ui.status === 200 && typeof ui.body?.markdown === "string" && ui.body.markdown.length > 0,
		guideFile: file.status === 200,
		progressApi: prog.status === 200 && typeof prog.body?.steps === "object",
		stagesApi: (wf.body?.definition?.engine?.stages ?? wf.body?.engine?.stages ?? []).length >= 4,
		isOwner: ref.status === 200 && typeof ref.body?.is_owner === "boolean" ? ref.body.is_owner : null,
		runs: ((runs.body?.runs ?? []) as Run[]).filter((r) => r.app === APP || r.run_id?.startsWith(`scheduled:${APP}:`)),
		progress: prog.status === 200 ? (prog.body?.steps ?? {}) : {},
		experiments: exps.body?.experiments ?? [],
	};
}

// /me/runs names a workflow "<app>:<id>" (onboarding:check_setup).
const succeeded = (wf: string) => (probe?.runs ?? []).filter((r) => (r.workflow_slug === wf || r.workflow_slug === `${APP}:${wf}`) && r.state === "succeeded");
const runTs = (r: Run) => r.run_id.split(":").pop() ?? "";

async function signIn(page: Page): Promise<void> {
	if (SESSION) {
		const host = new URL(process.env.BASE_URL || "https://lum.id").hostname;
		await page.context().addCookies([{ name: "lm_session", value: SESSION, domain: host,
			path: "/", httpOnly: true, secure: true, sameSite: "Lax" }]);
		await page.goto("/studio");
		return;
	}
	for (let attempt = 0; attempt < 3; attempt++) {
		await page.goto("/auth/login");
		if (await page.locator("#email").count().catch(() => 0)) break;
		await page.reload().catch(() => {});
	}
	await page.locator("#email").fill(EMAIL);
	await page.locator("#password").fill(PASSWORD);
	await page.getByRole("button", { name: /sign in/i }).click();
	await page.waitForURL(/\/auth\/redeem-invite|\/studio|\/dashboard|\/onboarding|\/account(\/|$)/, { timeout: 30_000 });
}

/** A fresh browser signed in as the test account. `guideOpen` starts it with the guide's rail open. */
async function newSession(browser: Browser, opts: { guideOpen?: boolean; width?: number; height?: number; dark?: boolean } = {}) {
	const ctx = await browser.newContext({
		storageState: session!,
		viewport: { width: opts.width ?? 1500, height: opts.height ?? 950 },
		colorScheme: opts.dark ? "dark" : "light",
	});
	if (opts.guideOpen) {
		await ctx.addInitScript(([key, app, g]) => {
			try {
				const old = JSON.parse(localStorage.getItem(key) || "null");
				localStorage.setItem(key, JSON.stringify({ ...(old && old.app === app ? old : {}), app, guide: g, open: true }));
				localStorage.setItem("studio_ws_chat_open", "0"); // the chat rail and the guide rail share the right edge
			} catch { /* storage blocked: the rail just doesn't open */ }
		}, [ACTIVE_KEY, APP, GUIDE] as const);
	}
	const page = await ctx.newPage();
	return { ctx, page };
}

/** Wait for the rail with its guide loaded, or skip: the rail ships with lumid-auth-ui #698. */
async function railReady(page: Page): Promise<void> {
	const rail = page.locator(RAIL).first();
	const there = await rail.waitFor({ state: "attached", timeout: 25_000 }).then(() => true, () => false);
	test.skip(!there, "The guide rail isn't on this Studio yet (lumid-auth-ui #698 not deployed)");
	if ((await rail.getAttribute("data-guide-rail")) === "sheet" && (await rail.getAttribute("data-open")) !== "1") {
		await page.getByRole("button", { name: "Open the guide" }).click();
	}
	await expect(page.locator("[data-guide-step]").first(), "the guide loads into the rail").toBeVisible({ timeout: 30_000 });
}

async function expandAllChapters(page: Page): Promise<void> {
	for (const c of guide.chapters) {
		const b = page.locator(`[data-guide-chapter="${c.id}"] > button`);
		if ((await b.getAttribute("aria-expanded")) !== "true") await b.click();
	}
}

/** Make the rail show one step's card. */
async function selectStep(page: Page, stepId: string): Promise<void> {
	const chapter = STEPS.find((s) => s.id === stepId)!.chapter;
	const b = page.locator(`[data-guide-chapter="${chapter}"] > button`);
	if ((await b.getAttribute("aria-expanded")) !== "true") await b.click();
	await page.locator(`[data-guide-item="${stepId}"]`).click();
	await expect(page.locator(`[data-guide-step="${stepId}"]`)).toBeVisible();
}

const stepDone = (page: Page, stepId: string) => page.locator(`[data-guide-step="${stepId}"]`).getAttribute("data-done");
const itemTicked = async (page: Page, stepId: string) => (await page.locator(`[data-guide-item="${stepId}"] .guide-tick`).count()) > 0;

/** Press "Show me" and report what happened: a ring round a control, or the "not on this page yet" note. */
async function showMe(page: Page, s: Show): Promise<{ rang: boolean; onAnchor: boolean; onStage: boolean; onWorkflow: boolean }> {
	await page.locator("[data-guide-show]").click();
	const ring = page.locator(`[data-guide-spotlight="${s.target}"] .guide-spot`);
	const missing = page.locator("[data-guide-missing]");
	// The ring can drop out for a moment: a Run button re-renders as its menu button once the workflow's schedule
	// loads, and the spotlight hides its ring while it finds the new one (lumid-ui REANCHOR_MS, 2.5 s). Reading
	// the ring once right then would call it "not on this page". Wait for an answer that holds: the note, or a
	// ring still there after the control has scrolled into view.
	const seen: { box: { x: number; y: number; width: number; height: number } | null } = { box: null };
	await expect.poll(async () => {
		if (await missing.isVisible()) return "missing";
		if (!(await ring.isVisible())) return "none";
		await page.waitForTimeout(1_200); // the control scrolls into view smoothly; the ring follows for ~1 s
		seen.box = await ring.boundingBox().catch(() => null);
		return seen.box ? "ring" : "none";
	}, { message: `Show me for ${s.target}${s.workflow ? ` (${s.workflow})` : ""} put up neither a ring nor "not on this page"`, timeout: 12_000, intervals: [250] })
		.not.toBe("none");
	const box = seen.box;
	if (!box) return { rang: false, onAnchor: false, onStage: false, onWorkflow: false };
	const cx = box.x + box.width / 2;
	const cy = box.y + box.height / 2;
	const hit = (sel: string) => page.evaluate(([q, x, y]) => Array.from(document.querySelectorAll(q)).some((el) => {
		const r = el.getBoundingClientRect();
		return r.width > 0 && r.height > 0 && x >= r.left - 8 && x <= r.right + 8 && y >= r.top - 8 && y <= r.bottom + 8;
	}), [sel, cx, cy] as const);
	const onAnchor = await hit(`[data-guide="${s.target}"]`);
	const onStage = s.stage ? await hit(`[data-guide="workflow.stage"][data-guide-stage="${s.stage}"]`) : false;
	// Anchors that belong to one workflow say which (data-guide-workflow, lumid-auth-ui #698 5f7e4aa8).
	const onWorkflow = s.workflow ? await hit(`[data-guide="${s.target}"][data-guide-workflow="${s.workflow}"]`) : false;
	return { rang: true, onAnchor, onStage, onWorkflow };
}

async function closeSpotlight(page: Page): Promise<void> {
	await page.keyboard.press("Escape");
	await expect(page.locator("[data-guide-spotlight]"), "Esc closes the spotlight").toHaveCount(0);
}

const noHorizontalScroll = (page: Page) =>
	page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

// ── the spec ───────────────────────────────────────────────────────────────────

// Not serial: one failure shouldn't hide the findings after it.
test.describe("36 — the onboarding tutorial in Studio", () => {
	test.beforeAll(async ({ browser }, testInfo) => {
		if (!ENABLED || testInfo.project.name !== "chromium") return;
		if (!CAN_SIGN_IN) return;
		testInfo.setTimeout(120_000);
		const ctx = await browser.newContext();
		const page = await ctx.newPage();
		await signIn(page);
		const me = await api(page, "GET", "/api/v1/user");
		const role = String(me.body?.role ?? "");
		const email = String(me.body?.email ?? "").toLowerCase();
		const sub = String(me.body?.id ?? me.body?.sub ?? "");
		if (role === "admin" || role === "super_admin" || email === "admin@lum.id") {
			await ctx.close();
			throw new Error("spec 36 runs as the tutorial's test account, never an admin account");
		}
		if (EXPECT_SUB && sub !== EXPECT_SUB) {
			await ctx.close();
			throw new Error("signed in as a different account than E2E_ONB_SUB names");
		}
		probe = await readProbe(page);
		session = await ctx.storageState();
		await ctx.close();
	});

	test.beforeEach(async ({}, testInfo) => {
		test.skip(!ENABLED, "ONB_E2E=1 to run the onboarding tutorial spec");
		test.skip(testInfo.project.name !== "chromium", "one browser is enough for a tour of the UI");
		test.skip(!CAN_SIGN_IN, "E2E_ONB_SESSION, or E2E_ONB_EMAIL / E2E_ONB_PASSWORD (or E2E_CC_EMAIL / E2E_CC_PASSWORD), not set");
		expect(session, "signed in during beforeAll").not.toBeNull();
	});

	// ── 1. the wizard starts the guide ─────────────────────────────────────────
	test("the wizard's Learn Lumid card starts the guide and the rail opens", async ({ browser }) => {
		test.setTimeout(5 * 60_000);
		test.skip(!probe!.installed && !LIVE_RUNS, "The app isn't installed for this account and the card would install it: ONB_LIVE_RUNS=1 allows that");
		const { ctx, page } = await newSession(browser);
		await gotoRedirect(page, "/onboarding/domain");
		const card = page.locator('[data-domain="learn"]');
		const there = await card.waitFor({ timeout: 20_000 }).then(() => true, () => false);
		test.skip(!there, "No Learn Lumid card on the wizard (lumid-auth-ui #698 not deployed)");
		await expect(card).toContainText(/Learn Lumid/);
		await expect(card).toContainText(/Start the guide|Resume guide/);

		await card.click();
		await page.waitForURL(new RegExp(`/studio/apps/${APP}(\\b|/|\\?|$)`), { timeout: 180_000 });
		await railReady(page);
		await expect(page.locator('[data-guide-rail="docked"]')).toBeVisible();
		await expect(page.locator("[data-guide-position]")).toHaveText(POSITION);
		await expect(page.locator("[data-guide-chapter]")).toHaveCount(guide.chapters.length);
		// The tutorial app has no keys to ask for: no credentials dialog on the way in.
		await expect(page.getByRole("dialog")).toHaveCount(0);

		// The rail stays open across a reload: the active guide is remembered.
		await page.reload();
		await expect(page.locator('[data-guide-rail="docked"]')).toBeVisible({ timeout: 25_000 });
		// On a fresh account the card just installed the app: the probe beforeAll read says it isn't, and every later
		// test (ticks, Show me, own copy) would judge the page against that. Read it again.
		if (!probe!.installed) probe = await readProbe(page);
		await ctx.close();
	});

	// ── 2. "Show me" rings a visible control, for every step that has one ────────
	test("each step's Show me rings its control", async ({ browser }) => {
		test.setTimeout(10 * 60_000);
		test.skip(!probe!.installed, "The app isn't installed for this account");
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);

		for (const s of STEPS) {
			if (!s.show?.target) continue; // a page-only show rings nothing: its own test below
			const route = targetRoute(s.show);
			if (route) await gotoRedirect(page, route);
			await expect(page.locator(RAIL).first()).toBeVisible({ timeout: 25_000 });
			await selectStep(page, s.id);
			const got = await showMe(page, s.show);
			const what = `step "${s.id}" (${s.show.target})`;
			if (!got.rang) {
				expect.soft(MUST_RING.has(s.show.target), `${what}: said "not on this page yet" for a control that is always there`).toBe(false);
				test.info().annotations.push({ type: "not on screen", description: `${what}: nothing to ring for this account yet` });
				continue;
			}
			expect.soft(got.onAnchor, `${what}: the ring sits on the control`).toBe(true);
			// #698 5f7e4aa8: stage nodes carry their stage id, and workflow controls their workflow's id.
			if (s.show.stage) expect.soft(got.onStage, `${what}: the ring sits on the ${s.show.stage} stage`).toBe(true);
			if (s.show.workflow && s.show.target !== "workflow.stage") {
				expect.soft(got.onWorkflow, `${what}: the ring sits on ${s.show.workflow}'s control`).toBe(true);
			}
			await closeSpotlight(page);
		}
		await ctx.close();
	});

	test("a step that points at a page links to it instead of ringing something", async ({ browser }) => {
		// read-idea: show {page: idea}. It used to ring the Resume guide button, which isn't drawn while the rail is open.
		const pageOnly = STEPS.filter((x) => x.show && !x.show.target && x.show.page);
		expect(pageOnly.map((x) => x.id), "the guide has page-only steps").toContain("read-idea");
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		for (const s of pageOnly) {
			await selectStep(page, s.id);
			const card = page.locator(`[data-guide-step="${s.id}"]`);
			await expect(card.locator("[data-guide-show]"), `${s.id}: no Show me, there is no control to ring`).toHaveCount(0);
			const link = card.getByRole("link", { name: "Read more on the app's page" });
			await expect(link).toHaveAttribute("href", `/studio/a/${encodeURIComponent(APP)}/${s.show!.page}`);
		}
		if (probe!.pagesV02) {
			const s = pageOnly[0];
			await page.locator(`[data-guide-step="${s.id}"]`).getByRole("link", { name: "Read more on the app's page" }).click();
			const heading = app.pages.find((p) => p.id === s.show!.page)!.heading;
			// Studio lifts an app page's title into the page header, outside <main>.
			await expect(page.getByRole("heading", { name: heading }).first()).toBeVisible({ timeout: 30_000 });
		}
		await ctx.close();
	});

	test("Show me for a workflow's Run rings that workflow, not the one open", async ({ browser }) => {
		// Fixed in lumid-auth-ui #698 5f7e4aa8 (scoped Show me): it used to ring whichever Run button was on screen.
		test.skip(!probe!.installed, "The app isn't installed for this account");
		const s = STEPS.find((x) => x.id === "run-case")!;
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}?wf=check_setup`);
		await railReady(page);
		await selectStep(page, s.id);
		const got = await showMe(page, s.show!);
		expect(got.rang).toBe(true);
		expect(got.onWorkflow, "the ring sits on solve_case's Run").toBe(true);
		// The ringed Run control says which workflow it runs (data-guide-workflow); the open panel's own Run is another.
		await expect(page.locator('[data-guide="workflow.run"][data-guide-workflow="solve_case"]:visible').first()).toBeVisible();
		await ctx.close();
	});

	// ── own-copy from Studio: "Make my own copy" asks first ─────────────────────
	test("Make my own copy asks before it copies anything", async ({ browser }) => {
		test.setTimeout(6 * 60_000);
		test.skip(!probe!.installed, "The app isn't installed for this account");
		test.skip(probe!.isOwner !== false, probe!.isOwner
			? "This account owns its install: Make my own copy is only shown to someone who doesn't"
			: "Couldn't tell whether this account owns its install (refs/resolve)");
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		// Without ONB_LIVE_FORK nothing may be copied, whatever the page does: the fork call is blocked outright.
		const forkCalls: string[] = [];
		await page.route("**/api/v1/me/apps/*/fork", (route) => {
			forkCalls.push(route.request().method());
			return LIVE_FORK ? route.continue() : route.abort();
		});
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		const control = page.locator('[data-guide="app.fork"]').first();
		const there = await control.waitFor({ timeout: 20_000 }).then(() => true, () => false);
		test.skip(!there, "No Make my own copy control (anchor app.fork) on the app page yet (lumid-auth-ui #698)");

		const step = STEPS.find((x) => x.id === "own-copy")!;
		await selectStep(page, step.id);
		const got = await showMe(page, step.show!);
		expect(got.rang && got.onAnchor, "own-copy's Show me rings Make my own copy").toBe(true);
		await closeSpotlight(page);

		const dialog = page.getByRole("dialog").or(page.getByRole("alertdialog")).first();
		const dismiss = async () => {   // never the confirm button
			await page.keyboard.press("Escape");
			if (await dialog.isVisible().catch(() => false)) {
				await dialog.getByRole("button", { name: /^(cancel|not now|close)$/i }).first().click();
			}
			await expect(dialog, "the pop-up closes without copying").toBeHidden();
		};

		// The control and the rail's "Do it for me" both open the same confirm, and neither copies anything yet.
		await control.click();
		await expect(dialog, "a confirm pop-up comes first").toBeVisible({ timeout: 10_000 });
		expect(forkCalls, "opening the pop-up copies nothing").toEqual([]);
		await dismiss();
		await selectStep(page, step.id);
		await page.locator(`[data-guide-step="${step.id}"] [data-guide-do]`).click();
		await expect(dialog, "Do it for me opens the same confirm").toBeVisible({ timeout: 10_000 });
		expect(forkCalls).toEqual([]);

		const resolve = () => api(page, "GET", `/api/v1/me/refs/resolve?ref=${encodeURIComponent(`app:${APP}`)}`);
		if (!LIVE_FORK) {
			await dismiss();
			expect(forkCalls, "nothing was copied").toEqual([]);
			expect((await resolve()).body?.is_owner, "still the publisher's copy").toBe(false);
		} else {
			// The one press that copies: the pop-up's button that isn't Cancel.
			await dialog.getByRole("button").filter({ hasNotText: /cancel|not now|close/i }).last().click();
			await expect.poll(async () => (await resolve()).body?.is_owner, { timeout: 4 * 60_000, intervals: [5_000] })
				.toBe(true);
			expect(forkCalls).toEqual(["POST"]);
			probe!.isOwner = true;
		}
		await ctx.close();
	});

	// ── the Claude Code commands: two blocks ────────────────────────────────────
	test("the Claude Code commands come as two steps: set up this computer, then open the app", async ({ browser }) => {
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		await selectStep(page, "claude-code-machine");
		await page.locator("[data-guide-cc]").click();
		const steps = page.locator("[data-cc-step]");
		await expect(steps).toHaveCount(2, { timeout: 15_000 });
		await expect(page.locator('[data-cc-step="1"]')).toContainText("Set up this computer (once)");
		// Block 2 only: block 1 carries a token right after one is made, and this test never makes one.
		const open = page.locator('[data-cc-step="2"] [data-testid="cc-command-block"]');
		await expect(open).toHaveCount(1);
		const text = await open.innerText();
		expect(text).toMatch(new RegExp(`git clone -q https://xp\\.io/\\S+/${APP}`));
		expect(text).toMatch(/git (switch|switch --detach) /);
		expect(text).toMatch(new RegExp(`claude "/mcp__lumid__open app:${APP}`));
		await ctx.close();
	});

	// ── 3. ticks come from live state ───────────────────────────────────────────
	test("ticks show what the account has done", async ({ browser }) => {
		test.setTimeout(8 * 60_000);
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		await expandAllChapters(page);

		const ready = probe!.installed && !/installing|failed/.test(probe!.appStatus);
		expect.soft(await itemTicked(page, "install"), "install is ticked iff the app is installed").toBe(ready);
		for (const s of STEPS) {
			const wf = s.done_when.run_succeeded;
			if (typeof wf === "string") {
				expect.soft(await itemTicked(page, s.id), `${s.id} is ticked iff a ${wf} run succeeded`).toBe(succeeded(wf).length > 0);
			}
			if (s.done_when.manual && probe!.progressApi) {
				expect.soft(await itemTicked(page, s.id), `${s.id} is ticked iff it is stored as done`).toBe(!!probe!.progress[s.id]);
			}
		}
		await expect(page.locator("[data-guide-position]")).toHaveText(POSITION);

		// A run started from the rail ticks its step when it succeeds.
		if (LIVE_RUNS && succeeded("check_setup").length === 0) {
			await selectStep(page, "check-setup");
			await page.locator("[data-guide-do]").click();
			await expect(page.locator('[data-guide-step="check-setup"]'), "check-setup ticks itself once its run succeeds")
				.toHaveAttribute("data-done", "1", { timeout: 6 * 60_000 });
		}
		await ctx.close();
	});

	test("a step Studio works out as done is saved to the account (via auto)", async ({ browser }) => {
		// Finding 8: ticks the rail derives from live state (installed, a run that succeeded) are never stored, so
		// Claude Code's tutorial (guide_get reads stored progress) starts at a step Studio already shows as done.
		test.skip(!probe!.progressApi, "lum.id doesn't store guide progress yet (lumid-identity #363 not deployed)");
		const ready = probe!.installed && !/installing|failed/.test(probe!.appStatus);
		const derived = STEPS.filter((s) => {
			const wf = s.done_when.run_succeeded;
			return (s.done_when.installed && ready) || (typeof wf === "string" && succeeded(wf).length > 0);
		}).map((s) => s.id).filter((id) => !probe!.progress[id]);
		test.skip(!derived.length, "Nothing Studio works out as done is unsaved for this account");
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		await expandAllChapters(page);
		expect(await itemTicked(page, derived[0]), `${derived[0]} shows as done`).toBe(true);
		const stored = async () => (await api(page, "GET", `/api/v1/me/guides/${encodeURIComponent(APP)}/${GUIDE}`)).body?.steps ?? {};
		await expect.poll(async () => Object.keys(await stored()), { timeout: 15_000 }).toEqual(expect.arrayContaining(derived));
		expect((await stored())[derived[0]]?.via).toBe("auto");
		await ctx.close();
	});

	// ── 4. a tick survives a reload and shows in a second browser ───────────────
	test("I did it survives a reload and shows in a second browser", async ({ browser }) => {
		const manual = STEPS.filter((s) => s.done_when.manual).map((s) => s.id);
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		await expandAllChapters(page);
		let pick = "";
		for (const id of manual) if (!(await itemTicked(page, id))) { pick = id; break; }
		test.skip(!pick, "Every step you tick yourself is already done for this account");

		const store = await page.locator("[data-guide-store]").getAttribute("data-guide-store");
		let other: { ctx: BrowserContext; page: Page } | null = null;
		try {
			await selectStep(page, pick);
			await page.locator("[data-guide-did]").click();
			await expect(page.locator(`[data-guide-step="${pick}"]`)).toHaveAttribute("data-done", "1");

			await page.reload();
			await railReady(page);
			await selectStep(page, pick);
			await expect(page.locator(`[data-guide-step="${pick}"]`), "the tick survives a reload").toHaveAttribute("data-done", "1");

			other = await newSession(browser, { guideOpen: true });
			await gotoRedirect(other.page, `/studio/apps/${APP}`);
			await railReady(other.page);
			await selectStep(other.page, pick);
			const seen = await stepDone(other.page, pick);
			if (store === "account") {
				expect(seen, "progress saved to the account shows in a second browser").toBe("1");
			} else {
				test.info().annotations.push({ type: "device store", description: "progress is kept per device here (lumid-identity #363 not deployed): a second browser starts fresh" });
				expect(seen).toBe("0");
			}
		} finally {
			// Take the tick back so the account is as it was.
			await other?.ctx.close();
			await selectStep(page, pick).catch(() => {});
			const undo = page.locator(`[data-guide-step="${pick}"]`).getByRole("button", { name: "Undo" });
			if (await undo.isVisible().catch(() => false)) {
				await undo.click();
				await expect(page.locator(`[data-guide-step="${pick}"]`)).toHaveAttribute("data-done", "0");
			}
			await ctx.close();
		}
	});

	// ── a tick made in Claude Code shows up in the open rail ────────────────────
	const cliStep = () => STEPS.find((s) => s.done_when.manual && !probe!.progress[s.id])?.id ?? "";
	const tickVia = (page: Page, step: string, done: boolean) =>
		api(page, "PUT", `/api/v1/me/guides/${encodeURIComponent(APP)}/${GUIDE}/steps/${step}`, { done, via: "cli" });

	test("a tick from Claude Code shows in the open rail within seconds", async ({ browser }) => {
		test.skip(!probe!.progressApi, "lum.id doesn't store guide progress yet (lumid-identity #363 not deployed)");
		const step = cliStep();
		test.skip(!step, "Every step you tick yourself is already done for this account");
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		await selectStep(page, step);
		await expect(page.locator(`[data-guide-step="${step}"]`)).toHaveAttribute("data-done", "0");
		try {
			// What guide_define does: the same PUT, marked as Claude Code's.
			expect((await tickVia(page, step, true)).status).toBe(200);
			await expect(page.locator(`[data-guide-step="${step}"]`), "the rail ticks it without a reload").toHaveAttribute("data-done", "1", { timeout: 5_000 });
			await page.reload();
			await railReady(page);
			await selectStep(page, step);
			await expect(page.locator(`[data-guide-step="${step}"]`)).toContainText("Done: done in Claude Code");
		} finally {
			await tickVia(page, step, false).catch(() => {});
			await ctx.close();
		}
	});

	test("a live Claude Code tick says it came from Claude Code", async ({ browser }) => {
		test.skip(!probe!.progressApi, "lum.id doesn't store guide progress yet (lumid-identity #363 not deployed)");
		const step = cliStep();
		test.skip(!step, "Every step you tick yourself is already done for this account");
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		await selectStep(page, step);
		try {
			expect((await tickVia(page, step, true)).status).toBe(200);
			await expect(page.locator(`[data-guide-step="${step}"]`)).toHaveAttribute("data-done", "1", { timeout: 5_000 });
			await expect(page.locator(`[data-guide-step="${step}"]`)).toContainText("Done: done in Claude Code", { timeout: 2_000 });
		} finally {
			await tickVia(page, step, false).catch(() => {});
			await ctx.close();
		}
	});

	// ── 5. phone width: a bottom sheet ──────────────────────────────────────────
	test("at phone width the guide is a bottom sheet", async ({ browser }) => {
		const { ctx, page } = await newSession(browser, { guideOpen: true, width: 390, height: 844 });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		const sheet = page.locator('[data-guide-rail="sheet"]');
		const there = await page.locator(RAIL).first().waitFor({ state: "attached", timeout: 25_000 }).then(() => true, () => false);
		test.skip(!there, "The guide rail isn't on this Studio yet (lumid-auth-ui #698 not deployed)");
		await expect(sheet).toBeVisible();
		await expect(page.locator('[data-guide-rail="docked"]')).toHaveCount(0);
		await expect(sheet).toHaveAttribute("data-open", "0");
		const box = (await sheet.boundingBox())!;
		expect(Math.round(box.width), "the sheet spans the screen").toBe(390);
		expect(Math.round(box.y + box.height), "the sheet sits on the bottom edge").toBe(844);

		await page.getByRole("button", { name: "Open the guide" }).click();
		await expect(sheet).toHaveAttribute("data-open", "1");
		await expect(page.locator("[data-guide-step]").first()).toBeVisible({ timeout: 30_000 });
		expect((await sheet.boundingBox())!.height, "an open sheet leaves some of the page in view").toBeLessThan(844 * 0.8);
		expect(await noHorizontalScroll(page), "no sideways scrolling").toBe(true);

		// Show me folds the sheet so the ringed control can be seen.
		await selectStep(page, "services");
		await page.locator("[data-guide-show]").click();
		await expect(sheet).toHaveAttribute("data-open", "0");
		await ctx.close();
	});

	// ── 6. every app page renders cleanly ───────────────────────────────────────
	for (const p of app.pages) {
		for (const width of [390, 1500]) {
			for (const dark of [false, true]) {
				test(`page "${p.title}" at ${width} px, ${dark ? "dark" : "light"}`, async ({ browser }) => {
					test.skip(!probe!.pagesV02, "The app's v0.2 pages aren't installed for this account");
					const { ctx, page } = await newSession(browser, { width, height: width < 500 ? 844 : 950, dark });
					await gotoRedirect(page, `/studio/a/${encodeURIComponent(APP)}/${p.id}`);
					const main = page.locator("main").first();
					// Studio lifts an app page's title into the page header, outside <main>. On a phone the app's page tabs
					// take that row and the title shrinks away; the selected tab is what names the page there.
					if (width < 500 && p.hidden) {
						// A hidden page has no tab, and on a phone the tabs leave its title no room: it is in the header, unseen.
						await expect(page.getByRole("heading", { name: p.heading }).first(), "the page's heading").toBeAttached({ timeout: 30_000 });
					} else if (width < 500) {
						const tab = page.getByRole("navigation", { name: "This app's pages" }).getByRole("link", { name: p.title, exact: true });
						await expect(tab, "the page's tab names it at phone width").toBeVisible({ timeout: 30_000 });
					} else {
						await expect(page.getByRole("heading", { name: p.heading }).first(), "the page's heading").toBeVisible({ timeout: 30_000 });
					}
					const text = await main.innerText();
					expect(text, "no raw HTML comment on the page").not.toContain("<!--");
					expect(text, "no raw HTML comment on the page").not.toContain("-->");
					expect(text, "no raw markdown heading marks").not.toMatch(/^#{1,6} /m);
					expect(text, "no raw code fences").not.toContain("```");
					if (width < 500) expect(await noHorizontalScroll(page), "no sideways scrolling at phone width").toBe(true);
					await ctx.close();
				});
			}
		}
	}

	// ── 7. the example graphs: four stages, Analyze is a measurement ────────────
	for (const wf of EXAMPLES) {
		test(`example "${app.workflows[wf].title}" shows its four stages`, async ({ browser }) => {
			test.skip(!probe!.installed, "The app isn't installed for this account");
			test.skip(!probe!.stagesApi, "lum.id doesn't list a workflow's stages yet (lumid-identity #363 not deployed)");
			const { ctx, page } = await newSession(browser);
			await gotoRedirect(page, `/studio/apps/${APP}?wf=${wf}`);
			const canvas = page.locator('[data-guide="workflow.canvas"]').first();
			const there = await canvas.waitFor({ timeout: 30_000 }).then(() => true, () => false);
			test.skip(!there, "No workflow.canvas anchor on the workflow (lumid-auth-ui #698 not deployed)");
			const nodes = canvas.locator('[data-pick-kind="workflow-node"]');
			await expect(nodes.first()).toBeVisible({ timeout: 30_000 });
			const titles = (await nodes.evaluateAll((els) => els.map((e) => (e.getAttribute("title") || e.textContent || "").toLowerCase())));
			for (const st of STAGES) expect.soft(titles.some((t) => t.includes(st)), `a stage called ${st} (nodes: ${titles.join(", ")})`).toBe(true);
			const analyze = nodes.filter({ hasText: /analy[sz]e/i }).first();
			await expect(analyze, "the Analyze stage is drawn").toBeVisible();
			const marked = (await analyze.locator('[data-badge="measurement"]').count()) > 0 || /measur/i.test(await analyze.innerText());
			expect(marked, "Analyze is marked as a measurement").toBe(true);
			await ctx.close();
		});
	}

	// ── 8. a run: score, cost, time, why ────────────────────────────────────────
	test("a solve_case run shows its score, cost, time and a way to ask why", async ({ browser }) => {
		test.setTimeout(20 * 60_000);
		test.skip(!probe!.installed, "The app isn't installed for this account");
		const { ctx, page } = await newSession(browser, { guideOpen: LIVE_RUNS });
		if (succeeded("solve_case").length === 0) {
			test.skip(!LIVE_RUNS, "No finished solve_case run on this account: ONB_LIVE_RUNS=1 starts one");
			await gotoRedirect(page, `/studio/apps/${APP}`);
			await railReady(page);
			await selectStep(page, "run-case");
			await page.locator("[data-guide-do]").click();
			await expect(page.locator('[data-guide-step="run-case"]'), "run-case ticks itself once the run succeeds")
				.toHaveAttribute("data-done", "1", { timeout: 18 * 60_000 });
			probe = await readProbe(page);
		}
		const run = succeeded("solve_case")[0];
		expect(run, "a succeeded solve_case run").toBeTruthy();
		await gotoRedirect(page, `/studio/apps/${APP}/w/solve_case/r/${encodeURIComponent(runTs(run))}`);
		const result = page.locator('[data-guide="run.result"]');
		const there = await result.waitFor({ timeout: 30_000 }).then(() => true, () => false);
		test.skip(!there, "No run.result anchor on the run page (lumid-auth-ui #698 not deployed)");
		const card = result.getByRole("region", { name: "What this run did" });
		await expect(card).toBeVisible();
		expect((await card.innerText()).trim().length, "the run says what it did").toBeGreaterThan(10);
		await expect(card, "the score").toContainText(/score/i);
		await expect(card, "the score is a number").toContainText(/\d/);
		await expect(card.getByTestId("run-cost"), "what it cost").toContainText("What it cost:");
		await expect(page.getByText(/took \d+\s*(ms|s|m|h)/).first(), "how long it took").toBeVisible();
		await expect(page.locator('[data-guide="run.why"]').first(), "a way to ask about the run").toBeVisible();
		await ctx.close();
	});

	// ── 9. the Services page lists the app's grader ─────────────────────────────
	test("the Services page lists the tutorial's grader", async ({ browser }) => {
		// A non-admin app's own command service registers and serves only that app's workflows (lumid-identity #364),
		// so the grader is listed for whoever owns the copy: the account after chapter 4's own-copy step.
		test.skip(probe!.isOwner === false, "This account uses the publisher's copy of the app: the grader is listed once it makes its own copy (chapter 4, own-copy)");
		const { ctx, page } = await newSession(browser);
		await gotoRedirect(page, "/studio/research-fleet/services");
		const head = page.locator('[data-guide="services.page"]');
		const there = await head.waitFor({ timeout: 30_000 }).then(() => true, () => false);
		test.skip(!there, "No services.page anchor (lumid-auth-ui #698 not deployed)");
		await expect(page.locator("#svc-apps"), "the From apps list").toBeVisible({ timeout: 30_000 });
		const grader = app.modules.find((m) => m.id === "grade_case")!;
		const list = page.locator("section", { has: page.locator("#svc-apps") });
		await expect(list.getByText(new RegExp(`${grader.title}|${grader.id}`, "i")).first(), `"${grader.title}" is offered (needs lumid-identity #364)`).toBeVisible({ timeout: 30_000 });
		await ctx.close();
	});

	// ── 10. chapter 4: the experiment's verdict ─────────────────────────────────
	test("the evolve_case experiment shows its verdict", async ({ browser }) => {
		const exp = probe!.experiments.find((e: any) => e?.id === "evolve_case");
		test.skip(!exp, "No evolve_case experiment on this account's install");
		test.skip(!((exp.n_results ?? 0) > 0 || exp.verdict || exp.criteria_met), "evolve_case hasn't run yet on this account: no verdict to show");
		const { ctx, page } = await newSession(browser, { guideOpen: true });
		await gotoRedirect(page, `/studio/apps/${APP}`);
		await railReady(page);
		await selectStep(page, "read-verdict");
		const got = await showMe(page, STEPS.find((s) => s.id === "read-verdict")!.show!);
		expect(got.rang, "Show me finds the experiment's answer").toBe(true);
		const answer = page.locator('[data-guide="experiments.verdict"]:visible').first();
		await expect(answer).toHaveAttribute("aria-label", "The answer so far");
		await expect(answer.locator("[data-answer-lead]"), "the verdict in a sentence").not.toBeEmpty();
		await ctx.close();
	});
});

import { test, expect, type Page } from "@playwright/test";
import { loginAsAdmin } from "../fixtures/admin-session";

// Studio chat model routing, end to end in a real browser as the TEST account
// (e2e-admin@yao.lu, never an operator account — it owns its own chat sandbox).
//
// Two things shipped 2026-12-17 and are checked here against prod:
//   1. identity v0.5.652: a turn the user sent to Claude Code Sonnet that only
//      READS (names run_get, asks about workflows) must STAY on Sonnet. Before,
//      controlIntent re-routed it to deepseek-v4.1-flash, which queued for
//      7m49s with an empty UI.
//   2. lumid-ui v0.5.934: when identity DOES re-route (Search toggle), the chat
//      says so immediately: "Answered by X — switched from Y automatically".
//
// Prod rules this follows: prompts say "[e2e route test]" and forbid runs, and
// the first test compares /me/runs before and after.

const MODEL_KEY = "studio_chat_model_v1";
const MODE_KEY = "studio_chat_mode_v1";

async function openChat(page: Page, mode: "" | "search") {
	await page.addInitScript(([mk, mdk, m]) => {
		try {
			localStorage.setItem(mk, "claude-code-sonnet");
			if (m) localStorage.setItem(mdk, m);
			else localStorage.removeItem(mdk);
		} catch { /* storage blocked: the test will fail loudly below */ }
	}, [MODEL_KEY, MODE_KEY, mode] as const);
	await loginAsAdmin(page);
	// Login already lands on /studio for most roles; a second goto races that
	// redirect in Firefox ("interrupted by another navigation").
	await page.waitForLoadState("load");
	if (!/\/studio(\/|$|\?)/.test(page.url())) await page.goto("/studio");
	await expect(page.getByPlaceholder(/Ask anything/)).toBeVisible({ timeout: 20_000 });
}

async function runCount(page: Page): Promise<number | null> {
	const r = await page.request.get("/api/v1/me/runs");
	if (!r.ok()) return null;
	const j = await r.json().catch(() => null);
	const d = j?.data ?? j;
	const arr = Array.isArray(d) ? d : d?.runs ?? d?.items ?? null;
	return Array.isArray(arr) ? arr.length : null;
}

async function send(page: Page, text: string) {
	const box = page.getByPlaceholder(/Ask anything/);
	await box.fill(text);
	await box.press("Enter");
}

test.describe("@chat routing", () => {
	test.describe.configure({ mode: "serial", timeout: 240_000 });

	test("a read-only prompt stays on Sonnet: no re-route note, and it answers", async ({ page }) => {
		await openChat(page, "");
		const before = await runCount(page);
		const t0 = Date.now();
		await send(
			page,
			"[e2e route test] Do not start, queue or cancel any run. Using run_get, read my most recent runs " +
				"and say how many you can see. Then end your reply with the token made by joining ROUTE and OK with a hyphen.",
		);
		// Re-routing is decided before any text, so the note would appear within seconds.
		await page.waitForTimeout(8_000);
		await expect(page.locator('[data-testid="route-note"]')).toHaveCount(0);
		// Streaming ends: the Stop button goes away. Then the answer carries the token.
		await expect(page.getByLabel("Stop generating")).toBeHidden({ timeout: 200_000 });
		await expect(page.getByText(/ROUTE-OK/).first()).toBeVisible({ timeout: 10_000 });
		await expect(page.locator('[data-testid="route-note"]')).toHaveCount(0);
		console.log(`read-only turn finished in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
		const after = await runCount(page);
		console.log(`runs before=${before} after=${after}`);
		if (before !== null && after !== null) expect(after, "no run may be started").toBe(before);
	});

	test("the Search toggle re-routes and the chat says which model answers", async ({ page }) => {
		await openChat(page, "search");
		await send(page, "[e2e route test] Do not start any run. What is 2+2? Answer with one word.");
		const note = page.locator('[data-testid="route-note"]');
		await expect(note).toBeVisible({ timeout: 20_000 });
		await expect(note).toContainText(/Answered by/);
		await expect(note).toContainText(/automatically/);
		// The point of the line: it shows before the (possibly slow) answer.
		const stop = page.getByLabel("Stop generating");
		if (await stop.isVisible()) await stop.click();
	});
});

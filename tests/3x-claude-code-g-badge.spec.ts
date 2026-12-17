import { test, expect } from "@playwright/test";
import { APP, git, loginAsE2eUser, requireLive } from "../fixtures/cc-session";

// Gate 4 (G): with Studio open on the app, a `git push` from the driver updates the app's git badge and
// view within 3 s, with NO reload. Contract: xpcloud -> identity events -> SSE `app_git` (CLAUDE-CODE.md s8).
// Assumed UI hooks (owned by the G/E UI streams; adjust here if they differ):
//   [data-testid="app-git-badge"] carries data-sha (full head sha) and the short sha as text. It is absent until
//   the first app_git event of the session (then it appears with the pushed sha); the app header also
//   renders it in the top status strip, hence .first().

const BUDGET_MS = 3000;

test.describe("claude-code G: live git badge", () => {
	test.beforeEach(() => requireLive());

	test("badge shows a pushed commit within 3 s, no reload", async ({ page }) => {
		await loginAsE2eUser(page);
		await page.goto(`/studio/apps/${APP}`);
		// The UI draws the badge only once a push has been SEEN on the runs stream (no contract call returns the
		// head on load), so a freshly opened page has none yet; the first push makes it appear.
		const badge = page.getByTestId("app-git-badge").first();
		await expect(page.getByTestId("claude-code-button").first()).toBeVisible();
		const before = (await badge.count()) ? await badge.getAttribute("data-sha") : null;

		let navigations = 0;
		page.on("framenavigated", (f) => { if (f === page.mainFrame()) navigations++; });

		const g = git(["switch", "-q", "-c", `cc/g-${Date.now()}`]);
		expect(g.rc, g.out).toBe(0);
		expect(git(["commit", "-q", "--allow-empty", "-m", "g badge probe"]).rc).toBe(0);
		const sha = git(["rev-parse", "HEAD"]).out.trim();
		const branch = git(["branch", "--show-current"]).out.trim();
		expect(sha).not.toBe(before);

		// the badge follows the owner's main; a draft branch must show up in the app's refs list instead.
		// Push main (fast-forward of the probe) so the badge itself changes.
		expect(git(["switch", "-q", "main"]).rc).toBe(0);
		expect(git(["merge", "-q", "--ff-only", branch]).rc).toBe(0);
		const t0 = Date.now();
		const push = git(["push", "origin", "main"]);
		expect(push.rc, push.out).toBe(0);
		await expect(badge).toHaveAttribute("data-sha", sha, { timeout: BUDGET_MS });
		const dt = Date.now() - t0;
		console.log(`G badge updated ${dt} ms after push`);
		expect(dt).toBeLessThanOrEqual(BUDGET_MS);
		expect(navigations).toBe(0);
	});
});

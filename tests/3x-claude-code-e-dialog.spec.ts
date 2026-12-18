import { test, expect } from "@playwright/test";
import { writeFileSync } from "node:fs";
import { APP, WORK, loginAsE2eUser, requireLive } from "../fixtures/cc-session";

// Gate 6 (E): click "Claude Code" on a run in Studio, read the dialog's command blocks and hand them to the
// driver (cc/gate.sh executes them and asserts the clone lands on the run's commit).
// Assumed UI hooks: [data-testid="claude-code-button"], dialog role=dialog containing one
// [data-testid="cc-command-block"] per block (machine, app, object; the machine one is collapsed behind
// "Show these commands again" for an account that already has a token). Create token shows the token only
// inside the first block, once; it is never read: the driver already holds the e2e PAT.
// CC_E2E_RUN_PATH must be a run page (/studio/apps/<app>/w/<wf>/r/<runId>) so the object block pins a sha.

test.describe("claude-code E: button + command blocks", () => {
	test.beforeEach(() => requireLive());

	test("dialog shows the three command blocks for a run", async ({ page }) => {
		await loginAsE2eUser(page);
		const runPath = process.env.CC_E2E_RUN_PATH || `/studio/apps/${APP}/w/screen`;
		await page.goto(runPath);
		// the app's git badge carries its own button and comes first; a run page's is labelled
		const runBtn = page.getByTestId("claude-code-button").and(page.getByLabel(/this run in Claude Code/i));
		await (process.env.CC_E2E_RUN_PATH ? runBtn.first() : page.getByTestId("claude-code-button").first()).click();
		const dlg = page.getByRole("dialog");
		await expect(dlg).toBeVisible();
		await expect(dlg.getByTestId("cc-command-block").first()).toBeVisible({ timeout: 15_000 });
		// step 1 is collapsed when the account already has a Claude Code token
		const again = dlg.getByRole("button", { name: /show these commands again/i });
		if (await again.isVisible().catch(() => false)) await again.click();
		await expect(dlg.getByTestId("cc-command-block")).toHaveCount(3);
		const blocks = await dlg.getByTestId("cc-command-block").allInnerTexts();
		expect(blocks.length).toBeGreaterThanOrEqual(3);
		const joined = blocks.join("\n");
		expect(joined).toContain("claude mcp add");
		expect(joined).toMatch(/git clone https:\/\/xp\.io\//);
		expect(joined).toMatch(/git switch (--detach )?\S+/);
		expect(joined).toMatch(/claude (--resume|"\/mcp__lumid__open)/);
		// a run's button pins a sha; the driver compares HEAD with this
		const m = joined.match(/git switch --detach ([0-9a-f]{40})/);
		expect(m, "run dialog must pin a 40-hex sha").toBeTruthy();
		writeFileSync(`${WORK}/e-blocks.json`, JSON.stringify({ blocks, expect_sha: m![1], ref: process.env.CC_E2E_RUN_REF || "" }));
	});
});

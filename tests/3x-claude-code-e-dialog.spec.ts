import { test, expect } from "@playwright/test";
import { writeFileSync } from "node:fs";
import { APP, WORK, loginAsE2eUser, requireLive } from "../fixtures/cc-session";

// Gate 6 (E): click "Claude Code" on a run in Studio, read the dialog's command blocks and hand them to the
// driver (cc/gate.sh executes them and asserts the clone lands on the run's commit).
// Assumed UI hooks: [data-testid="claude-code-button"], dialog role=dialog containing one
// [data-testid="cc-command-block"] per block (machine, app, object), and [data-testid="cc-token"] only
// after "Create token" (shown once). The token is never read: the driver already holds the e2e PAT.

test.describe("claude-code E: button + command blocks", () => {
	test.beforeEach(() => requireLive());

	test("dialog shows the three command blocks for a run", async ({ page }) => {
		await loginAsE2eUser(page);
		const runPath = process.env.CC_E2E_RUN_PATH || `/studio/apps/${APP}/w/screen`;
		await page.goto(runPath);
		await page.getByTestId("claude-code-button").first().click();
		const dlg = page.getByRole("dialog");
		await expect(dlg).toBeVisible();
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

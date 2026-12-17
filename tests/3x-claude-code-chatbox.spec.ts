import { test, expect } from "@playwright/test";
import { writeFileSync } from "node:fs";
import { APP, WORK, loginAsE2eUser, requireLive } from "../fixtures/cc-session";

// Gate 7: start a Claude Code lane chat on the test app, click "Continue in terminal", hand the command
// blocks to the driver (it runs the git part and `claude --resume <session_id>`).
// Assumed UI hooks: chat input [data-testid="chat-input"], lane switch [data-testid="chat-lane-claude-code"],
// button name /continue in terminal/i opening a dialog with [data-testid="cc-command-block"].

test.describe("claude-code chatbox: Continue in terminal", () => {
	test.beforeEach(() => requireLive());

	test("lane chat offers the working copy + resume commands", async ({ page }) => {
		test.setTimeout(180_000);
		await loginAsE2eUser(page);
		await page.goto(`/studio/apps/${APP}`);
		await page.getByTestId("chat-lane-claude-code").click();
		const input = page.getByTestId("chat-input");
		await input.fill("Reply with the single word READY. Do not call any tool.");
		await input.press("Enter");
		await expect(page.getByText(/READY/).first()).toBeVisible({ timeout: 120_000 });
		await page.getByRole("button", { name: /continue in terminal/i }).click();
		const dlg = page.getByRole("dialog");
		await expect(dlg).toBeVisible();
		const blocks = await dlg.getByTestId("cc-command-block").allInnerTexts();
		const joined = blocks.join("\n");
		const br = joined.match(/git switch (cc\/[A-Za-z0-9_-]+)/);
		expect(br, "branch cc/<thread>").toBeTruthy();
		expect(joined).toMatch(/claude --resume [0-9a-f-]{8,}/);
		writeFileSync(`${WORK}/chat-blocks.json`, JSON.stringify({ blocks, expect_branch: br![1] }));
	});
});

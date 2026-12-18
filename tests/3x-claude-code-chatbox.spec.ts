import { test, expect } from "@playwright/test";
import { writeFileSync } from "node:fs";
import { APP, WORK, loginAsE2eUser, requireLive } from "../fixtures/cc-session";

// Gate 7: start a Claude Code lane chat on the test app, click "Continue in terminal", hand the command
// blocks to the driver (it runs the git part and `claude --resume <session_id>`).
// Real UI hooks (lumid-ui StudioChat): there is no lane switch, the lane is a MODEL pick:
// [data-testid="chat-model-picker"] opens a menu of [data-testid="chat-model-option"][data-model-id], and the
// ids starting "claude-code" are the Claude Code lane (CC_E2E_CHAT_MODEL pins one). The composer is
// [data-testid="chat-composer"] (Enter sends). Once the thread has messages, the chat header shows the
// "Continue this conversation in Claude Code" button ([data-testid="claude-code-button"], chat: ref), which
// opens a dialog with [data-testid="cc-command-block"] blocks.

test.describe("claude-code chatbox: Continue in terminal", () => {
	test.beforeEach(() => requireLive());

	test("lane chat offers the working copy + resume commands", async ({ page }) => {
		test.setTimeout(180_000);
		await loginAsE2eUser(page);
		await page.goto(`/studio/apps/${APP}`);
		await page.getByTestId("chat-model-picker").click();
		const want = process.env.CC_E2E_CHAT_MODEL;
		const opt = want
			? page.locator(`[data-testid="chat-model-option"][data-model-id="${want}"]`)
			: page.locator('[data-testid="chat-model-option"][data-model-id^="claude-code"]').first();
		await expect(opt, "no Claude Code lane model offered to this account").toBeVisible();
		await opt.click();
		const input = page.getByTestId("chat-composer");
		await input.fill("Reply with the single word READY. Do not call any tool.");
		await input.press("Enter");
		await expect(page.getByText(/READY/).first()).toBeVisible({ timeout: 120_000 });
		await page.getByRole("button", { name: /continue this conversation in claude code/i }).click();
		const dlg = page.getByRole("dialog");
		await expect(dlg).toBeVisible();
		// collapsed when the account already has a Claude Code token; the object block is what we need
		await expect(dlg.getByTestId("cc-command-block").first()).toBeVisible({ timeout: 15_000 });
		// the session id is saved a moment after the branch is pushed; the dialog asks again, so wait for the line
		await expect(dlg, "claude --resume line (the chat's session id)").toContainText(/claude --resume [0-9a-f-]{8,}/, { timeout: 30_000 });
		const blocks = await dlg.getByTestId("cc-command-block").allInnerTexts();
		const joined = blocks.join("\n");
		const br = joined.match(/git switch (cc\/[A-Za-z0-9_-]+)/);
		expect(br, "branch cc/<thread>").toBeTruthy();
		expect(joined).toMatch(/claude --resume [0-9a-f-]{8,}/);
		writeFileSync(`${WORK}/chat-blocks.json`, JSON.stringify({ blocks, expect_branch: br![1] }));
	});
});

import { test, expect, type Page } from "@playwright/test";
import { spawnSync } from "node:child_process";
import { mkdirSync } from "node:fs";

// Shared bits for tests/3x-claude-code-*.spec.ts. These specs only run under cc/gate.sh --live
// (CC_LIVE=1): the driver exports the work dir, the clone, and an isolated git HOME. Secrets arrive
// via env only (E2E_CC_EMAIL / E2E_CC_PASSWORD for the dedicated lumid-e2e-* account); nothing is logged.

export const live = process.env.CC_LIVE === "1";
export const APP = process.env.CC_E2E_APP || "";
export const WORK = process.env.CC_WORK || "";

export function requireLive(): void {
	test.skip(!live, "quarantined: runs under cc/gate.sh --live (CC_LIVE=1)");
	test.skip(!APP || !WORK, "CC_E2E_APP / CC_WORK not set (gate.sh exports them)");
	test.skip(!process.env.E2E_CC_EMAIL || !process.env.E2E_CC_PASSWORD, "E2E_CC_EMAIL / E2E_CC_PASSWORD not set");
	mkdirSync(WORK, { recursive: true });
}

export async function loginAsE2eUser(page: Page): Promise<void> {
	await page.goto("/auth/login");
	await page.getByLabel(/email/i).fill(process.env.E2E_CC_EMAIL!);
	await page.getByLabel(/password/i, { exact: false }).first().fill(process.env.E2E_CC_PASSWORD!);
	await page.getByRole("button", { name: /sign in/i }).click();
	await page.waitForURL(/\/dashboard|\/studio|\/account(\/|$)/, { timeout: 15_000 });
}

/** Plain git in the driver's clone, with the driver's isolated HOME (never the operator's). */
export function git(args: string[], cwd = process.env.CC_CLONE_DIR!): { rc: number; out: string } {
	const home = process.env.CC_GIT_HOME!;
	const p = spawnSync("git", args, {
		cwd, encoding: "utf8",
		env: { ...process.env, HOME: home, GIT_CONFIG_GLOBAL: `${home}/.gitconfig`, GIT_CONFIG_NOSYSTEM: "1", GIT_TERMINAL_PROMPT: "0",
			GIT_AUTHOR_NAME: "cc-gate", GIT_AUTHOR_EMAIL: "cc-gate@example.invalid",
			GIT_COMMITTER_NAME: "cc-gate", GIT_COMMITTER_EMAIL: "cc-gate@example.invalid" },
	});
	return { rc: p.status ?? 1, out: (p.stdout || "") + (p.stderr || "") };
}

export { expect };

import { test, expect, type APIRequestContext } from "@playwright/test";
import { loginAsAdmin } from "../fixtures/admin-session";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

// The chatbox as a control plane: can a person DISPATCH an experiment arm by
// asking, and does the answer reflect what actually happened?
//
// Two failures this catches, both real:
//   * identity's chat tool catalog does not reach claude-code providers, and
//     super_admin DEFAULTS to one — so the dispatch tool was unreachable from
//     the operator's own chatbox while working for everyone else;
//   * the tool used to write ~/.lumilake/jobs.jsonl on identity's pod, which
//     nothing drains. Three real user runs sat queued for a day while the chat
//     reported them queued.
//
// Model choice is explicit: the tool catalog only reaches HTTP /v1/messages
// providers, and controlIntent re-routes platform turns off claude-code. Both
// are asserted.

const CONSULTANT = "mbb-consultant";
const CHAT = "/api/v1/me/agent/chat";

function ownerToken(): string {
	// Owner PAT from the dev box. CI writes no ~/.lumid/admin.pat, so without
	// this guard the whole file crashed with ENOENT on every nightly.
	const p = join(homedir(), ".lumid", "admin.pat");
	test.skip(!existsSync(p), "quarantined: ~/.lumid/admin.pat not present (owner PAT)");
	return readFileSync(p, "utf8").trim();
}

let owner: APIRequestContext;
test.beforeAll(async ({ playwright, baseURL }) => {
	owner = await playwright.request.newContext({
		baseURL,
		extraHTTPHeaders: { Authorization: `Bearer ${ownerToken()}` },
		timeout: 180_000,
	});
});
// The dispatch tests really queue work: dispatch_experiment_arm on
// judge_panel_parity queues an mbb-consultant case_eval on admin, a batch of
// Claude-analyst answers. Nothing cancelled it, so every run of this file left one
// behind (found running on prod 2026-11-28). Cancel what the chat queued
// (Cancel stops queued AND running units since scheduler v0.4.137); best-effort.
async function cancelQueued(app: string, loop: string) {
	if (!owner) return;
	try {
		// The scheduler claims queued work asynchronously, so a unit can start
		// AFTER one cancel (seen on prod 2026-11-28). Cancel until the app's queue
		// shows nothing queued or running for this loop, for at most ~90 s.
		for (let i = 0; i < 6; i++) {
			const r = await owner.post(`/api/v1/me/agents/${app}/workflows/${loop}/cancel`, { data: {} });
			if (r.status() >= 300) console.warn(`cleanup: cancel ${app}/${loop} -> HTTP ${r.status()}`);
			await new Promise((res) => setTimeout(res, 15_000));
			const q = await owner.get(`/api/v1/me/apps/${app}/queue`);
			const reqs: any[] = (await q.json().catch(() => ({})))?.data?.progress?.requests ?? [];
			const live = reqs.filter((x) => x.loop === loop || x.loop === undefined)
				.filter((x) => x.state === "queued" || x.state === "running");
			if (!live.length) break;
		}
	} catch (e) {
		console.warn(`cleanup: cancel ${app}/${loop} failed: ${(e as Error).message}`);
	}
}
test.afterAll(async () => {
	test.setTimeout(240_000); // the cleanup below waits for the queue to drain
	for (const loop of ["case_eval", "interview"]) await cancelQueued("mbb-consultant", loop);
	await owner?.dispose();
});

async function ask(content: string, model?: string) {
	const res = await owner.post(CHAT, {
		data: {
			...(model ? { model } : {}),
			messages: [{ role: "user", content }],
			context: { app: CONSULTANT, page: "app-surface" },
		},
		timeout: 175_000,
	});
	expect(res.ok(), `chat HTTP ${res.status()}`).toBeTruthy();
	const d = (await res.json()).data ?? {};
	return {
		tools: (d.tool_calls ?? []).map((t: any) => t.name),
		calls: d.tool_calls ?? [],
		reply: String(d.content ?? d.reply ?? ""),
	};
}

test.describe("@chatbox experiment control plane", () => {
	test("the chatbox can READ an experiment's state", async () => {
		const r = await ask("List the experiments on this app and their versions. Use experiment_get.");
		// list_experiments became experiment_get (LumidOS B2); accept any of the names.
		expect(r.tools.some((t: string) => /(^|__)(list_experiments|experiment_get|study_get)$/.test(t))).toBeTruthy();
	});

	// The chat offers the canonical workflow_run (mode "queue", study +
	// experiment); dispatch_experiment_arm is hidden from the catalog but is what
	// that call resolves to, and the chat records the tool that RAN (identity
	// me_agent_canonical.go) — so the assertions below still name it.
	// dispatch_experiment_arm is no longer a chat tool (experiments run from the UI / workflow_run);
	// re-point this at the new run path before enabling.
	test.fixme("the chatbox DISPATCHES a declared arm", async () => {
		const r = await ask(
			"Queue one run of the panel_single experiment of the judge_panel_parity study on mbb-consultant, " +
			"with args case=Case_002_FemaleExecutives_PK20_v5 and q=Q1. Use workflow_run with mode queue.",
		);
		expect(r.tools, "the dispatch tool was never called").toContain("dispatch_experiment_arm");
		const call = r.calls.find((t: any) => t.name === "dispatch_experiment_arm");
		const out = call?.result ?? {};
		expect(out.error, `dispatch refused: ${out.error}`).toBeFalsy();
		expect(out.queued).toBeTruthy();
		expect(out.arm).toBe("panel_single");
		// It must queue through the intent transport — the only channel that
		// crosses from identity to the scheduler's volume.
		expect(String(out.intent_id ?? "")).toMatch(/^[0-9a-f-]{16,}$/);
	});

	// dispatch_experiment_arm is no longer a chat tool (experiments run from the UI / workflow_run);
	// re-point this at the new run path before enabling.
	test.fixme("an invented arm is refused BY NAME, not silently run as the baseline", async () => {
		const r = await ask(
			"Queue a run of the experiment called panel_of_seven in the judge_panel_parity study " +
			"on mbb-consultant. Use workflow_run with mode queue.",
		);
		const call = r.calls.find((t: any) => t.name === "dispatch_experiment_arm");
		if (call) {
			const err = String(call.result?.error ?? "");
			expect(err, "an undeclared arm was accepted").toMatch(/panel_of_seven/);
			// The refusal has to name the real arms so the user can correct it.
			expect(err).toMatch(/panel_single|panel_median3/);
		} else {
			// Equally acceptable: the model declined rather than inventing a call.
			expect(r.reply.toLowerCase()).toMatch(/not declared|no arm|panel_single|panel_median3/);
		}
	});

	// dispatch_experiment_arm is no longer a chat tool (experiments run from the UI / workflow_run);
	// re-point this at the new run path before enabling.
	test.fixme("a claude-code default still reaches the tool via controlIntent", async () => {
		// super_admin defaults to claude-code-sonnet, whose CLI toolset cannot
		// see the me_agent registry. controlIntent must re-route the turn.
		const r = await ask(
			"Run the panel_single arm of judge_panel_parity on mbb-consultant.",
			"claude-sonnet-4-6",
		);
		expect(
			r.tools.includes("dispatch_experiment_arm") || r.tools.includes("list_experiments"),
			`no experiment tool reached the model; reply: ${r.reply.slice(0, 160)}`,
		).toBeTruthy();
	});
});

test.describe("@chatbox is reachable from the app surface", () => {
	test("an app page mounts a chat entry point", async ({ page }) => {
		await loginAsAdmin(page);
		await page.goto(`/studio/a/${CONSULTANT}`);
		const chat = page.getByPlaceholder(/ask|message|chat/i)
			.or(page.getByRole("button", { name: /ask|chat/i })).first();
		await expect(chat).toBeVisible({ timeout: 25_000 });
	});
});

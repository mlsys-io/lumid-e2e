#!/usr/bin/env node
// CI plumbing for the nightly fresh-user jobs (scorecard row 10).
//
// Until 2026-09-28 those jobs could not run a single test: no OTP source, no
// invitation code. Every test SKIPPED and the job still concluded success. This
// script is the part of the fix that lives outside the specs:
//
//   mint-invite  <note> [max_uses]   mint a single-purpose invitation code (1-day
//                                    TTL) with E2E_ADMIN_PAT; export it masked as
//                                    E2E_INVITATION_CODE and E2E_MINTED_INVITE.
//   revoke-invite                    revoke $E2E_MINTED_INVITE (idempotent).
//   assert-ran   <results.json> [min_passed]
//                                    FAIL unless >= min_passed tests passed and
//                                    none were skipped. The conclusion is not
//                                    evidence; the counts are.
//   sweep        <email-prefix> [min_age_min]
//                                    delete role=user accounts whose email starts
//                                    with <prefix> and are older than min_age_min
//                                    (default 60) — what a crashed run leaves.
//
//   doc-reader                       create a throwaway role=user account with the
//                                    apps the docs name, and write its sign-in token
//                                    to $PAT_FILE (needs E2E_INVITATION_CODE).
//   drop-reader                      delete that account.
//
// The admin credential is E2E_ADMIN_PAT: an ADMIN (not super_admin) account's
// PAT. It is never printed. Nothing here needs cluster access.

import { appendFileSync, readFileSync, existsSync, writeFileSync } from "node:fs";

const BASE = process.env.BASE_URL || "https://lum.id";
const PAT = (process.env.E2E_ADMIN_PAT || "").trim();

function die(msg) {
	console.log(`::error::${msg}`);
	process.exit(1);
}

async function api(method, path, body) {
	if (!PAT) die("E2E_ADMIN_PAT is not set — the fresh-user jobs cannot mint an invite, read an OTP, or clean up");
	const r = await fetch(`${BASE}${path}`, {
		method,
		headers: { Authorization: `Bearer ${PAT}`, "Content-Type": "application/json" },
		body: body ? JSON.stringify(body) : undefined,
		signal: AbortSignal.timeout(20_000),
	});
	const text = await r.text();
	let json = null;
	try {
		json = JSON.parse(text);
	} catch {
		/* non-JSON error page */
	}
	return { status: r.status, ok: r.ok, json, text };
}

function exportEnv(name, value) {
	if (process.env.GITHUB_ENV) appendFileSync(process.env.GITHUB_ENV, `${name}=${value}\n`);
}

async function mintInvite(note, maxUses) {
	const r = await api("POST", "/api/v1/admin/invitation-codes", {
		count: 1,
		max_uses: Number(maxUses || 1),
		ttl_days: 1,
		note: note || "e2e",
	});
	const code = r.json?.data?.codes?.[0]?.code;
	if (!r.ok || !code) die(`invitation mint failed: HTTP ${r.status} ${r.text.slice(0, 200)}`);
	console.log(`::add-mask::${code}`);
	exportEnv("E2E_INVITATION_CODE", code);
	exportEnv("E2E_MINTED_INVITE", code);
	console.log(`minted 1 invitation code (max_uses=${maxUses || 1}, ttl 1 day, note "${note}")`);
}

async function revokeInvite() {
	const code = process.env.E2E_MINTED_INVITE;
	if (!code) return console.log("no minted invite to revoke");
	const r = await api("DELETE", `/api/v1/admin/invitation-codes/${encodeURIComponent(code)}`);
	console.log(`revoke minted invite: HTTP ${r.status}`);
}

function assertRan(file, minPassed) {
	const min = Number(minPassed || 1);
	if (!existsSync(file)) die(`${file} missing — Playwright never wrote results, so nothing ran`);
	const s = JSON.parse(readFileSync(file, "utf8")).stats || {};
	const passed = s.expected ?? 0;
	const skipped = s.skipped ?? 0;
	const failed = s.unexpected ?? 0;
	const flaky = s.flaky ?? 0;
	const line = `tests: ${passed} passed, ${failed} failed, ${flaky} flaky, ${skipped} skipped`;
	console.log(line);
	if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, `\n**${line}**\n`);
	if (skipped > 0) die(`${skipped} test(s) SKIPPED — a skipped journey is not a measured journey`);
	if (passed + flaky < min) die(`only ${passed + flaky} test(s) passed; need >= ${min}`);
}

async function sweep(prefix, minAgeMin) {
	if (!/^lumid-e2e-[a-z0-9-]+$/.test(prefix || "")) die(`refusing to sweep an unscoped prefix: "${prefix}"`);
	const cutoff = Date.now() - Number(minAgeMin || 60) * 60_000;
	const r = await api("GET", `/api/v1/admin/users?q=${encodeURIComponent(prefix)}&role=user&page_size=200`);
	if (!r.ok) die(`user search failed: HTTP ${r.status}`);
	const users = (r.json?.data?.users || []).filter(
		(u) =>
			String(u.email).toLowerCase().startsWith(prefix) &&
			u.role === "user" &&
			Date.parse(u.created_at) < cutoff,
	);
	let deleted = 0;
	for (const u of users) {
		const d = await api("DELETE", `/api/v1/admin/users/${u.id}`);
		if (d.ok) deleted++;
		else console.log(`::warning::could not delete ${u.email}: HTTP ${d.status}`);
	}
	console.log(`sweep ${prefix}*: ${deleted}/${users.length} stale account(s) deleted`);
}

// The apps the documentation checks open, by full name: a bare name installs nothing.
const DOC_APPS = ["quant-research", "mbb-consultant"];
const APP_OWNER = "a3f48236-ffe9-4fb9-9548-6e044d5cd9c7";
const pause = (ms) => new Promise((res) => setTimeout(res, ms));

/** One call as the new account (or as nobody). Never prints a request or a token. */
async function call(method, path, body, token) {
	const r = await fetch(`${BASE}${path}`, {
		method,
		headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
		body: body ? JSON.stringify(body) : undefined,
		signal: AbortSignal.timeout(30_000),
	});
	const json = await r.json().catch(() => null);
	return { ok: r.ok, status: r.status, data: json?.data };
}

// Only inside Actions, which swallows the line; anywhere else it would print the value.
const mask = (v) => process.env.GITHUB_ACTIONS && console.log(`::add-mask::${v}`);

async function docReader() {
	const file = process.env.PAT_FILE;
	const invite = process.env.E2E_INVITATION_CODE;
	if (!file || !invite) die("doc-reader needs PAT_FILE and E2E_INVITATION_CODE");
	const id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
	const email = `lumid-e2e-doc-${id}@yao.lu`;
	const password = `Doc-${crypto.randomUUID()}!`;
	mask(password);
	exportEnv("DOC_READER_EMAIL", email);

	const sent = await call("POST", "/api/v1/send-verification-code", { email });
	if (!sent.ok) die(`could not request a sign-up code: HTTP ${sent.status}`);
	let code = "";
	for (let i = 0; i < 30 && !code; i++) {
		const r = await api("GET", `/api/v1/admin/e2e/signup-otp?email=${encodeURIComponent(email)}`);
		if (!r.ok) die(`could not read the sign-up code: HTTP ${r.status}`);
		code = r.json?.data?.code || "";
		if (!code) await pause(1_000);
	}
	const reg = await call("POST", "/api/v1/register", {
		email, password, name: `e2e-doc-${id}`, verification_code: code, invitation_code: invite,
	});
	if (!reg.ok) die(`sign-up failed: HTTP ${reg.status}`);
	const login = await call("POST", "/api/v1/login", { email, password });
	const token = login.data?.token;
	if (!token) die(`sign-in failed: HTTP ${login.status}`);
	mask(token);

	for (const name of DOC_APPS) {
		const r = await call("POST", "/api/v1/me/apps", { slug: `${APP_OWNER}/${name}`, runtime: "local" }, token);
		if (!r.ok && r.status !== 409) die(`could not add ${name}: HTTP ${r.status}`);
	}
	let waiting = DOC_APPS;
	for (let i = 0; i < 60 && waiting.length; i++) {
		await pause(3_000);
		const r = await call("GET", "/api/v1/me/apps", null, token);
		const ready = new Set((r.data?.apps || []).filter((x) => x.status === "ready").map((x) => x.name));
		waiting = DOC_APPS.filter((n) => !ready.has(n));
	}
	if (waiting.length) die(`not ready after 3 minutes: ${waiting.join(", ")}`);
	// One strategy of its own: the docs name the actions on a strategy's row, and a new account has none.
	const name = `doc_reader_${id}`;
	const strategy = `strategy ${name} {\n  params { threshold: 0.6, size_lots: 1 }\n  when signal("mom_30m") > params.threshold {\n    buy params.size_lots lots @ mid\n  }\n}`;
	const sentIn = await call("POST", "/api/v1/me/agents/quant-research/workflows/send_strategy/run", { args: { name, strategy } }, token);
	if (!sentIn.ok) die(`could not deploy the reader's strategy: HTTP ${sentIn.status}`);
	let isThere = false;
	for (let i = 0; i < 36 && !isThere; i++) {
		await pause(5_000);
		const r = await call("GET", "/api/v1/me/strategies", null, token);
		isThere = (r.data?.strategies || []).some((x) => x.name === name && x.program_hash);
	}
	if (!isThere) die("the reader's strategy did not compile within 3 minutes");
	writeFileSync(file, token, { mode: 0o600 });
	console.log(`reader ${email} is ready with ${DOC_APPS.join(", ")}`);
}

async function dropReader() {
	const email = process.env.DOC_READER_EMAIL || "";
	if (!/^lumid-e2e-doc-[a-z0-9]+@yao\.lu$/.test(email)) return console.log("no reader account to delete");
	const r = await api("GET", `/api/v1/admin/users?q=${encodeURIComponent(email)}&role=user&page_size=5`);
	const u = (r.json?.data?.users || []).find((x) => String(x.email).toLowerCase() === email && x.role === "user");
	if (!u) return console.log("the reader account does not exist");
	const d = await api("DELETE", `/api/v1/admin/users/${u.id}`);
	console.log(d.ok ? "reader account deleted" : `::warning::could not delete ${email}: HTTP ${d.status}`);
}

const [cmd, a, b] = process.argv.slice(2);
switch (cmd) {
	case "mint-invite":
		await mintInvite(a, b);
		break;
	case "revoke-invite":
		await revokeInvite();
		break;
	case "assert-ran":
		assertRan(a, b);
		break;
	case "doc-reader":
		await docReader();
		break;
	case "drop-reader":
		await dropReader();
		break;
	case "sweep":
		await sweep(a, b);
		break;
	default:
		die(`unknown command: ${cmd}`);
}

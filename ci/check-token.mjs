// Stop at once, in plain words, when the reader's token is not accepted.
//
// Without this an expired token made every page blank, each check waited out its
// ceiling, and the job was cancelled at its time limit without naming the cause
// (every night from 2026-12-26).
export async function checkToken(token, base = process.env.BASE_URL || "https://lum.id") {
	let why = "the token file is empty";
	if (token) {
		for (let i = 0; i < 3; i++) {
			try {
				const r = await fetch(`${base}/api/v1/me/apps`, {
					headers: { Authorization: `Bearer ${token}` },
					signal: AbortSignal.timeout(20_000),
				});
				if (r.ok) return;
				why = `HTTP ${r.status}`;
				if (r.status === 401 || r.status === 403) break;
			} catch (e) {
				why = String(e);
			}
			await new Promise((res) => setTimeout(res, 3_000));
		}
	}
	console.log(`::error::the reader's token was not accepted (${why}); no page was checked`);
	process.exit(1);
}

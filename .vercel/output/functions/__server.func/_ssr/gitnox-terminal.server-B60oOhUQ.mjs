import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { randomUUID } from "node:crypto";
// node_modules/.nitro/vite/services/ssr/assets/gitnox-terminal.server-B60oOhUQ.js
function bag() {
	const g = globalThis;
	if (!g.__gitnoxSessions) g.__gitnoxSessions = {
		sessions: /* @__PURE__ */ new Map(),
		order: []
	};
	return g.__gitnoxSessions;
}
function absEnd(session) {
	return session.base + session.buf.length;
}
function notify(session) {
	const waiters = session.waiters.splice(0);
	for (const wake of waiters) wake();
}
function append(session, chunk) {
	if (!chunk.length) return;
	session.buf = session.buf.length ? Buffer.concat([session.buf, chunk]) : chunk;
	if (session.buf.length > 15e5) {
		const drop = session.buf.length - 4e5;
		session.base += drop;
		session.buf = session.buf.subarray(drop);
	}
	notify(session);
}
function killSession(session) {
	try {
		session.child.stdin.write(`${JSON.stringify({ op: "kill" })}\n`);
	} catch {}
	setTimeout(() => {
		try {
			session.child.kill("SIGKILL");
		} catch {}
	}, 400);
}
function startShell() {
	const store = bag();
	while (store.order.length >= 3) {
		const oldest = store.order.shift();
		if (!oldest) break;
		const session = store.sessions.get(oldest);
		store.sessions.delete(oldest);
		if (session && !session.exited) killSession(session);
	}
	const id = randomUUID();
	const child = spawn("python3", ["/workspace/scripts/gitnox-pty-bridge.py"], {
		cwd: "/workspace",
		stdio: [
			"pipe",
			"pipe",
			"pipe"
		],
		env: {
			...process.env,
			TERM: "xterm-256color",
			GITNOX_ROOT: "/workspace/gitnox",
			PYTHONPATH: ["/workspace/gitnox", process.env.PYTHONPATH || ""].filter(Boolean).join(":")
		}
	});
	const session = {
		id,
		child,
		buf: Buffer.alloc(0),
		base: 0,
		exited: false,
		waiters: []
	};
	const markExit = () => {
		if (session.exited) return;
		session.exited = true;
		notify(session);
	};
	createInterface({ input: child.stdout }).on("line", (line) => {
		try {
			const msg = JSON.parse(line);
			if (msg.t === "out" && msg.d) {
				append(session, Buffer.from(msg.d, "base64"));
				return;
			}
			if (msg.t === "exit") {
				markExit();
				return;
			}
		} catch {
			append(session, Buffer.from(`${line}\r\n`));
		}
	});
	child.stderr.on("data", (chunk) => {
		append(session, chunk);
	});
	child.on("error", (error) => {
		append(session, Buffer.from(`\r\nCould not start gitnox (${error.message}).\r\n`));
		markExit();
	});
	child.on("exit", () => {
		markExit();
	});
	store.sessions.set(id, session);
	store.order.push(id);
	return { sessionId: id };
}
function writeShell(sessionId, dataB64) {
	const session = bag().sessions.get(sessionId);
	if (!session || session.exited) return { ok: false };
	let raw;
	try {
		raw = Buffer.from(dataB64, "base64");
	} catch {
		return { ok: false };
	}
	if (!raw.length || raw.length > 2e5) return { ok: false };
	try {
		session.child.stdin.write(`${JSON.stringify({
			op: "in",
			d: raw.toString("base64")
		})}\n`);
	} catch {
		return { ok: false };
	}
	return { ok: true };
}
function resizeShell(sessionId, cols, rows) {
	const session = bag().sessions.get(sessionId);
	if (!session || session.exited) return { ok: false };
	const safeCols = Math.max(2, Math.min(Math.round(cols) || 80, 500));
	const safeRows = Math.max(2, Math.min(Math.round(rows) || 24, 400));
	try {
		session.child.stdin.write(`${JSON.stringify({
			op: "resize",
			cols: safeCols,
			rows: safeRows
		})}\n`);
	} catch {
		return { ok: false };
	}
	return { ok: true };
}
function readShell(sessionId, cursor, timeoutMs = 2800) {
	const session = bag().sessions.get(sessionId);
	if (!session) return Promise.resolve({
		sessionId,
		cursor,
		dataB64: "",
		exited: true,
		reset: false
	});
	const snapshot = () => {
		if (cursor < session.base) return {
			sessionId,
			cursor: absEnd(session),
			dataB64: session.buf.toString("base64"),
			exited: session.exited,
			reset: true
		};
		const start = Math.max(0, cursor - session.base);
		const slice = session.buf.subarray(start);
		return {
			sessionId,
			cursor: absEnd(session),
			dataB64: slice.length ? slice.toString("base64") : "",
			exited: session.exited,
			reset: false
		};
	};
	if (absEnd(session) > cursor || session.exited) return Promise.resolve(snapshot());
	return new Promise((resolve) => {
		const timer = setTimeout(() => {
			session.waiters = session.waiters.filter((waiter) => waiter !== wake);
			resolve(snapshot());
		}, timeoutMs);
		const wake = () => {
			clearTimeout(timer);
			resolve(snapshot());
		};
		session.waiters.push(wake);
	});
}
function killShell(sessionId) {
	const session = bag().sessions.get(sessionId);
	if (!session) return { ok: false };
	killSession(session);
	session.exited = true;
	notify(session);
	return { ok: true };
}
export { killShell, readShell, resizeShell, startShell, writeShell };

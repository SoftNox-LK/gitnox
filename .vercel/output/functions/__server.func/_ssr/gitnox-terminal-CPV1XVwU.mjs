import { n as TSS_SERVER_FUNCTION, t as createServerFn } from "./ssr.mjs";
// node_modules/.nitro/vite/services/ssr/assets/gitnox-terminal-CPV1XVwU.js
var createServerRpc = (serverFnMeta, splitImportFn) => {
	const url = "/_serverFn/" + serverFnMeta.id;
	return Object.assign(splitImportFn, {
		url,
		serverFnMeta,
		[TSS_SERVER_FUNCTION]: true
	});
};
var startShell_createServerFn_handler = createServerRpc({
	id: "deece9f8e98e22bb75448ada702d528b9de73033922e2b42f000045310d416b0",
	name: "startShell",
	filename: "src/lib/gitnox-terminal.ts"
}, (opts) => startShell.__executeServer(opts));
var startShell = createServerFn({ method: "POST" }).handler(startShell_createServerFn_handler, async () => {
	return (await import("./gitnox-terminal.server-B60oOhUQ.mjs")).startShell();
});
var writeShell_createServerFn_handler = createServerRpc({
	id: "5ee7ebb99773ca5620da57e53982f8a2e7ccba547c272f1f4b5786852daeadf4",
	name: "writeShell",
	filename: "src/lib/gitnox-terminal.ts"
}, (opts) => writeShell.__executeServer(opts));
var writeShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string" || typeof data.data !== "string") throw new Error("Invalid terminal input.");
	if (data.data.length > 4e5) throw new Error("Input too large.");
	return data;
}).handler(writeShell_createServerFn_handler, async ({ data }) => {
	return (await import("./gitnox-terminal.server-B60oOhUQ.mjs")).writeShell(data.sessionId, data.data);
});
var readShell_createServerFn_handler = createServerRpc({
	id: "58178837bda8f58cb6ed30cc3cb8212d82a38af1bbb506550fe2b2811fed24d1",
	name: "readShell",
	filename: "src/lib/gitnox-terminal.ts"
}, (opts) => readShell.__executeServer(opts));
var readShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string" || typeof data.cursor !== "number") throw new Error("Invalid terminal read.");
	if (!Number.isFinite(data.cursor) || data.cursor < 0) throw new Error("Invalid cursor.");
	return {
		sessionId: data.sessionId,
		cursor: data.cursor
	};
}).handler(readShell_createServerFn_handler, async ({ data }) => {
	return (await import("./gitnox-terminal.server-B60oOhUQ.mjs")).readShell(data.sessionId, data.cursor);
});
var resizeShell_createServerFn_handler = createServerRpc({
	id: "33d38b01deecbe14ed1ac79ad706c4e461dfed12def638f5969d6bb0b5e074d9",
	name: "resizeShell",
	filename: "src/lib/gitnox-terminal.ts"
}, (opts) => resizeShell.__executeServer(opts));
var resizeShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string") throw new Error("Invalid resize.");
	return {
		sessionId: data.sessionId,
		cols: Number(data.cols) || 80,
		rows: Number(data.rows) || 24
	};
}).handler(resizeShell_createServerFn_handler, async ({ data }) => {
	return (await import("./gitnox-terminal.server-B60oOhUQ.mjs")).resizeShell(data.sessionId, data.cols, data.rows);
});
var killShell_createServerFn_handler = createServerRpc({
	id: "b6870c763642f820ed2e34056160df20877aed65b5b463baacff4cc937f1cc08",
	name: "killShell",
	filename: "src/lib/gitnox-terminal.ts"
}, (opts) => killShell.__executeServer(opts));
var killShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string") throw new Error("Invalid session.");
	return data;
}).handler(killShell_createServerFn_handler, async ({ data }) => {
	return (await import("./gitnox-terminal.server-B60oOhUQ.mjs")).killShell(data.sessionId);
});
export { killShell_createServerFn_handler, readShell_createServerFn_handler, resizeShell_createServerFn_handler, startShell_createServerFn_handler, writeShell_createServerFn_handler };

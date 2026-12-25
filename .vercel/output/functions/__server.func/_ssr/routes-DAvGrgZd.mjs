import { r as __toESM } from "../_runtime.mjs";
import { i as KeyRound, n as SquareTerminal, r as ShieldCheck } from "../_libs/lucide-react.mjs";
import { d as require_jsx_runtime, f as require_react } from "../_libs/@tanstack/react-router+[...].mjs";
import { n as TSS_SERVER_FUNCTION, r as getServerFnById, t as createServerFn } from "./ssr.mjs";
// node_modules/.nitro/vite/services/ssr/assets/routes-DAvGrgZd.js
var import_react = /* @__PURE__ */ __toESM(require_react());
var import_jsx_runtime = require_jsx_runtime();
var createSsrRpc = (functionId) => {
	const url = "/_serverFn/" + functionId;
	const serverFnMeta = { id: functionId };
	const fn = async (...args) => {
		return (await getServerFnById(functionId, { origin: "server" }))(...args);
	};
	return Object.assign(fn, {
		url,
		serverFnMeta,
		[TSS_SERVER_FUNCTION]: true
	});
};
var startShell = createServerFn({ method: "POST" }).handler(createSsrRpc("deece9f8e98e22bb75448ada702d528b9de73033922e2b42f000045310d416b0"));
var writeShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string" || typeof data.data !== "string") throw new Error("Invalid terminal input.");
	if (data.data.length > 4e5) throw new Error("Input too large.");
	return data;
}).handler(createSsrRpc("5ee7ebb99773ca5620da57e53982f8a2e7ccba547c272f1f4b5786852daeadf4"));
var readShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string" || typeof data.cursor !== "number") throw new Error("Invalid terminal read.");
	if (!Number.isFinite(data.cursor) || data.cursor < 0) throw new Error("Invalid cursor.");
	return {
		sessionId: data.sessionId,
		cursor: data.cursor
	};
}).handler(createSsrRpc("58178837bda8f58cb6ed30cc3cb8212d82a38af1bbb506550fe2b2811fed24d1"));
var resizeShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string") throw new Error("Invalid resize.");
	return {
		sessionId: data.sessionId,
		cols: Number(data.cols) || 80,
		rows: Number(data.rows) || 24
	};
}).handler(createSsrRpc("33d38b01deecbe14ed1ac79ad706c4e461dfed12def638f5969d6bb0b5e074d9"));
var killShell = createServerFn({ method: "POST" }).validator((data) => {
	if (!data || typeof data.sessionId !== "string") throw new Error("Invalid session.");
	return data;
}).handler(createSsrRpc("b6870c763642f820ed2e34056160df20877aed65b5b463baacff4cc937f1cc08"));
var QUICK = [
	{
		label: "1 Login",
		send: "1\n"
	},
	{
		label: "2 Access token",
		send: "2\n"
	},
	{
		label: "ls",
		send: "ls\n"
	},
	{
		label: "list",
		send: "list\n"
	}
];
function token(name, fallback) {
	return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}
function utf8ToB64(text) {
	const bytes = new TextEncoder().encode(text);
	let binary = "";
	for (const byte of bytes) binary += String.fromCharCode(byte);
	return btoa(binary);
}
function b64ToBytes(data) {
	const binary = atob(data);
	const bytes = new Uint8Array(binary.length);
	for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
	return bytes;
}
function LiveShell() {
	const hostRef = (0, import_react.useRef)(null);
	const sessionRef = (0, import_react.useRef)("");
	const cursorRef = (0, import_react.useRef)(0);
	const sendRef = (0, import_react.useRef)(() => {});
	const [phase, setPhase] = (0, import_react.useState)("boot");
	const [detail, setDetail] = (0, import_react.useState)("Starting the shell…");
	const [generation, setGeneration] = (0, import_react.useState)(0);
	(0, import_react.useEffect)(() => {
		const host = hostRef.current;
		if (!host) return;
		let stop = false;
		let term = null;
		let observer = null;
		let chain = Promise.resolve();
		const send = (text) => {
			const sessionId = sessionRef.current;
			if (!sessionId || !text) return;
			const data = utf8ToB64(text);
			chain = chain.then(() => writeShell({ data: {
				sessionId,
				data
			} })).then(() => void 0).catch(() => void 0);
		};
		sendRef.current = send;
		const boot = async () => {
			try {
				const [{ Terminal }, { FitAddon }] = await Promise.all([import("../_libs/xterm__xterm.mjs"), import("../_libs/xterm__addon-fit.mjs")]);
				if (stop) return;
				const terminal = new Terminal({
					cursorBlink: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
					fontFamily: "IBM Plex Mono, ui-monospace, monospace",
					fontSize: 14,
					lineHeight: 1.35,
					scrollback: 1e3,
					theme: {
						background: token("--color-bg", "#14160f"),
						foreground: token("--color-fg", "#efe8d6"),
						cursor: token("--color-accent", "#d6f25c"),
						cursorAccent: token("--color-bg", "#14160f"),
						selectionBackground: token("--color-surface-2", "#262b1e"),
						black: token("--color-bg", "#14160f"),
						red: token("--color-danger", "#e85d4c"),
						green: token("--color-accent", "#d6f25c"),
						yellow: token("--color-copper", "#e07a3d"),
						blue: "#9bb8ff",
						magenta: "#e7b8ff",
						cyan: "#8fd8c8",
						white: token("--color-fg", "#efe8d6"),
						brightBlack: token("--color-muted", "#a39b86"),
						brightWhite: "#fffaf0"
					}
				});
				term = terminal;
				const fit = new FitAddon();
				terminal.loadAddon(fit);
				terminal.open(host);
				fit.fit();
				terminal.onData((data) => send(data));
				terminal.onResize(({ cols, rows }) => {
					const sessionId = sessionRef.current;
					if (!sessionId) return;
					resizeShell({ data: {
						sessionId,
						cols,
						rows
					} }).catch(() => void 0);
				});
				observer = new ResizeObserver(() => {
					try {
						fit.fit();
					} catch {}
				});
				observer.observe(host);
				const started = await startShell();
				if (stop) {
					killShell({ data: { sessionId: started.sessionId } });
					return;
				}
				sessionRef.current = started.sessionId;
				cursorRef.current = 0;
				setPhase("live");
				setDetail("Shell open. Quick commands are typed in for you — press Enter. Ctrl+C cancels a line. exit or Ctrl+D closes it.");
				terminal.focus();
				while (!stop && sessionRef.current === started.sessionId) {
					const sessionId = started.sessionId;
					try {
						const chunk = await readShell({ data: {
							sessionId,
							cursor: cursorRef.current
						} });
						if (stop || sessionRef.current !== sessionId) return;
						if (chunk.reset) terminal.reset();
						if (chunk.dataB64) terminal.write(b64ToBytes(chunk.dataB64));
						cursorRef.current = chunk.cursor;
						if (chunk.exited) {
							setPhase("closed");
							setDetail("Shell closed. Start it again whenever you want.");
							return;
						}
					} catch {
						if (stop) return;
						await new Promise((resolve) => setTimeout(resolve, 400));
					}
				}
			} catch (error) {
				if (stop) return;
				const message = error instanceof Error ? error.message : "The shell failed to start.";
				setPhase("error");
				setDetail(message);
			}
		};
		boot();
		return () => {
			stop = true;
			const sessionId = sessionRef.current;
			sessionRef.current = "";
			if (sessionId) killShell({ data: { sessionId } }).catch(() => void 0);
			observer?.disconnect();
			term?.dispose();
		};
	}, [generation]);
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("section", {
		className: "flex min-w-0 flex-col gap-4 rounded-shell border border-line bg-surface p-3 sm:p-4",
		children: [
			/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
				className: "flex flex-wrap items-center justify-between gap-3 px-1",
				children: [/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
					className: "flex items-center gap-3",
					children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
						className: phase === "live" ? "size-2.5 rounded-full bg-accent" : phase === "error" ? "size-2.5 rounded-full bg-danger" : "size-2.5 rounded-full bg-copper",
						"aria-hidden": "true"
					}), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
						className: "text-sm font-medium",
						children: phase === "live" ? "Live shell" : phase === "closed" ? "Shell closed" : phase === "error" ? "Shell unavailable" : "Starting"
					})]
				}), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", {
					type: "button",
					className: "min-h-11 rounded-full bg-accent px-4 text-sm font-semibold text-accent-ink disabled:opacity-50",
					disabled: phase === "boot",
					onClick: () => {
						setPhase("boot");
						setDetail("Starting the shell…");
						setGeneration((value) => value + 1);
					},
					children: phase === "boot" ? "Starting…" : "Restart shell"
				})]
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", {
				ref: hostRef,
				className: "term-frame rounded-shell border border-line bg-bg"
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
				className: "px-1 text-sm leading-6 text-muted",
				children: detail
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", {
				className: "flex flex-wrap gap-2",
				children: QUICK.map((item) => /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", {
					type: "button",
					disabled: phase !== "live",
					className: "min-h-11 rounded-full border border-line bg-bg px-4 text-sm text-fg disabled:opacity-40",
					onClick: () => sendRef.current(item.send),
					children: item.label
				}, item.label))
			})
		]
	});
}
var COMMANDS = [
	["login", "Store a PAT, land at /, and list your repositories."],
	["ls, cd, pwd, cat", "Move through repositories and their files. cd .. climbs back."],
	["settings [repo]", "See visibility, description, homepage, issues, and wiki, then pick one."],
	["visibility [repo] public", "Inside a repo the name is optional. From anywhere, naming one wins."],
	["create <repo>", "Asks public or private when you leave that off."],
	["add_contributor / remove", "Invite or remove someone. Changes ask y/N."],
	["delete [repo]", "Confirm phrase, then type delete <repo>. Nothing is sent before that."],
	["transfer [repo] <owner>", "Same two steps. You retype transfer <repo> <owner>."],
	["token", "Shows your login, token type, and PIN. Never prints the token. Can replace it."],
	["phrase", "Set the local confirm phrase. It is not your GitHub password."],
	["exit, quit", "Leave the shell. Ctrl+D does the same. Ctrl+C does not."]
];
function Home() {
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("main", {
		className: "mx-auto flex w-full max-w-6xl flex-col gap-10 px-4 py-8 sm:px-6 sm:py-12",
		children: [
			/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("header", {
				className: "grid items-end gap-8 lg:grid-cols-[1.4fr_0.8fr]",
				children: [/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
					className: "flex flex-col gap-4",
					children: [
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
							className: "text-sm font-semibold tracking-widest text-copper",
							children: "GITHUB SHELL"
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("h1", {
							className: "text-5xl font-semibold tracking-tight sm:text-6xl",
							children: "gitnox"
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
							className: "max-w-xl text-lg leading-7 text-muted",
							children: "The first time, choose Login or paste an access token. Login opens GitHub in the browser, where two-factor is handled. Then pick a 4-digit PIN. Next time, gitnox asks for that PIN, welcomes you, and lists your repositories."
						})
					]
				}), /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("dl", {
					className: "grid gap-3",
					children: [
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Fact, {
							icon: /* @__PURE__ */ (0, import_jsx_runtime.jsx)(SquareTerminal, {
								"aria-hidden": "true",
								className: "size-5"
							}),
							title: "PIN on the next launch",
							body: "After the first sign-in, gitnox asks for the 4-digit PIN and shows each digit as *. Then it lists repositories."
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Fact, {
							icon: /* @__PURE__ */ (0, import_jsx_runtime.jsx)(KeyRound, {
								"aria-hidden": "true",
								className: "size-5"
							}),
							title: "No config file to write",
							body: "The token goes to the OS keyring, or to ~/.gitnox/config.json at mode 0600 when the keyring is unavailable."
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Fact, {
							icon: /* @__PURE__ */ (0, import_jsx_runtime.jsx)(ShieldCheck, {
								"aria-hidden": "true",
								className: "size-5"
							}),
							title: "Delete asks twice",
							body: "A local confirm phrase, then you type delete reponame. A saved token cannot pop GitHub's authenticator."
						})
					]
				})]
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)(LiveShell, {}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("section", {
				className: "grid gap-6 lg:grid-cols-[1fr_0.85fr]",
				children: [/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
					className: "flex flex-col gap-4",
					children: [
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("h2", {
							className: "text-2xl font-semibold",
							children: "Commands"
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("ul", {
							className: "flex flex-col divide-y divide-line border-y border-line",
							children: COMMANDS.map(([usage, summary]) => /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("li", {
								className: "flex flex-col gap-1 py-3 sm:flex-row sm:gap-6",
								children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("code", {
									className: "font-mono text-sm text-accent sm:w-64 sm:shrink-0",
									children: usage
								}), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
									className: "text-sm leading-6 text-muted",
									children: summary
								})]
							}, usage))
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("p", {
							className: "text-sm leading-6 text-muted",
							children: [
								"Permissions for add_contributor: pull, push, admin, maintain, triage. Install the same shell anywhere with ",
								/* @__PURE__ */ (0, import_jsx_runtime.jsx)("code", {
									className: "font-mono text-fg",
									children: "pipx install gitnox"
								}),
								". Token scopes: repo, delete_repo, and admin:org when you transfer into an organization."
							]
						})
					]
				}), /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("aside", {
					className: "flex flex-col gap-4 rounded-shell border border-line bg-surface p-5",
					children: [
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("h2", {
							className: "text-2xl font-semibold",
							children: "From a checkout"
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("pre", {
							className: "overflow-x-auto rounded-shell bg-bg p-4 font-mono text-sm leading-6 text-fg",
							children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)("code", { children: `pipx install .\ngitnox\n2\nPIN` })
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("ol", {
							className: "flex list-decimal flex-col gap-3 pl-5 text-sm leading-6 text-muted",
							children: [
								/* @__PURE__ */ (0, import_jsx_runtime.jsx)("li", { children: "First launch: 1 Login opens GitHub in the browser, or 2 Access token takes a paste." }),
								/* @__PURE__ */ (0, import_jsx_runtime.jsx)("li", { children: "Choose a 4-digit PIN. Each digit shows as *. The next gitnox asks for that PIN and continues as you." }),
								/* @__PURE__ */ (0, import_jsx_runtime.jsx)("li", { children: "The welcome screen says welcome to gitnox, developed by SoftNox, then lists repositories." }),
								/* @__PURE__ */ (0, import_jsx_runtime.jsx)("li", { children: "delete still asks for your confirm phrase, then the line delete widget." })
							]
						}),
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
							className: "text-sm leading-6 text-muted",
							children: "Changes such as visibility ask y/N. The shell still opens with a bad token, no network, or stray flags, and returns to the prompt after every error."
						})
					]
				})]
			})
		]
	});
}
function Fact({ icon, title, body }) {
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
		className: "flex gap-3 rounded-shell border border-line bg-surface px-4 py-3",
		children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
			className: "mt-0.5 text-accent",
			children: icon
		}), /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("dt", {
			className: "font-semibold",
			children: title
		}), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("dd", {
			className: "text-sm leading-6 text-muted",
			children: body
		})] })]
	});
}
export { Home as component };

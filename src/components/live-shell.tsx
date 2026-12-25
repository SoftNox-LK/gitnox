import { useEffect, useRef, useState } from "react";
import "@xterm/xterm/css/xterm.css";
import { killShell, readShell, resizeShell, startShell, writeShell } from "@/lib/gitnox-terminal";

const QUICK = [
  { label: "1 Login", send: "1\n" },
  { label: "2 Access token", send: "2\n" },
  { label: "ls", send: "ls\n" },
  { label: "list", send: "list\n" },
];

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function utf8ToB64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function b64ToBytes(data: string): Uint8Array {
  const binary = atob(data);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export function LiveShell() {
  const hostRef = useRef<HTMLDivElement>(null);
  const sessionRef = useRef("");
  const cursorRef = useRef(0);
  const sendRef = useRef<(text: string) => void>(() => {});
  const [phase, setPhase] = useState<"boot" | "live" | "closed" | "error">("boot");
  const [detail, setDetail] = useState("Starting the shell…");
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    let stop = false;
    let term: import("@xterm/xterm").Terminal | null = null;
    let observer: ResizeObserver | null = null;
    let chain = Promise.resolve();

    const send = (text: string) => {
      const sessionId = sessionRef.current;
      if (!sessionId || !text) return;
      const data = utf8ToB64(text);
      chain = chain
        .then(() => writeShell({ data: { sessionId, data } }))
        .then(() => undefined)
        .catch(() => undefined);
    };
    sendRef.current = send;

    const boot = async () => {
      try {
        const [{ Terminal }, { FitAddon }] = await Promise.all([
          import("@xterm/xterm"),
          import("@xterm/addon-fit"),
        ]);
        if (stop) return;
        const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        const terminal = new Terminal({
          cursorBlink: !reduce,
          fontFamily: "IBM Plex Mono, ui-monospace, monospace",
          fontSize: 14,
          lineHeight: 1.35,
          scrollback: 1000,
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
            brightWhite: "#fffaf0",
          },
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
          void resizeShell({ data: { sessionId, cols, rows } }).catch(() => undefined);
        });
        observer = new ResizeObserver(() => {
          try {
            fit.fit();
          } catch {
            /* host detached */
          }
        });
        observer.observe(host);

        const started = await startShell();
        if (stop) {
          void killShell({ data: { sessionId: started.sessionId } });
          return;
        }
        sessionRef.current = started.sessionId;
        cursorRef.current = 0;
        setPhase("live");
        setDetail(
          "Shell open. Quick commands are typed in for you — press Enter. Ctrl+C cancels a line. exit or Ctrl+D closes it.",
        );
        terminal.focus();

        while (!stop && sessionRef.current === started.sessionId) {
          const sessionId = started.sessionId;
          try {
            const chunk = await readShell({
              data: { sessionId, cursor: cursorRef.current },
            });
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

    void boot();
    return () => {
      stop = true;
      const sessionId = sessionRef.current;
      sessionRef.current = "";
      if (sessionId) void killShell({ data: { sessionId } }).catch(() => undefined);
      observer?.disconnect();
      term?.dispose();
    };
  }, [generation]);

  return (
    <section className="flex min-w-0 flex-col gap-4 rounded-shell border border-line bg-surface p-3 sm:p-4">
      <div className="flex flex-wrap items-center justify-between gap-3 px-1">
        <div className="flex items-center gap-3">
          <span
            className={
              phase === "live"
                ? "size-2.5 rounded-full bg-accent"
                : phase === "error"
                  ? "size-2.5 rounded-full bg-danger"
                  : "size-2.5 rounded-full bg-copper"
            }
            aria-hidden="true"
          />
          <p className="text-sm font-medium">
            {phase === "live" ? "Live shell" : phase === "closed" ? "Shell closed" : phase === "error" ? "Shell unavailable" : "Starting"}
          </p>
        </div>
        <button
          type="button"
          className="min-h-11 rounded-full bg-accent px-4 text-sm font-semibold text-accent-ink disabled:opacity-50"
          disabled={phase === "boot"}
          onClick={() => {
            setPhase("boot");
            setDetail("Starting the shell…");
            setGeneration((value) => value + 1);
          }}
        >
          {phase === "boot" ? "Starting…" : "Restart shell"}
        </button>
      </div>
      <div ref={hostRef} className="term-frame rounded-shell border border-line bg-bg" />
      <p className="px-1 text-sm leading-6 text-muted">{detail}</p>
      <div className="flex flex-wrap gap-2">
        {QUICK.map((item) => (
          <button
            key={item.label}
            type="button"
            disabled={phase !== "live"}
            className="min-h-11 rounded-full border border-line bg-bg px-4 text-sm text-fg disabled:opacity-40"
            onClick={() => sendRef.current(item.send)}
          >
            {item.label}
          </button>
        ))}
      </div>
    </section>
  );
}

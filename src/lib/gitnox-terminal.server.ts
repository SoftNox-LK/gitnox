import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { createInterface } from "node:readline";
import { randomUUID } from "node:crypto";

type Session = {
  id: string;
  child: ChildProcessWithoutNullStreams;
  buf: Buffer;
  base: number;
  exited: boolean;
  waiters: Array<() => void>;
};

type Bag = { sessions: Map<string, Session>; order: string[] };

function bag(): Bag {
  const g = globalThis as unknown as { __gitnoxSessions?: Bag };
  if (!g.__gitnoxSessions) {
    g.__gitnoxSessions = { sessions: new Map(), order: [] };
  }
  return g.__gitnoxSessions;
}

function absEnd(session: Session): number {
  return session.base + session.buf.length;
}

function notify(session: Session): void {
  const waiters = session.waiters.splice(0);
  for (const wake of waiters) wake();
}

function append(session: Session, chunk: Buffer): void {
  if (!chunk.length) return;
  session.buf = session.buf.length ? Buffer.concat([session.buf, chunk]) : chunk;
  if (session.buf.length > 1_500_000) {
    const drop = session.buf.length - 400_000;
    session.base += drop;
    session.buf = session.buf.subarray(drop);
  }
  notify(session);
}

function killSession(session: Session): void {
  try {
    session.child.stdin.write(`${JSON.stringify({ op: "kill" })}\n`);
  } catch {
    /* process already gone */
  }
  setTimeout(() => {
    try {
      session.child.kill("SIGKILL");
    } catch {
      /* already exited */
    }
  }, 400);
}

export function startShell(): { sessionId: string } {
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
    stdio: ["pipe", "pipe", "pipe"],
    env: {
      ...process.env,
      TERM: "xterm-256color",
      GITNOX_ROOT: "/workspace/gitnox",
      PYTHONPATH: ["/workspace/gitnox", process.env.PYTHONPATH || ""]
        .filter(Boolean)
        .join(":"),
    },
  });

  const session: Session = {
    id,
    child,
    buf: Buffer.alloc(0),
    base: 0,
    exited: false,
    waiters: [],
  };

  const markExit = (): void => {
    if (session.exited) return;
    session.exited = true;
    notify(session);
  };

  const rl = createInterface({ input: child.stdout });
  rl.on("line", (line) => {
    try {
      const msg = JSON.parse(line) as { t?: string; d?: string };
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

  child.stderr.on("data", (chunk: Buffer) => {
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

export function writeShell(sessionId: string, dataB64: string): { ok: boolean } {
  const session = bag().sessions.get(sessionId);
  if (!session || session.exited) return { ok: false };
  let raw: Buffer;
  try {
    raw = Buffer.from(dataB64, "base64");
  } catch {
    return { ok: false };
  }
  if (!raw.length || raw.length > 200_000) return { ok: false };
  try {
    session.child.stdin.write(`${JSON.stringify({ op: "in", d: raw.toString("base64") })}\n`);
  } catch {
    return { ok: false };
  }
  return { ok: true };
}

export function resizeShell(
  sessionId: string,
  cols: number,
  rows: number,
): { ok: boolean } {
  const session = bag().sessions.get(sessionId);
  if (!session || session.exited) return { ok: false };
  const safeCols = Math.max(2, Math.min(Math.round(cols) || 80, 500));
  const safeRows = Math.max(2, Math.min(Math.round(rows) || 24, 400));
  try {
    session.child.stdin.write(
      `${JSON.stringify({ op: "resize", cols: safeCols, rows: safeRows })}\n`,
    );
  } catch {
    return { ok: false };
  }
  return { ok: true };
}

export function readShell(
  sessionId: string,
  cursor: number,
  timeoutMs = 2800,
): Promise<{
  sessionId: string;
  cursor: number;
  dataB64: string;
  exited: boolean;
  reset: boolean;
}> {
  const session = bag().sessions.get(sessionId);
  if (!session) {
    return Promise.resolve({
      sessionId,
      cursor,
      dataB64: "",
      exited: true,
      reset: false,
    });
  }

  const snapshot = () => {
    if (cursor < session.base) {
      return {
        sessionId,
        cursor: absEnd(session),
        dataB64: session.buf.toString("base64"),
        exited: session.exited,
        reset: true,
      };
    }
    const start = Math.max(0, cursor - session.base);
    const slice = session.buf.subarray(start);
    return {
      sessionId,
      cursor: absEnd(session),
      dataB64: slice.length ? slice.toString("base64") : "",
      exited: session.exited,
      reset: false,
    };
  };

  if (absEnd(session) > cursor || session.exited) {
    return Promise.resolve(snapshot());
  }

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

export function killShell(sessionId: string): { ok: boolean } {
  const store = bag();
  const session = store.sessions.get(sessionId);
  if (!session) return { ok: false };
  killSession(session);
  session.exited = true;
  notify(session);
  return { ok: true };
}

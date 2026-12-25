import { createServerFn } from "@tanstack/react-start";

export const startShell = createServerFn({ method: "POST" }).handler(async () => {
  const mod = await import("./gitnox-terminal.server");
  return mod.startShell();
});

export const writeShell = createServerFn({ method: "POST" })
  .validator((data: { sessionId: string; data: string }) => {
    if (!data || typeof data.sessionId !== "string" || typeof data.data !== "string") {
      throw new Error("Invalid terminal input.");
    }
    if (data.data.length > 400_000) throw new Error("Input too large.");
    return data;
  })
  .handler(async ({ data }) => {
    const mod = await import("./gitnox-terminal.server");
    return mod.writeShell(data.sessionId, data.data);
  });

export const readShell = createServerFn({ method: "POST" })
  .validator((data: { sessionId: string; cursor: number }) => {
    if (!data || typeof data.sessionId !== "string" || typeof data.cursor !== "number") {
      throw new Error("Invalid terminal read.");
    }
    if (!Number.isFinite(data.cursor) || data.cursor < 0) {
      throw new Error("Invalid cursor.");
    }
    return { sessionId: data.sessionId, cursor: data.cursor };
  })
  .handler(async ({ data }) => {
    const mod = await import("./gitnox-terminal.server");
    return mod.readShell(data.sessionId, data.cursor);
  });

export const resizeShell = createServerFn({ method: "POST" })
  .validator((data: { sessionId: string; cols: number; rows: number }) => {
    if (!data || typeof data.sessionId !== "string") throw new Error("Invalid resize.");
    return {
      sessionId: data.sessionId,
      cols: Number(data.cols) || 80,
      rows: Number(data.rows) || 24,
    };
  })
  .handler(async ({ data }) => {
    const mod = await import("./gitnox-terminal.server");
    return mod.resizeShell(data.sessionId, data.cols, data.rows);
  });

export const killShell = createServerFn({ method: "POST" })
  .validator((data: { sessionId: string }) => {
    if (!data || typeof data.sessionId !== "string") throw new Error("Invalid session.");
    return data;
  })
  .handler(async ({ data }) => {
    const mod = await import("./gitnox-terminal.server");
    return mod.killShell(data.sessionId);
  });

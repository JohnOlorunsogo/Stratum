/** Keeps open screens up to date.
 *
 * Realtime says what changed and numbers each change. A missing number means a missed change, so
 * the screen loads again. While the connection is down the screen loads again every 30 seconds.
 */
import type { Change, ClientMessage, ServerMessage } from "realtime/src/protocol.ts";
import { MINE, SIGNED_OUT } from "realtime/src/protocol.ts";
import { refresh } from "./session.ts";

export type LiveState = "connecting" | "live" | "polling";
export type { Change };
export { MINE };

export interface ProjectHandlers {
  onChange: (change: Change) => void;
  /** Load again. With a number, only what does not have that change yet. */
  onReload: (upTo?: number) => void;
}

interface Project {
  org: string;
  handlers: Set<ProjectHandlers>;
  last: number | null;
}

const POLL_MS = 30_000;
const MAX_WAIT_MS = 30_000;
/** Realtime says something every 25 seconds. After two that did not come, nobody is there. */
const SILENT_MS = 60_000;

export class Live {
  readonly #open: () => WebSocket;
  readonly #refresh: () => Promise<boolean>;
  readonly #projects = new Map<string, Project>();
  readonly #watchers = new Set<() => void>();
  #socket: WebSocket | null = null;
  #retry: ReturnType<typeof setTimeout> | null = null;
  #poll: ReturnType<typeof setInterval> | null = null;
  #silence: ReturnType<typeof setTimeout> | null = null;
  #failures = 0;
  state: LiveState = "connecting";

  constructor(open: () => WebSocket, refresh: () => Promise<boolean>) {
    this.#open = open;
    this.#refresh = refresh;
  }

  watch = (watcher: () => void): (() => void) => {
    this.#watchers.add(watcher);
    return () => this.#watchers.delete(watcher);
  };

  listen(org: string, project: string, handlers: ProjectHandlers): () => void {
    let item = this.#projects.get(project);
    if (!item) {
      item = { org, handlers: new Set(), last: null };
      this.#projects.set(project, item);
      if (this.#socket?.readyState === 1) this.#send({ op: "listen", org, project });
    }
    item.handlers.add(handlers);
    if (item.last !== null) {
      // Others listen already, so nothing will say "listening" again. What was announced before this
      // moment, this one has missed
      const upTo = project === MINE ? undefined : item.last;
      queueMicrotask(() => item.handlers.has(handlers) && handlers.onReload(upTo));
    }
    if (!this.#socket && !this.#retry) this.#connect();
    return () => {
      item.handlers.delete(handlers);
      if (item.handlers.size > 0 || this.#projects.get(project) !== item) return;
      this.#projects.delete(project);
      if (this.#socket?.readyState === 1) this.#send({ op: "stop", org, project });
      if (this.#projects.size === 0) this.#close();
    };
  }

  #connect(): void {
    this.#retry = null;
    const socket = this.#open();
    this.#socket = socket;
    socket.onopen = () => {
      for (const [project, { org }] of this.#projects) this.#send({ op: "listen", org, project });
    };
    socket.onmessage = (e) => {
      if (this.#socket !== socket) return;
      this.#listenFor(socket);
      this.#receive(JSON.parse(String(e.data)) as ServerMessage);
    };
    socket.onclose = async (e) => {
      if (this.#socket !== socket) return;
      if (e.code === SIGNED_OUT && this.#failures === 0) {
        // Usually only the 10-minute token that ran out. Once: after that, wait like for any other
        this.#failures = 1;
        const fresh = await this.#refresh();
        if (this.#socket !== socket) return;
        if (fresh) return this.#connect();
      }
      this.#lost();
    };
    this.#listenFor(socket);
  }

  /** A changed network or a frozen server closes nothing: the connection just falls silent. */
  #listenFor(socket: WebSocket): void {
    if (this.#silence) clearTimeout(this.#silence);
    this.#silence = setTimeout(() => {
      if (this.#socket !== socket) return;
      this.#lost();
      socket.close();
    }, SILENT_MS);
  }

  #lost(): void {
    if (this.#silence) clearTimeout(this.#silence);
    this.#silence = null;
    this.#socket = null;
    this.#failures += 1;
    this.#set("polling");
    this.#poll ??= setInterval(() => this.#reloadAll(), POLL_MS);
    // A random wait, so a restart does not bring every screen back at the same moment
    const longest = Math.min(MAX_WAIT_MS, 1_000 * 2 ** (this.#failures - 1));
    this.#retry = setTimeout(() => this.#connect(), longest * (0.5 + Math.random() / 2));
  }

  #receive(message: ServerMessage): void {
    if (message.op === "beat") return;
    if (message.op === "reload") {
      this.#reloadAll();
      return;
    }
    const item = this.#projects.get(message.project);
    if (!item) return;
    if (message.op === "listening") {
      this.#failures = 0;
      if (this.#poll) clearInterval(this.#poll);
      this.#poll = null;
      item.last = message.seq;
      this.#set("live");
      // Whatever happened before this moment was not announced to us
      const upTo = message.project === MINE ? undefined : message.seq;
      for (const h of item.handlers) h.onReload(upTo);
    } else if (message.op === "refused") {
      item.last = null;
      for (const h of item.handlers) h.onReload();
    } else if (message.project === MINE) {
      for (const h of item.handlers) h.onChange(message);
    } else if (item.last !== null && message.seq > item.last) {
      const missed = message.seq !== item.last + 1;
      item.last = message.seq;
      for (const h of item.handlers) missed ? h.onReload(message.seq) : h.onChange(message);
    }
  }

  #reloadAll(): void {
    for (const { handlers } of this.#projects.values()) for (const h of handlers) h.onReload();
  }

  #send(message: ClientMessage): void {
    this.#socket?.send(JSON.stringify(message));
  }

  #set(state: LiveState): void {
    if (this.state === state) return;
    this.state = state;
    for (const w of this.#watchers) w();
  }

  #close(): void {
    const socket = this.#socket;
    this.#socket = null;
    if (this.#retry) clearTimeout(this.#retry);
    if (this.#poll) clearInterval(this.#poll);
    if (this.#silence) clearTimeout(this.#silence);
    this.#retry = this.#poll = this.#silence = null;
    this.#failures = 0;
    this.#set("connecting");
    socket?.close();
  }
}

export const live = new Live(
  () => new WebSocket(`${location.origin.replace(/^http/, "ws")}/v1/realtime`),
  refresh,
);

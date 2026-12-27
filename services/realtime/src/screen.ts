import { context, propagation, trace } from "@opentelemetry/api";
import type { WebSocket } from "ws";
import type { Config } from "./config.ts";
import { type Answer, mayListen, type Who } from "./core.ts";
import { type Feed, ofPerson, ofProject } from "./feed.ts";
import {
  type Change,
  MINE,
  parseClientMessage,
  type ServerMessage,
  SIGNED_OUT,
} from "./protocol.ts";

const MAX_PROJECTS = 50;
const MAX_WAITING_BYTES = 1_000_000;
/** A person opening pages sends a few. This many between two beats is a program gone wrong. */
const MAX_MESSAGES = 300;
const tracer = trace.getTracer("realtime");

interface Listening {
  org: string;
  project: string;
  /** Null while it is not known whose work to follow. */
  channel: string | null;
  /** Null until Core has allowed it. Changes wait here meanwhile. */
  confirmedAt: number | null;
  waiting: Change[];
  listener: (change: Change) => void;
}

/** One open screen. */
export class Screen {
  readonly #projects = new Map<string, Listening>();
  readonly #socket: WebSocket;
  readonly #access: string;
  readonly #config: Config;
  readonly #feed: Feed;
  readonly #timer: NodeJS.Timeout;
  #who: Who | null = null;
  #alive = true;
  #messages = 0;
  readonly #since = Date.now();

  constructor(socket: WebSocket, access: string, config: Config, feed: Feed) {
    this.#socket = socket;
    this.#access = access;
    this.#config = config;
    this.#feed = feed;
    // Spread the checks out, so screens that reconnect together do not ask Core together
    const every = config.recheckMs * (0.8 + Math.random() * 0.2);
    this.#timer = setInterval(() => void this.#beat(), every);
    socket.on("message", (raw) => void this.#receive(String(raw)));
    socket.on("pong", () => {
      this.#alive = true;
    });
    socket.on("close", () => this.#end());
    socket.on("error", () => socket.terminate());
  }

  send(message: ServerMessage): void {
    if (this.#socket.readyState !== this.#socket.OPEN) return;
    // A screen too slow to keep up is cut off. It reconnects and loads again.
    if (this.#socket.bufferedAmount > MAX_WAITING_BYTES) this.#socket.terminate();
    else this.#socket.send(JSON.stringify(message));
  }

  async #receive(raw: string): Promise<void> {
    this.#messages += 1;
    if (this.#messages > MAX_MESSAGES) return this.#socket.close(1008, "too many messages");
    const message = parseClientMessage(raw);
    if (!message) return this.#socket.close(1008, "unreadable message");
    if (message.op === "stop") return this.#stop(message.project);
    if (this.#projects.has(message.project)) return;
    if (this.#projects.size >= MAX_PROJECTS) return this.#socket.close(1008, "too many projects");
    await this.#listen(message.org, message.project);
  }

  async #listen(org: string, project: string): Promise<void> {
    const item: Listening = {
      org,
      project,
      channel: project === MINE ? null : ofProject(org, project),
      confirmedAt: null,
      waiting: [],
      listener: (change) => {
        if (item.confirmedAt === null) item.waiting.push(change);
        else if (this.#tooLongAgo(item.confirmedAt)) this.#cutOff();
        else this.#deliver(project, change);
      },
    };
    this.#projects.set(project, item);
    // Listen first, then ask: anything that happens between the two waits instead of being lost
    if (item.channel) await this.#feed.add(item.channel, item.listener);
    const answer = await this.#ask(org, project);
    if (this.#projects.get(project) !== item) return;
    if (answer.ok !== true) {
      this.#stop(project);
      // Core could not say: close, and the screen polls until it can connect again
      if (answer.ok === "unknown") this.#socket.close(1013, "try again later");
      else if (answer.ok === "signed out") this.#socket.close(SIGNED_OUT, "sign in");
      else this.send({ op: "refused", project });
      return;
    }
    if (!item.channel) {
      // Nothing can be missed here either: the screen loads its data after it hears "listening"
      item.channel = ofPerson(org, answer.who.user_id);
      await this.#feed.add(item.channel, item.listener);
      if (this.#projects.get(project) !== item) return;
      item.waiting = [];
    }
    item.confirmedAt = Date.now();
    this.send({ op: "listening", project, seq: answer.seq });
    for (const change of item.waiting) {
      if (change.seq > answer.seq) this.#deliver(project, change);
    }
    item.waiting = [];
  }

  #deliver(project: string, change: Change): void {
    const parent = propagation.extract(
      context.active(),
      change.traceparent ? { traceparent: change.traceparent } : {},
    );
    tracer.startActiveSpan(`deliver ${change.type}`, {}, parent, (span) => {
      this.send({ op: "change", project, ...change });
      span.end();
    });
  }

  #stop(project: string): void {
    const item = this.#projects.get(project);
    if (!item) return;
    this.#projects.delete(project);
    if (item.channel) this.#feed.remove(item.channel, item.listener);
  }

  async #ask(org: string, project: string): Promise<Answer> {
    const session = this.#who ? { session_id: this.#who.session_id } : { access: this.#access };
    const answer = await mayListen(this.#config, session, org, project);
    if (answer.ok === true) this.#who = answer.who;
    return answer;
  }

  /** Whether a session, person, project or organization that just changed has to do with this screen. */
  concerns(subject: string): boolean {
    if (subject === this.#who?.session_id || subject === this.#who?.user_id) return true;
    return [...this.#projects.values()].some((p) => p.org === subject || p.project === subject);
  }

  async #beat(): Promise<void> {
    if (!this.#alive) return this.#socket.terminate();
    // It only holds a place that others may need
    if (!this.#who && Date.now() - this.#since > this.#config.unusedMs) {
      return this.#socket.close(1008, "not listening");
    }
    this.#alive = false;
    this.#messages = 0;
    this.#socket.ping();
    this.send({ op: "beat" });
    await this.check();
  }

  #tooLongAgo(confirmedAt: number): boolean {
    return Date.now() - confirmedAt > this.#config.unconfirmedMs;
  }

  #cutOff(): void {
    this.#socket.close(1013, "access could not be confirmed");
  }

  /** Access can end while a screen is open, so ask again for as long as it is. */
  async check(): Promise<void> {
    await Promise.all(
      [...this.#projects.values()].map(async (item) => {
        if (item.confirmedAt === null) return;
        // Core may be so slow that the last question still waits
        if (this.#tooLongAgo(item.confirmedAt)) return this.#cutOff();
        const answer = await this.#ask(item.org, item.project);
        if (this.#projects.get(item.project) !== item) return;
        if (answer.ok === true) item.confirmedAt = Date.now();
        else if (answer.ok === false) {
          this.#stop(item.project);
          this.send({ op: "refused", project: item.project });
        } else if (answer.ok === "signed out") {
          this.#end();
          this.#socket.close(SIGNED_OUT, "sign in");
        } else if (this.#tooLongAgo(item.confirmedAt)) this.#cutOff();
      }),
    );
  }

  #end(): void {
    clearInterval(this.#timer);
    for (const project of [...this.#projects.keys()]) this.#stop(project);
  }
}

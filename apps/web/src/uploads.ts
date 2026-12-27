/** The files being uploaded. They go on while other pages are looked at, and after a reload once the
 * same file is chosen again. */
import {
  ApiError,
  data,
  type FileView,
  type NewUpload,
  newKey,
  type UploadView,
} from "@stratum/api-client";
import { useSyncExternalStore } from "react";
import { Cancelled, Told, words } from "./action.ts";
import { alsoForget, api, queries } from "./data.ts";
import { Interrupted, sendAll, type Wire } from "./sending.ts";

export type Where = Pick<NewUpload, "project_id" | "task_id" | "file_id" | "purpose">;

export interface Job {
  key: string;
  org: string;
  /** The project it goes to, which its screens follow. */
  project: string;
  where: Where;
  name: string;
  size: number;
  modified: number;
  /** `unnamed` ones wait for the person to choose the same file again. */
  state: "waiting" | "sending" | "finishing" | "done" | "stopped" | "failed" | "unnamed";
  sent: number;
  problem: string | null;
}
/** What is remembered over a reload, by this browser only. */
type Kept = Pick<Job, "key" | "org" | "project" | "where" | "name" | "size" | "modified"> & {
  id: string;
};

const KEEP = "uploads";
const AT_ONCE = 3;
const EMPTY = "This file is empty";

interface Inner {
  file: File | null;
  id: string | null;
  stop: AbortController;
  settle: { done: (made: FileView) => void; not: (e: unknown) => void } | null;
}

let jobs: Job[] = [];
const inner = new Map<string, Inner>();
const watchers = new Set<() => void>();

const show = (next: Job[]) => {
  jobs = next;
  for (const w of watchers) w();
};
const change = (key: string, now: Partial<Job>) =>
  show(jobs.map((j) => (j.key === key ? { ...j, ...now } : j)));
const job = (key: string) => jobs.find((j) => j.key === key);

const readKept = (): Kept[] => {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(KEEP) ?? "[]");
    return Array.isArray(found) ? found : [];
  } catch {
    return [];
  }
};
/** Read again each time, since other tabs write it too. */
const keep = (edit: (kept: Kept[]) => Kept[]) => {
  try {
    localStorage.setItem(KEEP, JSON.stringify(edit(readKept())));
  } catch {
    // Without it an upload cannot go on after a reload, but it can still finish
  }
};
const lockOf = (id: string) => `upload:${id}`;

export const reloadFiles = (org: string) => queries.invalidateQueries({ queryKey: ["files", org] });

function put(url: string, part: Blob, onSent: (bytes: number) => void, signal: AbortSignal) {
  // Not fetch, which does not say how far it is
  return new Promise<number>((resolve) => {
    const x = new XMLHttpRequest();
    const stop = () => x.abort();
    x.upload.onprogress = (e) => onSent(e.loaded);
    x.onloadend = () => {
      signal.removeEventListener("abort", stop);
      resolve(x.status);
    };
    x.open("PUT", url);
    signal.addEventListener("abort", stop);
    x.send(part);
  });
}

/** A second, then twice as long each time, or until the connection is back. */
const rest = (tries: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const go = () => {
      clearTimeout(timer);
      window.removeEventListener("online", go);
      signal.removeEventListener("abort", go);
      resolve();
    };
    const timer = setTimeout(go, Math.min(30_000, 500 * 2 ** tries));
    window.addEventListener("online", go);
    signal.addEventListener("abort", go);
  });

const passes = (e: unknown) => !(e instanceof ApiError) || e.status >= 500 || e.status === 429;

const wireOf = (org_id: string, upload_id: string): Wire => {
  const params = { path: { org_id, upload_id } };
  return {
    look: () => data(api.GET("/v1/orgs/{org_id}/uploads/{upload_id}", { params })),
    complete: () => data(api.POST("/v1/orgs/{org_id}/uploads/{upload_id}/complete", { params })),
    put,
    passes,
    rest,
  };
};

/** While it runs, other tabs see from the lock that this one is at it. */
const holding = <T>(id: string, work: () => Promise<T>): Promise<T> =>
  navigator.locks ? (navigator.locks.request(lockOf(id), work) as Promise<T>) : work();

function next(): void {
  const busy = jobs.filter((j) => j.state === "sending" || j.state === "finishing").length;
  for (const j of jobs.filter((j) => j.state === "waiting").slice(0, Math.max(0, AT_ONCE - busy)))
    void run(j.key);
}

async function begin(j: Job): Promise<UploadView> {
  // With the same key, so a lost answer does not begin a second one
  return data(
    api.POST("/v1/orgs/{org_id}/uploads", {
      params: { path: { org_id: j.org }, header: { "idempotency-key": j.key } },
      body: { ...j.where, name: j.name, size: j.size },
    }),
  );
}

async function run(key: string): Promise<void> {
  const j = job(key);
  const its = inner.get(key);
  if (!j || !its?.file) return;
  const { file, stop } = its;
  change(key, { state: "sending", problem: null });
  try {
    let first: UploadView | null = null;
    if (!its.id) {
      first = await begin(j);
      its.id = first.id;
      const { org, project, where, name, size, modified } = j;
      keep((all) => [
        ...all,
        { key, org, project, where, name, size, modified, id: first?.id ?? "" },
      ]);
    }
    const id = its.id;
    const made = await holding(id, () =>
      sendAll(
        file,
        first,
        wireOf(j.org, id),
        (sent) => change(key, { sent, state: sent >= j.size ? "finishing" : "sending" }),
        stop.signal,
      ),
    );
    keep((all) => all.filter((k) => k.key !== key));
    change(key, { state: "done", sent: j.size });
    void reloadFiles(j.org);
    its.settle?.done(made);
    // Long enough to be read. The file itself is in the list
    setTimeout(() => dismiss(key), 6_000);
  } catch (e) {
    if (!job(key)) return;
    // Without an answer at the very start there is nothing to go on with, but trying again is fine
    const later = e instanceof Interrupted || passes(e);
    if (!later) keep((all) => all.filter((k) => k.key !== key));
    change(key, {
      state: later ? "stopped" : "failed",
      problem: later ? "The connection was lost. What was sent is kept" : words(e),
    });
    if (!later) its.settle?.not(e);
  } finally {
    next();
  }
}

/** Starts sending these files. */
export function upload(org: string, project: string, where: Where, files: readonly File[]): Job[] {
  const made = files.map((file): Job => {
    const key = newKey();
    inner.set(key, { file, id: null, stop: new AbortController(), settle: null });
    const { name, size, lastModified: modified } = file;
    const empty = size === 0;
    return {
      ...{ key, org, project, where, name, size, modified, sent: 0 },
      state: empty ? "failed" : "waiting",
      problem: empty ? EMPTY : null,
    };
  });
  show([...jobs, ...made]);
  next();
  return made;
}

/** Sends one file for a form that waits for it. */
export function uploadOne(
  org: string,
  project: string,
  where: Where,
  file: File,
): { key: string; made: Promise<FileView> } {
  const made = new Promise<FileView>((done, not) => {
    // Set before `run` gets far enough to need it
    queueMicrotask(() => {
      const its = inner.get(key);
      if (its) its.settle = { done, not };
      if (job(key)?.state === "failed") not(new Told(EMPTY));
    });
  });
  const key = upload(org, project, where, [file])[0]?.key ?? "";
  return { key, made };
}

/** Takes it up again where it stopped. */
export function goOn(key: string): void {
  const its = inner.get(key);
  if (!its?.file) return;
  its.stop = new AbortController();
  change(key, { state: "waiting", problem: null });
  next();
}

/** After a reload the browser has no hold on the file any more, so the person points at it again. */
export function chooseAgain(key: string, file: File): void {
  const j = job(key);
  const its = inner.get(key);
  if (!j || !its) return;
  if (file.name !== j.name || file.size !== j.size || file.lastModified !== j.modified) {
    change(key, { problem: `That is not the same file. Choose ${j.name} as it was` });
    return;
  }
  its.file = file;
  goOn(key);
}

export function dismiss(key: string): void {
  inner.delete(key);
  show(jobs.filter((j) => j.key !== key));
}

/** Stops it and throws away what arrived. */
export async function cancel(key: string): Promise<void> {
  const j = job(key);
  const its = inner.get(key);
  dismiss(key);
  its?.stop.abort();
  its?.settle?.not(new Cancelled());
  keep((all) => all.filter((k) => k.key !== key));
  next();
  if (j && its?.id && j.state !== "done")
    // If this gets lost, it goes by itself after a week
    await api
      .DELETE("/v1/orgs/{org_id}/uploads/{upload_id}", {
        params: { path: { org_id: j.org, upload_id: its.id } },
      })
      .catch(() => {});
}

/** Someone signed in or out: their uploads end, and the names of their files go. */
function forgetUploads(): void {
  for (const its of inner.values()) its.stop.abort();
  inner.clear();
  show([]);
  localStorage.removeItem(KEEP);
}

/** What was left unfinished here before, unless another tab is at it. */
export async function findUnfinished(org: string): Promise<void> {
  const held = new Set((await navigator.locks?.query())?.held?.map((l) => l.name));
  for (const k of readKept()) {
    if (k.org !== org || held.has(lockOf(k.id)) || inner.has(k.key)) continue;
    const its: Inner = { file: null, id: k.id, stop: new AbortController(), settle: null };
    inner.set(k.key, its);
    try {
      const now = await wireOf(org, k.id).look();
      const { id: _, ...known } = k;
      const sent = Math.min(k.size, now.arrived * now.part_size);
      show([...jobs, { ...known, state: "unnamed", sent, problem: null }]);
    } catch (e) {
      inner.delete(k.key);
      // Too old, or no longer allowed
      if (!passes(e)) keep((all) => all.filter((x) => x.key !== k.key));
    }
  }
}

alsoForget.add(forgetUploads);

export const useUploads = (): Job[] =>
  useSyncExternalStore(
    (then) => {
      watchers.add(then);
      return () => watchers.delete(then);
    },
    () => jobs,
  );

window.addEventListener("beforeunload", (e) => {
  if (jobs.some((j) => j.state === "sending" || j.state === "waiting" || j.state === "finishing"))
    e.preventDefault();
});

import { ApiError, createApi } from "@stratum/api-client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

const org_id = "01a2b3b6-c42e-771c-87ea-138e4231a370";
const problem = (status: number, code: string) =>
  Response.json({ title: "No", code }, { status, headers: { "Retry-After": "2" } });
const busy = () => problem(503, "busy");
const fine = () => new Response(null, { status: 204 });

/** What was sent, and a server that gives these answers in turn. */
function server(...answers: (() => Response)[]) {
  const sent: { method: string; key: string | null; body: string }[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const { method, headers } = request;
    sent.push({ method, key: headers.get("idempotency-key"), body: await request.text() });
    return (answers.length > 1 ? answers.shift() : answers[0])?.();
  });
  return sent;
}

const refresh = vi.fn(async () => true);
const api = createApi(refresh, "http://stratum.test");
const stop = () => api.DELETE("/v1/orgs/{org_id}/timer", { params: { path: { org_id } } });

beforeEach(() => {
  vi.useFakeTimers();
  refresh.mockClear();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("a change that a full server turned away is sent again", async () => {
  const sent = server(busy, fine);
  const done = stop();
  await vi.advanceTimersByTimeAsync(1_900);
  expect(sent).toHaveLength(1);
  await vi.advanceTimersByTimeAsync(700);
  await done;
  expect(sent).toHaveLength(2);
});

test("it is the same request, with its body and its key", async () => {
  const sent = server(busy, busy, () => Response.json({}, { status: 201 }));
  const done = api.POST("/v1/orgs/{org_id}/timer/stop", {
    params: { path: { org_id }, header: { "idempotency-key": "one" } },
    body: { seconds: 60 },
  });
  await vi.runAllTimersAsync();
  await done;
  expect(sent).toEqual(Array(3).fill({ method: "POST", key: "one", body: '{"seconds":60}' }));
});

test("after three times the person is told", async () => {
  const sent = server(busy);
  const said = stop().catch((e) => e);
  await vi.runAllTimersAsync();
  expect(await said).toBeInstanceOf(ApiError);
  expect(await said).toMatchObject({ status: 503, code: "busy" });
  expect(sent).toHaveLength(3);
});

test("a read, and any other error, is not sent again here", async () => {
  const read = server(busy);
  const path = { params: { path: { org_id } } };
  await expect(api.GET("/v1/orgs/{org_id}/timer", path)).rejects.toMatchObject({ code: "busy" });
  expect(read).toHaveLength(1);
  const change = server(() => problem(503, "permissions_unavailable"));
  await expect(stop()).rejects.toMatchObject({ code: "permissions_unavailable" });
  expect(change).toHaveLength(1);
});

test("a full server and a token that ran out, one after the other", async () => {
  const sent = server(busy, () => problem(401, "sign_in_required"), busy, fine);
  const done = stop();
  await vi.runAllTimersAsync();
  await done;
  expect(sent).toHaveLength(4);
  expect(refresh).toHaveBeenCalledTimes(1);
});

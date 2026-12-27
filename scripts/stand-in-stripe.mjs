/**
 * Plays Stripe on this computer: the few calls Core makes, and a payment page that asks for no
 * card. Everything is gone when it stops. Used by `make dev` and the tests, never when hosted.
 *
 *   node scripts/stand-in-stripe.mjs [port]
 */
import { createHmac, randomBytes } from "node:crypto";
import { createServer } from "node:http";

const PORT = Number(process.argv[2] ?? 58090);
const HOOK = process.env.STRIPE_HOOK ?? "http://127.0.0.1:58000/v1/stripe";
const SECRET = process.env.CORE_STRIPE_WEBHOOK_SECRET ?? "whsec_local";
const PRICES = {
  price_team_month: [1500, "month"],
  price_team_year: [14400, "year"],
  price_business_month: [3000, "month"],
  price_business_year: [28800, "year"],
};
const customers = new Map();
const pages = new Map();
const subscriptions = new Map();
const answered = new Map();

const id = (kind) => `${kind}_${randomBytes(8).toString("hex")}`;
const now = () => Math.floor(Date.now() / 1000);
const DAY = 86400;

/** a[b][0]=c becomes {a: {b: [c]}} */
function read(form) {
  const found = {};
  for (const [name, value] of new URLSearchParams(form)) {
    const path = name.replaceAll("]", "").split("[");
    let at = found;
    path.forEach((key, i) => {
      if (i === path.length - 1) at[key] = value;
      else at = at[key] ??= {};
    });
  }
  const lists = (v) => {
    if (typeof v !== "object") return v;
    const keys = Object.keys(v);
    for (const k of keys) v[k] = lists(v[k]);
    return keys.length && keys.every((k, i) => k === String(i)) ? Object.values(v) : v;
  };
  return lists(found);
}

async function tell(type, object) {
  const body = JSON.stringify({ id: id("evt"), type, data: { object } });
  const t = now();
  const v1 = createHmac("sha256", SECRET).update(`${t}.${body}`).digest("hex");
  await fetch(HOOK, {
    method: "POST",
    headers: { "content-type": "application/json", "stripe-signature": `t=${t},v1=${v1}` },
    body,
  }).catch(() => undefined);
}

function subscribe(customer, line, metadata, more = {}) {
  const every = PRICES[line.price][1];
  const trial = more.trial_end ? Number(more.trial_end) : null;
  const made = {
    id: id("sub"),
    customer,
    metadata,
    status: trial ? "trialing" : "active",
    collection_method: more.collection_method ?? "charge_automatically",
    cancel_at_period_end: false,
    cancel_at: null,
    ended_at: null,
    items: {
      data: [
        {
          id: id("si"),
          quantity: Number(line.quantity),
          price: { id: line.price },
          current_period_end: trial ?? now() + (every === "year" ? 365 : 30) * DAY,
        },
      ],
    },
  };
  subscriptions.set(made.id, made);
  void tell("customer.subscription.created", made);
  return made;
}

const refuse = (status, code) => ({ status, body: { error: { code, type: "invalid_request" } } });
const ok = (body) => ({ status: 200, body });

function answer(method, path, form) {
  const [, kind, key, action] = path.split("/");
  if (method === "GET" && kind === "prices")
    return PRICES[key]
      ? ok({ id: key, unit_amount: PRICES[key][0], currency: "usd" })
      : refuse(404, "resource_missing");
  if (method === "POST" && kind === "customers") {
    const made = { id: id("cus"), ...form };
    customers.set(made.id, made);
    return ok(made);
  }
  if (kind === "checkout") {
    if (action && path.endsWith("/expire")) {
      const page = pages.get(action);
      if (!page || page.status !== "open") return refuse(400, "resource_missing");
      page.status = "expired";
      return ok(page);
    }
    const page = { id: id("cs"), status: "open", ...form };
    page.url = `http://localhost:${PORT}/pay/${page.id}`;
    pages.set(page.id, page);
    return ok(page);
  }
  if (kind === "billing_portal")
    return ok({
      url: `http://localhost:${PORT}/portal?back=${encodeURIComponent(form.return_url)}`,
    });
  // Of a subscription by invoice, until someone says {"paid": "true"} below
  if (method === "GET" && kind === "invoices")
    return ok({
      data: [...subscriptions.values()]
        .filter((s) => s.customer === form.customer && s.collection_method === "send_invoice")
        .filter((s) => !s.paid && form.status === "open"),
    });
  if (kind === "subscription_items") {
    for (const s of subscriptions.values()) {
      const item = s.items.data.find((i) => i.id === key);
      if (!item) continue;
      item.quantity = Number(form.quantity);
      void tell("customer.subscription.updated", s);
      return ok(item);
    }
    return refuse(404, "resource_missing");
  }
  if (kind === "subscriptions" && method === "GET" && !key)
    return ok({
      data: [...subscriptions.values()].filter((s) => s.customer === form.customer).reverse(),
    });
  if (kind === "subscriptions" && method === "POST" && !key)
    return ok(subscribe(form.customer, form.items[0], form.metadata, form));
  if (kind === "subscriptions" && method === "POST") {
    const s = subscriptions.get(key);
    if (!s) return refuse(404, "resource_missing");
    if (form.items) {
      const [item] = s.items.data;
      item.price = { id: form.items[0].price };
      item.quantity = Number(form.items[0].quantity);
    }
    if (form.cancel_at_period_end) s.cancel_at_period_end = form.cancel_at_period_end === "true";
    void tell("customer.subscription.updated", s);
    return ok(s);
  }
  if (kind === "subscriptions" && method === "DELETE") {
    const s = subscriptions.get(key);
    if (!s) return refuse(404, "resource_missing");
    Object.assign(s, { status: "canceled", ended_at: now() });
    void tell("customer.subscription.deleted", s);
    return ok(s);
  }
  // Only here: what time or a bank would do. For example {"status": "past_due"}
  if (kind === "test" && method === "POST") {
    const s = [...subscriptions.values()].findLast((x) => x.metadata.org_id === key);
    if (!s) return refuse(404, "resource_missing");
    if (form.price) s.items.data[0].price = { id: form.price };
    Object.assign(s, form, form.ended_at ? { ended_at: Number(form.ended_at) } : {});
    void tell("customer.subscription.updated", s);
    return ok(s);
  }
  return refuse(404, "unknown");
}

const page = (title, inside) => `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>${title}</title>
<style>body{font:16px/1.5 system-ui;max-width:30em;margin:3em auto;padding:0 1em}
button{font:inherit;padding:.5em 1em;margin-right:1em}</style>
<h1>${title}</h1>${inside}</html>`;
const text = (s) => String(s).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

function show(method, url) {
  const [, where, key] = url.pathname.split("/");
  if (where === "portal")
    return {
      html: page(
        "Invoices (stand-in)",
        `<p>At the real Stripe, invoices and the card are here.</p>
         <p><a href="${text(url.searchParams.get("back"))}">Back to Stratum</a></p>`,
      ),
    };
  const found = pages.get(key);
  if (where !== "pay" || !found) return null;
  if (found.status !== "open") return { html: page("This page has expired", "") };
  const line = found.line_items[0];
  if (method === "POST") {
    found.status = "complete";
    subscribe(found.customer, line, found.subscription_data.metadata, found.subscription_data);
    return { to: found.success_url };
  }
  const [amount, every] = PRICES[line.price];
  const people = Number(line.quantity);
  return {
    html: page(
      "Pay (stand-in)",
      `<p>${people} × $${amount / 100} a ${every} = <strong>$${(people * amount) / 100}</strong></p>
       <p>No card is needed: this only plays the payment service on this computer.</p>
       <form method="post"><button>Pay</button><a href="${text(found.cancel_url)}">Back</a></form>`,
    ),
  };
}

createServer(async (request, response) => {
  const url = new URL(request.url, "http://x");
  let sent = "";
  for await (const part of request) sent += part;
  if (!url.pathname.startsWith("/v1/")) {
    const shown = show(request.method, url);
    if (shown?.to) return response.writeHead(303, { location: shown.to }).end();
    return response
      .writeHead(shown ? 200 : 404, { "content-type": "text/html; charset=utf-8" })
      .end(shown?.html ?? "Not here");
  }
  const once = request.headers["idempotency-key"];
  const form = read(request.method === "GET" ? url.search : sent);
  const reply = answered.get(once) ?? answer(request.method, url.pathname.slice(3), form);
  if (once && reply.status === 200) answered.set(once, reply);
  response.writeHead(reply.status, { "content-type": "application/json" });
  response.end(JSON.stringify(reply.body));
}).listen(PORT, "127.0.0.1", () => console.log(`stand-in for Stripe on ${PORT}`));

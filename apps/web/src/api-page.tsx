/** How programs work with Stratum. Open to anyone: whoever writes one reads it first. */
import { SearchInput, Tip } from "@stratum/ui";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";
import { type Description, type Endpoint, endpoints, type FieldLine } from "./api-words.ts";

const descriptionQuery = queryOptions({
  queryKey: ["api-description"],
  queryFn: async () => {
    const answer = await fetch("/v1/openapi.json");
    if (!answer.ok) throw new Error("no description");
    return endpoints((await answer.json()) as Description);
  },
  staleTime: Number.POSITIVE_INFINITY,
});

const example = (origin: string) => `curl ${origin}/v1/orgs/ORGANIZATION/tasks \\
  -H "Authorization: Bearer stm_YOUR_KEY" \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: import-row-17" \\
  -d '{"project_id": "PROJECT", "title": "Measure the site"}'`;

export function ApiPage() {
  const { data: found, isError } = useQuery(descriptionQuery);
  const [typed, setTyped] = useState("");
  const wanted = useDeferredValue(typed).trim().toLowerCase();
  const shown = [...(found ?? [])]
    .map(([tag, all]) => [tag, all.filter((e) => matches(e, wanted))] as const)
    .filter(([, all]) => all.length > 0);
  return (
    <main className="api">
      <title>API · Stratum</title>
      <header className="sheet-head">
        <h1>Stratum API</h1>
        <Link to="/">To Stratum</Link>
      </header>

      <section className="api-guide" aria-labelledby="api-start">
        <h2 id="api-start">Start</h2>
        <p>
          Make a key under “API keys” in your organization and send it with every request. The key
          works as you, in that organization only. The address of any page in Stratum holds the ids:{" "}
          <span className="code">/o/ORGANIZATION/p/PROJECT</span>.
        </p>
        {/* Scrolls sideways, so it has to be reachable by keyboard */}
        {/* biome-ignore lint/a11y/noNoninteractiveTabindex: a region that scrolls */}
        <section className="api-example" tabIndex={0} aria-label="Example">
          <pre className="code">{example(location.origin)}</pre>
        </section>
      </section>

      <section className="api-guide" aria-labelledby="api-rules">
        <h2 id="api-rules">What holds everywhere</h2>
        <dl>
          <dt>Changing</dt>
          <dd>
            Every record has a <span className="code">version</span>. Send it as{" "}
            <span className="code">If-Match: "3"</span> with a PATCH. If someone was faster you get
            412, with the record as it is now under <span className="code">current</span>.
          </dd>
          <dt>Sending again</dt>
          <dd>
            Give a POST an <span className="code">Idempotency-Key</span> of 8 to 200 characters. The
            same request with the same key within 24 hours is done once, and gives the same answer.
          </dd>
          <dt>Long lists</dt>
          <dd>
            Come in pages. Send <span className="code">next_cursor</span> of one answer as{" "}
            <span className="code">cursor</span> in the next request, until it is null.
          </dd>
          <dt>Refusals</dt>
          <dd>
            Are <span className="code">application/problem+json</span>. Go by{" "}
            <span className="code">code</span>, which stays as it is, and show{" "}
            <span className="code">title</span> to people. What you may not know about answers 404.
          </dd>
          <dt>Limits</dt>
          <dd>
            600 requests a minute for each key, 3,000 for the organization. After that you get 429,
            and <span className="code">Retry-After</span> says how many seconds to wait.
          </dd>
          <dt>Values</dt>
          <dd>
            Moments are in UTC, due dates are plain dates, durations are in seconds, and money is in
            the smallest unit of its currency.
          </dd>
        </dl>
      </section>

      <section aria-labelledby="api-all">
        <h2 id="api-all">Everything a key opens</h2>
        <p className="quiet">
          How people sign in, who belongs to the organization, its plan and its keys are for people
          only. The same list for machines is at{" "}
          <Tip text="An OpenAPI description, for tools that make a client from it">
            <a href="/v1/openapi.json">
              <span className="code">/v1/openapi.json</span>
            </a>
          </Tip>
          .
        </p>
        <div className="narrow api-find">
          <SearchInput
            label="Find"
            help="Looks at what a request does, its method and its address"
            value={typed}
            onChange={setTyped}
          />
        </div>
        {isError && <p role="alert">The list did not load. Open the page again.</p>}
        {!found && !isError && <p role="status">Loading the list</p>}
        {found && shown.length === 0 && <p role="status">Nothing by that name.</p>}
        {shown.map(([tag, all]) => (
          <section key={tag} className="api-group" aria-label={tag}>
            <h3>{tag.charAt(0).toUpperCase() + tag.slice(1)}</h3>
            {all.map((e) => (
              <Entry key={e.id} endpoint={e} />
            ))}
          </section>
        ))}
      </section>
    </main>
  );
}

const matches = (e: Endpoint, wanted: string) =>
  `${e.title} ${e.method} ${e.path}`.toLowerCase().includes(wanted);

function Entry({ endpoint: e }: { endpoint: Endpoint }) {
  // Drawn when opened. There are close to two hundred
  const [open, setOpen] = useState(false);
  return (
    <details className="api-entry" onToggle={(t) => setOpen(t.currentTarget.open)}>
      <summary>
        <span className="api-title">{e.title}</span>
        <span className="api-endpoint">
          <span className="tag code">{e.method}</span>{" "}
          <span className="code">{e.path.replace("/v1/orgs/{org_id}", "…") || "…"}</span>
        </span>
      </summary>
      {open && (
        <div className="api-body">
          <p className="api-endpoint">
            <span className="tag code">{e.method}</span> <span className="code">{e.path}</span>
          </p>
          {e.about && <p>{e.about}</p>}
          <Fields title="Parameters" lines={e.parameters} />
          <Fields title="Send" lines={e.body} />
          <Fields title={e.many ? "Answers a list of" : "Answers"} lines={e.answer} plain />
        </div>
      )}
    </details>
  );
}

function Fields({ title, lines, plain }: { title: string; lines: FieldLine[]; plain?: boolean }) {
  if (lines.length === 0) return null;
  return (
    <>
      <h4>{title}</h4>
      <ul className="api-fields">
        {lines.map((l) => (
          <li key={l.name}>
            <span className="code">{l.name}</span> {l.type}
            {l.required && !plain && ", required"}
            {l.about && <span className="quiet under">{l.about}</span>}
          </li>
        ))}
      </ul>
    </>
  );
}

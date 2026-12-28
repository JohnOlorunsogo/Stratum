/** The documentation of Stratum. Open to anyone, like the page about the API. */
import { SearchInput } from "@stratum/ui";
import { Glyph, Mark } from "@stratum/ui/art";
import { Link, useLocation } from "@tanstack/react-router";
import {
  Fragment,
  type ReactNode,
  useDeferredValue,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { GROUPS, PAGES } from "./pages.ts";
import { type Block, type DocPage, find, pieces } from "./words.ts";

export function Docs({ slug }: { slug?: string | undefined }) {
  const page = PAGES.find((p) => p.slug === slug);
  const hash = useLocation({ select: (l) => l.hash });
  const heading = useRef<HTMLHeadingElement>(null);
  const first = useRef(true);

  // This page comes after the address is read, so it has to find its own place in itself
  useEffect(() => {
    const section = hash ? document.getElementById(hash) : null;
    if (section) section.scrollIntoView();
    else if (!first.current) {
      // Another page. Its title takes the focus, so whoever cannot see it change hears it
      scrollTo(0, 0);
      heading.current?.focus({ preventScroll: true });
    }
    first.current = false;
  }, [slug, hash]);

  return (
    <div className="docs">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="docs-side">
        <div className="docs-brand">
          <Link to="/docs" activeOptions={{ exact: true }} className="org-name">
            <Mark size={26} />
            <span>Documentation</span>
          </Link>
          <Link to="/">To Stratum</Link>
        </div>
        <Contents key={slug} />
      </header>
      <main id="content" tabIndex={-1} className="docs-main">
        <title>{`${page ? `${page.title} · ` : ""}Documentation · Stratum`}</title>
        {page ? (
          <Article page={page} heading={heading} />
        ) : (
          <Front missing={slug !== undefined} heading={heading} />
        )}
      </main>
    </div>
  );
}

const slim = matchMedia("(max-width: 900px)");
const onWidth = (tell: () => void) => {
  slim.addEventListener("change", tell);
  return () => slim.removeEventListener("change", tell);
};

/** On a narrow screen the list stands above the page, so it stays closed until asked for. */
function Fold({ when, children }: { when: boolean; children: ReactNode }) {
  if (!when) return children;
  return (
    <details className="docs-fold">
      <summary>All pages</summary>
      {children}
    </details>
  );
}

/** Every page, or what was found of them. */
function Contents() {
  const [typed, setTyped] = useState("");
  const wanted = useDeferredValue(typed).trim();
  const found = find(PAGES, wanted);
  const narrow = useSyncExternalStore(onWidth, () => slim.matches);
  return (
    <>
      <SearchInput label="Search the documentation" value={typed} onChange={setTyped} />
      <p className="visually-hidden" role="status">
        {wanted && `${found.length} found`}
      </p>
      {wanted ? (
        <nav aria-label="Found in the documentation" className="docs-found">
          {found.length === 0 && <p>Nothing about that. Try another word.</p>}
          <ul>
            {found.slice(0, 30).map(({ page, section, says }) => (
              <li key={`${page.slug} ${section.id}`}>
                <Link
                  to="/docs/$page"
                  params={{ page: page.slug }}
                  hash={section.id}
                  onClick={() => setTyped("")}
                >
                  <span className="docs-found-title">{section.title}</span>
                  <span className="docs-found-page">{page.title}</span>
                  <span className="docs-found-says">{says}</span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      ) : (
        <Fold when={narrow}>
          <nav aria-label="Documentation" className="docs-contents">
            {GROUPS.map((g) => (
              <Fragment key={g.title}>
                <h2 className="rail-title">{g.title}</h2>
                <ul>
                  {g.pages.map((p) => (
                    <li key={p.slug}>
                      <Link to="/docs/$page" params={{ page: p.slug }} className="rail-link">
                        <Glyph name={p.glyph} size={18} />
                        <span>{p.title}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </Fragment>
            ))}
          </nav>
        </Fold>
      )}
    </>
  );
}

type HeadingRef = React.RefObject<HTMLHeadingElement | null>;

function Front({ missing, heading }: { missing: boolean; heading: HeadingRef }) {
  return (
    <article className="docs-article">
      <header className="docs-head">
        <h1 ref={heading} tabIndex={-1}>
          {missing ? "No such page" : "How Stratum works"}
        </h1>
        <p className="docs-about">
          {missing
            ? "It may have moved. Everything there is to read is listed here."
            : "Plan, time, budget and client approval in one place, explained screen by screen."}
        </p>
      </header>
      {GROUPS.map((g) => (
        <section key={g.title} aria-label={g.title} className="docs-group">
          <h2>{g.title}</h2>
          <p>{g.about}</p>
          <ul className="docs-cards">
            {g.pages.map((p) => (
              <li key={p.slug}>
                <Link to="/docs/$page" params={{ page: p.slug }} className="docs-card">
                  <Glyph name={p.glyph} size={20} />
                  <span className="docs-card-title">{p.title}</span>
                  <span className="docs-card-about">{p.about}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </article>
  );
}

function Article({ page, heading }: { page: DocPage; heading: HeadingRef }) {
  const at = PAGES.indexOf(page);
  const [before, after] = [PAGES[at - 1], PAGES[at + 1]];
  return (
    <article className="docs-article">
      <header className="docs-head">
        <h1 ref={heading} tabIndex={-1}>
          {page.title}
        </h1>
        <p className="docs-about">{page.about}</p>
      </header>
      <nav aria-label="On this page" className="docs-here">
        <h2 className="rail-title">On this page</h2>
        <ul>
          {page.sections.map((s) => (
            <li key={s.id}>
              <Link
                to="/docs/$page"
                params={{ page: page.slug }}
                hash={s.id}
                activeOptions={{ includeHash: true }}
              >
                {s.title}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      {page.sections.map((s) => (
        <section key={s.id} id={s.id} aria-labelledby={`${s.id}-title`} className="docs-section">
          <h2 id={`${s.id}-title`}>{s.title}</h2>
          {s.who && (
            <p className="docs-who">
              <Glyph name="lock" size={14} />
              <span>{s.who}</span>
            </p>
          )}
          {s.body.map((b, i) => (
            // The text of a page never changes while it is open, so its place can name it
            <Part key={i} block={b} about={s.title} />
          ))}
        </section>
      ))}
      <nav aria-label="More pages" className="docs-next">
        {before && (
          <Link to="/docs/$page" params={{ page: before.slug }}>
            <span>Before this</span>
            {before.title}
          </Link>
        )}
        {after && (
          <Link to="/docs/$page" params={{ page: after.slug }} data-after="">
            <span>Next</span>
            {after.title}
          </Link>
        )}
      </nav>
    </article>
  );
}

function Part({ block, about }: { block: Block; about: string }) {
  if (typeof block === "string") {
    return (
      <p>
        <Marked>{block}</Marked>
      </p>
    );
  }
  if ("steps" in block || "list" in block) {
    const steps = "steps" in block;
    const items = (steps ? block.steps : block.list).map((t) => (
      <li key={t}>
        <Marked>{t}</Marked>
      </li>
    ));
    return steps ? <ol className="docs-steps">{items}</ol> : <ul>{items}</ul>;
  }
  if ("terms" in block) {
    return (
      <dl>
        {block.terms.map(([term, meaning]) => (
          <div key={term}>
            <dt>
              <Marked>{term}</Marked>
            </dt>
            <dd>
              <Marked>{meaning}</Marked>
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  if ("table" in block) {
    const { head, rows } = block.table;
    return (
      // biome-ignore lint/a11y/noNoninteractiveTabindex: it scrolls sideways when narrow
      <section className="docs-table" tabIndex={0} aria-label={`Table: ${about}`}>
        <table>
          <thead>
            <tr>
              {head.map((h) => (
                <th key={h} scope="col">
                  <Marked>{h}</Marked>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([first = "", ...rest]) => (
              <tr key={first}>
                <th scope="row">
                  <Marked>{first}</Marked>
                </th>
                {rest.map((cell, i) => (
                  <td key={head[i + 1]}>
                    <Marked>{cell}</Marked>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    );
  }
  if ("code" in block) {
    return (
      // biome-ignore lint/a11y/noNoninteractiveTabindex: it scrolls sideways when narrow
      <section className="api-example" tabIndex={0} aria-label={`Example: ${about}`}>
        <pre className="code">{block.code}</pre>
      </section>
    );
  }
  const careful = "careful" in block;
  return (
    <div className="docs-note" data-tone={careful ? "careful" : undefined}>
      {careful && <Glyph name="warning" size={18} />}
      <p>
        <strong>{careful ? "Careful. " : "Good to know. "}</strong>
        <Marked>{careful ? block.careful : block.note}</Marked>
      </p>
    </div>
  );
}

function Marked({ children }: { children: string }) {
  return pieces(children).map((p, i) => {
    const key = `${i} ${p.text}`;
    if (p.kind === "strong") return <strong key={key}>{p.text}</strong>;
    if (p.kind === "code") {
      return (
        <code key={key} className="code">
          {p.text}
        </code>
      );
    }
    if (p.kind !== "link") return p.text;
    // To a place in Stratum, or elsewhere
    if (/^(\/|https:)/.test(p.to)) {
      return (
        <a key={key} href={p.to}>
          {p.text}
        </a>
      );
    }
    const [page = "", hash] = p.to.split("#");
    return (
      <Link key={key} to="/docs/$page" params={{ page }} {...(hash ? { hash } : {})}>
        {p.text}
      </Link>
    );
  });
}

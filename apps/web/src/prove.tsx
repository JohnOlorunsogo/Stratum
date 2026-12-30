/** Proving who you are: to sign in, and again before a sensitive change. */
import { ApiError, data } from "@stratum/api-client";
import { Button, Dialog, Field } from "@stratum/ui";
import { askPasskey, passkeysWork } from "@stratum/ui/passkey";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { type FormEvent, useState, useSyncExternalStore } from "react";
import { Cancelled, useAction } from "./action.ts";
import { api, meQuery, queries } from "./data.ts";
import { Problem } from "./parts.tsx";

export const PROVIDERS = { google: "Google", microsoft: "Microsoft" } as const;
export type Provider = keyof typeof PROVIDERS;

export const methodsQuery = queryOptions({
  queryKey: ["methods"],
  queryFn: () => data(api.GET("/v1/me/methods")),
});
export const providersQuery = queryOptions({
  queryKey: ["providers"],
  queryFn: () => data(api.GET("/v1/auth/providers")),
  staleTime: Number.POSITIVE_INFINITY,
});

interface Goal {
  /** True: the session stays, and only notes that it is still you. */
  confirm: boolean;
  onDone: () => unknown;
}

export function PasskeyButton({ confirm, onDone }: Goal) {
  const { busy, problem, run } = useAction();
  const use = async () => {
    const offer = await data(api.POST("/v1/auth/passkey/options"));
    const credential = await askPasskey(offer.options);
    await api.POST("/v1/auth/passkey", { body: { flow: offer.flow, credential, confirm } });
    await onDone();
  };
  return (
    <div className="stack prove-wide">
      <Button
        kind="primary"
        isDisabled={busy}
        tip="Your device asks for your fingerprint, face or PIN"
        onPress={() => void run(use)}
      >
        {busy ? "Waiting for your device…" : "Use a passkey"}
      </Button>
      <Problem>{problem}</Problem>
    </div>
  );
}

/** A password, then a code. `email` is given when we already know who it is. */
export function PasswordForm({ confirm, onDone, email }: Goal & { email?: string }) {
  const [typed, setTyped] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [flow, setFlow] = useState<string | null>(null);
  const { busy, problem, run } = useAction();

  async function submit(e: FormEvent) {
    e.preventDefault();
    await run(async () => {
      if (flow === null) {
        const body = { email: email ?? typed.trim(), password };
        setFlow((await data(api.POST("/v1/auth/password", { body }))).flow);
        return;
      }
      try {
        await api.POST("/v1/auth/second-factor", { body: { flow, code, confirm } });
      } catch (e) {
        // Too slow, or too many wrong codes: back to the password
        if (e instanceof ApiError && e.code === "expired") setFlow(null);
        setCode("");
        throw e;
      }
      await onDone();
    });
  }

  return (
    <form onSubmit={submit} className="stack prove-wide">
      {flow === null ? (
        <>
          {email === undefined && (
            <Field
              label="Email"
              type="email"
              autoComplete="username"
              value={typed}
              onChange={setTyped}
              isRequired
            />
          )}
          <Field
            label="Password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={setPassword}
            isRequired
          />
        </>
      ) : (
        <Field
          key="code"
          label="Code"
          hint="From your authenticator app, or one of your recovery codes"
          autoComplete="one-time-code"
          value={code}
          onChange={setCode}
          isCode
          isRequired
          autoFocus
        />
      )}
      <Problem>{problem}</Problem>
      <Button
        type="submit"
        isDisabled={busy}
        tip={
          flow === null
            ? "Next we ask for a code from your authenticator app"
            : "Each code works only once"
        }
      >
        {flow === null ? "Continue with password" : "Check code"}
      </Button>
    </form>
  );
}

const PROVIDER_TIPS = {
  sign_in: "You sign in on their page and come back here",
  link: "You sign in there once. After that it opens this account",
  confirm: "They ask you to sign in again, then you come back here",
};

interface ProviderProps {
  only?: Provider[];
  purpose: "sign_in" | "link" | "confirm";
  back: string;
}

export function ProviderButtons({ only, purpose, back }: ProviderProps) {
  const { data: enabled = [] } = useQuery(providersQuery);
  const { busy, problem, run } = useAction();
  const shown = enabled.filter((p) => !only || only.includes(p));
  if (shown.length === 0) return null;
  const go = async (name: Provider) => {
    const { url } = await data(
      api.POST("/v1/auth/provider/{name}", { params: { path: { name } }, body: { purpose, back } }),
    );
    location.assign(url);
    await new Promise(() => {}); // Stay busy until the page has gone
  };
  return (
    <>
      <div className="row">
        {shown.map((p) => (
          <Button
            key={p}
            isDisabled={busy}
            tip={PROVIDER_TIPS[purpose]}
            onPress={() => void run(() => go(p))}
          >
            {purpose === "link" ? `Add ${PROVIDERS[p]}` : `Continue with ${PROVIDERS[p]}`}
          </Button>
        ))}
      </div>
      <Problem>{problem}</Problem>
    </>
  );
}

/** Off to the organization's own sign-in, and back to this page. */
export function SsoButton(props: { org: string; name: string; again?: boolean; kind?: "primary" }) {
  const { org: org_id, name, again = false, kind = "plain" } = props;
  const { busy, problem, run } = useAction();
  const go = async () => {
    const search = new URLSearchParams(location.search);
    search.delete("problem");
    const back = location.pathname + (search.size ? `?${search}` : "");
    const { url } = await data(
      api.POST("/v1/auth/sso/{org_id}", { params: { path: { org_id } }, body: { back, again } }),
    );
    location.assign(url);
    await new Promise(() => {}); // Stay busy until the page has gone
  };
  return (
    <>
      <Button
        kind={kind}
        isDisabled={busy}
        tip="Opens the sign-in page of the organization, then brings you back"
        onPress={() => void run(go)}
      >
        Continue through {name}
      </Button>
      <Problem>{problem}</Problem>
    </>
  );
}

/** For someone who only ever came in through an organization. */
function FirstOwnWay({ email }: { email: string }) {
  const [sent, setSent] = useState(false);
  const { busy, problem, run } = useAction();
  const send = async () => {
    await api.POST("/v1/auth/recover", { body: { email } });
    setSent(true);
  };
  return (
    <>
      <p>
        No way of your own to sign in yet? We can email you a link to set up a passkey or a
        password. It opens everything that your organization’s sign-in does not.
      </p>
      <Problem>{problem}</Problem>
      <Button
        isDisabled={busy || sent}
        tip="The link lets you set up a passkey or password of your own"
        onPress={() => void run(send)}
      >
        Email me a link
      </Button>
      <p role="status">{sent && `On its way to ${email}`}</p>
    </>
  );
}

/** The second factor, for someone who came in with Google or Microsoft. */
export function CodeForm({ onDone }: { onDone: () => unknown }) {
  const [code, setCode] = useState("");
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      try {
        await surely(() => api.POST("/v1/me/second-factor", { body: { code } }));
      } catch (e) {
        setCode("");
        throw e;
      }
      await onDone();
    });
  };
  return (
    <form onSubmit={submit} className="stack prove-wide">
      <Field
        label="Code"
        hint="From your authenticator app, or one of your recovery codes"
        autoComplete="one-time-code"
        value={code}
        onChange={setCode}
        isCode
        isRequired
      />
      <Problem>{problem}</Problem>
      <Button type="submit" isDisabled={busy}>
        Check code
      </Button>
    </form>
  );
}

/** Any way to sign in that this person has. `strong`: only ways that count as two factors. */
export function Prove({ onDone, strong = false }: { onDone: () => unknown; strong?: boolean }) {
  const { data: me } = useSuspenseQuery(meQuery);
  // Someone let in by an organization's system does not learn how this person signs in elsewhere
  const { data: methods } = useQuery({ ...methodsQuery, enabled: me.own });
  if (me.own && !methods) return <p role="status">Loading your ways to sign in</p>;
  const has = new Set(
    methods ? methods.items.map((m) => m.kind) : (["passkey", "password"] as const),
  );
  const done = async () => {
    await queries.invalidateQueries({ queryKey: ["me"] });
    await onDone();
  };
  const own = has.has("passkey") || has.has("password");
  // Counts inside that organization, and to open the app on a phone
  const at = location.pathname;
  const through = me.organizations.filter(
    (o) => o.single_sign_on && (at.startsWith(`/o/${o.id}`) || (at === "/phone" && !me.own)),
  );
  return (
    <div className="stack">
      {!strong && through.map((o) => <SsoButton key={o.id} org={o.id} name={o.name} again />)}
      {has.has("passkey") && passkeysWork() && <PasskeyButton confirm onDone={done} />}
      {has.has("password") && <PasswordForm confirm onDone={done} email={me.user.email} />}
      {strong && !has.has("password") && <CodeForm onDone={done} />}
      {!strong && !own && (
        <ProviderButtons
          only={(["google", "microsoft"] as const).filter((p) => has.has(p))}
          purpose="confirm"
          back={location.pathname}
        />
      )}
      {!me.own && !strong && <ProviderButtons purpose="confirm" back={location.pathname} />}
      {!me.own && <FirstOwnWay email={me.user.email} />}
    </div>
  );
}

// --- asking again before a sensitive change ----------------------------------

type Why = "confirm_sign_in" | "second_factor_first";
interface Question {
  why: Why;
  answer: (sure: boolean) => void;
}
let question: Question | null = null;
const watchers = new Set<() => void>();
const ask = (next: Question | null) => {
  question = next;
  for (const w of watchers) w();
};
const watch = (w: () => void) => {
  watchers.add(w);
  return () => watchers.delete(w);
};

/** Do it. If that needs a fresh or a stronger sign-in, ask for one and do it again. */
export async function surely<T>(action: () => Promise<T>): Promise<T> {
  // At most one question of each kind, so a server that keeps asking cannot trap anyone here
  const asked = new Set<string>();
  for (;;) {
    try {
      return await action();
    } catch (e) {
      const why = e instanceof ApiError ? e.code : "";
      if ((why !== "confirm_sign_in" && why !== "second_factor_first") || asked.has(why)) throw e;
      asked.add(why);
      if (!(await new Promise<boolean>((answer) => ask({ why, answer })))) throw new Cancelled();
    }
  }
}

/** Put once near the top of the app. */
export function ConfirmDialog() {
  const open = useSyncExternalStore(watch, () => question);
  const answer = (sure: boolean) => {
    ask(null);
    open?.answer(sure);
  };
  return (
    <Dialog title="Confirm it is you" isOpen={open !== null} onClose={() => answer(false)}>
      <p>
        {open?.why === "second_factor_first"
          ? "This change needs your second factor too."
          : "This change needs a sign-in of your own from the last 10 minutes."}
      </p>
      {open && (
        <Prove
          key={open.why}
          strong={open.why === "second_factor_first"}
          onDone={() => answer(true)}
        />
      )}
      <Button kind="quiet" onPress={() => answer(false)}>
        Cancel
      </Button>
    </Dialog>
  );
}

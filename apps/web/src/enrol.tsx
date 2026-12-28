/** Setting up a way to sign in: for a new account, and after losing the old way. */
import { ApiError, data } from "@stratum/api-client";
import { Button, Check, Field } from "@stratum/ui";
import { createPasskey, passkeysWork } from "@stratum/ui/passkey";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { useAction } from "./action.ts";
import { api, forget } from "./data.ts";
import { tokenFor } from "./emailed.ts";
import { Plate, Problem } from "./parts.tsx";
import { PROVIDERS } from "./prove.tsx";

export function Expired() {
  return (
    <Plate title="This link no longer works" scene="gone">
      <p>It may be too old, or it was already used. You can ask for a new one.</p>
      <p className="links">
        <Link to="/sign-in">Sign in</Link>
        <Link to="/sign-up">Create an account</Link>
        {/* A full load, so the page asks for an address instead of trying this link again */}
        <Link to="/recover" reloadDocument>
          Can’t sign in?
        </Link>
      </p>
    </Plate>
  );
}

const TITLES = {
  sign_up: "Set up your account",
  reset: "Set up your sign-in again",
  recover: "Set up a new way to sign in",
};

type App = { secret: string; picture: string };

export function Enrol({ token, next }: { token: string; next: string }) {
  const about = useQuery({
    queryKey: ["enrol", token],
    queryFn: () => data(api.POST("/v1/auth/enrol", { body: { token } })),
    // The link is used up by finishing, so never ask twice
    staleTime: Number.POSITIVE_INFINITY,
  });
  const navigate = useNavigate();
  const [name, setName] = useState<string | null>(null);
  const [app, setApp] = useState<App | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const { busy, problem, run } = useAction();

  const enter = async () => {
    forget();
    await navigate({ href: next });
  };
  const finish = (welcome: { recovery_codes: string[] }) => {
    if (welcome.recovery_codes.length === 0) return enter();
    setCodes(welcome.recovery_codes);
  };

  if (codes) {
    return (
      <Plate
        key="codes"
        title="Keep your recovery codes"
        sheet={[3, 3]}
        stage="key"
        scene="security"
      >
        <RecoveryCodes codes={codes} onDone={enter} />
      </Plate>
    );
  }
  if (app) {
    return (
      <Plate key="app" title="Add your authenticator app" sheet={[2, 3]} stage="key">
        <p>Your password always works together with a code from an app on your phone.</p>
        <AppCode
          app={app}
          onCode={async (code) =>
            finish(await data(api.POST("/v1/auth/enrol/code", { body: { token, code } })))
          }
        />
      </Plate>
    );
  }

  if (!token || (about.error instanceof ApiError && about.error.status === 410)) return <Expired />;
  if (about.error) {
    return (
      <Plate title="This page did not load" scene="problem">
        <Problem>{about.error.message}</Problem>
      </Plate>
    );
  }
  if (!about.data) return <Plate title="Checking your link">{null}</Plate>;

  const { purpose, email, organization, provider } = about.data;
  const who = name ?? about.data.name;
  const body = { token, name: who.trim() };
  const withPasskey = async () => {
    const offer = await data(api.POST("/v1/auth/enrol/passkey/options", { body }));
    const credential = await createPasskey(offer.options);
    await finish(
      await data(
        api.POST("/v1/auth/enrol/passkey", { body: { ...body, flow: offer.flow, credential } }),
      ),
    );
  };
  const withProvider = async () =>
    finish(await data(api.POST("/v1/auth/enrol/provider", { body })));

  return (
    <Plate title={TITLES[purpose]} sheet={provider ? [1, 1] : [1, 3]} stage="build">
      <p>
        {purpose === "sign_up" && organization ? `You are joining ${organization} as ` : "For "}
        <strong>{email}</strong>
      </p>
      {purpose === "reset" && (
        <p>This removes every way you sign in today and ends all your sessions.</p>
      )}
      {purpose === "sign_up" && (
        <Field
          label="Your name"
          autoComplete="name"
          value={who}
          onChange={setName}
          maxLength={200}
        />
      )}
      <Problem>{problem}</Problem>
      {provider ? (
        <Button
          kind="primary"
          isDisabled={busy || !who.trim()}
          onPress={() => void run(withProvider)}
        >
          Continue with {PROVIDERS[provider]}
        </Button>
      ) : (
        <>
          {passkeysWork() && (
            <>
              <Button
                kind="primary"
                isDisabled={busy || !who.trim()}
                onPress={() => void run(withPasskey)}
              >
                Create a passkey
              </Button>
              <p className="quiet">
                Sign in with your fingerprint, face or device PIN. Nothing to remember, and nothing
                to steal.
              </p>
            </>
          )}
          <hr />
          <NewPassword
            email={email}
            isDisabled={!who.trim()}
            button="Use a password instead"
            onPassword={async (password) =>
              setApp(
                await data(api.POST("/v1/auth/enrol/password", { body: { ...body, password } })),
              )
            }
          />
        </>
      )}
    </Plate>
  );
}

interface NewPasswordProps {
  email: string;
  button: string;
  isDisabled?: boolean;
  onPassword: (password: string) => Promise<unknown>;
}

export function NewPassword({ email, button, isDisabled, onPassword }: NewPasswordProps) {
  const [password, setPassword] = useState("");
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(() => onPassword(password)).then((ok) => ok && setPassword(""));
  };
  return (
    <form onSubmit={submit} className="stack">
      {/* Tells a password manager which account this is for */}
      <input type="text" autoComplete="username" value={email} readOnly hidden />
      <Field
        label="New password"
        type="password"
        autoComplete="new-password"
        hint="At least 15 characters. Four unrelated words work well"
        value={password}
        onChange={setPassword}
        isRequired
      />
      <Problem>{problem}</Problem>
      <Button type="submit" isDisabled={busy || (isDisabled ?? false)}>
        {button}
      </Button>
    </form>
  );
}

export function AppCode({ app, onCode }: { app: App; onCode: (code: string) => Promise<unknown> }) {
  const [code, setCode] = useState("");
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(() => onCode(code));
  };
  return (
    <form onSubmit={submit} className="stack">
      <img className="qr" src={app.picture} alt="QR code for your authenticator app" />
      <p className="quiet">
        Can’t scan it? Type this key into the app instead:{" "}
        <span className="code secret">{app.secret.match(/.{1,4}/g)?.join(" ")}</span>
      </p>
      <Field
        label="Code from the app"
        help="Six digits that change every 30 seconds. If one is refused, wait for the next"
        autoComplete="one-time-code"
        value={code}
        onChange={setCode}
        isCode
        isRequired
      />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy}>
        Check code
      </Button>
    </form>
  );
}

export function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => unknown }) {
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);
  return (
    <>
      <p>
        If you lose your device, one of these gets you back in. Each works once. We cannot show them
        again, so keep them somewhere safe.
      </p>
      <ul className="codes code">
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
      <Button
        tip="Paste them into a password manager, or print them"
        onPress={() =>
          void navigator.clipboard.writeText(codes.join("\n")).then(() => setCopied(true))
        }
      >
        {copied ? "Copied" : "Copy all"}
      </Button>
      <Check isSelected={saved} onChange={setSaved}>
        I have saved these codes
      </Check>
      <Button kind="primary" isDisabled={!saved} onPress={() => void onDone()}>
        Continue
      </Button>
    </>
  );
}

// --- the pages that emailed links open ---------------------------------------

export function Start() {
  const [token] = useState(() => tokenFor("/start"));
  return <Enrol token={token} next="/" />;
}

export function Recover() {
  const [token] = useState(() => tokenFor("/recover"));
  const [enrol, setEnrol] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [gone, setGone] = useState(!token);
  const { busy, problem, run } = useAction();
  if (enrol) return <Enrol token={enrol} next="/" />;
  if (gone) return <Expired />;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      try {
        const reply = await data(api.POST("/v1/auth/recover/prove", { body: { token, code } }));
        setEnrol(reply.flow);
      } catch (e) {
        if (e instanceof ApiError && e.code === "expired") setGone(true);
        throw e;
      }
    });
  };
  return (
    <Plate title="One more proof" stage="key">
      <p>Your email is confirmed. Now a code that only you have.</p>
      <form onSubmit={submit} className="stack">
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
        <Button type="submit" kind="primary" isDisabled={busy}>
          Continue
        </Button>
      </form>
    </Plate>
  );
}

export function Invitation() {
  const [token] = useState(() => tokenFor("/invitation"));
  const navigate = useNavigate();
  const { busy, problem, run } = useAction();
  const state = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => data(api.POST("/v1/auth/invitation", { body: { token } })),
    staleTime: Number.POSITIVE_INFINITY,
    enabled: Boolean(token),
  });
  if (!token || (state.error instanceof ApiError && state.error.status === 410)) return <Expired />;
  if (state.error) {
    return (
      <Plate title="This page did not load" scene="problem">
        <Problem>{state.error.message}</Problem>
      </Plate>
    );
  }
  if (!state.data) return <Plate title="Checking your invitation">{null}</Plate>;
  const { next, organization, org_id, email, flow } = state.data;
  if (next === "new" && flow) return <Enrol token={flow} next={`/o/${org_id}`} />;

  const join = async () => {
    await api.POST("/v1/me/join/{org_id}", { params: { path: { org_id } } });
    forget();
    await navigate({ to: "/o/$org", params: { org: org_id } });
  };
  const change = async () => {
    await api.POST("/v1/auth/sign-out");
    await state.refetch();
  };
  return (
    <Plate title={`Join ${organization}`} stage="welcome">
      <p>
        This invitation is for <strong>{email}</strong>.
      </p>
      <Problem>{problem}</Problem>
      {next === "join" && (
        <Button kind="primary" isDisabled={busy} onPress={() => void run(join)}>
          Join {organization}
        </Button>
      )}
      {next === "sign_in" && (
        <>
          <p>You already have an account. Sign in, and the invitation will be waiting there.</p>
          <p className="links">
            <Link to="/sign-in" search={{ back: "/organizations" }}>
              Sign in
            </Link>
          </p>
        </>
      )}
      {next === "other_account" && (
        <>
          <p>You are signed in with another account.</p>
          <Button
            isDisabled={busy}
            tip="The invitation stays open, so you can go on with the right account"
            onPress={() => void run(change)}
          >
            Sign out of that one
          </Button>
        </>
      )}
    </Plate>
  );
}

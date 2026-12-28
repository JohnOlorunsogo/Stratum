/** A person's own account: their name, how they sign in, where they are signed in. */
import { type AppSetup, data, type MethodInfo } from "@stratum/api-client";
import { Button, Dialog, Field, Notice, Pick } from "@stratum/ui";
import { createPasskey, passkeysWork } from "@stratum/ui/passkey";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { problemIn, useAction } from "./action.ts";
import { TimeOff } from "./calendars.tsx";
import { api, forget, meQuery, queries } from "./data.ts";
import { download } from "./download.ts";
import { AppCode, NewPassword, RecoveryCodes } from "./enrol.tsx";
import { Page, Problem, Section, Sure, when } from "./parts.tsx";
import { methodsQuery, PROVIDERS, Prove, ProviderButtons, surely } from "./prove.tsx";
import { chooseTheme, type Theme, useTheme } from "./theme.ts";
import { YourPicture } from "./your-picture.tsx";

const sessionsQuery = queryOptions({
  queryKey: ["sessions"],
  queryFn: () => data(api.GET("/v1/me/sessions")),
});

export function Account() {
  const { problem } = useSearch({ from: "/inside/account" });
  const { data: me } = useSuspenseQuery(meQuery);
  if (!me.own) return <ThroughCompany />;
  return (
    <Page title="Your account">
      <Problem>{problemIn(problem)}</Problem>
      <YourName />
      <Section
        title="Ways to sign in"
        about="Keep at least two, so losing one device does not lock you out."
      >
        <MethodList />
        <AddMethods />
      </Section>
      <Appearance />
      <Away />
      <RecoverySection />
      <Sessions />
      <YourData />
    </Page>
  );
}

/** An organization vouched for them. Its administrators could do that for anyone they add. */
function ThroughCompany() {
  const { data: me } = useSuspenseQuery(meQuery);
  return (
    <Page title="Your account">
      <Section title={me.user.name} about={me.user.email}>
        <p>
          You came in through your organization. That opens your work there, not the rest of your
          account: your name, how you sign in and where you are signed in.
        </p>
      </Section>
      <Section title="Open the rest" about="Show once that it is you, in a way of your own.">
        <Prove onDone={changed} />
      </Section>
      <Appearance />
      <Away />
    </Page>
  );
}

const LOOKS: { id: Theme; text: string }[] = [
  { id: "system", text: "Same as this device" },
  { id: "light", text: "Light" },
  { id: "dark", text: "Dark" },
];

function Appearance() {
  const { theme } = useTheme();
  return (
    <Section title="Appearance" about="Only for this browser.">
      <Pick label="Theme" value={theme} choices={LOOKS} onChange={chooseTheme} />
    </Section>
  );
}

function Away() {
  const { data: me } = useSuspenseQuery(meQuery);
  const open = me.organizations.filter((o) => !o.need);
  const [org, setOrg] = useState(open[0]?.id ?? "");
  if (open.length === 0) return null;
  return (
    <Section
      title="Time off"
      about="Plans keep these days free of your work. Colleagues see only that dates move, not why."
    >
      {open.length > 1 && (
        <Pick
          label="Organization"
          value={org}
          choices={open.map((o) => ({ id: o.id, text: o.name }))}
          onChange={setOrg}
        />
      )}
      <TimeOff key={org} org={org} user={me.user.id} />
    </Section>
  );
}

function YourName() {
  const { data: me } = useSuspenseQuery(meQuery);
  const [name, setName] = useState(me.user.name);
  const { busy, problem, run } = useAction();
  const save = async () => {
    await api.PATCH("/v1/me", { body: { name: name.trim() } });
    await Promise.all([
      queries.invalidateQueries({ queryKey: ["me"] }),
      queries.invalidateQueries({ queryKey: ["members"] }),
    ]);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(save);
  };
  return (
    <Section title="You" about={me.user.email}>
      <YourPicture />
      <form onSubmit={submit} className="stack">
        <Field
          label="Name"
          help="Everyone you work with sees it, clients too"
          autoComplete="name"
          value={name}
          onChange={setName}
          maxLength={200}
        />
        <Problem>{problem}</Problem>
        <Button type="submit" isDisabled={busy || !name.trim() || name.trim() === me.user.name}>
          Save name
        </Button>
      </form>
    </Section>
  );
}

const KINDS: Record<MethodInfo["kind"], string> = {
  passkey: "Passkey",
  password: "Password",
  totp: "Authenticator app",
  ...PROVIDERS,
};

const changed = () =>
  Promise.all([
    queries.invalidateQueries({ queryKey: ["methods"] }),
    queries.invalidateQueries({ queryKey: ["me"] }),
    queries.invalidateQueries({ queryKey: ["sessions"] }),
  ]);

function MethodList() {
  const { data: methods } = useQuery(methodsQuery);
  const [going, setGoing] = useState<MethodInfo | null>(null);
  if (!methods) return <p role="status">Loading</p>;
  const title = (m: MethodInfo) =>
    m.kind === "passkey" && m.name && m.name !== "Passkey" ? `Passkey, ${m.name}` : KINDS[m.kind];
  return (
    <>
      <ul className="lines">
        {methods.items.map((m) => (
          <li key={m.id}>
            <div>
              <p className="line-title">{title(m)}</p>
              <p className="quiet">
                {m.last_used_at ? <>Last used {when(m.last_used_at)}</> : "Not used yet"}
              </p>
            </div>
            <Button kind="quiet" aria-label={`Remove ${title(m)}`} onPress={() => setGoing(m)}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
      <Sure
        title={going ? `Remove ${title(going)}?` : ""}
        button="Remove"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          const method_id = going?.id as string;
          await surely(() =>
            api.DELETE("/v1/me/methods/{method_id}", { params: { path: { method_id } } }),
          );
          await changed();
        }}
      >
        <p>You can no longer sign in with it. You can add it again later.</p>
      </Sure>
    </>
  );
}

/** Everything that can be added. Also shown when an organization asks for a second factor. */
export function AddMethods() {
  const { data: methods } = useQuery(methodsQuery);
  const { busy, problem, run } = useAction();
  const [app, setApp] = useState<AppSetup | null>(null);
  const [password, setPassword] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);
  const { data: me } = useSuspenseQuery(meQuery);
  if (!methods) return null;
  const has = new Set(methods.items.map((m) => m.kind));

  const added = async (made: string[]) => {
    // Shown before anything else loads again, because they are shown only once
    if (made.length > 0) setCodes(made);
    else await changed();
  };
  const addPasskey = async () => {
    const offer = await surely(() => data(api.POST("/v1/me/passkeys/options")));
    const credential = await createPasskey(offer.options);
    const body = { flow: offer.flow, credential, name: deviceName() };
    await added((await data(api.POST("/v1/me/passkeys", { body }))).recovery_codes);
  };
  const addApp = async () => setApp(await surely(() => data(api.POST("/v1/me/app"))));
  const confirmApp = async (code: string) => {
    const body = { flow: app?.flow as string, code };
    const { recovery_codes } = await surely(() => data(api.POST("/v1/me/app/confirm", { body })));
    setApp(null);
    await added(recovery_codes);
  };
  const savePassword = async (value: string) => {
    await surely(() => api.PUT("/v1/me/password", { body: { password: value } }));
    setPassword(false);
    await changed();
  };

  return (
    <>
      <div className="row">
        {passkeysWork() && (
          <Button
            isDisabled={busy}
            tip="Fingerprint, face or device PIN. It counts as two factors by itself"
            onPress={() => void run(addPasskey)}
          >
            Add a passkey
          </Button>
        )}
        <Button
          isDisabled={busy}
          tip={
            has.has("totp")
              ? "The codes of the app you have now stop working"
              : "Gives a new code every 30 seconds. A password needs it"
          }
          onPress={() => void run(addApp)}
        >
          {has.has("totp") ? "Replace authenticator app" : "Add an authenticator app"}
        </Button>
        {has.has("totp") && (
          <Button
            isDisabled={busy}
            tip={
              has.has("password")
                ? "Your other devices are signed out"
                : "It always works together with a code from your app"
            }
            onPress={() => setPassword(true)}
          >
            {has.has("password") ? "Change password" : "Add a password"}
          </Button>
        )}
      </div>
      <Problem>{problem}</Problem>
      <ProviderButtons
        only={(["google", "microsoft"] as const).filter((p) => !has.has(p))}
        purpose="link"
        back="/account"
      />
      <Dialog title="Add an authenticator app" isOpen={app !== null} onClose={() => setApp(null)}>
        {app && <AppCode app={app} onCode={confirmApp} />}
      </Dialog>
      <Dialog
        title={has.has("password") ? "Change password" : "Add a password"}
        isOpen={password}
        onClose={() => setPassword(false)}
      >
        <p>Other devices are signed out when you change it.</p>
        <NewPassword email={me.user.email} button="Save password" onPassword={savePassword} />
      </Dialog>
      <CodesDialog
        codes={codes}
        onDone={() => {
          setCodes(null);
          void changed();
        }}
      />
    </>
  );
}

function CodesDialog({ codes, onDone }: { codes: string[] | null; onDone: () => void }) {
  return (
    // Nothing but the button closes it: these are never shown again
    <Dialog title="Keep your recovery codes" isOpen={codes !== null} onClose={null}>
      {codes && <RecoveryCodes codes={codes} onDone={onDone} />}
    </Dialog>
  );
}

function deviceName(): string {
  const found = /iPhone|iPad|Android|Mac|Windows|Linux/.exec(navigator.userAgent)?.[0];
  return found ?? "Passkey";
}

function RecoverySection() {
  const { data: methods } = useQuery(methodsQuery);
  const [asking, setAsking] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);
  if (!methods?.items.some((m) => m.kind === "passkey" || m.kind === "totp")) return null;
  const left = methods.recovery_codes_left;
  return (
    <Section title="Recovery codes" about="For when you have lost your device.">
      <p>
        {left === 0
          ? "You have none left."
          : `${left} of your codes ${left === 1 ? "is" : "are"} unused.`}
      </p>
      {left < 3 && (
        <Notice>
          <p>Make new ones now, while you can still sign in.</p>
        </Notice>
      )}
      <Button
        tip="Ten codes that each work once. Your old ones stop working"
        onPress={() => setAsking(true)}
      >
        Make new codes
      </Button>
      <Sure
        title="Make new recovery codes?"
        button="Make new codes"
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={async () =>
          setCodes((await surely(() => data(api.POST("/v1/me/recovery-codes")))).recovery_codes)
        }
      >
        <p>The ones you have now stop working.</p>
      </Sure>
      <CodesDialog
        codes={codes}
        onDone={() => {
          setCodes(null);
          void changed();
        }}
      />
    </Section>
  );
}

function Sessions() {
  const { data: sessions } = useQuery(sessionsQuery);
  const { busy, problem, run } = useAction();
  const reload = () => queries.invalidateQueries({ queryKey: ["sessions"] });
  const end = async (session_id: string) => {
    await api.DELETE("/v1/me/sessions/{session_id}", { params: { path: { session_id } } });
    await reload();
  };
  const endOthers = async () => {
    await api.POST("/v1/me/sessions/end-others");
    await reload();
  };
  return (
    <Section title="Where you are signed in" about="End any you do not recognize.">
      {!sessions && <p role="status">Loading</p>}
      <ul className="lines">
        {sessions?.map((s) => (
          <li key={s.id}>
            <div>
              <p className="line-title">{s.device}</p>
              <p className="quiet">
                {s.current ? "This device" : <>Last used {when(s.last_used_at)}</>}
                {s.ip && <> · {s.ip}</>}
              </p>
            </div>
            {!s.current && (
              <Button
                kind="quiet"
                aria-label={`End the session on ${s.device}`}
                isDisabled={busy}
                onPress={() => void run(() => end(s.id))}
              >
                End
              </Button>
            )}
          </li>
        ))}
      </ul>
      <Problem>{problem}</Problem>
      {(sessions?.length ?? 0) > 1 && (
        <Button
          isDisabled={busy}
          tip="Signs you out everywhere but here, phones too"
          onPress={() => void run(endOthers)}
        >
          End all others
        </Button>
      )}
    </Section>
  );
}

function YourData() {
  const { data: me } = useSuspenseQuery(meQuery);
  const navigate = useNavigate();
  const { busy, problem, run } = useAction();
  const [leaving, setLeaving] = useState(false);
  const [email, setEmail] = useState("");
  return (
    <Section
      title="Your data"
      about="What you wrote and entered, as a file. Or delete the account for good."
    >
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          isDisabled={busy}
          tip="Your details and what you wrote and entered in each organization, as JSON"
          onPress={() =>
            void run(async () => {
              const copy = await surely(() => data(api.GET("/v1/me/copy", { parseAs: "blob" })));
              download(copy, "stratum-my-data.json");
            })
          }
        >
          Download a copy
        </Button>
        <Button
          tip="Shows what goes and what stays, and asks for your email address first"
          onPress={() => {
            setEmail("");
            setLeaving(true);
          }}
        >
          Delete your account
        </Button>
      </div>
      <Sure
        title="Delete your account?"
        button="Delete it for good"
        isOpen={leaving}
        onClose={() => setLeaving(false)}
        onSure={async () => {
          await surely(() => api.POST("/v1/me/deletion", { body: { email } }));
          await navigate({ to: "/sign-in" });
          forget();
        }}
      >
        <p>
          Your name, your ways to sign in and your settings are deleted now, and nobody can bring
          them back. Your open tasks lose their owner.
        </p>
        <p>
          What you did for an organization stays there, under “Former member”: tasks, comments,
          files, approvals and hours. It is theirs to keep.
        </p>
        <Field
          label={`Type ${me.user.email} to go on`}
          value={email}
          onChange={setEmail}
          autoComplete="off"
          isRequired
        />
      </Sure>
    </Section>
  );
}

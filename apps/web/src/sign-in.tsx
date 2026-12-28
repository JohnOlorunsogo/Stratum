import { Button, Field, Tip } from "@stratum/ui";
import { passkeysWork } from "@stratum/ui/passkey";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { problemIn, useAction } from "./action.ts";
import { api, forget } from "./data.ts";
import { Plate, Problem } from "./parts.tsx";
import { PasskeyButton, PasswordForm, ProviderButtons } from "./prove.tsx";
import { ownPage } from "./session.ts";

export function SignIn() {
  const { back, problem } = useSearch({ from: "/sign-in" });
  const navigate = useNavigate();
  const done = async () => {
    forget();
    await navigate({ href: ownPage(back) });
  };
  return (
    <Plate title="Sign in" announce={false}>
      <Problem>{problemIn(problem)}</Problem>
      {passkeysWork() && <PasskeyButton confirm={false} onDone={done} />}
      <ProviderButtons purpose="sign_in" back={ownPage(back)} />
      <hr />
      <PasswordForm confirm={false} onDone={done} />
      <p className="links">
        <Link to="/sign-up">Create an account</Link>
        <Tip text="For organizations with a sign-in system of their own">
          <Link to="/single-sign-on" search={back ? { back } : {}}>
            Sign in through your company
          </Link>
        </Tip>
        <Tip text="We email you a link. Have your app or a recovery code ready">
          <Link to="/recover">Can’t sign in?</Link>
        </Tip>
      </p>
    </Plate>
  );
}

/** Asks for an email and always gives the same answer, so it tells nobody who has an account. */
function MailForm({ button, send }: { button: string; send: (email: string) => Promise<unknown> }) {
  const [email, setEmail] = useState("");
  const navigate = useNavigate();
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await send(email.trim());
      await navigate({ to: "/check-email" });
    });
  };
  return (
    <form onSubmit={submit} className="stack">
      <Field
        label="Email"
        type="email"
        autoComplete="email"
        value={email}
        onChange={setEmail}
        isRequired
      />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy}>
        {button}
      </Button>
    </form>
  );
}

export function SignUp() {
  return (
    <Plate title="Create an account" stage="build" announce={false}>
      <p>We send you a link to confirm the address. Use your work email if you have one.</p>
      <MailForm
        button="Email me a link"
        send={(email) => api.POST("/v1/auth/sign-up", { body: { email } })}
      />
      <ProviderButtons purpose="sign_in" back="/" />
      <p className="links">
        <Link to="/sign-in">I already have an account</Link>
      </p>
    </Plate>
  );
}

export function AskRecovery() {
  return (
    <Plate title="Get back in" stage="key" announce={false}>
      <p>
        We email you a link. You also need a code from your authenticator app, or one of your
        recovery codes.
      </p>
      <MailForm
        button="Email me a link"
        send={(email) => api.POST("/v1/auth/recover", { body: { email } })}
      />
      <p className="quiet">
        No codes left? An administrator of your organization can reset how you sign in.
      </p>
      <p className="links">
        <Link to="/sign-in">Back to sign in</Link>
      </p>
    </Plate>
  );
}

export function CheckEmail() {
  return (
    <Plate title="Check your email" scene="mail-sent">
      <p>
        If the address can be used, a message is on its way. Open the link in this browser. It can
        take a minute, and it may land in spam.
      </p>
      <p className="links">
        <Link to="/sign-in">Back to sign in</Link>
      </p>
    </Plate>
  );
}

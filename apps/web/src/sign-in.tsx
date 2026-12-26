import { ApiError } from "@stratum/api-client";
import { Button, Field, Notice } from "@stratum/ui";
import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { api, queries } from "./data.ts";

export function SignIn() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      await api.POST("/v1/auth/dev-sign-in", { body: { email, password } });
      queries.clear();
      await navigate({ to: "/" });
    } catch (e) {
      setProblem(e instanceof ApiError ? e.message : "The server did not answer. Try again");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="alone">
      <h1>Sign in</h1>
      <form onSubmit={submit} className="stack">
        <Field
          label="Email"
          type="email"
          autoComplete="username"
          value={email}
          onChange={setEmail}
          isRequired
        />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
          isRequired
        />
        {problem && (
          <Notice tone="problem">
            <p>{problem}</p>
          </Notice>
        )}
        <Button type="submit" kind="primary" isDisabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </main>
  );
}

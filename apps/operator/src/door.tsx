/** Getting in: with a hardware key, for an hour, and with a reason. */
import { data } from "@stratum/api-client";
import { Area, Button } from "@stratum/ui";
import { askPasskey, createPasskey } from "@stratum/ui/passkey";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { api, meQuery, queries } from "./data.ts";
import { Plate, Problem, SHORTEST, useAction } from "./parts.tsx";

export function SignIn() {
  const [reason, setReason] = useState("");
  const { busy, problem, run } = useAction();
  return (
    <Plate title="Sign in">
      <p>It lasts one hour. What you do here is written down.</p>
      <Area
        label="What brings you here"
        value={reason}
        onChange={setReason}
        maxLength={500}
        rows={2}
        hint="Such as the number of a ticket, and what it is about"
      />
      <Problem>{problem}</Problem>
      <Button
        kind="primary"
        tip="Your browser asks for your hardware key. The reason goes on the log"
        isDisabled={busy || reason.trim().length < SHORTEST}
        onPress={() =>
          void run(async () => {
            const { step, options } = await data(api.POST("/api/sign-in"));
            const credential = await askPasskey(options);
            const me = await data(
              api.POST("/api/sign-in/key", { body: { step, credential, reason } }),
            );
            queries.setQueryData(meQuery.queryKey, me);
          })
        }
      >
        Use your key
      </Button>
    </Plate>
  );
}

export function Enrol({ token }: { token: string }) {
  const [done, setDone] = useState(false);
  const { busy, problem, run } = useAction();
  if (done) {
    return (
      <Plate title="Your key is set up">
        <p>From now on, it is how you get in here.</p>
        <Link to="/">Sign in</Link>
      </Plate>
    );
  }
  return (
    <Plate title="Set up your key">
      <p>
        Have your hardware key ready. If you had one here before, it stops working when this one
        starts.
      </p>
      <Problem>{problem}</Problem>
      <Button
        kind="primary"
        isDisabled={busy}
        onPress={() =>
          void run(async () => {
            const { step, options } = await data(api.POST("/api/enrol", { body: { token } }));
            const credential = await createPasskey(options);
            await api.POST("/api/enrol/key", { body: { token, step, credential } });
            setDone(true);
          })
        }
      >
        Set up this key
      </Button>
    </Plate>
  );
}

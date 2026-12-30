/**
 * Opened by the app on a phone, to sign in there. It never opens a session by itself: the person
 * says yes first, and only the app that asked can use the code it gets.
 */
import { data } from "@stratum/api-client";
import { Button } from "@stratum/ui";
import { useSuspenseQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { useState } from "react";
import { problemIn, useAction } from "./action.ts";
import { api, forget, meQuery } from "./data.ts";
import { isOnlyForApp, onlyForApp } from "./for-app.ts";
import { Plate, Problem } from "./parts.tsx";
import { ConfirmDialog, SsoButton, surely } from "./prove.tsx";

/** Only ever this app, so a changed link cannot send the code somewhere else. */
const APP = "stratum://signed-in";

export function Phone() {
  const { challenge, state, problem: came } = useSearch({ from: "/phone" });
  const { data: me } = useSuspenseQuery(meQuery);
  const { busy, problem, run } = useAction();
  const [link, setLink] = useState<string | null>(null);
  const navigate = useNavigate();

  const open = async () => {
    const { code } = await surely(() =>
      data(
        api.POST("/v1/auth/phone-codes", {
          body: { challenge: challenge ?? "", only_for_app: isOnlyForApp(state) },
        }),
      ),
    );
    const to = `${APP}?${new URLSearchParams({ code, state: state ?? "" })}`;
    setLink(to);
    location.assign(to);
  };
  const other = async () => {
    await api.POST("/v1/auth/sign-out");
    onlyForApp(state);
    const back = location.pathname + location.search;
    await navigate({ to: "/sign-in", search: { back } });
    forget();
  };

  if (!challenge || !state)
    return (
      <Plate title="Open this from the app" scene="phone-pair">
        <p>This page signs you in to Stratum on your phone. Start in the app, under Sign in.</p>
      </Plate>
    );
  return (
    <Plate title="Sign in to the app" scene="phone-pair">
      <p>
        The Stratum app on this phone will be signed in as <strong>{me.user.email}</strong>. Go on
        only if you just asked for this in the app.
      </p>
      <Problem>{problem ?? problemIn(came)}</Problem>
      {!link &&
        me.organizations
          .filter((o) => o.need === "single_sign_on")
          .map((o) => (
            <div key={o.id} className="stack">
              <p>{o.name} opens on the phone only after its own sign-in.</p>
              <SsoButton org={o.id} name={o.name} />
            </div>
          ))}
      {link ? (
        <p>
          Back to the app. If nothing happens, <a href={link}>open it here</a>.
        </p>
      ) : (
        <div className="stack prove-wide">
          <Button
            kind="primary"
            isDisabled={busy}
            tip="The phone then shows under Where you are signed in, where you can end it"
            onPress={() => void run(open)}
          >
            Continue in the app
          </Button>
          <Button
            kind="quiet"
            isDisabled={busy}
            tip="Signs this browser out first, then asks who you are"
            onPress={() => void run(other)}
          >
            Use another account
          </Button>
        </div>
      )}
      <ConfirmDialog />
    </Plate>
  );
}

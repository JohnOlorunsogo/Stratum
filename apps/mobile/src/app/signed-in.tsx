/** Where the page that signs in leads back to. Mostly the browser hands the answer over itself, and
 * this is seen only when the phone had stopped the app meanwhile. */
import { Redirect, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { finish } from "../session.ts";
import { Loading, Screen } from "../ui.tsx";

export default function SignedIn() {
  const { code, state } = useLocalSearchParams<{ code?: string; state?: string }>();
  const [done, setDone] = useState(false);
  useEffect(() => {
    void finish(code ?? null, state ?? null)
      .catch(() => false)
      .then(() => setDone(true));
  }, [code, state]);
  if (done) return <Redirect href="/" />;
  return (
    <Screen>
      <Loading what="your account" />
    </Screen>
  );
}

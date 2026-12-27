/** Asks before the phone does, so its one question is not spent on a surprise. */
import { useState } from "react";
import { Linking } from "react-native";
import { useAllowed } from "./push.ts";
import { Button, Notice, Row, Words } from "./ui.tsx";

let later = false;

export function AskForPushes() {
  const [allowed, ask] = useAllowed();
  const [hidden, setHidden] = useState(later);
  if (hidden || allowed !== "not_asked") return null;
  return (
    <Notice>
      <Words>Hear at once when someone needs you, also while the app is closed.</Words>
      <Row>
        <Button onPress={() => void ask()}>Turn on notifications</Button>
        <Button
          kind="quiet"
          onPress={() => {
            later = true;
            setHidden(true);
          }}
        >
          Not now
        </Button>
      </Row>
    </Notice>
  );
}

/** For the settings: what the phone itself allows. */
export function PhoneAllows() {
  const [allowed, ask] = useAllowed();
  if (allowed === "yes") return <Words tone="graphite2">This phone shows our notifications.</Words>;
  return (
    <Notice>
      <Words>This phone does not show our notifications.</Words>
      <Row>
        {allowed === "no" ? (
          <Button onPress={() => void Linking.openSettings()}>Open the phone’s settings</Button>
        ) : (
          <Button onPress={() => void ask()}>Turn on notifications</Button>
        )}
      </Row>
    </Notice>
  );
}

/** The timer that runs, wherever it was started. */
import { data, newKey, type TimerView } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { readDuration, sayDuration } from "@stratum/shared/duration";
import { LONG, ranFor } from "@stratum/shared/weeks";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Alert, useWindowDimensions, View } from "react-native";
import { useAction } from "./action.ts";
import { api, queries } from "./api.ts";
import { EDGE, SPACE, useColors } from "./look.ts";
import { reloadTime, timerQuery } from "./queries.ts";
import { Below, Button, Field, Note, Problem, Row, Words } from "./ui.tsx";

/** Starts one, which stops and saves the one that runs. */
export async function startTimer(
  org_id: string,
  what: { project_id: string; task_id: string },
  seconds?: number,
): Promise<void> {
  const state = await data(
    api.POST("/v1/orgs/{org_id}/timer", {
      params: { path: { org_id }, header: { "idempotency-key": newKey() } },
      body: { ...what, today: today(), ...(seconds ? { seconds } : {}) },
    }),
  );
  queries.setQueryData(timerQuery(org_id).queryKey, state.timer);
  await reloadTime(org_id);
}

export async function stopTimer(org_id: string, seconds?: number): Promise<void> {
  await api.POST("/v1/orgs/{org_id}/timer/stop", {
    params: { path: { org_id }, header: { "idempotency-key": newKey() } },
    body: seconds ? { seconds } : {},
  });
  queries.setQueryData(timerQuery(org_id).queryKey, null);
  await reloadTime(org_id);
}

export const ranLong = (timer: TimerView) => ranFor(timer.started_at, Date.now()) >= LONG;

/** The bar stays over the page, so its text grows to twice its size and not further. */
const GROWS = 2;

function Running({ since }: { since: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 5_000);
    return () => clearInterval(timer);
  }, []);
  const secs = ranFor(since, now);
  return (
    <Words strong maxFontSizeMultiplier={GROWS} style={{ fontVariant: ["tabular-nums"] }}>
      {sayDuration(Math.floor(secs / 60) * 60)}
    </Words>
  );
}

export function subjectOf({ project, task }: TimerView): string {
  if (!project) return "A project you have left";
  return task ? `${project.code}-${task.number} ${task.title}` : `${project.code} ${project.name}`;
}

/** Above the tabs while it runs. */
export function TimerBar({ org }: { org: string }) {
  const colors = useColors();
  const { data: timer } = useQuery(timerQuery(org));
  const [asking, setAsking] = useState(false);
  const { busy, problem, run } = useAction();
  // With large text the buttons take the whole width, so they go under the words
  const large = useWindowDimensions().fontScale > 1.3;
  if (!timer) return null;
  const discard = () =>
    Alert.alert("Discard this timer?", "The time it counted is not saved.", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Discard timer",
        style: "destructive",
        onPress: () =>
          void run(async () => {
            await api.DELETE("/v1/orgs/{org_id}/timer", { params: { path: { org_id: org } } });
            await reloadTime(org);
          }),
      },
    ]);
  const buttons = (
    <>
      <Button kind="quiet" disabled={busy} label="Discard timer" grows={GROWS} onPress={discard}>
        Discard
      </Button>
      <Button
        disabled={busy}
        label="Stop timer"
        grows={GROWS}
        onPress={() => (ranLong(timer) ? setAsking(true) : void run(() => stopTimer(org)))}
      >
        Stop
      </Button>
    </>
  );
  return (
    <View style={{ paddingHorizontal: SPACE.base, paddingBottom: SPACE.base }}>
      <View
        style={{
          gap: SPACE.small,
          paddingVertical: SPACE.small,
          paddingHorizontal: SPACE.base,
          backgroundColor: colors.raised,
          borderRadius: 16,
          boxShadow: EDGE.raised(colors),
        }}
      >
        <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.small }}>
          <View
            aria-hidden
            accessible={false}
            style={{
              width: 8,
              height: 8,
              borderRadius: 4,
              backgroundColor: colors.done,
            }}
          />
          <View style={{ flex: 1 }}>
            <Running since={timer.started_at} />
            <Note numberOfLines={large ? 2 : 1} maxFontSizeMultiplier={GROWS}>
              {timer.org_id === org ? subjectOf(timer) : "In another organization"}
            </Note>
          </View>
          {!large && buttons}
        </View>
        {large && <Row>{buttons}</Row>}
        <Problem>{problem}</Problem>
        <Below title="How long was it really?" open={asking} onClose={() => setAsking(false)}>
          <HowLong
            button="Stop timer"
            onSay={(s) => stopTimer(org, s)}
            onDone={() => setAsking(false)}
          />
        </Below>
      </View>
    </View>
  );
}

interface HowLongProps {
  button: string;
  onSay: (seconds: number) => Promise<void>;
  onDone: () => void;
}

/** After more than 10 hours a timer was most likely forgotten. */
export function HowLong({ button, onSay, onDone }: HowLongProps) {
  const [typed, setTyped] = useState("");
  const { busy, problem, run } = useAction();
  const seconds = readDuration(typed);
  const fits = typeof seconds === "number" && seconds >= 60 && seconds <= 86_400;
  return (
    <>
      <Words>
        The timer has run for more than 10 hours. Say how long you worked, and that is saved.
      </Words>
      <Field
        label="Time worked"
        hint="Like 7h 30m or 7.5"
        value={typed}
        onChangeText={setTyped}
        error={typed && !fits ? "Write between 1 minute and 24 hours, like 7h 30m" : null}
        maxLength={20}
      />
      <Problem>{problem}</Problem>
      <Row>
        <Button
          kind="primary"
          disabled={busy || !fits}
          onPress={() => void run(() => onSay(seconds as number)).then((ok) => ok && onDone())}
        >
          {button}
        </Button>
      </Row>
    </>
  );
}

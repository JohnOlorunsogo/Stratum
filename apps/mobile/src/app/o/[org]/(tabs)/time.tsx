import { data, type EntryView, type Week } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { isMonday, mondayOf, plusDays } from "@stratum/shared/weeks";
import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useState } from "react";
import { Alert, useWindowDimensions, View } from "react-native";
import { useAction } from "../../../../action.ts";
import { api, queries } from "../../../../api.ts";
import { span, spoken } from "../../../../days.ts";
import { aboutOf, Entries, sayTime, total } from "../../../../entries.tsx";
import { useHere } from "../../../../here.ts";
import { LogTime } from "../../../../log-time.tsx";
import { SPACE, useColors } from "../../../../look.ts";
import { reloadTime, weekQuery } from "../../../../queries.ts";
import {
  Below,
  Button,
  Empty,
  Heading,
  Note,
  Notice,
  Problem,
  Row,
  Screen,
  Section,
  Waiting,
  Words,
} from "../../../../ui.tsx";

export default function Time() {
  const org = useHere();
  const { week: asked } = useLocalSearchParams<{ week?: string }>();
  const router = useRouter();
  const now = today();
  const thisWeek = mondayOf(now);
  const week = isMonday(asked) ? asked : thisWeek;
  const show = (monday: string) => router.setParams({ week: monday });
  const found = useQuery(weekQuery(org, week));
  const [adding, setAdding] = useState(false);
  const [entry, setEntry] = useState<EntryView | null>(null);
  const days = Array.from({ length: 7 }, (_, n) => plusDays(week, n));
  return (
    <Screen onRefresh={() => found.refetch()}>
      <View style={{ gap: SPACE.small }}>
        <Heading>{span(week)}</Heading>
        <Row>
          <Button label="Week before" onPress={() => show(plusDays(week, -7))}>
            Before
          </Button>
          <Button label="Week after" onPress={() => show(plusDays(week, 7))}>
            After
          </Button>
          {week !== thisWeek && (
            <Button kind="quiet" onPress={() => show(thisWeek)}>
              This week
            </Button>
          )}
        </Row>
      </View>
      {found.data ? (
        <>
          <Ruler week={found.data} days={days} now={now} />
          <Standing org={org} week={found.data} />
          <Button kind="primary" onPress={() => setAdding(true)}>
            Log time
          </Button>
          {found.data.entries.length === 0 && (
            <Empty title="No time this week yet">
              Log what you worked, or start a timer on a task.
            </Empty>
          )}
          {days.map((d) => {
            const entries = found.data.entries.filter((e) => e.worked_on === d);
            return (
              entries.length > 0 && (
                <Section key={d} title={`${spoken(d)}: ${sayTime(total(entries))}`}>
                  <Entries entries={entries} onOpen={setEntry} />
                </Section>
              )
            );
          })}
        </>
      ) : (
        <Waiting what="your time" error={found.error} onAgain={() => void found.refetch()} />
      )}
      <Below title="Log time" open={adding} onClose={() => setAdding(false)}>
        <LogTime
          org={org}
          day={days.includes(now) || week > now ? now : week}
          onDone={() => setAdding(false)}
        />
      </Below>
      <Below
        title={entry ? aboutOf(entry) : ""}
        open={entry !== null}
        onClose={() => setEntry(null)}
      >
        {entry && (
          <>
            <LogTime org={org} entry={entry} onDone={() => setEntry(null)} />
            <Remove org={org} entry={entry} onDone={() => setEntry(null)} />
          </>
        )}
      </Below>
    </Screen>
  );
}

function Remove({ org, entry, onDone }: { org: string; entry: EntryView; onDone: () => void }) {
  const { busy, problem, run } = useAction();
  const remove = async () => {
    await api.DELETE("/v1/orgs/{org_id}/time-entries/{entry_id}", {
      params: { path: { org_id: org, entry_id: entry.id } },
    });
    await reloadTime(org);
    onDone();
  };
  return (
    <>
      <Problem>{problem}</Problem>
      <Button
        kind="quiet"
        disabled={busy}
        onPress={() =>
          Alert.alert(`Remove ${sayTime(entry.seconds)}?`, "This cannot be undone.", [
            { text: "Cancel", style: "cancel" },
            { text: "Remove", style: "destructive", onPress: () => void run(remove) },
          ])
        }
      >
        Remove this time
      </Button>
    </>
  );
}

/** The week as a ruler: a bar for each day, against an eight-hour mark. */
function Ruler({ week, days, now }: { week: Week; days: string[]; now: string }) {
  const colors = useColors();
  const by = days.map((d) => total(week.entries.filter((e) => e.worked_on === d)));
  const most = Math.max(10 * 3600, ...by);
  const HIGH = 88;
  // Seven names side by side. The days with their time are below in full size
  const GROWS = 1.4;
  const { fontScale } = useWindowDimensions();
  const high = (secs: number) => (HIGH * Math.max(0, secs)) / most;
  const billable = total(week.entries.filter((e) => e.billable));
  return (
    <View style={{ gap: SPACE.base }}>
      <View style={{ flexDirection: "row" }}>
        <Note
          aria-hidden
          style={{
            position: "absolute",
            left: 0,
            top: HIGH - high(8 * 3600) - 20 * Math.min(fontScale, GROWS),
          }}
          maxFontSizeMultiplier={GROWS}
        >
          8h
        </Note>
        {days.map((d, i) => (
          <View
            key={d}
            accessible
            accessibilityLabel={`${spoken(d)}: ${sayTime(by[i] as number)}`}
            style={{ flex: 1, alignItems: "center", gap: SPACE.hair }}
          >
            <View
              style={{
                width: "100%",
                height: HIGH,
                justifyContent: "flex-end",
                alignItems: "center",
                borderBottomWidth: 1,
                borderColor: colors.ruleStrong,
              }}
            >
              <View
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  bottom: high(8 * 3600),
                  height: 1,
                  backgroundColor: colors.ruleStrong,
                }}
              />
              <View
                style={{
                  width: "50%",
                  height: high(by[i] as number),
                  backgroundColor: colors.blueprint,
                }}
              />
            </View>
            <Note
              maxFontSizeMultiplier={GROWS}
              strong={d === now}
              tone={d === now ? "graphite" : "graphite3"}
            >
              {spoken(d).slice(0, 3)}
            </Note>
          </View>
        ))}
      </View>
      <Words>
        <Words strong size="lead">
          {sayTime(total(week.entries))}
        </Words>
        , {sayTime(billable)} of it billable
      </Words>
    </View>
  );
}

/** Where the week stands with the people who approve it. */
function Standing({ org, week }: { org: string; week: Week }) {
  const { busy, problem, run } = useAction();
  const path = { org_id: org, week_on: week.week_on };
  const open = week.entries.filter((e) => e.state === "open");
  const sheets = (state: string) => week.timesheets.filter((s) => s.state === state);
  const names = (state: string) =>
    sheets(state)
      .map((s) => s.project?.name ?? "a project you left")
      .join(", ");
  // What an approver put right stays with the approvers
  const mine = week.entries.some((e) => e.state === "submitted" && e.created_by === e.user_id);
  const act = (what: "submit" | "withdraw") =>
    void run(async () => {
      const now = await data(
        what === "submit"
          ? api.POST("/v1/orgs/{org_id}/weeks/{week_on}/submit", { params: { path } })
          : api.POST("/v1/orgs/{org_id}/weeks/{week_on}/withdraw", { params: { path } }),
      );
      queries.setQueryData(weekQuery(org, week.week_on).queryKey, now);
      await reloadTime(org);
    });
  if (week.entries.length === 0 && sheets("returned").length === 0) return null;
  return (
    <View style={{ gap: SPACE.small }}>
      {sheets("returned").map((s) => (
        <Notice key={s.id} problem>
          <Words strong>{s.project?.name ?? "A project"} came back</Words>
          <Words>{s.reason}</Words>
        </Notice>
      ))}
      <View accessibilityLiveRegion="polite">
        {open.length > 0 && <Words>{sayTime(total(open))} not submitted</Words>}
        {sheets("submitted").length > 0 && (
          <Words>Waiting for approval: {names("submitted")}</Words>
        )}
        {sheets("approved").length > 0 && <Words>Approved: {names("approved")}</Words>}
      </View>
      <Problem>{problem}</Problem>
      <Row>
        {open.length > 0 && (
          <Button disabled={busy} onPress={() => act("submit")}>
            Submit week
          </Button>
        )}
        {mine && (
          <Button kind="quiet" disabled={busy} onPress={() => act("withdraw")}>
            Withdraw to change it
          </Button>
        )}
      </Row>
    </View>
  );
}

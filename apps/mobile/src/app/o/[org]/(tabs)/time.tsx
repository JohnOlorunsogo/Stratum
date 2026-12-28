import { data, type EntryView, type Week } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { isMonday, mondayOf, plusDays } from "@stratum/shared/weeks";
import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useId, useState } from "react";
import { Alert, Pressable, useWindowDimensions, View } from "react-native";
import Svg, { Defs, LinearGradient, Path, Rect, Stop, Line as SvgLine } from "react-native-svg";
import { useAction } from "../../../../action.ts";
import { api, queries } from "../../../../api.ts";
import { span, spoken } from "../../../../days.ts";
import { aboutOf, Entries, sayTime, total } from "../../../../entries.tsx";
import { useHere } from "../../../../here.ts";
import { LogTime } from "../../../../log-time.tsx";
import { EDGE, SPACE, useColors } from "../../../../look.ts";
import { StatusMark } from "../../../../marks.tsx";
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
  Sheet,
  Waiting,
  Words,
} from "../../../../ui.tsx";

function RoundChevron({
  direction,
  label,
  onPress,
}: {
  direction: "left" | "right";
  label: string;
  onPress: () => void;
}) {
  const colors = useColors();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={({ pressed }) => ({
        width: 44,
        height: 44,
        borderRadius: 22,
        backgroundColor: colors.raised,
        borderWidth: 1,
        borderColor: colors.lineControl,
        boxShadow: EDGE.raised(colors),
        alignItems: "center",
        justifyContent: "center",
        opacity: pressed ? 0.78 : 1,
      })}
    >
      <Svg
        width={18}
        height={18}
        viewBox="0 0 18 18"
        fill="none"
        stroke={colors.ink}
        strokeWidth={1.8}
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
        accessible={false}
      >
        <Path d={direction === "left" ? "M11 4.5 6.5 9l4.5 4.5" : "M7 4.5 11.5 9 7 13.5"} />
      </Svg>
    </Pressable>
  );
}

export default function Time() {
  const org = useHere();
  const { week: asked } = useLocalSearchParams<{ week?: string }>();
  const router = useRouter();
  const now = today();
  const thisWeek = mondayOf(now);
  const week = isMonday(asked) ? asked : thisWeek;
  const show = (monday: string) => router.setParams({ week: monday });
  const found = useQuery(weekQuery(org, week));
  // With large text the week needs the whole width, and the arrows go under it
  const large = useWindowDimensions().fontScale > 1.5;
  const [adding, setAdding] = useState(false);
  const [entry, setEntry] = useState<EntryView | null>(null);
  const days = Array.from({ length: 7 }, (_, n) => plusDays(week, n));
  return (
    <Screen onRefresh={() => found.refetch()}>
      <View style={{ gap: SPACE.small }}>
        {large && <Heading>{span(week)}</Heading>}
        <View
          style={{
            flexDirection: "row",
            alignItems: "center",
            justifyContent: "space-between",
            gap: SPACE.small,
          }}
        >
          <RoundChevron
            direction="left"
            label="Week before"
            onPress={() => show(plusDays(week, -7))}
          />
          {!large && (
            <View style={{ flex: 1, alignItems: "center" }}>
              <Heading>{span(week)}</Heading>
            </View>
          )}
          <RoundChevron
            direction="right"
            label="Week after"
            onPress={() => show(plusDays(week, 7))}
          />
        </View>
        {week !== thisWeek && (
          <Row>
            <Button kind="quiet" onPress={() => show(thisWeek)}>
              This week
            </Button>
          </Row>
        )}
      </View>
      {found.data ? (
        <>
          <Sheet padded>
            <Ruler week={found.data} days={days} now={now} />
            <Standing org={org} week={found.data} />
          </Sheet>
          <Button kind="primary" onPress={() => setAdding(true)}>
            Log time
          </Button>
          {found.data.entries.length === 0 && (
            <Empty scene="time-none" title="No time this week yet">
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

/** The week as a ruler: seven tracks in well, filled from below with cobalt glass. */
function Ruler({ week, days, now }: { week: Week; days: string[]; now: string }) {
  const colors = useColors();
  const uid = useId().replace(/:/g, "");
  const by = days.map((d) => total(week.entries.filter((e) => e.worked_on === d)));
  const most = Math.max(10 * 3600, ...by);
  const HIGH = 92;
  const GROWS = 1.4;
  const high = (secs: number) => (HIGH * Math.max(0, secs)) / most;
  const markY = HIGH - high(8 * 3600);
  const billable = total(week.entries.filter((e) => e.billable));
  return (
    <View style={{ gap: SPACE.base }}>
      <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 6 }}>
        <View style={{ flex: 1, flexDirection: "row", gap: 6 }}>
          {days.map((d, i) => {
            const barH = high(by[i] as number);
            return (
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
                    borderRadius: 8,
                    backgroundColor: colors.well,
                    borderWidth: 1,
                    borderColor: colors.line,
                    overflow: "hidden",
                    justifyContent: "flex-end",
                  }}
                >
                  <Svg
                    width="100%"
                    height={HIGH}
                    viewBox={`0 0 40 ${HIGH}`}
                    preserveAspectRatio="none"
                    aria-hidden
                    accessible={false}
                  >
                    <Defs>
                      <LinearGradient id={`${uid}-${i}`} x1="0" y1="0" x2="0" y2="1">
                        <Stop offset="0%" stopColor={colors.accentLit} />
                        <Stop offset="100%" stopColor={colors.accent} />
                      </LinearGradient>
                    </Defs>
                    <SvgLine
                      x1="0"
                      y1={markY}
                      x2="40"
                      y2={markY}
                      stroke={colors.lineControl}
                      strokeWidth={1}
                      strokeDasharray="3 3"
                    />
                    {barH > 0 && (
                      <Rect
                        x="0"
                        y={HIGH - barH}
                        width="40"
                        height={barH}
                        rx="6"
                        fill={`url(#${uid}-${i})`}
                      />
                    )}
                  </Svg>
                </View>
                <Note
                  maxFontSizeMultiplier={GROWS}
                  strong={d === now}
                  tone={d === now ? "ink" : "ink3"}
                >
                  {spoken(d).slice(0, 3)}
                </Note>
              </View>
            );
          })}
        </View>
        <View
          aria-hidden
          accessible={false}
          importantForAccessibility="no-hide-descendants"
          style={{ height: HIGH, justifyContent: "flex-start" }}
        >
          <Note
            maxFontSizeMultiplier={GROWS}
            style={{ marginTop: Math.max(0, markY - 8), fontVariant: ["tabular-nums"] }}
          >
            8h
          </Note>
        </View>
      </View>
      <View style={{ gap: 2 }}>
        <Words size="title" strong style={{ fontVariant: ["tabular-nums"] }}>
          {sayTime(total(week.entries))}
        </Words>
        <Note>{sayTime(billable)} of it billable</Note>
      </View>
    </View>
  );
}

/** Where the week stands with the people who approve it. */
function Standing({ org, week }: { org: string; week: Week }) {
  const colors = useColors();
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
  const markCategory =
    open.length > 0
      ? "ready"
      : sheets("submitted").length > 0
        ? "active"
        : sheets("approved").length > 0
          ? "done"
          : "backlog";
  return (
    <View
      style={{
        gap: SPACE.small,
        paddingTop: SPACE.base,
        borderTopWidth: 1,
        borderColor: colors.line,
      }}
    >
      {sheets("returned").map((s) => (
        <Notice key={s.id} problem>
          <Words strong>{s.project?.name ?? "A project"} came back</Words>
          <Words>{s.reason}</Words>
        </Notice>
      ))}
      <View
        style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: SPACE.small }}
      >
        <View style={{ flex: 1, gap: SPACE.hair }} accessibilityLiveRegion="polite">
          {open.length > 0 && (
            <StatusMark
              category={markCategory}
              name={`${sayTime(total(open))} not submitted`}
              size="body"
            />
          )}
          {sheets("submitted").length > 0 && (
            <StatusMark
              category="active"
              name={`Waiting for approval: ${names("submitted")}`}
              size="body"
            />
          )}
          {sheets("approved").length > 0 && (
            <StatusMark category="done" name={`Approved: ${names("approved")}`} size="body" />
          )}
        </View>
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
      <Problem>{problem}</Problem>
    </View>
  );
}

import type { NoticeView } from "@stratum/api-client";
import { sayNotice } from "@stratum/shared/notice-words";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { openBrowserAsync } from "expo-web-browser";
import { View } from "react-native";
import { useAction } from "../../../../action.ts";
import { Glyph, type GlyphName } from "../../../../art.tsx";
import { onDay, when } from "../../../../days.ts";
import { useHere } from "../../../../here.ts";
import { RADIUS, SPACE, useColors } from "../../../../look.ts";
import { placeOf } from "../../../../notice-place.ts";
import { AskForPushes } from "../../../../pushes-off.tsx";
import { noticesQuery, readNotices, unreadQuery } from "../../../../queries.ts";
import { SERVER } from "../../../../server.ts";
import {
  Button,
  Empty,
  Line,
  Note,
  Problem,
  Row,
  Screen,
  Sheet,
  Tag,
  Waiting,
  Words,
} from "../../../../ui.tsx";
import { whereTo } from "../../../../where.ts";

export default function Notices() {
  const org = useHere();
  const list = useInfiniteQuery(noticesQuery(org));
  const { data: unread } = useQuery(unreadQuery(org));
  const { busy, problem, run } = useAction();
  const found = list.data?.pages.flatMap((p) => p.items) ?? [];
  const [newest] = found;
  return (
    <Screen onRefresh={() => list.refetch()}>
      <AskForPushes />
      <Problem>{problem}</Problem>
      {!list.data && (
        <Waiting what="your notifications" error={list.error} onAgain={() => void list.refetch()} />
      )}
      {list.data && !newest && (
        <Empty scene="notices-none" title="Nothing yet">
          What concerns you appears here, and stays for 90 days.
        </Empty>
      )}
      {newest && Boolean(unread) && (
        <Button
          disabled={busy}
          // Not what arrives while they press
          onPress={() => void run(() => readNotices(org, { until: newest.last_at }))}
        >
          Mark all as read
        </Button>
      )}
      {newest && (
        <Sheet>
          {found.map((n, i) => (
            <Item key={n.id} org={org} notice={n} first={i === 0} />
          ))}
        </Sheet>
      )}
      {list.hasNextPage && (
        <Button disabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
    </Screen>
  );
}

const GONE = {
  task: "a task that is gone",
  file: "a file that is gone",
  project: "a project that is gone",
  timesheet: "a week that is gone",
};

function glyphOf(n: NoticeView): GlyphName {
  if (n.what.includes("approv") || n.what.includes("changes")) return "approvals";
  if (n.about === "file") return "files";
  if (n.about === "project") return "projects";
  if (n.about === "timesheet") return "my-time";
  return "tasks";
}

function nameOf(n: NoticeView, s: NoticeView["subjects"][number] | undefined): string {
  if (n.about === "timesheet")
    return s?.week_on
      ? `${n.what === "submitted" ? `${s.person}, ` : ""}week of ${onDay(s.week_on)}`
      : GONE.timesheet;
  if (!s?.title) return GONE[n.about];
  return n.about === "task" && !n.portal ? `${n.project_code}-${s.number} ${s.title}` : s.title;
}

function Item({ org, notice: n, first }: { org: string; notice: NoticeView; first: boolean }) {
  const colors = useColors();
  const router = useRouter();
  const { who, before, many, after } = sayNotice(n);
  const unread = !n.read_at;
  const open = () => {
    if (unread) void readNotices(org, { ids: [n.id] }).catch(() => undefined);
    const path = placeOf(org, n);
    const here = whereTo(path);
    if (here) router.push(here as "/");
    else void openBrowserAsync(SERVER + path);
  };
  return (
    <Line first={first} opens onPress={open}>
      <View style={{ flexDirection: "row", alignItems: "flex-start", gap: SPACE.small }}>
        <View
          aria-hidden
          accessible={false}
          style={{
            width: 8,
            height: 8,
            borderRadius: 4,
            marginTop: 12,
            backgroundColor: unread ? colors.accent : "transparent",
          }}
        />
        <View
          aria-hidden
          accessible={false}
          style={{
            width: 32,
            height: 32,
            borderRadius: RADIUS.control,
            backgroundColor: colors.accentWash,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <Glyph name={glyphOf(n)} size={20} color={colors.accent} plateColor={colors.accent} />
        </View>
        <View style={{ flex: 1, gap: SPACE.hair }}>
          {unread && (
            <Row>
              <Tag>New</Tag>
            </Row>
          )}
          <Words>
            {who && <Words strong>{who} </Words>}
            {[before, many ?? nameOf(n, n.subjects[0]), after].filter(Boolean).join(" ")}
          </Words>
          {many && n.subjects.slice(0, 3).map((s) => <Note key={s.id}>{nameOf(n, s)}</Note>)}
          <Note>
            {n.project}, {when(n.last_at)}
          </Note>
        </View>
      </View>
    </Line>
  );
}

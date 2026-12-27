import type { WorkItem } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { type Horizon, horizon, readyFirst } from "@stratum/shared/horizon";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { useState } from "react";
import { onDay } from "../../../../days.ts";
import { useHere } from "../../../../here.ts";
import { StatusMark } from "../../../../marks.tsx";
import { PortalHome } from "../../../../portal.tsx";
import { meQuery, useOrg, workQuery } from "../../../../queries.ts";
import { PRIORITY } from "../../../../task-words.ts";
import {
  Button,
  Empty,
  Line,
  Note,
  Row,
  Screen,
  Section,
  Sheet,
  Tag,
  Waiting,
  Words,
} from "../../../../ui.tsx";

const HORIZONS: [Horizon, string][] = [
  ["overdue", "Overdue"],
  ["today", "Today"],
  ["week", "This week"],
  ["later", "Later"],
  ["someday", "No date"],
];
/** A group longer than this starts folded. */
const FIRST = 25;

export default function FirstTab() {
  const org = useHere();
  return useOrg(org)?.role === "guest" ? <PortalHome org={org} /> : <MyWork org={org} />;
}

function MyWork({ org }: { org: string }) {
  const { data: me } = useQuery(meQuery);
  const work = useQuery(workQuery(org));
  const now = today();
  return (
    <Screen onRefresh={() => work.refetch()}>
      {!work.data && (
        <Waiting what="your work" error={work.error} onAgain={() => void work.refetch()} />
      )}
      {work.data?.length === 0 && (
        <Empty title="Nothing to do">Open tasks you own or help with appear here.</Empty>
      )}
      {HORIZONS.map(([id, title]) => {
        const tasks = (work.data ?? []).filter((t) => horizon(t.due_on, now) === id);
        return (
          tasks.length > 0 && (
            <Group
              key={id}
              org={org}
              title={title}
              late={id === "overdue"}
              tasks={readyFirst(tasks)}
              me={me?.user.id}
            />
          )
        );
      })}
    </Screen>
  );
}

interface GroupProps {
  org: string;
  title: string;
  late: boolean;
  tasks: WorkItem[];
  me: string | undefined;
}

function Group({ org, title, late, tasks, me }: GroupProps) {
  const router = useRouter();
  const [all, setAll] = useState(false);
  const shown = all ? tasks : tasks.slice(0, FIRST);
  return (
    <Section title={title} count={tasks.length}>
      <Sheet>
        {shown.map((t, i) => {
          const [first, ...more] = t.waits_for;
          return (
            <Line
              key={t.id}
              first={i === 0}
              onPress={() => router.push(`/o/${org}/task/${t.id}` as "/")}
            >
              <Words strong>{t.title}</Words>
              <Note>
                <Note code tone="graphite2">
                  {t.project_code}-{t.number}
                </Note>{" "}
                {t.project_name}
              </Note>
              <Row>
                <StatusMark category={t.status.category} name={t.status.name} />
                {t.due_on && (
                  <Note tone={late ? "redline" : "graphite2"}>
                    {late ? "Was due" : "Due"} {onDay(t.due_on)}
                  </Note>
                )}
                {t.priority < 2 && <Tag>{PRIORITY[t.priority] as string}</Tag>}
                {t.owner_id !== me && <Tag>Helping</Tag>}
              </Row>
              {first && (
                <Note>
                  Waits for {t.project_code}-{first.number} {first.title}
                  {more.length > 0 && ` and ${more.length} more`}
                </Note>
              )}
            </Line>
          );
        })}
      </Sheet>
      {shown.length < tasks.length && (
        <Button kind="quiet" onPress={() => setAll(true)}>
          {`Show all ${tasks.length}`}
        </Button>
      )}
    </Section>
  );
}

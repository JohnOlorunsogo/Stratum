import { ApiError, type ProjectView, type TaskChange, type TaskDetail } from "@stratum/api-client";
import { clashes, partOf } from "@stratum/shared/changed";
import { sayDuration } from "@stratum/shared/duration";
import { Clash } from "@stratum/shared/merge";
import { LONG, ranFor } from "@stratum/shared/weeks";
import { useQuery } from "@tanstack/react-query";
import { Stack, useLocalSearchParams } from "expo-router";
import { openBrowserAsync } from "expo-web-browser";
import { useState } from "react";
import { View } from "react-native";
import { useAction } from "../../../../action.ts";
import { queries } from "../../../../api.ts";
import { DateField } from "../../../../date-field.tsx";
import { spoken } from "../../../../days.ts";
import { useHere } from "../../../../here.ts";
import { LogTime } from "../../../../log-time.tsx";
import { SPACE, useColors } from "../../../../look.ts";
import { StatusMark } from "../../../../marks.tsx";
import { PersonFace } from "../../../../person-face.tsx";
import {
  changeTask,
  meQuery,
  projectQuery,
  taskQuery,
  timerQuery,
  usePeople,
  useSeen,
} from "../../../../queries.ts";
import { RichText } from "../../../../rich.tsx";
import { SERVER } from "../../../../server.ts";
import { Talk } from "../../../../talk.tsx";
import { PRIORITY } from "../../../../task-words.ts";
import { HowLong, startTimer, stopTimer } from "../../../../timer.tsx";
import {
  Below,
  Button,
  Group,
  Heading,
  Note,
  Notice,
  Pick,
  Problem,
  Row,
  Screen,
  Section,
  Sheet,
  Waiting,
  Words,
} from "../../../../ui.tsx";

export default function TaskScreen() {
  const org = useHere();
  const { task: id, comment } = useLocalSearchParams<{ task: string; comment?: string }>();
  const task = useQuery(taskQuery(org, id));
  const project = useQuery({
    ...projectQuery(org, task.data?.project_id ?? ""),
    enabled: task.data !== undefined,
  });
  const { data: me } = useQuery(meQuery);
  const again = () =>
    Promise.all([
      task.refetch(),
      project.refetch(),
      queries.invalidateQueries({ queryKey: ["comments", org, id] }),
    ]);
  // Access can end while it is open. Then what is on screen must go too
  const gone = [task.error, project.error].find((e) => e instanceof ApiError && e.status === 404);
  if (gone || !task.data || !project.data || !me)
    return (
      <Screen>
        <Waiting
          what="the task"
          error={gone ?? task.error ?? project.error}
          onAgain={() => void again()}
        />
      </Screen>
    );
  return (
    <Screen onRefresh={again}>
      <Stack.Screen options={{ title: `${project.data.code}-${task.data.number}` }} />
      <OneTask org={org} view={project.data} task={task.data} me={me.user.id} comment={comment} />
    </Screen>
  );
}

interface OneTaskProps {
  org: string;
  view: ProjectView;
  task: TaskDetail;
  me: string;
  comment: string | undefined;
}

function OneTask({ org, view, task, me, comment }: OneTaskProps) {
  useSeen(org, task.id);
  const { named, nameOf } = usePeople(org, view.id);
  const [clash, setClash] = useState<{
    from: TaskDetail;
    current: TaskDetail;
    change: TaskChange;
  } | null>(null);
  const { busy, problem, run } = useAction();
  const can = (action: string) => view.actions.includes(action);
  const leads = can("can_edit_any_task");
  const mine = task.owner_id === me || task.contributor_ids.includes(me);
  const mayEdit = leads || (can("can_edit_own_task") && mine);

  const save = (from: TaskDetail, change: TaskChange) =>
    void run(async () => {
      setClash(null);
      try {
        await changeTask(org, from, change);
      } catch (e) {
        if (!(e instanceof Clash)) throw e;
        setClash({ from, current: e.current as TaskDetail, change });
      }
    });
  const inWords = (field: string, value: unknown): string => {
    if (field === "status_id")
      return view.statuses.find((s) => s.id === value)?.name ?? "A status that is gone";
    if (field === "priority") return PRIORITY[value as number] ?? "";
    return typeof value === "string" ? spoken(value) : "No date";
  };

  return (
    <>
      <Group tight>
        <Heading size="title">{task.title}</Heading>
        <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.small }}>
          {task.owner_id && (
            <PersonFace id={task.owner_id} name={nameOf(task.owner_id)} size={24} />
          )}
          <Note style={{ flex: 1 }}>
            {view.name}. Owner: {nameOf(task.owner_id)}
            {task.contributor_ids.length > 0 &&
              `. Helping: ${task.contributor_ids.map(nameOf).join(", ")}`}
          </Note>
        </View>
      </Group>
      {clash && (
        <Notice problem>
          <Words strong>Someone changed this first</Words>
          {clashes(clash.from, clash.current, clash.change).map(([field, wanted]) => (
            <Words key={field}>
              Now: {inWords(field, partOf(clash.current, field))}. Yours: {inWords(field, wanted)}
            </Words>
          ))}
          <Row>
            <Button onPress={() => save(clash.current, clash.change)}>Use mine</Button>
            <Button kind="quiet" onPress={() => setClash(null)}>
              Keep theirs
            </Button>
          </Row>
        </Notice>
      )}
      <Problem>{problem}</Problem>
      {!mayEdit && <Note>You can read this task but not change it.</Note>}
      <Sheet padded>
        <Pick
          label="Status"
          value={task.status_id}
          choices={view.statuses.map((s) => ({
            id: s.id,
            text: s.name,
            mark: <StatusMark category={s.category} name={s.name} size="body" />,
          }))}
          onChange={(status_id) => save(task, { status_id })}
          disabled={!mayEdit || busy}
        />
        <Pick
          label="Priority"
          value={String(task.priority)}
          choices={PRIORITY.map((text, i) => ({ id: String(i), text }))}
          onChange={(p) => save(task, { priority: Number(p) })}
          disabled={!mayEdit || busy}
        />
        <DateField
          label={task.milestone ? "Date" : "Due"}
          value={task.due_on}
          onChange={(due_on) => save(task, { due_on })}
          clears
          disabled={!leads || busy}
        />
      </Sheet>
      {task.description !== null && (
        <Section title="Description">
          <Sheet padded>
            <RichText doc={task.description} />
          </Sheet>
        </Section>
      )}
      {can("can_log_time") && <TaskTime org={org} task={task} />}
      <Section title="Comments">
        <Talk org={org} view={view} task={task.id} me={me} named={named} at={comment} />
      </Section>
      <Button
        kind="quiet"
        onPress={() => void openBrowserAsync(`${SERVER}/o/${org}/p/${view.id}?task=${task.id}`)}
      >
        Open on the web, with files and history
      </Button>
    </>
  );
}

function TaskTime({ org, task }: { org: string; task: TaskDetail }) {
  const colors = useColors();
  const { data: timer } = useQuery(timerQuery(org));
  const { busy, problem, run } = useAction();
  const [open, setOpen] = useState<"log" | "start" | "stop" | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const close = () => setOpen(null);
  const running = timer?.task_id === task.id;
  const what = { project_id: task.project_id, task_id: task.id };
  const long = timer ? ranFor(timer.started_at, Date.now()) >= LONG : false;
  return (
    <Section title="Time">
      <Sheet padded>
        {(task.estimate_secs !== null || running) && (
          <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.small }}>
            {running && (
              <View
                aria-hidden
                accessible={false}
                style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.done }}
              />
            )}
            {task.estimate_secs !== null && (
              <Note>Estimate: {sayDuration(task.estimate_secs)}</Note>
            )}
          </View>
        )}
        <Problem>{problem}</Problem>
        <Row>
          <Button
            kind={running ? "plain" : "primary"}
            disabled={busy}
            onPress={() => {
              setSaid(null);
              if (long) setOpen(running ? "stop" : "start");
              else void run(() => (running ? stopTimer(org) : startTimer(org, what)));
            }}
          >
            {running ? "Stop timer" : "Start timer"}
          </Button>
          <Button onPress={() => setOpen("log")}>Log time</Button>
        </Row>
        <View accessibilityLiveRegion="polite">{said && <Words>{said}</Words>}</View>
        {timer && !running && <Note>Starting one here stops and saves the one that runs.</Note>}
      </Sheet>
      <Below title="Log time" open={open === "log"} onClose={close}>
        <LogTime
          org={org}
          about={what}
          onDone={(seconds) => {
            close();
            setSaid(`${sayDuration(seconds)} logged`);
          }}
        />
      </Below>
      <Below
        title="How long was it really?"
        open={open === "start" || open === "stop"}
        onClose={close}
      >
        <HowLong
          button={open === "start" ? "Save it and start this one" : "Stop timer"}
          onSay={(s) => (open === "start" ? startTimer(org, what, s) : stopTimer(org, s))}
          onDone={close}
        />
      </Below>
    </Section>
  );
}

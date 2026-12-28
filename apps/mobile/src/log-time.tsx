/** Time worked, written down or put right. */
import { data, type EntryView, ifMatch, newKey } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { readDuration, sayDuration } from "@stratum/shared/duration";
import { LONGEST_NOTE } from "@stratum/shared/limits";
import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Switch, View } from "react-native";
import { useAction } from "./action.ts";
import { api } from "./api.ts";
import { DateField } from "./date-field.tsx";
import { SPACE, useColors } from "./look.ts";
import { myProjectsQuery, reloadTime } from "./queries.ts";
import { Button, Field, Group, Pick, Problem, Row, Words } from "./ui.tsx";

interface LogTimeProps {
  org: string;
  /** What it is for. Without it, the person picks a project. */
  about?: { project_id: string; task_id: string };
  day?: string;
  /** The one that is changed. */
  entry?: EntryView;
  onDone: (seconds: number) => void;
}

export function LogTime({ org, about, day, entry, onDone }: LogTimeProps) {
  const colors = useColors();
  const [typed, setTyped] = useState(entry ? sayDuration(entry.seconds) : "");
  const [on, setOn] = useState(entry?.worked_on ?? day ?? today());
  const [note, setNote] = useState(entry?.note ?? "");
  const [billable, setBillable] = useState(entry?.billable ?? true);
  const [picked, setPicked] = useState<string | null>(null);
  const { data: projects } = useQuery({ ...myProjectsQuery(org), enabled: !about && !entry });
  const { busy, problem, run } = useAction();
  const attempt = useRef({ what: "", key: "" });
  const seconds = readDuration(typed);
  const fits = typeof seconds === "number" && seconds >= 60 && seconds <= 86_400;
  const what = about ?? (picked ? { project_id: picked } : null);

  const save = async () => {
    const said = { seconds: seconds as number, worked_on: on, note: note.trim() || null, billable };
    if (entry) {
      await data(
        api.PATCH("/v1/orgs/{org_id}/time-entries/{entry_id}", {
          params: {
            path: { org_id: org, entry_id: entry.id },
            header: { "if-match": ifMatch(entry.version) },
          },
          body: said,
        }),
      );
    } else if (what) {
      const body = { ...what, ...said };
      const words = JSON.stringify(body);
      if (attempt.current.what !== words) attempt.current = { what: words, key: newKey() };
      await data(
        api.POST("/v1/orgs/{org_id}/time-entries", {
          params: { path: { org_id: org }, header: { "idempotency-key": attempt.current.key } },
          body,
        }),
      );
    }
    await reloadTime(org);
  };
  return (
    <Group>
      {!about && !entry && (
        <Pick
          label="Project"
          value={picked}
          none="Choose a project"
          choices={(projects ?? []).map((p) => ({ id: p.id, text: `${p.code} ${p.name}` }))}
          onChange={setPicked}
        />
      )}
      <Field
        label="Time worked"
        hint="Like 1h 30m or 1.5"
        value={typed}
        onChangeText={setTyped}
        error={typed && !fits ? "Write between 1 minute and 24 hours, like 1h 30m" : null}
        maxLength={20}
        autoCapitalize="none"
      />
      <DateField label="Day" value={on} onChange={(d) => d && setOn(d)} latest={today()} />
      <Field label="Note" value={note} onChangeText={setNote} maxLength={LONGEST_NOTE} multiline />
      <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.base }}>
        <Switch
          accessibilityLabel="Billable"
          value={billable}
          onValueChange={setBillable}
          trackColor={{ true: colors.accent, false: colors.lineControl }}
        />
        <Words>Billable</Words>
      </View>
      <Problem>{problem}</Problem>
      <Row>
        <Button
          kind="primary"
          disabled={busy || !fits || !(entry || what)}
          onPress={() => void run(save).then((ok) => ok && onDone(seconds as number))}
        >
          {entry ? "Save" : "Log time"}
        </Button>
      </Row>
    </Group>
  );
}

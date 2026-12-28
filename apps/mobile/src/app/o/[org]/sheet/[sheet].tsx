/** Someone's week on a project, to approve or to send back. */
import { data, ifMatch } from "@stratum/api-client";
import { LONGEST_NOTE } from "@stratum/shared/limits";
import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { useAction } from "../../../../action.ts";
import { api } from "../../../../api.ts";
import { span, spoken } from "../../../../days.ts";
import { Entries, sayTime } from "../../../../entries.tsx";
import { useHere } from "../../../../here.ts";
import { SPACE } from "../../../../look.ts";
import { PersonFace } from "../../../../person-face.tsx";
import { reloadTime, sheetQuery, useSeen } from "../../../../queries.ts";
import {
  Button,
  Field,
  Heading,
  Note,
  Problem,
  Row,
  Screen,
  Sheet,
  Waiting,
  Words,
} from "../../../../ui.tsx";

export default function SheetScreen() {
  const org = useHere();
  const { sheet } = useLocalSearchParams<{ sheet: string }>();
  const router = useRouter();
  const found = useQuery(sheetQuery(org, sheet));
  const [returning, setReturning] = useState(false);
  const [reason, setReason] = useState("");
  const { busy, problem, run } = useAction();
  useSeen(org, sheet);
  const s = found.data;
  if (!s)
    return (
      <Screen>
        <Waiting what="the week" error={found.error} onAgain={() => void found.refetch()} />
      </Screen>
    );
  const params = {
    path: { org_id: org, sheet_id: sheet },
    header: { "if-match": ifMatch(s.version) },
  };
  const decide = (act: () => Promise<unknown>) =>
    void run(async () => {
      try {
        await act();
      } finally {
        await reloadTime(org);
      }
      router.back();
    });
  const approve = () =>
    data(api.POST("/v1/orgs/{org_id}/timesheets/{sheet_id}/approve", { params }));
  const giveBack = () =>
    data(
      api.POST("/v1/orgs/{org_id}/timesheets/{sheet_id}/return", {
        params,
        body: { reason: reason.trim() },
      }),
    );
  return (
    <Screen onRefresh={() => found.refetch()}>
      <Sheet padded>
        <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.base }}>
          <PersonFace id={s.user_id} name={s.person} size={40} />
          <View style={{ flex: 1, gap: 2 }}>
            <Heading size="title">{s.person}</Heading>
            <Note>
              {s.project?.name}, {span(s.week_on)}
            </Note>
          </View>
        </View>
        <Words size="lead" strong style={{ fontVariant: ["tabular-nums"] }}>
          {sayTime(s.seconds)}
          <Words tone="ink2"> · {sayTime(s.billable_seconds)} billable</Words>
        </Words>
      </Sheet>
      <Entries entries={s.entries} dated={spoken} />
      <Problem>{problem}</Problem>
      {s.state !== "submitted" ? (
        <Note>This week was withdrawn or decided meanwhile.</Note>
      ) : !s.may_decide ? (
        <Note>Someone else has to approve your own.</Note>
      ) : returning ? (
        <>
          <Field
            label="What should change"
            value={reason}
            onChangeText={setReason}
            maxLength={LONGEST_NOTE}
            multiline
            autoFocus
          />
          <Row>
            <Button
              kind="primary"
              disabled={busy || !reason.trim()}
              onPress={() => decide(giveBack)}
            >
              Return
            </Button>
            <Button kind="quiet" onPress={() => setReturning(false)}>
              Cancel
            </Button>
          </Row>
        </>
      ) : (
        <Row>
          <Button kind="primary" disabled={busy} onPress={() => decide(approve)}>
            Approve
          </Button>
          <Button disabled={busy} onPress={() => setReturning(true)}>
            Return
          </Button>
        </Row>
      )}
    </Screen>
  );
}

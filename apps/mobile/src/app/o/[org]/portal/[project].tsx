import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { useHere } from "../../../../here.ts";
import { Thing, Whole } from "../../../../portal.tsx";
import { portalQuery } from "../../../../queries.ts";
import { Screen, Waiting } from "../../../../ui.tsx";

export default function PortalScreen() {
  const org = useHere();
  const { project, task, file, comment } = useLocalSearchParams<{
    project: string;
    task?: string;
    file?: string;
    comment?: string;
  }>();
  const found = useQuery(portalQuery(org, project));
  const view = found.data;
  return (
    <Screen onRefresh={() => found.refetch()}>
      {!view ? (
        <Waiting what="the project" error={found.error} onAgain={() => void found.refetch()} />
      ) : task || file ? (
        <Thing org={org} view={view} task={task} file={file} comment={comment} />
      ) : (
        <Whole org={org} view={view} comment={comment} />
      )}
    </Screen>
  );
}

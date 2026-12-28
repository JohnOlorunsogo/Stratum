/** The face of someone in the organization that is open: their picture, or else their initials. */
import { data } from "@stratum/api-client";
import { keepPictures } from "@stratum/shared/pictures";
import { useEffect, useSyncExternalStore } from "react";
import { alsoForget, api } from "./api.ts";
import { Face } from "./art.tsx";
import { useHere } from "./here.ts";

const pictures = keepPictures((org_id, ids) =>
  data(api.GET("/v1/orgs/{org_id}/pictures", { params: { path: { org_id }, query: { ids } } })),
);
alsoForget.add(pictures.forget);

interface PersonFaceProps {
  id: string;
  name: string;
  size?: 24 | 30 | 40;
}

/** Not on a client's own pages: they may not ask about people. */
export function PersonFace({ id, name, size = 30 }: PersonFaceProps) {
  const org = useHere();
  useEffect(() => pictures.want(org, id), [org, id]);
  const picture = useSyncExternalStore(pictures.subscribe, () => pictures.of(org, id));
  return <Face name={name} size={size} picture={picture} />;
}

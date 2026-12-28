/** The face of someone in the organization that is open: their picture, or else their initials. */
import { data } from "@stratum/api-client";
import { keepPictures } from "@stratum/shared/pictures";
import { Face } from "@stratum/ui";
import { createContext, useContext, useEffect, useSyncExternalStore } from "react";
import { alsoForget, api } from "./data.ts";

export const pictures = keepPictures((org_id, ids) =>
  data(api.GET("/v1/orgs/{org_id}/pictures", { params: { path: { org_id }, query: { ids } } })),
);
alsoForget.add(pictures.forget);

/** The organization whose people are shown. Null for clients, who may not ask about people. */
export const PeopleOf = createContext<string | null>(null);

interface PersonFaceProps {
  id: string | null | undefined;
  name: string;
  size?: 24 | 30 | 40;
}

export function PersonFace({ id, name, size = 30 }: PersonFaceProps) {
  const org = useContext(PeopleOf);
  useEffect(() => {
    if (org && id) pictures.want(org, id);
  }, [org, id]);
  const picture = useSyncExternalStore(pictures.subscribe, () =>
    org && id ? pictures.of(org, id) : null,
  );
  return <Face name={name} size={size} picture={picture} />;
}

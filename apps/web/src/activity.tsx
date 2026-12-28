/** What people say about a project as a whole, and what happened in it. */
import type { HappeningView, ProjectView } from "@stratum/api-client";
import { Button, Pick } from "@stratum/ui";
import { Mark } from "@stratum/ui/art";
import { useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { sayDone, TOPICS, type TopicChoice } from "./activity-words.ts";
import { meQuery, projectPeopleQuery, projectQuery, useLiveProject } from "./data.ts";
import { Empty, Section, when } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { Loading, ProjectHead } from "./project.tsx";
import { Talk } from "./talk.tsx";
import { activityQuery } from "./talk-data.ts";

export function Activity(p: { org: string; project: string; comment?: string | undefined }) {
  const { org, project, comment } = p;
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const view = useQuery(projectQuery(org, project));
  if (view.error) throw view.error;
  if (!view.data) return <Loading />;
  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view.data} page="Activity" />
      <Section title="Discussion" about="About the project as a whole. A task has its own.">
        <Talk
          org={org}
          view={view.data}
          place={{ project_id: project }}
          me={me.user.id}
          at={comment}
        />
      </Section>
      <Happened org={org} view={view.data} me={me.user.id} />
    </section>
  );
}

function Happened({ org, view, me }: { org: string; view: ProjectView; me: string }) {
  const [who, setWho] = useState("all");
  const [topic, setTopic] = useState<TopicChoice>("all");
  const { data: on } = useQuery(projectPeopleQuery(org, view.id));
  const list = useInfiniteQuery(
    activityQuery(org, view.id, {
      ...(who === "all" ? {} : { user_id: who }),
      ...(topic === "all" ? {} : { topic }),
    }),
  );
  const found = list.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      <Section title="What happened">
        <div className="pair">
          <Pick
            label="By"
            value={who}
            choices={[
              { id: "all", text: "Everyone" },
              ...(on?.people ?? []).map((p) => ({ id: p.user_id, text: p.name })),
            ]}
            onChange={setWho}
          />
          <Pick label="About" value={topic} choices={[...TOPICS]} onChange={setTopic} />
        </div>
      </Section>
      {list.isError && !list.data && (
        <div className="history-pane">
          <p role="alert">The activity could not be loaded.</p>
        </div>
      )}
      {list.isPending && (
        <div className="history-pane">
          <p role="status">Loading what happened</p>
        </div>
      )}
      {list.data && found.length === 0 && (
        <Empty scene="activity-none" title="Nothing like this yet." />
      )}
      {found.length > 0 && (
        <div className="history-pane">
          <Happenings org={org} items={found} me={me} codeOf={() => view.code} />
          {list.hasNextPage && (
            <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
              Show older
            </Button>
          )}
        </div>
      )}
    </>
  );
}

interface HappeningsProps {
  org: string;
  items: HappeningView[];
  me: string;
  codeOf: (project: string) => string;
  /** For a list over several projects. */
  nameOf?: (project: string) => string;
}

export function Happenings({ org, items, me, codeOf, nameOf }: HappeningsProps) {
  return (
    <ol className="history" aria-label="Activity">
      {items.map((h) => (
        <li key={h.id}>
          <span className="history-node" aria-hidden="true">
            {h.actor_id === null ? (
              <Mark size={24} />
            ) : (
              <PersonFace id={h.actor_id} name={h.actor || "Someone"} size={24} />
            )}
          </span>
          <div className="history-body">
            <p>
              <strong>
                {h.actor_id === null ? "Stratum" : h.actor_id === me ? "You" : h.actor || "Someone"}
              </strong>{" "}
              {sayDone(h)}{" "}
              {h.about === "task" &&
                (h.title === null ? (
                  "a task that is gone"
                ) : (
                  <Link
                    to="/o/$org/p/$project"
                    params={{ org, project: h.project_id }}
                    search={{ task: h.about_id }}
                  >
                    <span className="code">
                      {codeOf(h.project_id)}-{h.number}
                    </span>{" "}
                    {h.title}
                  </Link>
                ))}
              {h.about === "file" &&
                h.kind !== "file.file.deleted" &&
                (h.title === null ? (
                  "one that is gone"
                ) : (
                  <Link
                    to="/o/$org/p/$project/files"
                    params={{ org, project: h.project_id }}
                    search={{ file: h.about_id }}
                  >
                    {h.title}
                  </Link>
                ))}
            </p>
            <p className="quiet">
              {nameOf && `${nameOf(h.project_id)} · `}
              {when(h.at)}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}

/** What happened that concerns someone, the newest first. */
import type { NoticeView } from "@stratum/api-client";
import { day } from "@stratum/shared/day";
import { sayNotice } from "@stratum/shared/notice-words";
import { Button, Pick, Tip } from "@stratum/ui";
import { Mark } from "@stratum/ui/art";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";
import { useAction } from "./action.ts";
import { noticesQuery, readNotices, unreadQuery } from "./notices.ts";
import { Empty, Page, Problem, when } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { Loading } from "./project.tsx";

/** Of a notice about several things, so many are named. */
const NAMED = 3;

export function Notifications({ org }: { org: string }) {
  const [show, setShow] = useState<"all" | "unread">("all");
  const list = useInfiniteQuery(noticesQuery(org, show === "unread"));
  const { data: unread } = useQuery(unreadQuery(org));
  const { busy, problem, run } = useAction();
  if (list.error && !list.data) throw list.error;
  const found = list.data?.pages.flatMap((p) => p.items) ?? [];
  const [newest] = found;
  return (
    <Page title="Notifications">
      <div className="tools notices-tools">
        <Pick
          label="Show"
          value={show}
          choices={[
            { id: "all", text: "All" },
            { id: "unread", text: "Unread" },
          ]}
          onChange={setShow}
        />
        <div className="row">
          {newest && unread !== undefined && unread > 0 && (
            <Button
              tip="No email or phone message comes any more for what is read"
              isDisabled={busy}
              // Not what arrives while they press
              onPress={() => void run(() => readNotices(org, { until: newest.last_at }))}
            >
              Mark all as read
            </Button>
          )}
          <Tip text="What you are told of, by which way, and at which hours">
            <Link to="/o/$org/notifications/settings" params={{ org }}>
              Notification settings
            </Link>
          </Tip>
        </div>
      </div>
      <Problem>{problem}</Problem>
      {list.isPending && <Loading what="your notifications" />}
      {list.data && found.length === 0 && (
        <Empty scene="notices-none" title={show === "unread" ? "Nothing unread" : "Nothing yet"}>
          <p>What concerns you appears here, and stays for 90 days.</p>
        </Empty>
      )}
      {found.length > 0 && (
        <ol className="notices" aria-label="Notifications">
          {found.map((n) => (
            <Item key={n.id} org={org} notice={n} />
          ))}
        </ol>
      )}
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
    </Page>
  );
}

function Item({ org, notice: n }: { org: string; notice: NoticeView }) {
  const { who, before, many, after } = sayNotice(n);
  const opened = () => {
    if (!n.read_at) void readNotices(org, { ids: [n.id] }).catch(() => undefined);
  };
  const more = n.count - Math.min(NAMED, n.subjects.length);
  return (
    <li data-unread={!n.read_at || undefined}>
      <div className="notice-lead">
        <span className="notice-dot" aria-hidden="true" />
        {who ? (
          <PersonFace id={n.actor_ids[0]} name={n.actors[0] || who} />
        ) : (
          <span className="member-team-tile" aria-hidden="true">
            <Mark size={20} />
          </span>
        )}
        <div className="notice-body">
          <p className="notice-line">
            {!n.read_at && <span className="tag">New</span>} {who && <strong>{who}</strong>}{" "}
            {before} {many ?? <About org={org} notice={n} onOpen={opened} />} {after}
          </p>
          {many && (
            <ul className="lines notice-things">
              {n.subjects.slice(0, NAMED).map((s) => (
                <li key={s.id}>
                  <About org={org} notice={{ ...n, subjects: [s] }} onOpen={opened} />
                </li>
              ))}
              {more > 0 && <li className="quiet">and {more} more</li>}
            </ul>
          )}
          <p className="quiet">
            {n.project} · {when(n.last_at)}
          </p>
        </div>
      </div>
      {!n.read_at && (
        <Button kind="quiet" onPress={opened} aria-label={`Mark as read: ${who ?? ""} ${before}`}>
          Mark as read
        </Button>
      )}
    </li>
  );
}

interface AboutProps {
  org: string;
  notice: NoticeView;
  onOpen: () => void;
}

/** A link to the first thing it is about. */
function About({ org, notice: n, onOpen }: AboutProps): ReactNode {
  const [s] = n.subjects;
  const project = { org, project: n.project_id };
  const comment = n.comment_id ? { comment: n.comment_id } : {};
  if (n.about === "timesheet") {
    if (!s?.week_on) return "a week that is gone";
    const week = `week of ${day.format(new Date(s.week_on))}`;
    return n.what === "submitted" ? (
      <Link to="/o/$org/approvals" params={{ org }} onClick={onOpen}>
        {s.person}, {week}
      </Link>
    ) : (
      <Link to="/o/$org/time" params={{ org }} search={{ week: s.week_on }} onClick={onOpen}>
        {week}
      </Link>
    );
  }
  if (!s?.title) return n.about === "file" ? "a file that is gone" : "a task that is gone";
  if (n.portal) {
    const about = n.about === "task" ? { task: s.id } : n.about === "file" ? { file: s.id } : {};
    return (
      <Link
        to="/o/$org/portal/$project"
        params={project}
        search={{ ...about, ...comment }}
        onClick={onOpen}
      >
        {s.title}
      </Link>
    );
  }
  if (n.kind === "client") {
    return (
      <Link to="/o/$org/p/$project/client" params={project} onClick={onOpen}>
        {s.title}
      </Link>
    );
  }
  if (n.kind === "budget") {
    return (
      <Link to="/o/$org/p/$project/budget" params={project} onClick={onOpen}>
        {s.title}
      </Link>
    );
  }
  if (n.about === "project") {
    return (
      <Link to="/o/$org/p/$project/activity" params={project} search={comment} onClick={onOpen}>
        {s.title}
      </Link>
    );
  }
  if (n.about === "file") {
    const search = { file: s.id, ...comment };
    return (
      <Link to="/o/$org/p/$project/files" params={project} search={search} onClick={onOpen}>
        {s.title}
      </Link>
    );
  }
  return (
    <Link
      to="/o/$org/p/$project"
      params={project}
      search={{ task: s.id, ...comment }}
      onClick={onOpen}
    >
      <span className="code">
        {n.project_code}-{s.number}
      </span>{" "}
      {s.title}
    </Link>
  );
}

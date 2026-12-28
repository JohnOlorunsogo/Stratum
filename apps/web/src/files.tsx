/** The one library of a project's files, and each file with its pages, versions and comments. */
import {
  ApiError,
  data,
  type FileView,
  ifMatch,
  type ProjectView,
  type VersionView,
} from "@stratum/api-client";
import { Button, Dialog, DropArea, Field, FileButton, Find, Notice } from "@stratum/ui";
import { FileTile, Glyph } from "@stratum/ui/art";
import { useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { type FormEvent, useDeferredValue, useEffect, useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { AskApproval } from "./ask-approval.tsx";
import { reloadClientSide } from "./client-data.ts";
import { api, meQuery, projectQuery, tasksQuery, useLiveProject } from "./data.ts";
import { kindOf, sayCheck, saySize, sayState } from "./file-words.ts";
import { fileQuery, filesQuery, picturesQuery, save, versionsQuery } from "./files-data.ts";
import { useSeen } from "./notices.ts";
import { Empty, Problem, Section, Sure, when } from "./parts.tsx";
import { Loading, ProjectHead } from "./project.tsx";
import { Talk } from "./talk.tsx";
import { reloadFiles, upload, type Where } from "./uploads.ts";

interface FilesProps {
  org: string;
  project: string;
  file?: string;
  comment?: string;
}

export function Files({ org, project, file, comment }: FilesProps) {
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const view = useQuery(projectQuery(org, project));
  if (view.error) throw view.error;
  if (!view.data) return <Loading />;
  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view.data} page="Files" />
      {file ? (
        <OneFile key={file} org={org} view={view.data} id={file} me={me.user.id} at={comment} />
      ) : (
        <Library org={org} view={view.data} />
      )}
    </section>
  );
}

const mayAdd = (view: ProjectView) =>
  view.actions.includes("can_edit_own_task") && !view.archived_at;

// --- adding -------------------------------------------------------------------

interface AddFilesProps {
  org: string;
  view: ProjectView;
  where: Where;
  children: React.ReactNode;
}

/** What is inside takes files that are dropped on it. */
function Adding({ org, view, where, children }: AddFilesProps) {
  const [folders, setFolders] = useState(0);
  if (!mayAdd(view)) return children;
  const add = (files: File[]) => upload(org, view.id, where, files);
  return (
    <DropArea
      label="Drop files here to add them"
      onFiles={(files, left) => {
        setFolders(left);
        add(files);
      }}
    >
      <div className="row">
        <FileButton
          many
          kind="primary"
          tip="Each is checked for viruses first. Then everyone who can open the project can open it"
          onPick={(f) => add([f])}
        >
          Add files
        </FileButton>
        <span className="quiet">or drop them here. Up to 5 GB each</span>
      </div>
      <Problem>
        {folders > 0 ? "A folder cannot be added. Add its files, or put it in a ZIP file" : null}
      </Problem>
      {children}
    </DropArea>
  );
}

// --- the library --------------------------------------------------------------

function Library({ org, view }: { org: string; view: ProjectView }) {
  const [words, setWords] = useState("");
  const q = useDeferredValue(words.trim());
  const list = useInfiniteQuery(filesQuery(org, view.id, q ? { q } : {}));
  if (list.error && !list.data) throw list.error;
  if (!list.data) return <Loading what="the files" />;
  const files = list.data.pages.flatMap((p) => p.items);
  return (
    <div className="library">
      <Adding org={org} view={view} where={{ project_id: view.id }}>
        {(files.length > 0 || words) && (
          <Field label="Find a file" value={words} onChange={setWords} isSearch />
        )}
        {files.length === 0 &&
          (words ? (
            <Empty scene="nothing-found" title="No file has this in its name">
              <p>Try fewer letters.</p>
            </Empty>
          ) : (
            <Empty scene="files-none" title="No files yet">
              <p>Everything added to this project or to one of its tasks is kept here.</p>
            </Empty>
          ))}
        <FileList org={org} files={files} withTask={view.code} />
        {list.hasNextPage && (
          <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
            Show more
          </Button>
        )}
      </Adding>
    </div>
  );
}

interface FileListProps {
  org: string;
  files: FileView[];
  /** The code of the project, where each file says which task it is with. */
  withTask?: string;
}

function FileList({ org, files, withTask }: FileListProps) {
  const { busy, problem, run } = useAction();
  if (files.length === 0) return null;
  return (
    <>
      <Problem>{problem}</Problem>
      <ul className="lines lines-tools" aria-label="Files">
        {files.map((f) => {
          const { latest, current } = f;
          const stands = sayState(latest);
          return (
            <li key={f.id}>
              <div className="file-row-lead">
                <FileTile kind={kindOf(f.name)} size={40} />
                <div>
                  <p className="line-title">
                    <Link
                      to="/o/$org/p/$project/files"
                      params={{ org, project: f.project_id }}
                      search={{ file: f.id }}
                    >
                      {f.name}
                    </Link>
                  </p>
                  <p className="quiet">
                    {saySize(latest.size)}
                    {latest.number > 1 && `, version ${latest.number}`},{" "}
                    {latest.person || "someone"}, {when(latest.uploaded_at)}
                    {withTask && f.task_title && (
                      <>
                        , with{" "}
                        <Link
                          to="/o/$org/p/$project"
                          params={{ org, project: f.project_id }}
                          search={{ task: f.task_id ?? "" }}
                        >
                          <span className="code">
                            {withTask}-{f.task_number}
                          </span>{" "}
                          {f.task_title}
                        </Link>
                      </>
                    )}
                  </p>
                  {stands && (
                    <p className="file-state" data-state={latest.state}>
                      {stands}
                      {current !== null && `. Version ${current} can be opened`}
                    </p>
                  )}
                </div>
              </div>
              <div className="row">
                {current !== null && (
                  <Button
                    kind="quiet"
                    aria-label={`Download ${f.name}`}
                    isDisabled={busy}
                    onPress={() => void run(() => save(org, f, current))}
                  >
                    <Glyph name="download" size={16} />
                    Download
                  </Button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}

/** The files of one task, in its panel. */
export function TaskFiles({ org, view, task }: { org: string; view: ProjectView; task: string }) {
  const list = useInfiniteQuery(filesQuery(org, view.id, { task_id: task }));
  if (list.isError && !list.data) return <p role="alert">The files could not be loaded.</p>;
  if (!list.data) return <p role="status">Loading the files</p>;
  const files = list.data.pages.flatMap((p) => p.items);
  return (
    <Adding org={org} view={view} where={{ project_id: view.id, task_id: task }}>
      {files.length === 0 && <p className="quiet">No files with this task yet.</p>}
      <FileList org={org} files={files} />
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show more
        </Button>
      )}
    </Adding>
  );
}

// --- one file -----------------------------------------------------------------

interface OneFileProps {
  org: string;
  view: ProjectView;
  id: string;
  me: string;
  at?: string | undefined;
}

function OneFile({ org, view, id, me, at }: OneFileProps) {
  const navigate = useNavigate();
  const found = useQuery(fileQuery(org, id));
  useSeen(org, id);
  const [doing, setDoing] = useState<"rename" | "delete" | null>(null);
  const [shown, setShown] = useState<number | null>(null);
  const { busy, problem, run } = useAction();
  const heading = useRef<HTMLHeadingElement>(null);
  const there = found.data !== undefined;
  useEffect(() => {
    if (there && !at) heading.current?.focus();
  }, [there, at]);
  const back = (
    <p>
      <Link to="/o/$org/p/$project/files" params={{ org, project: view.id }}>
        All files
      </Link>
    </p>
  );
  // It moved to a project with its task, or was deleted while it was open
  const gone =
    (found.error instanceof ApiError && found.error.status === 404) ||
    (found.data && found.data.project_id !== view.id);
  if (gone)
    return (
      <Empty scene="gone" title="This file is not here any more">
        <p>It was deleted, or it moved to another project with its task.</p>
        {back}
      </Empty>
    );
  if (found.error && !found.data) throw found.error;
  if (!found.data) return <Loading what="the file" />;
  const file = found.data;
  const { latest, current } = file;
  const number = shown ?? current;
  const stands = sayState(latest);
  return (
    <article className="file" aria-labelledby="file-name">
      {back}
      <div className="file-layout">
        <header className="file-head">
          <div className="file-row-lead">
            <FileTile kind={kindOf(file.name)} size={40} />
            <div>
              <h2 id="file-name" ref={heading} tabIndex={-1}>
                {file.name}
              </h2>
              <p className="quiet">
                {saySize(latest.size)}, {latest.person || "someone"}, {when(latest.uploaded_at)}
                {file.task_title && (
                  <>
                    , with{" "}
                    <Link
                      to="/o/$org/p/$project"
                      params={{ org, project: file.project_id }}
                      search={{ task: file.task_id ?? "" }}
                    >
                      <span className="code">
                        {view.code}-{file.task_number}
                      </span>{" "}
                      {file.task_title}
                    </Link>
                  </>
                )}
              </p>
            </div>
          </div>
          <div className="row">
            {current !== null && (
              <Button
                kind="primary"
                tip="Saves the newest version that passed the virus check"
                isDisabled={busy}
                onPress={() => void run(() => save(org, file, current))}
              >
                <Glyph name="download" size={16} />
                Download
              </Button>
            )}
            {mayAdd(view) && (
              <FileButton
                tip="Earlier versions stay. The client does not see the new one until you share it"
                onPick={(f) => upload(org, view.id, { file_id: file.id }, [f])}
              >
                Add a version
              </FileButton>
            )}
            {file.may_change && (
              <Button
                kind="quiet"
                tip="Its name, and the task it belongs to"
                onPress={() => setDoing("rename")}
              >
                Change
              </Button>
            )}
            {file.may_delete && (
              <Button
                kind="quiet"
                tip="For good, with all its versions. Asks first"
                onPress={() => setDoing("delete")}
              >
                Delete
              </Button>
            )}
          </div>
          <Problem>{problem}</Problem>
          {stands && (
            <Notice tone={latest.state === "blocked" ? "problem" : "plain"}>
              <p>
                {stands}.{" "}
                {latest.state === "scanning"
                  ? "It can be opened as soon as that is done."
                  : "Nobody can open it, and its content was erased."}
                {current !== null && ` Version ${current} can still be opened.`}
              </p>
            </Notice>
          )}
        </header>
        {number !== null && (
          <div className="file-preview">
            <Pages {...{ org, file, number }} />
          </div>
        )}
        <Versions {...{ org, view, file, number }} onShow={setShown} />
      </div>
      <Section title="Comments" about="About this file.">
        <Talk org={org} view={view} place={{ file_id: file.id }} me={me} at={at} />
      </Section>
      <Dialog title="Change this file" isOpen={doing === "rename"} onClose={() => setDoing(null)}>
        <EditFile {...{ org, file }} onDone={() => setDoing(null)} />
      </Dialog>
      <Sure
        title="Delete this file?"
        button="Delete file"
        isOpen={doing === "delete"}
        onClose={() => setDoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/files/{file_id}", {
            params: { path: { org_id: org, file_id: file.id } },
          });
          await navigate({ to: "/o/$org/p/$project/files", params: { org, project: view.id } });
          await reloadFiles(org);
        }}
      >
        <p>
          All {latest.number > 1 && `${latest.number} `}versions go for good. A deleted file is not
          kept in the trash.
        </p>
      </Sure>
    </article>
  );
}

/** What is in it, as pictures that were drawn on the server. The file itself never runs here. */
function Pages({ org, file, number }: { org: string; file: FileView; number: number }) {
  const versions = useQuery(versionsQuery(org, file.id));
  const version = versions.data?.find((v) => v.number === number);
  const has = version?.preview === "ready";
  const pictures = useQuery({ ...picturesQuery(org, file.id, number), enabled: has });
  if (!version) return null;
  if (version.preview === "waiting") return <p role="status">Drawing a preview</p>;
  if (version.preview === "failed")
    return <p className="quiet">No preview could be made. The file itself may still be fine.</p>;
  if (!has) return <p className="quiet">There is no preview for this kind of file.</p>;
  if (pictures.isError && !pictures.data)
    return <p role="alert">The preview could not be loaded.</p>;
  if (!pictures.data) return <p role="status">Loading the preview</p>;
  const many = pictures.data.length;
  return (
    <>
      <section className="pages" aria-label="Preview" tabIndex={many > 1 ? 0 : -1}>
        {pictures.data.map((p, i) => (
          <img
            // The same page under a fresh link stays the same picture
            key={`${number} ${i + 1}`}
            src={p.url}
            width={p.width}
            height={p.height}
            loading="lazy"
            alt={many > 1 ? `Page ${i + 1} of ${file.name}` : file.name}
          />
        ))}
      </section>
      {many === 20 && <p className="quiet">These are the first 20 pages. Download it for more.</p>}
    </>
  );
}

interface VersionsProps {
  org: string;
  view: ProjectView;
  file: FileView;
  /** The one whose pages are shown. */
  number: number | null;
  onShow: (number: number) => void;
}

function Versions({ org, view, file, number, onShow }: VersionsProps) {
  const [asking, setAsking] = useState<number | null>(null);
  const shares =
    view.client_id !== null &&
    view.actions.includes("can_share_with_client") &&
    file.purpose === "library";
  const share = (v: VersionView) =>
    run(async () => {
      const params = { path: { org_id: org, file_id: file.id, number: v.number } };
      await (v.shared_at
        ? api.POST("/v1/orgs/{org_id}/files/{file_id}/versions/{number}/unshare", { params })
        : api.POST("/v1/orgs/{org_id}/files/{file_id}/versions/{number}/share", { params }));
      await reloadClientSide(org, view.id);
    });
  const found = useQuery(versionsQuery(org, file.id));
  const { busy, problem, run } = useAction();
  const note = (v: VersionView) =>
    [sayState(v), sayCheck(v.checked)].filter((s) => s !== null).join(". ");
  return (
    <Section title="Versions" about="Every version is kept.">
      {found.isError && !found.data && <p role="alert">The versions could not be loaded.</p>}
      <Problem>{problem}</Problem>
      <ol className="lines lines-tools" aria-label="Versions" reversed>
        {found.data?.map((v) => (
          <li key={v.id}>
            <div>
              <p className="line-title">
                Version {v.number}
                {v.number === number && file.latest.number > 1 && ", shown above"}{" "}
                {v.shared_at && (
                  <span className="readers" data-audience="client">
                    Client sees this
                  </span>
                )}
              </p>
              <p className="quiet">
                {v.name !== file.name && `${v.name}, `}
                {saySize(v.size)}, {v.person || "someone"}, {when(v.uploaded_at)}
              </p>
              {note(v) && (
                <p className="file-state" data-state={v.state}>
                  {note(v)}
                </p>
              )}
            </div>
            <div className="row">
              {shares && v.state === "ready" && (
                <>
                  <Button
                    kind="quiet"
                    aria-label={`${v.shared_at ? "Stop sharing" : "Share"} version ${v.number}`}
                    tip={
                      v.shared_at
                        ? "Clients can no longer open this version"
                        : "Every client on the project can open exactly this version"
                    }
                    isDisabled={busy}
                    onPress={() => void share(v)}
                  >
                    {v.shared_at ? "Stop sharing" : "Share with client"}
                  </Button>
                  <Button
                    kind="quiet"
                    aria-label={`Ask for approval of version ${v.number}`}
                    tip="Shares this version too, and writes to every client on the project"
                    onPress={() => setAsking(v.number)}
                  >
                    Ask for approval
                  </Button>
                </>
              )}
              {v.state === "ready" && v.preview === "ready" && v.number !== number && (
                <Button
                  kind="quiet"
                  aria-label={`Show version ${v.number}`}
                  tip="Puts this version in the preview"
                  onPress={() => onShow(v.number)}
                >
                  Show
                </Button>
              )}
              {v.state === "ready" && (
                <Button
                  kind="quiet"
                  aria-label={`Download version ${v.number}`}
                  isDisabled={busy}
                  onPress={() => void run(() => save(org, file, v.number))}
                >
                  <Glyph name="download" size={16} />
                  Download
                </Button>
              )}
            </div>
          </li>
        ))}
      </ol>
      <AskApproval
        org={org}
        project={view.id}
        what={{ file_id: file.id, file_version: asking ?? 1 }}
        name={`Version ${asking} of ${file.name}`}
        isOpen={asking !== null}
        onClose={() => setAsking(null)}
      />
    </Section>
  );
}

const NO_TASK = "none";

function EditFile({ org, file, onDone }: { org: string; file: FileView; onDone: () => void }) {
  const [name, setName] = useState(file.name);
  const [task, setTask] = useState(file.task_id ?? NO_TASK);
  const tasks = useQuery(tasksQuery(org, file.project_id));
  const against = useVersion(file.version);
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await against((version) =>
        data(
          api.PATCH("/v1/orgs/{org_id}/files/{file_id}", {
            params: {
              path: { org_id: org, file_id: file.id },
              header: { "if-match": ifMatch(version) },
            },
            body: { name, task_id: task === NO_TASK ? null : task },
          }),
        ),
      );
      await reloadFiles(org);
      onDone();
    });
  };
  return (
    <form className="stack" onSubmit={submit}>
      <Field label="Name" value={name} onChange={setName} maxLength={200} isRequired />
      {tasks.data && (
        <Find
          label="With task"
          help="It is listed with that task too, and stays among the files of the project"
          value={task}
          choices={[
            { id: NO_TASK, text: "No task" },
            ...tasks.data.map((t) => ({ id: t.id, text: t.title })),
          ]}
          onChange={(id) => setTask(id ?? NO_TASK)}
        />
      )}
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !name.trim()}>
          Save
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

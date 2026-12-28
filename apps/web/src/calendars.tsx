/** The days an organization works, its holidays, and when someone is away. */
import {
  type CalendarValues,
  data,
  type Holiday,
  ifMatch,
  newKey,
  type WorkingCalendar,
} from "@stratum/api-client";
import { day } from "@stratum/shared/day";
import { Button, Check, DateInput, Dialog, Field, Find, Pick } from "@stratum/ui";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { type FormEvent, useMemo, useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { api, queries } from "./data.ts";
import { Problem, Section, Sure } from "./parts.tsx";

export const calendarsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["calendars", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/calendars", { params: { path: { org_id } } })),
  });

/** Plans go by calendars and by who is away, so they are out of date too. */
const reload = (org: string) =>
  Promise.all([
    queries.invalidateQueries({ queryKey: ["calendars", org] }),
    queries.invalidateQueries({ queryKey: ["project", org] }),
  ]);

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const inFull = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const sayDate = (d: string) => inFull.format(new Date(d));

function sayDays(weekdays: number[]): string {
  if (weekdays.join() === "0,1,2,3,4") return "Monday to Friday";
  if (weekdays.length === 7) return "Every day";
  return weekdays.map((d) => DAYS[d]?.slice(0, 3)).join(", ");
}

export function Calendars({ org }: { org: string }) {
  const { data: calendars } = useQuery(calendarsQuery(org));
  const [editing, setEditing] = useState<WorkingCalendar | "new" | null>(null);
  const [going, setGoing] = useState<WorkingCalendar | null>(null);
  return (
    <Section
      title="Working days"
      about="Plans count only these days and skip the holidays. Without a calendar, that is Monday to Friday."
    >
      {calendars && calendars.length > 0 && (
        <ul className="lines" aria-label="Calendars">
          {calendars.map((c) => (
            <li key={c.id}>
              <div>
                <p className="line-title">{c.name}</p>
                <p className="quiet">
                  {sayDays(c.weekdays)}, {c.holidays.length}{" "}
                  {c.holidays.length === 1 ? "holiday" : "holidays"}
                  {c.is_default && ". Used unless a project picks another"}
                </p>
              </div>
              <div className="row">
                <Button kind="quiet" aria-label={`Edit ${c.name}`} onPress={() => setEditing(c)}>
                  Edit
                </Button>
                <Button kind="quiet" aria-label={`Remove ${c.name}`} onPress={() => setGoing(c)}>
                  Remove
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="row">
        {/* Whether it is the first one, and so the default, is known once the others are here */}
        <Button
          isDisabled={!calendars}
          tip="For people who work other days or have other holidays"
          onPress={() => setEditing("new")}
        >
          Add calendar
        </Button>
      </div>
      <Dialog
        title={editing === "new" ? "Add calendar" : "Edit calendar"}
        isOpen={editing !== null}
        onClose={() => setEditing(null)}
      >
        {editing && (
          <Edit
            org={org}
            calendar={editing === "new" ? null : editing}
            first={calendars?.length === 0}
            onDone={() => setEditing(null)}
          />
        )}
      </Dialog>
      <Sure
        title={`Remove ${going?.name}?`}
        button="Remove calendar"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/calendars/{calendar_id}", {
            params: { path: { org_id: org, calendar_id: going?.id ?? "" } },
          });
          await reload(org);
        }}
      >
        <p>Projects that use it go by the default calendar from now on. No task moves by itself.</p>
      </Sure>
    </Section>
  );
}

interface EditProps {
  org: string;
  calendar: WorkingCalendar | null;
  /** The first one is what everyone expects to be used. */
  first: boolean;
  onDone: () => void;
}

function Edit({ org, calendar, first, onDone }: EditProps) {
  const [name, setName] = useState(calendar?.name ?? "");
  const [weekdays, setWeekdays] = useState(calendar?.weekdays ?? [0, 1, 2, 3, 4]);
  const [isDefault, setDefault] = useState(calendar?.is_default ?? first);
  const [holidays, setHolidays] = useState<Holiday[]>(calendar?.holidays ?? []);
  const [date, setDate] = useState<string | null>(null);
  const [what, setWhat] = useState("");
  const { busy, problem, run } = useAction();
  const attempt = useRef({ what: "", key: "" });
  const against = useVersion(calendar?.version ?? 0);
  const put = (more: Holiday[]) => {
    const known = new Set(holidays.map((h) => `${h.day} ${h.name}`));
    setHolidays(
      [...holidays, ...more.filter((h) => !known.has(`${h.day} ${h.name}`))].sort((a, b) =>
        a.day < b.day ? -1 : 1,
      ),
    );
  };
  const save = () =>
    run(async () => {
      const body: CalendarValues = {
        name: name.trim(),
        weekdays,
        is_default: isDefault,
        holidays,
      };
      if (calendar) {
        await against((version) =>
          api.PUT("/v1/orgs/{org_id}/calendars/{calendar_id}", {
            params: {
              path: { org_id: org, calendar_id: calendar.id },
              header: { "if-match": ifMatch(version) },
            },
            body,
          }),
        );
      } else {
        const now = JSON.stringify(body);
        if (attempt.current.what !== now) attempt.current = { what: now, key: newKey() };
        await api.POST("/v1/orgs/{org_id}/calendars", {
          params: {
            path: { org_id: org },
            header: { "idempotency-key": attempt.current.key },
          },
          body,
        });
      }
      await reload(org);
      onDone();
    });
  return (
    <div className="stack">
      <Field label="Name" value={name} onChange={setName} maxLength={60} autoFocus />
      <fieldset className="checks">
        <legend>Working days</legend>
        {DAYS.map((d, i) => (
          <Check
            key={d}
            isSelected={weekdays.includes(i)}
            onChange={(on) =>
              setWeekdays(on ? [...weekdays, i].sort() : weekdays.filter((x) => x !== i))
            }
          >
            {d}
          </Check>
        ))}
      </fieldset>
      <Check
        help="Only one calendar can be this. The one that was before no longer is"
        isSelected={isDefault}
        onChange={setDefault}
      >
        Use it for every project that has not picked another
      </Check>
      <Public org={org} onAdd={put} />
      <div className="pair">
        <DateInput
          label="Another day off"
          help="A day on which nobody works, such as the days between two holidays"
          value={date}
          onChange={setDate}
        />
        <Field label="What it is" value={what} onChange={setWhat} maxLength={200} />
      </div>
      <Button
        isDisabled={!date || !what.trim()}
        onPress={() => {
          if (date) put([{ day: date, name: what.trim() }]);
          setDate(null);
          setWhat("");
        }}
      >
        Add day off
      </Button>
      {holidays.length > 0 && (
        <ul className="lines holidays" aria-label="Holidays">
          {holidays.map((h) => (
            <li key={`${h.day} ${h.name}`}>
              <span>
                {sayDate(h.day)} · {h.name}
              </span>
              <Button
                kind="quiet"
                aria-label={`Remove ${h.name}, ${sayDate(h.day)}`}
                onPress={() => setHolidays(holidays.filter((x) => x !== h))}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          kind="primary"
          tip="Plans count these days from now on. No task moves by itself"
          isDisabled={busy || !name.trim() || weekdays.length === 0}
          onPress={() => void save()}
        >
          Save calendar
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

const ALL = "all";

function Public({ org, onAdd }: { org: string; onAdd: (holidays: Holiday[]) => void }) {
  const { data: countries = [] } = useQuery({
    queryKey: ["holiday-countries"],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/holiday-countries", { params: { path: { org_id: org } } })),
    staleTime: Number.POSITIVE_INFINITY,
  });
  const names = useMemo(() => new Intl.DisplayNames(undefined, { type: "region" }), []);
  const [country, setCountry] = useState<string | null>(null);
  const [region, setRegion] = useState(ALL);
  const [said, setSaid] = useState("");
  const { busy, problem, run } = useAction();
  const choices = useMemo(
    () =>
      countries
        .map((c) => ({ id: c.code, text: names.of(c.code) ?? c.code }))
        .sort((a, b) => a.text.localeCompare(b.text)),
    [countries, names],
  );
  const regions = countries.find((c) => c.code === country)?.regions ?? [];
  const add = () =>
    run(async () => {
      if (!country) return;
      const year = new Date().getFullYear();
      const found = await data(
        api.GET("/v1/orgs/{org_id}/public-holidays", {
          params: {
            path: { org_id: org },
            query: { country, year, years: 3, ...(region === ALL ? {} : { region }) },
          },
        }),
      );
      onAdd(found);
      setSaid(`${found.length} holidays from ${year} to ${year + 2} added. Check them below.`);
    });
  return (
    <>
      <div className="pair">
        <Find
          label="Public holidays of"
          value={country}
          choices={choices}
          onChange={(c) => {
            setCountry(c);
            setRegion(ALL);
          }}
        />
        {regions.length > 0 && (
          <Pick
            label="Region"
            value={region}
            choices={[
              { id: ALL, text: "Whole country" },
              ...regions.map((r) => ({ id: r, text: r })),
            ]}
            onChange={setRegion}
          />
        )}
      </div>
      <Button
        tip="Adds this year and the two after it. They count once you save the calendar"
        isDisabled={busy || !country}
        onPress={() => void add()}
      >
        Add public holidays
      </Button>
      <p className="quiet" role="status">
        {said}
      </p>
      <Problem>{problem}</Problem>
    </>
  );
}

// --- time off -----------------------------------------------------------------

/** When someone is away. Their own, or anyone's for an administrator. */
export function TimeOff({ org, user, name }: { org: string; user: string; name?: string }) {
  const path = { org_id: org, user_id: user };
  const { data: list } = useQuery({
    queryKey: ["time-off", org, user],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/members/{user_id}/time-off", { params: { path } })),
  });
  const [first, setFirst] = useState<string | null>(null);
  const [last, setLast] = useState<string | null>(null);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const done = () =>
    Promise.all([
      queries.invalidateQueries({ queryKey: ["time-off", org, user] }),
      queries.invalidateQueries({ queryKey: ["project", org] }),
    ]);
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!first) return;
    const body = { first_on: first, last_on: last ?? first };
    const what = JSON.stringify(body);
    if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/members/{user_id}/time-off", {
        params: { path, header: { "idempotency-key": attempt.current.key } },
        body,
      });
      attempt.current = { what: "", key: "" };
      setFirst(null);
      setLast(null);
      await done();
    });
  };
  const wrong = first !== null && last !== null && last < first;
  const say = (f: string, l: string) =>
    f === l ? sayDate(f) : `${day.format(new Date(f))} to ${sayDate(l)}`;
  return (
    <>
      {list?.length === 0 && <p>{name ? `${name} has` : "You have"} no time off entered.</p>}
      {list && list.length > 0 && (
        <ul className="lines" aria-label="Time off">
          {list.map((t) => (
            <li key={t.id}>
              <span>{say(t.first_on, t.last_on)}</span>
              <Button
                kind="quiet"
                aria-label={`Remove ${say(t.first_on, t.last_on)}`}
                isDisabled={busy}
                onPress={() =>
                  void run(async () => {
                    await api.DELETE("/v1/orgs/{org_id}/time-off/{time_off_id}", {
                      params: { path: { org_id: org, time_off_id: t.id } },
                    });
                    await done();
                  })
                }
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form className="inline-form" onSubmit={add}>
        <div className="pair">
          <DateInput label="First day off" value={first} onChange={setFirst} />
          <DateInput
            label="Last day off"
            help="Leave it empty for a single day"
            value={last}
            onChange={setLast}
          />
        </div>
        <Button type="submit" isDisabled={busy || !first || wrong}>
          Add time off
        </Button>
      </form>
      <Problem>{wrong ? "The last day is before the first" : problem}</Problem>
    </>
  );
}

import type { NoticeView } from "@stratum/api-client";
import { placeOf } from "../src/notice-place.ts";
import { whereTo } from "../src/where.ts";

const org = "0199aaaa-0000-7000-8000-000000000001";
const project = "0199aaaa-0000-7000-8000-000000000002";
const thing = "0199aaaa-0000-7000-8000-000000000003";
const comment = "0199aaaa-0000-7000-8000-000000000004";
const home = `/o/${org}`;

test.each([
  [`${home}/p/${project}?task=${thing}`, `${home}/task/${thing}`],
  [
    `${home}/p/${project}?task=${thing}&comment=${comment}`,
    `${home}/task/${thing}?comment=${comment}`,
  ],
  [`${home}/approvals`, `${home}/approvals`],
  [`${home}/time?week=2026-03-09`, `${home}/time?week=2026-03-09`],
  [`${home}/notifications`, `${home}/notices`],
  [`${home}/portal/${project}?`, `${home}/portal/${project}`],
  [`${home}/portal/${project}?file=${thing}`, `${home}/portal/${project}?file=${thing}`],
  [home, home],
  // Only on the web
  [`${home}/p/${project}`, null],
  [`${home}/p/${project}/budget`, null],
  [`${home}/p/${project}/files?file=${thing}`, null],
  [`${home}/notifications/settings`, null],
  // Not one of ours
  ["https://example.test/", null],
  [`${home}/p/${project}?task=../../sign-in`, null],
  [`/o/${org}x/approvals`, null],
])("%s", (from, to) => {
  expect(whereTo(from)).toBe(to);
});

const notice = {
  about: "task",
  about_ids: [thing],
  comment_id: null,
  count: 1,
  kind: "assigned",
  portal: false,
  project_id: project,
  subjects: [],
  what: "",
} as unknown as NoticeView;

test("a notice leads where its email does", () => {
  const place = (some: Partial<NoticeView>) => placeOf(org, { ...notice, ...some });
  expect(place({ comment_id: comment })).toBe(
    `${home}/p/${project}?task=${thing}&comment=${comment}`,
  );
  expect(place({ about: "timesheet", what: "submitted" })).toBe(`${home}/approvals`);
  expect(
    place({
      about: "timesheet",
      what: "approved",
      subjects: [{ id: thing, title: null, week_on: "2026-03-09" }],
    }),
  ).toBe(`${home}/time?week=2026-03-09`);
  expect(place({ portal: true, about: "file" })).toBe(`${home}/portal/${project}?file=${thing}`);
  expect(place({ kind: "client", about: "file" })).toBe(`${home}/p/${project}/client`);
});

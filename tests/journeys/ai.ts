import { sql } from "./database.ts";

/** What operators do for one organization at a time. */
export const letIntoAi = (org: string) =>
  sql(
    `UPDATE ai.stop SET let_in = array_append(let_in, '${org}'::uuid) WHERE NOT '${org}'::uuid = ANY (let_in)`,
  );

/** From `make dev`. It takes any key. */
export const STAND_IN = "http://127.0.0.1:58091/v1";

import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

const COMPOSE = resolve(import.meta.dirname, "../../infra/compose/compose.yaml");

/** Straight into the local database, for what a journey cannot do in a browser. */
export const sql = (statement: string): string =>
  execFileSync(
    "docker",
    [
      "compose",
      "-f",
      COMPOSE,
      "exec",
      "-T",
      "postgres",
      "psql",
      "-U",
      "postgres",
      "-d",
      "core",
      "-v",
      "ON_ERROR_STOP=1",
      "-Atc",
      statement,
    ],
    { encoding: "utf8" },
  ).trim();

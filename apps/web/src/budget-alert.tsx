import type { ProjectView } from "@stratum/api-client";
import { Notice, Tip } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { Link, useMatchRoute } from "@tanstack/react-router";
import { standing } from "./budget-words.ts";
import { budgetQuery } from "./time.ts";

/** For the head of every page of the project, once a level was passed. */
export function BudgetAlert({ org, view }: { org: string; view: ProjectView }) {
  // It says the same as the page itself there
  const there = useMatchRoute()({ to: "/o/$org/p/$project/budget" });
  const { data: budget } = useQuery({
    ...budgetQuery(org, view.id),
    enabled: view.actions.includes("can_view_budget"),
  });
  const now = budget && standing(budget);
  if (there || !now || !budget.thresholds.some((t) => t.reached_at !== null)) return null;
  return (
    <Notice tone={now.over ? "problem" : "plain"}>
      <p>
        <strong>{now.percent}% of the budget is used</strong>, {now.used} of {now.of}.{" "}
        <Tip text="What used it up, time and expenses, and at which rates">
          <Link to="/o/$org/p/$project/budget" params={{ org, project: view.id }}>
            Look at the budget
          </Link>
        </Tip>
      </p>
    </Notice>
  );
}

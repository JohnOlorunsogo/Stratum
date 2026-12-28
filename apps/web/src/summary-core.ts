/** Shares of each glass layer for the live Core on a project's Overview. */
import type { Standing } from "@stratum/shared/client-words";
import type { CoreLayers } from "@stratum/ui/art";

export interface CoreInput {
  tasks: number;
  tasksDone: number;
  /** Agreed budget percentage when one exists and the reader may view it. */
  budgetPercent?: number | null | undefined;
  hasClient: boolean;
  /** Standing of every approval on the project (`null` when withdrawn). */
  approvals?: readonly (Standing | null)[] | undefined;
}

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));

export function coreOf(input: CoreInput): CoreLayers {
  const plan = input.tasks > 0 ? clamp01(input.tasksDone / input.tasks) : 0;
  const layers: CoreLayers = { plan };
  if (input.budgetPercent !== null && input.budgetPercent !== undefined) {
    layers.budget = clamp01(input.budgetPercent / 100);
  }
  const all = input.approvals ?? [];
  if (input.hasClient && all.length > 0) {
    const decided = all.filter((s) => s === "approved" || s === "changes_requested").length;
    layers.approval = clamp01(decided / all.length);
  }
  return layers;
}

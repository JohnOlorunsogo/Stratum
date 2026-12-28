export const SCENE_NAMES = [
  "door-core",
  "door-build",
  "door-key",
  "door-welcome",
  "work-clear",
  "projects-none",
  "tasks-none",
  "nothing-found",
  "files-none",
  "gone",
  "notices-none",
  "time-none",
  "approvals-none",
  "clients-none",
  "teams-none",
  "templates-none",
  "trash-empty",
  "activity-none",
  "budget-none",
  "portal-none",
  "import-start",
  "export-ready",
  "phone-pair",
  "plan-team",
  "plan-business",
  "plan-ended",
  "problem",
  "mail-sent",
  "approved",
  "security",
] as const;

export type SceneName = (typeof SCENE_NAMES)[number];

const SCENE_URLS = import.meta.glob<string>("./scenes/*.webp", {
  eager: true,
  query: "?url",
  import: "default",
});

/** Look up both theme URLs for a scene name; returns null if either theme is absent. */
export function resolveSceneUrls(name: string): { light: string; dark: string } | null {
  const light = SCENE_URLS[`./scenes/${name}-light.webp`];
  const dark = SCENE_URLS[`./scenes/${name}-dark.webp`];
  if (!light || !dark) {
    return null;
  }
  return { light, dark };
}

/** Whether both light and dark WebP files exist for a scene. */
export function hasScene(name: SceneName): boolean {
  return resolveSceneUrls(name) !== null;
}

/** Decorative glass-strata scene that loads only the active theme's image. */
export function Scene({ name }: { name: SceneName }) {
  const urls = resolveSceneUrls(name);
  if (!urls) {
    return null;
  }

  const isStage = name.startsWith("door-");
  const width = isStage ? 864 : 800;
  const height = isStage ? 1080 : 600;

  return (
    <span className="scene" aria-hidden="true">
      <img
        className="of-light"
        src={urls.light}
        alt=""
        width={width}
        height={height}
        loading="lazy"
        decoding="async"
        draggable={false}
      />
      <img
        className="of-dark"
        src={urls.dark}
        alt=""
        width={width}
        height={height}
        loading="lazy"
        decoding="async"
        draggable={false}
      />
    </span>
  );
}

/** Light or dark: what this person chose in this browser, or what the device asks for. */
import { useSyncExternalStore } from "react";

export type Theme = "system" | "light" | "dark";

const device = matchMedia("(prefers-color-scheme: dark)");
const listeners = new Set<() => void>();
const tell = () => {
  for (const listener of listeners) listener();
};
device.addEventListener("change", tell);

const chosen = (): Theme =>
  (document.documentElement.dataset.theme as Theme | undefined) ?? "system";

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export function chooseTheme(to: Theme) {
  if (to === "system") {
    delete document.documentElement.dataset.theme;
    localStorage.removeItem("theme");
  } else {
    document.documentElement.dataset.theme = to;
    localStorage.setItem("theme", to);
  }
  tell();
}

/** What was chosen, and what that looks like now. */
export function useTheme(): { theme: Theme; dark: boolean } {
  const theme = useSyncExternalStore(subscribe, chosen);
  const deviceDark = useSyncExternalStore(subscribe, () => device.matches);
  return { theme, dark: theme === "system" ? deviceDark : theme === "dark" };
}

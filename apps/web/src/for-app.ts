/**
 * Someone who signs in here only for the app does not expect to stay signed in in the browser. That
 * session is marked by the `state` the app opened the page with, and ends once the app has its own.
 */
const NAME = "only-for-app";

export function onlyForApp(state: string | undefined): void {
  if (state) sessionStorage.setItem(NAME, state);
}
export const isOnlyForApp = (state: string | undefined): boolean =>
  !!state && sessionStorage.getItem(NAME) === state;

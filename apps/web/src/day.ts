/** Due dates are plain dates, the same everywhere on earth. */
export const day = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
export const today = () => new Date().toLocaleDateString("en-CA");

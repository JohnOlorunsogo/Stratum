/** Due dates are plain dates, the same everywhere on earth. */
export const day = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
/** The plain date on this device's clock. */
export const dayOf = (at: Date) =>
  [at.getFullYear(), at.getMonth() + 1, at.getDate()]
    .map((n) => String(n).padStart(2, "0"))
    .join("-");
export const today = () => dayOf(new Date());

import { initialsOf } from "@stratum/shared/initials";

export { initialsOf };

/** A person's initials on a uniform rounded glass tile. */
export function Face({ name, size = 30 }: { name: string; size?: 24 | 30 | 40 }) {
  return (
    <span className="face" data-size={size} aria-hidden="true">
      {initialsOf(name)}
    </span>
  );
}

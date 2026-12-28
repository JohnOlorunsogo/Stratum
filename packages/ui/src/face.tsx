import { initialsOf } from "@stratum/shared/initials";

export { initialsOf };

interface FaceProps {
  name: string;
  size?: 24 | 30 | 40 | 72;
  /** Its address. Without one, their initials. */
  picture?: string | null | undefined;
}

/** A person's picture, or their initials, on a uniform rounded tile. Their name is always beside it. */
export function Face({ name, size = 30, picture }: FaceProps) {
  return (
    <span className="face" data-size={size} aria-hidden="true">
      {picture ? <img src={picture} alt="" draggable={false} /> : initialsOf(name)}
    </span>
  );
}

import { Button as AriaButton, type ButtonProps as AriaProps } from "react-aria-components";

export interface ButtonProps extends Omit<AriaProps, "className" | "style"> {
  kind?: "primary" | "plain" | "quiet";
}

export function Button({ kind = "plain", ...props }: ButtonProps) {
  return <AriaButton {...props} className="button" data-kind={kind} />;
}

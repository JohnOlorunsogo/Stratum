import { type CSSProperties, type ReactElement, type ReactNode, useState } from "react";
import {
  Button as AriaButton,
  Focusable,
  Label,
  Tooltip,
  TooltipTrigger,
} from "react-aria-components";

type Side = "top" | "bottom" | "left" | "right";

/** Long enough that crossing a row of buttons opens nothing. */
const REST = 600;

interface AroundProps {
  text: ReactNode;
  side?: Side | undefined;
  children: ReactElement;
}

/** Around a control that is built on React Aria. The others take `Tip`. */
export function Around({ text, side = "top", children }: AroundProps) {
  return (
    <TooltipTrigger delay={REST} closeDelay={100}>
      {children}
      <Tooltip className="tip" placement={side} offset={6}>
        {text}
      </Tooltip>
    </TooltipTrigger>
  );
}

interface TipProps {
  /** One short sentence that says more than the words already on screen. */
  text: string;
  side?: Side;
  /** One link or other element that takes focus and hands its props and ref on. */
  children: ReactElement<Record<string, unknown>, string>;
}

/** Says more about a link, on resting the pointer on it and on reaching it by keyboard. */
export function Tip({ text, side, children }: TipProps) {
  return (
    <Around text={text} side={side}>
      <Focusable>{children}</Focusable>
    </Around>
  );
}

interface PointProps {
  /** Everything it stands for, a line for each. */
  text: string;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
}

/** A bar or another mark in a chart, that says what it stands for as soon as it is pointed at. */
export function Point({ text, className, style, children }: PointProps) {
  return (
    <TooltipTrigger delay={0} closeDelay={0}>
      <Focusable>
        <span
          role="img"
          // biome-ignore lint/a11y/noNoninteractiveTabindex: without a pointer, this is how to read it
          tabIndex={0}
          aria-label={text.replaceAll("\n", ", ")}
          className={className}
          style={style}
        >
          {children}
        </span>
      </Focusable>
      <Tooltip className="tip tip-lines" offset={6}>
        {text}
      </Tooltip>
    </TooltipTrigger>
  );
}

/** A question mark that explains what stands beside it. A finger opens it with a tap. */
export function Help({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <TooltipTrigger
      delay={150}
      closeDelay={150}
      isOpen={open}
      onOpenChange={setOpen}
      shouldCloseOnPress={false}
    >
      {/* No slot: inside a field it would otherwise become the button that opens its list */}
      <AriaButton
        slot={null}
        className="help"
        aria-label="Help"
        onPress={(e) => setOpen(e.pointerType === "touch" ? !open : true)}
      >
        <span aria-hidden="true">?</span>
      </AriaButton>
      <Tooltip className="tip" placement="top" offset={6}>
        {children}
      </Tooltip>
    </TooltipTrigger>
  );
}

/** The label of a field, with its explanation when it has one. */
export function FieldLabel({ help, children }: { help?: string | undefined; children: ReactNode }) {
  if (!help) return <Label>{children}</Label>;
  return (
    <span className="named">
      <Label>{children}</Label>
      <Help>{help}</Help>
    </span>
  );
}

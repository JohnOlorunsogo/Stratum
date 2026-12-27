/** Writing a comment with a thumb: plain words, and people named with @. */
import { newKey } from "@stratum/api-client";
import { fromWords, type Named, type RichTextDoc, saysAnything } from "@stratum/shared/rich";
import { type ReactNode, useRef, useState } from "react";
import { Keyboard } from "react-native";
import { useAction } from "./action.ts";
import { drafts } from "./drafts.ts";
import { SPACE } from "./look.ts";
import { naming } from "./naming.ts";
import { Together } from "./scroll.tsx";
import { Button, Field, Line, Problem, Row, Sheet, Words } from "./ui.tsx";

interface ComposeProps {
  /** Where it goes. */
  draft: string;
  label: string;
  button: string;
  named: Named[];
  start?: string;
  /** Above the button, such as who will read it. */
  children?: ReactNode;
  onSend: (body: RichTextDoc, key: string) => Promise<unknown>;
  onClose?: () => void;
}

export function Compose(props: ComposeProps) {
  const { draft, label, button, named, start = "", children, onSend, onClose } = props;
  const [typed, setTyped] = useState(drafts.get(draft) ?? start);
  const { busy, problem, run } = useAction();
  // The same words sent again after a lost reply are one comment, not two
  const attempt = useRef({ what: "", key: "" });
  const say = (text: string) => {
    drafts.set(draft, text);
    setTyped(text);
  };
  const asked = naming(typed)?.toLowerCase();
  const found =
    asked === undefined || named.some((n) => n.name.toLowerCase() === asked.trim())
      ? []
      : named.filter((n) => n.name.toLowerCase().includes(asked)).slice(0, 5);
  const body = fromWords(typed, named);
  const send = async () => {
    const what = JSON.stringify([button, body]);
    if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
    const sent = await run(() => onSend(body, attempt.current.key));
    if (!sent) return;
    drafts.delete(draft);
    setTyped("");
    Keyboard.dismiss();
    attempt.current = { what: "", key: "" };
    onClose?.();
  };
  return (
    <Together gap={SPACE.small}>
      <Field
        label={label}
        value={typed}
        onChangeText={say}
        multiline
        maxLength={10_000}
        {...(named.length > 0 ? { hint: "Write @ to name someone" } : {})}
      />
      {found.length > 0 && (
        <Sheet>
          {found.map((n, i) => (
            <Line
              key={n.id}
              first={i === 0}
              accessibilityLabel={`Name ${n.name}`}
              onPress={() => say(`${typed.slice(0, typed.lastIndexOf("@"))}@${n.name} `)}
            >
              <Words>{n.name}</Words>
            </Line>
          ))}
        </Sheet>
      )}
      {children}
      <Problem>{problem}</Problem>
      <Row>
        <Button kind="primary" disabled={busy || !saysAnything(body)} onPress={() => void send()}>
          {button}
        </Button>
        {onClose && (
          <Button
            kind="quiet"
            onPress={() => {
              drafts.delete(draft);
              onClose();
            }}
          >
            Cancel
          </Button>
        )}
      </Row>
    </Together>
  );
}

/** Writes rich text. Loaded on demand, because the editor is large and most visits only read. */
import { EditorContent, type JSONContent, useEditor, useEditorState } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { type ReactNode, useState } from "react";
import { ToggleButton, Toolbar } from "react-aria-components";
import { Button } from "./button.tsx";
import { Dialog } from "./dialog.tsx";
import { Field } from "./fields.tsx";
import { type RichTextDoc, safeLink } from "./rich-text.tsx";

const KEPT: Record<string, string[]> = {
  heading: ["level"],
  orderedList: ["start"],
  link: ["href"],
};

/** Only what the server keeps: pasted text may bring links to elsewhere and names of languages. */
export function tidy(part: JSONContent): JSONContent {
  const { type = "", attrs, marks, content } = part;
  const some = Object.entries(attrs ?? {}).filter(([k, v]) => KEPT[type]?.includes(k) && v != null);
  const fine = marks
    ?.filter((m) => m.type !== "link" || safeLink(m.attrs?.href))
    .map((m) =>
      m.type === "link" ? { type: m.type, attrs: { href: m.attrs?.href } } : { type: m.type },
    );
  return {
    type,
    ...(part.text === undefined ? {} : { text: part.text }),
    ...(some.length ? { attrs: Object.fromEntries(some) } : {}),
    ...(fine?.length ? { marks: fine } : {}),
    ...(content?.length ? { content: content.map(tidy) } : {}),
  };
}

interface EditorProps {
  label: string;
  start: RichTextDoc | null;
  onChange: (doc: RichTextDoc) => void;
}

export function Editor({ label, start, onChange }: EditorProps) {
  const [linking, setLinking] = useState<string | null>(null);
  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
        underline: false,
        link: { openOnClick: false, defaultProtocol: "https" },
      }),
    ],
    content: start,
    autofocus: "end",
    editorProps: {
      attributes: { class: "rich", role: "textbox", "aria-multiline": "true", "aria-label": label },
    },
    onUpdate: ({ editor }) => onChange(tidy(editor.getJSON()) as RichTextDoc),
  });
  const on = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      bold: e.isActive("bold"),
      italic: e.isActive("italic"),
      code: e.isActive("code"),
      heading: e.isActive("heading"),
      bullets: e.isActive("bulletList"),
      numbers: e.isActive("orderedList"),
      quote: e.isActive("blockquote"),
      link: e.isActive("link"),
    }),
  });
  const run = () => editor.chain().focus();
  const tools: [keyof typeof on, string, ReactNode, () => void][] = [
    ["bold", "Bold", <b key="b">B</b>, () => run().toggleBold().run()],
    ["italic", "Italic", <i key="i">I</i>, () => run().toggleItalic().run()],
    ["code", "Code", "<>", () => run().toggleCode().run()],
    ["heading", "Heading", "H", () => run().toggleHeading({ level: 2 }).run()],
    ["bullets", "Bulleted list", <Lines key="l" />, () => run().toggleBulletList().run()],
    ["numbers", "Numbered list", <Numbers key="n" />, () => run().toggleOrderedList().run()],
    ["quote", "Quote", "”", () => run().toggleBlockquote().run()],
    ["link", "Link", <Chain key="c" />, () => setLinking(editor.getAttributes("link").href ?? "")],
  ];
  const wanted = linking?.trim() ?? "";
  const href = wanted && !/^[a-z]+:/i.test(wanted) ? `https://${wanted}` : wanted;
  const putLink = () => {
    const at = run().extendMarkRange("link");
    if (!href) at.unsetLink().run();
    else if (editor.state.selection.empty && !on.link) {
      run()
        .insertContent({ type: "text", text: wanted, marks: [{ type: "link", attrs: { href } }] })
        .run();
    } else at.setLink({ href }).run();
    setLinking(null);
  };
  return (
    <div className="editor">
      <Toolbar aria-label={`${label} formatting`} className="editor-tools">
        {tools.map(([id, name, face, toggle]) => (
          <ToggleButton
            key={id}
            aria-label={name}
            className="editor-tool"
            isSelected={on[id]}
            onChange={toggle}
          >
            {face}
          </ToggleButton>
        ))}
      </Toolbar>
      <EditorContent editor={editor} />
      <Dialog title="Link" isOpen={linking !== null} onClose={() => setLinking(null)}>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            // The page behind may be a form of its own
            e.stopPropagation();
            putLink();
          }}
        >
          <Field
            label="Address"
            value={linking ?? ""}
            onChange={setLinking}
            hint="Leave empty to remove the link"
            maxLength={1900}
            autoFocus
          />
          <Button type="submit" kind="primary" isDisabled={href !== "" && !safeLink(href)}>
            Save link
          </Button>
        </form>
      </Dialog>
    </div>
  );
}

const Lines = () => (
  <svg width="16" height="14" viewBox="0 0 16 14" aria-hidden="true" fill="currentColor">
    <circle cx="1.6" cy="2" r="1.4" />
    <circle cx="1.6" cy="7" r="1.4" />
    <circle cx="1.6" cy="12" r="1.4" />
    <path d="M5 1.2h11v1.6H5zM5 6.2h11v1.6H5zM5 11.2h11v1.6H5z" />
  </svg>
);
const Numbers = () => (
  <svg width="16" height="14" viewBox="0 0 16 14" aria-hidden="true" fill="currentColor">
    <path d="M1.2 1.5 2.4.6h.8v5H2.1V2l-.9.5zM.7 9.6c.1-1 .8-1.6 1.7-1.6 1 0 1.7.6 1.7 1.4 0 .6-.3 1-.9 1.6l-.9.9h1.8v1H.7v-.8l1.7-1.7c.3-.3.5-.6.5-.9 0-.3-.2-.5-.6-.5-.3 0-.6.2-.6.6z" />
    <path d="M6 2.4h10V4H6zM6 9.6h10v1.6H6z" />
  </svg>
);
const Chain = () => (
  <svg
    width="16"
    height="16"
    viewBox="0 0 16 16"
    aria-hidden="true"
    fill="none"
    stroke="currentColor"
  >
    <path
      strokeWidth="1.6"
      strokeLinecap="round"
      d="M6.7 9.3l2.6-2.6M7.4 4.6l1.3-1.3a2.8 2.8 0 014 4l-1.3 1.3M8.6 11.4l-1.3 1.3a2.8 2.8 0 01-4-4l1.3-1.3"
    />
  </svg>
);

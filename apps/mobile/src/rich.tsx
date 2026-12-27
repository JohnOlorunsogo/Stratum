/** Shows rich text. It is a tree of known parts, never HTML, and anything unknown is left out. */
import { type Named, nameIn, type Part, type RichTextDoc, safeLink } from "@stratum/shared/rich";
import type { ReactNode } from "react";
import { Linking, StyleSheet, type TextStyle, View } from "react-native";
import { SPACE, STRONG, useColors } from "./look.ts";
import { Words } from "./ui.tsx";

const MARKS: Record<string, TextStyle> = {
  bold: { fontFamily: STRONG },
  italic: { fontStyle: "italic" },
  strike: { textDecorationLine: "line-through" },
};

function Inline({ part, named }: { part: Part; named: Named[] }): ReactNode {
  if (part.type === "hardBreak") return "\n";
  if (part.type === "mention")
    return (
      <Words strong tone="blueprint">
        @{nameIn(named, part.attrs)}
      </Words>
    );
  if (part.type !== "text") return null;
  const marks = part.marks ?? [];
  const href = marks.find((m) => m.type === "link")?.attrs?.href;
  const link = safeLink(href) ? href : null;
  return (
    <Words
      code={marks.some((m) => m.type === "code")}
      style={marks.map((m) => MARKS[m.type])}
      {...(link
        ? {
            tone: "blueprint" as const,
            accessibilityRole: "link" as const,
            onPress: () => void Linking.openURL(link),
          }
        : {})}
    >
      {part.text}
    </Words>
  );
}

function Block({ part, named, mark }: { part: Part; named: Named[]; mark?: string }): ReactNode {
  const colors = useColors();
  const inside = part.content ?? [];
  const inline = () => inside.map((p, i) => <Inline key={String(i)} part={p} named={named} />);
  switch (part.type) {
    case "paragraph":
      return <Words>{inline()}</Words>;
    case "heading":
      return (
        <Words strong accessibilityRole="header">
          {inline()}
        </Words>
      );
    case "codeBlock":
      return (
        <View style={{ backgroundColor: colors.well, padding: SPACE.base }}>
          <Words code size="note">
            {inside.map((p) => p.text).join("")}
          </Words>
        </View>
      );
    case "horizontalRule":
      return (
        <View style={{ height: StyleSheet.hairlineWidth, backgroundColor: colors.ruleStrong }} />
      );
    case "blockquote":
      return (
        <View
          style={{
            borderLeftWidth: 2,
            borderColor: colors.ruleControl,
            paddingLeft: SPACE.base,
            gap: SPACE.small,
          }}
        >
          {inside.map((p, i) => (
            <Block key={String(i)} part={p} named={named} />
          ))}
        </View>
      );
    case "bulletList":
    case "orderedList": {
      const from = part.type === "orderedList" ? Number(part.attrs?.start ?? 1) : null;
      return inside.map((p, i) => (
        <Block key={String(i)} part={p} named={named} mark={from === null ? "•" : `${from + i}.`} />
      ));
    }
    case "listItem":
      return (
        <View style={{ flexDirection: "row", gap: SPACE.small }}>
          <Words tone="graphite3">{mark}</Words>
          <View style={{ flex: 1, gap: SPACE.hair }}>
            {inside.map((p, i) => (
              <Block key={String(i)} part={p} named={named} />
            ))}
          </View>
        </View>
      );
    default:
      return null;
  }
}

export function RichText({ doc, named = [] }: { doc: RichTextDoc; named?: Named[] }) {
  return (
    <View style={{ gap: SPACE.small }}>
      {((doc as Part).content ?? []).map((p, i) => (
        <Block key={String(i)} part={p} named={named} />
      ))}
    </View>
  );
}

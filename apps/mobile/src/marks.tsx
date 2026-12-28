/** The marks of the web app: a shape for each, and always the words beside it. */
import type { Standing } from "@stratum/shared/client-words";
import { type Reader, sayStanding } from "@stratum/shared/client-words";
import type { ReactNode } from "react";
import { useWindowDimensions, View } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";
import { RADIUS, SPACE, useColors } from "./look.ts";
import { Words } from "./ui.tsx";

export type Category = "backlog" | "ready" | "active" | "done" | "cancelled";

interface StatusMarkProps {
  category: Category;
  name: string;
  size?: "note" | "body";
}

export function StatusMark({ category, name, size = "note" }: StatusMarkProps) {
  const colors = useColors();
  // As large as the words the person chose
  const side = 15 * useWindowDimensions().fontScale;
  const ink = {
    backlog: "ink3",
    ready: "ink2",
    active: "accent",
    done: "done",
    cancelled: "ink3",
  } as const;
  const color = colors[ink[category]];
  const ring = <Circle cx={7} cy={7} r={5.25} />;
  const shapes: Record<Category, ReactNode> = {
    backlog: <Circle cx={7} cy={7} r={5.25} strokeDasharray="2 2.1" />,
    ready: ring,
    active: (
      <>
        {ring}
        <Path d="M7 3.5a3.5 3.5 0 0 1 0 7z" fill={color} stroke="none" />
      </>
    ),
    done: (
      <>
        <Circle cx={7} cy={7} r={6} fill={color} stroke="none" />
        <Path d="M4.3 7.2 6.2 9l3.5-3.8" stroke={colors.paneSolid} />
      </>
    ),
    cancelled: (
      <>
        {ring}
        <Path d="M4.5 9.5l5-5" />
      </>
    ),
  };
  return (
    <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 6 }}>
      {/* A drawing that is used again would keep the dashes of the one before */}
      <Svg
        key={category}
        width={side}
        height={side}
        viewBox="0 0 14 14"
        fill="none"
        stroke={color}
        strokeWidth={1.5}
        style={{ marginTop: 2 }}
      >
        {shapes[category]}
      </Svg>
      <Words size={size} tone={size === "note" ? "ink2" : "ink"} style={{ flexShrink: 1 }}>
        {name}
      </Words>
    </View>
  );
}

/** Like a stamp on a drawing. Its edge differs for each, and the words always say it. */
export function Stamp({ standing, reader }: { standing: Standing | null; reader: Reader }) {
  const colors = useColors();
  const tone =
    standing === "approved"
      ? "done"
      : standing === "changes_requested"
        ? "danger"
        : standing === "asked"
          ? "accent"
          : "ink2";
  return (
    <View
      style={{
        alignSelf: "flex-start",
        borderWidth: standing === "approved" ? 2.5 : 1.5,
        borderStyle:
          standing === "approved" || standing === "changes_requested" ? "solid" : "dashed",
        borderColor: colors[tone],
        borderRadius: RADIUS.control,
        paddingHorizontal: SPACE.small,
      }}
    >
      <Words size="note" strong tone={tone}>
        {sayStanding(standing, reader)}
      </Words>
    </View>
  );
}

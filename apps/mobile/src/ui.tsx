/** The controls of the app. Every screen is made of these, so they behave and sound alike. */
import { type ReactNode, useState } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  type PressableProps,
  RefreshControl,
  StyleSheet,
  Text,
  TextInput,
  type TextInputProps,
  type TextProps,
  useWindowDimensions,
  View,
} from "react-native";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Path } from "react-native-svg";
import { words } from "./action.ts";
import { CODE, RADIUS, SIZE, SPACE, STRONG, TEXT, TOUCH, useColors } from "./look.ts";
import { Scroller, useInSight } from "./scroll.tsx";

// --- words ----------------------------------------------------------------------

interface WordsProps extends TextProps {
  size?: keyof typeof SIZE;
  tone?: "graphite" | "graphite2" | "graphite3" | "blueprint" | "redline" | "onBlueprint" | "stamp";
  strong?: boolean;
  code?: boolean;
}

export function Words({
  size = "body",
  tone = "graphite",
  strong,
  code,
  style,
  ...rest
}: WordsProps) {
  const colors = useColors();
  return (
    <Text
      {...rest}
      style={[
        {
          color: colors[tone],
          fontFamily: code ? CODE : strong ? STRONG : TEXT,
          fontSize: SIZE[size],
          lineHeight: Math.round(SIZE[size] * (size === "title" ? 1.2 : 1.45)),
        },
        style,
      ]}
    />
  );
}

export const Heading = ({
  children,
  size = "lead",
}: {
  children: ReactNode;
  size?: "lead" | "title";
}) => (
  <Words size={size} strong accessibilityRole="header">
    {children}
  </Words>
);
/** Over a control that says the same words itself, so they are not heard twice. */
export const Label = ({ children }: { children: string }) => (
  <Note tone="graphite2" aria-hidden>
    {children}
  </Note>
);
/** Things that belong together, closer than the parts of a page. */
export const Group = ({ children, tight }: { children: ReactNode; tight?: boolean }) => (
  <View style={{ gap: tight ? SPACE.hair : SPACE.wide }}>{children}</View>
);
export const Note = (props: WordsProps) => <Words size="note" tone="graphite3" {...props} />;

// --- the page ---------------------------------------------------------------------

interface ScreenProps {
  children: ReactNode;
  /** Pulled down, it loads again. */
  onRefresh?: () => Promise<unknown>;
}

export function Screen({ children, onRefresh }: ScreenProps) {
  const colors = useColors();
  const { bottom } = useSafeAreaInsets();
  const [loading, setLoading] = useState(false);
  const again = async () => {
    setLoading(true);
    try {
      await onRefresh?.();
    } finally {
      setLoading(false);
    }
  };
  return (
    <View style={{ flex: 1, backgroundColor: colors.vellum }}>
      <Scroller
        contentInsetAdjustmentBehavior="automatic"
        contentContainerStyle={[styles.page, { paddingBottom: bottom + SPACE.section }]}
        refreshControl={
          onRefresh ? (
            <RefreshControl refreshing={loading} onRefresh={again} tintColor={colors.graphite3} />
          ) : undefined
        }
      >
        {children}
      </Scroller>
    </View>
  );
}

export function Section({
  title,
  count,
  children,
}: {
  title: string;
  count?: number;
  children: ReactNode;
}) {
  return (
    <View style={{ gap: SPACE.small }}>
      <View style={styles.sectionHead}>
        <Heading>{title}</Heading>
        {count !== undefined && <Note style={styles.figures}>{count}</Note>}
      </View>
      {children}
    </View>
  );
}

/** Lines on one sheet, parted by hairlines. */
export function Sheet({ children }: { children: ReactNode }) {
  const colors = useColors();
  return (
    <View style={[styles.sheet, { backgroundColor: colors.sheet, borderColor: colors.ruleStrong }]}>
      {children}
    </View>
  );
}

interface LineProps extends Omit<PressableProps, "children" | "style"> {
  children: ReactNode;
  first?: boolean;
}

export function Line({ children, first, onPress, ...rest }: LineProps) {
  const colors = useColors();
  const edge = first
    ? null
    : { borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.ruleStrong };
  if (!onPress) return <View style={[styles.line, edge]}>{children}</View>;
  return (
    <Pressable
      accessibilityRole="button"
      {...rest}
      onPress={onPress}
      style={({ pressed }) => [styles.line, edge, pressed && { backgroundColor: colors.well }]}
    >
      {children}
    </Pressable>
  );
}

// --- controls -----------------------------------------------------------------------

interface ButtonProps {
  children: string;
  onPress: () => void;
  kind?: "primary" | "plain" | "quiet";
  disabled?: boolean;
  /** When the words alone do not say what it is for. */
  label?: string;
}

export function Button({
  children,
  onPress,
  kind = "plain",
  disabled = false,
  label,
}: ButtonProps) {
  const colors = useColors();
  const primary = kind === "primary";
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label ?? children}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        {
          backgroundColor: primary
            ? colors.blueprint
            : kind === "plain"
              ? colors.sheet
              : "transparent",
          borderColor: kind === "plain" ? colors.ruleControl : "transparent",
          opacity: disabled ? 0.5 : pressed ? 0.75 : 1,
        },
        kind === "quiet" && { paddingHorizontal: SPACE.small },
      ]}
    >
      <Words strong tone={primary ? "onBlueprint" : kind === "quiet" ? "blueprint" : "graphite"}>
        {children}
      </Words>
    </Pressable>
  );
}

export const Row = ({ children }: { children: ReactNode }) => (
  <View style={styles.row}>{children}</View>
);

interface FieldProps extends TextInputProps {
  label: string;
  hint?: string;
  error?: string | null;
}

export function Field({ label, hint, error, multiline, style, ...rest }: FieldProps) {
  const colors = useColors();
  const [focused, setFocused] = useState(false);
  const { own, begin } = useInSight();
  return (
    <View ref={own} collapsable={false} style={{ gap: SPACE.hair }}>
      <Label>{label}</Label>
      <TextInput
        {...rest}
        multiline={multiline}
        accessibilityLabel={label}
        accessibilityHint={error ?? hint}
        placeholderTextColor={colors.graphite3}
        onFocus={(e) => {
          setFocused(true);
          begin();
          rest.onFocus?.(e);
        }}
        onBlur={(e) => {
          setFocused(false);
          rest.onBlur?.(e);
        }}
        style={[
          styles.input,
          {
            backgroundColor: colors.well,
            borderColor: error ? colors.redline : focused ? colors.blueprint : colors.ruleControl,
            color: colors.graphite,
          },
          multiline && { minHeight: 96, textAlignVertical: "top" },
          style,
        ]}
      />
      {hint && !error && <Note>{hint}</Note>}
      {error && <Note tone="redline">{error}</Note>}
    </View>
  );
}

export interface Choice<T extends string> {
  id: T;
  text: string;
  mark?: ReactNode;
}

interface PickProps<T extends string> {
  label: string;
  value: T | null;
  choices: Choice<T>[];
  onChange: (id: T) => void;
  disabled?: boolean;
  none?: string;
}

/** One of a few. Opens a sheet from below, where a thumb reaches. */
export function Pick<T extends string>({
  label,
  value,
  choices,
  onChange,
  disabled,
  none,
}: PickProps<T>) {
  const { fontScale } = useWindowDimensions();
  const colors = useColors();
  const [open, setOpen] = useState(false);
  const now = choices.find((c) => c.id === value);
  return (
    <View style={{ gap: SPACE.hair }}>
      <Label>{label}</Label>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${label}: ${now?.text ?? none ?? "none"}`}
        accessibilityState={{ disabled: Boolean(disabled), expanded: open }}
        disabled={disabled}
        onPress={() => setOpen(true)}
        style={[
          styles.input,
          styles.pick,
          {
            backgroundColor: colors.well,
            borderColor: colors.ruleControl,
            opacity: disabled ? 0.6 : 1,
          },
        ]}
      >
        {now?.mark ?? (
          <Words tone={now ? "graphite" : "graphite3"}>{now?.text ?? none ?? "None"}</Words>
        )}
        <Svg
          width={14 * fontScale}
          height={14 * fontScale}
          viewBox="0 0 14 14"
          fill="none"
          stroke={colors.graphite3}
          strokeWidth={1.5}
        >
          <Path d="M3 5l4 4 4-4" />
        </Svg>
      </Pressable>
      <Below title={label} open={open} onClose={() => setOpen(false)}>
        <Sheet>
          {choices.map((c, i) => (
            <Line
              key={c.id}
              first={i === 0}
              accessibilityRole="radio"
              accessibilityLabel={c.text}
              accessibilityState={{ checked: c.id === value }}
              onPress={() => {
                setOpen(false);
                if (c.id !== value) onChange(c.id);
              }}
            >
              <View style={styles.between}>
                {c.mark ?? <Words>{c.text}</Words>}
                {c.id === value && <Note tone="blueprint">Chosen</Note>}
              </View>
            </Line>
          ))}
        </Sheet>
      </Below>
    </View>
  );
}

/** Comes up from below, over the page it belongs to. */
export function Below(p: {
  title: string;
  open: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const colors = useColors();
  return (
    <Modal
      visible={p.open}
      animationType="slide"
      presentationStyle="pageSheet"
      onRequestClose={p.onClose}
      allowSwipeDismissal
    >
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.vellum }}>
        <View style={[styles.between, styles.belowHead]}>
          <View style={{ flex: 1 }}>
            <Heading>{p.title}</Heading>
          </View>
          <Button kind="quiet" onPress={p.onClose}>
            Close
          </Button>
        </View>
        <Scroller contentContainerStyle={styles.page}>{p.children}</Scroller>
      </SafeAreaView>
    </Modal>
  );
}

// --- what a page has to say ------------------------------------------------------------

export const Tag = ({ children }: { children: string }) => {
  const colors = useColors();
  return (
    <View style={[styles.tag, { borderColor: colors.ruleControl }]}>
      <Note tone="graphite2">{children}</Note>
    </View>
  );
};

export function Notice({ children, problem }: { children: ReactNode; problem?: boolean }) {
  const colors = useColors();
  return (
    <View
      accessibilityRole={problem ? "alert" : "summary"}
      style={[
        styles.notice,
        {
          backgroundColor: problem ? colors.redlineWash : colors.blueprintWash,
          borderColor: problem ? colors.redline : colors.blueprint,
        },
      ]}
    >
      {children}
    </View>
  );
}

export const Problem = ({ children }: { children: string | null }) =>
  children ? (
    <Notice problem>
      <Words accessibilityLiveRegion="assertive">{children}</Words>
    </Notice>
  ) : null;

export const Empty = ({ title, children }: { title: string; children: string }) => (
  <View style={styles.empty}>
    <Heading>{title}</Heading>
    <Words tone="graphite2">{children}</Words>
  </View>
);

export function Loading({ what }: { what: string }) {
  const colors = useColors();
  return (
    <View style={styles.empty} accessible accessibilityLabel={`Loading ${what}`}>
      <ActivityIndicator color={colors.graphite3} />
      <Note>Loading {what}</Note>
    </View>
  );
}

/** What a page shows until it has something, and what it says when it never will. */
export function Waiting({
  what,
  error,
  onAgain,
}: {
  what: string;
  error: unknown;
  onAgain: () => void;
}) {
  if (!error) return <Loading what={what} />;
  const gone = (error as { status?: number }).status === 404;
  return (
    <View style={styles.empty}>
      <Heading>{gone ? "Nothing here" : "This did not load"}</Heading>
      <Words tone="graphite2">
        {gone ? "It was removed, or you can no longer open it." : words(error)}
      </Words>
      {!gone && <Button onPress={onAgain}>Try again</Button>}
    </View>
  );
}

const styles = StyleSheet.create({
  page: { padding: SPACE.wide, gap: SPACE.section },
  sectionHead: { flexDirection: "row", alignItems: "baseline", gap: SPACE.small },
  figures: { fontVariant: ["tabular-nums"] },
  sheet: { borderWidth: StyleSheet.hairlineWidth, borderRadius: RADIUS.panel, overflow: "hidden" },
  line: {
    minHeight: TOUCH,
    paddingVertical: SPACE.base,
    paddingHorizontal: SPACE.wide,
    gap: SPACE.hair,
  },
  button: {
    minHeight: TOUCH,
    paddingHorizontal: SPACE.wide,
    borderWidth: 1,
    borderRadius: RADIUS.control,
    alignItems: "center",
    justifyContent: "center",
  },
  row: { flexDirection: "row", flexWrap: "wrap", gap: SPACE.small, alignItems: "center" },
  input: {
    minHeight: TOUCH,
    paddingHorizontal: SPACE.base,
    paddingVertical: SPACE.small,
    borderWidth: 1,
    borderRadius: RADIUS.control,
    fontFamily: TEXT,
    fontSize: SIZE.body,
  },
  pick: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  between: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACE.base,
  },
  belowHead: { paddingLeft: SPACE.wide, paddingRight: SPACE.small, paddingTop: SPACE.wide },
  tag: { borderWidth: 1, borderRadius: RADIUS.control, paddingHorizontal: 6 },
  notice: {
    borderLeftWidth: 3,
    padding: SPACE.base,
    gap: SPACE.small,
    borderRadius: RADIUS.control,
  },
  empty: { gap: SPACE.small, paddingVertical: SPACE.section, alignItems: "flex-start" },
});

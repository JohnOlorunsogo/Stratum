/** The controls of the app. Every screen is made of these, so they behave and sound alike. */
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import {
  AccessibilityInfo,
  ActivityIndicator,
  Animated,
  Modal,
  Pressable,
  type PressableProps,
  RefreshControl,
  StyleSheet,
  Text,
  TextInput,
  type TextInputProps,
  type TextProps,
  useColorScheme,
  useWindowDimensions,
  View,
} from "react-native";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Defs, Path, RadialGradient, Rect, Stop } from "react-native-svg";
import { words } from "./action.ts";
import { Core, Glyph, type GlyphName, hasScene, type MobileSceneName, Scene } from "./art.tsx";
import { CODE, EDGE, RADIUS, SIZE, SPACE, STRONG, TEXT, useColors } from "./look.ts";
import { Scroller, useInSight } from "./scroll.tsx";

// --- words ----------------------------------------------------------------------

interface WordsProps extends TextProps {
  size?: keyof typeof SIZE;
  tone?: "ink" | "ink2" | "ink3" | "accent" | "danger" | "onAccent" | "done" | "warn";
  strong?: boolean;
  code?: boolean;
}

export function Words({ size = "body", tone = "ink", strong, code, style, ...rest }: WordsProps) {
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
  tone = "ink",
}: {
  children: ReactNode;
  size?: "lead" | "title";
  tone?: "ink" | "danger";
}) => (
  <Words size={size} tone={tone} strong accessibilityRole="header">
    {children}
  </Words>
);
/** Over a control that says the same words itself, so they are not heard twice. */
export const Label = ({ children }: { children: string }) => (
  <Note tone="ink2" aria-hidden>
    {children}
  </Note>
);
/** Things that belong together, closer than the parts of a page. */
export const Group = ({ children, tight }: { children: ReactNode; tight?: boolean }) => (
  <View style={{ gap: tight ? SPACE.hair : SPACE.wide }}>{children}</View>
);
export const Note = (props: WordsProps) => <Words size="note" tone="ink3" {...props} />;

// --- the room & page -------------------------------------------------------------

function useReducedAtmosphere(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    let alive = true;
    const check = async () => {
      try {
        const [trans, contrast] = await Promise.all([
          AccessibilityInfo.isReduceTransparencyEnabled?.() ?? Promise.resolve(false),
          (
            AccessibilityInfo as { isDarkerSystemColorsEnabled?: () => Promise<boolean> }
          ).isDarkerSystemColorsEnabled?.() ?? Promise.resolve(false),
        ]);
        if (alive) setReduced(Boolean(trans || contrast));
      } catch {
        // Older platforms without the check keep the default glows
      }
    };
    void check();
    const sub = AccessibilityInfo.addEventListener?.("reduceTransparencyChanged", (v) =>
      setReduced(Boolean(v)),
    );
    return () => {
      alive = false;
      sub?.remove();
    };
  }, []);
  return reduced;
}

/** The lit canvas behind every screen: three soft glows that fade before the top edge. */
export function Room({ children }: { children: ReactNode }) {
  const colors = useColors();
  const dark = useColorScheme() === "dark";
  const reduced = useReducedAtmosphere();
  const uid = useId().replace(/:/g, "");
  const strength = dark ? 0.45 : 0.55;
  return (
    <View style={{ flex: 1, backgroundColor: colors.canvas }}>
      {!reduced && (
        <View pointerEvents="none" style={StyleSheet.absoluteFill} aria-hidden accessible={false}>
          <Svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
            <Defs>
              <RadialGradient id={`${uid}-c`} cx="18%" cy="46%" r="42%">
                <Stop offset="0%" stopColor={colors.glowCobalt} stopOpacity={strength} />
                <Stop offset="100%" stopColor={colors.glowCobalt} stopOpacity={0} />
              </RadialGradient>
              <RadialGradient id={`${uid}-s`} cx="92%" cy="54%" r="40%">
                <Stop offset="0%" stopColor={colors.glowSea} stopOpacity={strength} />
                <Stop offset="100%" stopColor={colors.glowSea} stopOpacity={0} />
              </RadialGradient>
              <RadialGradient id={`${uid}-a`} cx="68%" cy="94%" r="40%">
                <Stop offset="0%" stopColor={colors.glowAmber} stopOpacity={strength} />
                <Stop offset="100%" stopColor={colors.glowAmber} stopOpacity={0} />
              </RadialGradient>
            </Defs>
            <Rect x="0" y="0" width="100" height="100" fill={`url(#${uid}-c)`} />
            <Rect x="0" y="0" width="100" height="100" fill={`url(#${uid}-s)`} />
            <Rect x="0" y="0" width="100" height="100" fill={`url(#${uid}-a)`} />
          </Svg>
        </View>
      )}
      {children}
    </View>
  );
}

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
    <Room>
      <Scroller
        contentInsetAdjustmentBehavior="automatic"
        contentContainerStyle={[styles.page, { paddingBottom: bottom + SPACE.section }]}
        refreshControl={
          onRefresh ? (
            <RefreshControl refreshing={loading} onRefresh={again} tintColor={colors.ink3} />
          ) : undefined
        }
      >
        {children}
      </Scroller>
    </Room>
  );
}

export function Section({
  title,
  count,
  tone = "ink",
  children,
}: {
  title: string;
  count?: number;
  tone?: "ink" | "danger";
  children: ReactNode;
}) {
  return (
    <View style={{ gap: SPACE.small }}>
      <View style={styles.sectionHead}>
        <Heading tone={tone}>{title}</Heading>
        {count !== undefined && <Note style={styles.figures}>{count}</Note>}
      </View>
      {children}
    </View>
  );
}

/** A glass pane on the canvas: solid pane fill, radius 18, pane shadow, no border. */
export function Sheet({
  children,
  padded,
  amber,
}: {
  children: ReactNode;
  padded?: boolean;
  amber?: boolean;
}) {
  const colors = useColors();
  return (
    <View
      style={[
        styles.sheet,
        {
          backgroundColor: amber ? colors.glowAmber : colors.paneSolid,
          boxShadow: EDGE.pane(colors),
        },
        padded && styles.sheetPad,
      ]}
    >
      {children}
    </View>
  );
}

interface LineProps extends Omit<PressableProps, "children" | "style"> {
  children: ReactNode;
  first?: boolean;
  glyph?: GlyphName;
  glyphTone?: "accent" | "danger";
  /** Shows a small chevron at the right when tapping opens another page. */
  opens?: boolean;
}

export function Line({
  children,
  first,
  glyph,
  glyphTone = "accent",
  opens,
  onPress,
  ...rest
}: LineProps) {
  const colors = useColors();
  const inset = glyph ? SPACE.wide + 32 + SPACE.base : SPACE.wide;
  const tileBg = glyphTone === "danger" ? colors.dangerWash : colors.accentWash;
  const tileInk = glyphTone === "danger" ? colors.danger : colors.accent;

  const content = (
    <>
      {!first && (
        <View
          aria-hidden
          accessible={false}
          style={[styles.hairline, { left: inset, backgroundColor: colors.line }]}
        />
      )}
      <View style={styles.lineInner}>
        {glyph && (
          <View
            aria-hidden
            accessible={false}
            style={[styles.lineGlyph, { backgroundColor: tileBg }]}
          >
            <Glyph name={glyph} size={22} color={tileInk} plateColor={tileInk} />
          </View>
        )}
        <View style={styles.lineBody}>{children}</View>
        {opens && (
          <Svg
            width={16}
            height={16}
            viewBox="0 0 16 16"
            fill="none"
            stroke={colors.ink3}
            strokeWidth={1.6}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
            accessible={false}
          >
            <Path d="M6 3.5 10.5 8 6 12.5" />
          </Svg>
        )}
      </View>
    </>
  );

  if (!onPress) return <View style={styles.line}>{content}</View>;
  return (
    <PressCard onPress={onPress} {...rest}>
      {content}
    </PressCard>
  );
}

function usePressScale() {
  const scale = useRef(new Animated.Value(1)).current;
  const reduced = useRef(false);
  useEffect(() => {
    let alive = true;
    void AccessibilityInfo.isReduceMotionEnabled()
      .then((on) => {
        if (alive) reduced.current = on;
      })
      .catch(() => {});
    const sub = AccessibilityInfo.addEventListener("reduceMotionChanged", (on) => {
      reduced.current = on;
      if (on) scale.setValue(1);
    });
    return () => {
      alive = false;
      sub.remove();
    };
  }, [scale]);
  const to = (value: number) => {
    if (reduced.current) return;
    Animated.timing(scale, {
      toValue: value,
      duration: 120,
      useNativeDriver: true,
    }).start();
  };
  return { scale, onPressIn: () => to(0.98), onPressOut: () => to(1) };
}

function PressCard({
  children,
  onPress,
  ...rest
}: Omit<PressableProps, "children" | "style"> & { children: ReactNode }) {
  const colors = useColors();
  const { scale, onPressIn, onPressOut } = usePressScale();
  return (
    <Animated.View style={{ transform: [{ scale }] }}>
      <Pressable
        accessibilityRole="button"
        {...rest}
        onPress={onPress}
        onPressIn={onPressIn}
        onPressOut={onPressOut}
        style={({ pressed }) => [styles.line, pressed && { backgroundColor: colors.well }]}
      >
        {children}
      </Pressable>
    </Animated.View>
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
  /** How far its text may grow, where the button stays over other content. */
  grows?: number | undefined;
}

export function Button({
  children,
  onPress,
  kind = "plain",
  disabled = false,
  label,
  grows,
}: ButtonProps) {
  const colors = useColors();
  const { scale, onPressIn, onPressOut } = usePressScale();
  const primary = kind === "primary";
  const plain = kind === "plain";
  const shadow = disabled
    ? undefined
    : primary
      ? `inset 0 1px 0 ${colors.edge}, 0 6px 14px -6px ${colors.accent}`
      : plain
        ? EDGE.raised(colors)
        : undefined;
  return (
    <Animated.View style={{ transform: [{ scale }] }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={label ?? children}
        accessibilityState={{ disabled }}
        disabled={disabled}
        onPress={onPress}
        onPressIn={disabled ? undefined : onPressIn}
        onPressOut={disabled ? undefined : onPressOut}
        style={({ pressed }) => [
          styles.button,
          {
            backgroundColor: primary ? colors.accent : plain ? colors.raised : "transparent",
            borderColor: plain ? colors.lineControl : "transparent",
            boxShadow: shadow,
            opacity: disabled ? 0.5 : pressed ? 0.82 : 1,
          },
          kind === "quiet" && { paddingHorizontal: SPACE.small },
        ]}
      >
        <Words
          strong
          tone={primary ? "onAccent" : kind === "quiet" ? "accent" : "ink"}
          style={styles.buttonText}
          maxFontSizeMultiplier={grows}
        >
          {children}
        </Words>
      </Pressable>
    </Animated.View>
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
        placeholderTextColor={colors.ink3}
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
            borderColor: error ? colors.danger : focused ? colors.accent : colors.lineControl,
            boxShadow: focused ? `0 0 0 2px ${error ? colors.danger : colors.accent}` : undefined,
            color: colors.ink,
          },
          multiline && { minHeight: 96, textAlignVertical: "top" },
          style,
        ]}
      />
      {hint && !error && <Note>{hint}</Note>}
      {error && <Note tone="danger">{error}</Note>}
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
            borderColor: open ? colors.accent : colors.lineControl,
            boxShadow: open ? `0 0 0 2px ${colors.accent}` : undefined,
            opacity: disabled ? 0.6 : 1,
          },
        ]}
      >
        <View style={{ flex: 1 }}>
          {now?.mark ?? <Words tone={now ? "ink" : "ink3"}>{now?.text ?? none ?? "None"}</Words>}
        </View>
        <Svg
          width={14 * fontScale}
          height={14 * fontScale}
          viewBox="0 0 14 14"
          fill="none"
          stroke={colors.ink3}
          strokeWidth={1.5}
          aria-hidden
          accessible={false}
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
                <View style={{ flex: 1 }}>{c.mark ?? <Words>{c.text}</Words>}</View>
                {c.id === value && (
                  <View style={styles.chosenMark}>
                    <Svg
                      width={16}
                      height={16}
                      viewBox="0 0 16 16"
                      fill="none"
                      stroke={colors.accent}
                      strokeWidth={1.8}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden
                      accessible={false}
                    >
                      <Path d="M3.5 8.5 6.5 11.5 12.5 5" />
                    </Svg>
                    <Note tone="accent" strong>
                      Chosen
                    </Note>
                  </View>
                )}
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
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.canvas }}>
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
    <View style={[styles.tag, { backgroundColor: colors.well }]}>
      <Note tone="ink2">{children}</Note>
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
          backgroundColor: colors.raised,
          borderLeftColor: problem ? colors.danger : colors.accent,
          boxShadow: EDGE.raised(colors),
        },
      ]}
    >
      <View style={styles.noticeRow}>
        {problem && (
          <View style={{ paddingTop: 2 }}>
            <Glyph name="warning" size={18} color={colors.danger} plateColor={colors.danger} />
          </View>
        )}
        <View style={{ flex: 1, gap: SPACE.small }}>{children}</View>
      </View>
    </View>
  );
}

export const Problem = ({ children }: { children: string | null }) =>
  children ? (
    <Notice problem>
      <Words accessibilityLiveRegion="assertive">{children}</Words>
    </Notice>
  ) : null;

export function Empty({
  title,
  scene,
  children,
}: {
  title: string;
  scene?: MobileSceneName;
  children: string;
}) {
  const { height } = useWindowDimensions();
  const showArt = height >= 380;
  return (
    <Sheet padded>
      <View style={styles.empty}>
        {showArt &&
          (scene && hasScene(scene) ? (
            <Scene name={scene} width={200} height={150} />
          ) : (
            <Core size={96} />
          ))}
        <Heading>{title}</Heading>
        <Words tone="ink2" style={styles.centered}>
          {children}
        </Words>
      </View>
    </Sheet>
  );
}

export function Loading({ what }: { what: string }) {
  const colors = useColors();
  return (
    <Sheet padded>
      <View style={styles.empty} accessible accessibilityLabel={`Loading ${what}`}>
        <ActivityIndicator color={colors.ink3} />
        <Note>Loading {what}</Note>
      </View>
    </Sheet>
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
  const { height } = useWindowDimensions();
  if (!error) return <Loading what={what} />;
  const gone = (error as { status?: number }).status === 404;
  const scene: MobileSceneName = gone ? "gone" : "problem";
  return (
    <Sheet padded>
      <View style={styles.empty}>
        {height >= 380 &&
          (hasScene(scene) ? <Scene name={scene} width={200} height={150} /> : <Core size={96} />)}
        <Heading>{gone ? "Nothing here" : "This did not load"}</Heading>
        <Words tone="ink2" style={styles.centered}>
          {gone ? "It was removed, or you can no longer open it." : words(error)}
        </Words>
        {!gone && <Button onPress={onAgain}>Try again</Button>}
      </View>
    </Sheet>
  );
}

const styles = StyleSheet.create({
  page: { padding: SPACE.wide, gap: SPACE.section },
  sectionHead: { flexDirection: "row", alignItems: "baseline", gap: SPACE.small },
  figures: { fontVariant: ["tabular-nums"] },
  sheet: { borderRadius: RADIUS.panel, overflow: "hidden" },
  sheetPad: { padding: SPACE.wide, gap: SPACE.base },
  hairline: { position: "absolute", top: 0, right: 0, height: StyleSheet.hairlineWidth },
  line: {
    position: "relative",
    minHeight: 52,
    paddingVertical: SPACE.base,
    paddingHorizontal: SPACE.wide,
    justifyContent: "center",
  },
  lineInner: { flexDirection: "row", alignItems: "center", gap: SPACE.base },
  lineGlyph: {
    width: 32,
    height: 32,
    borderRadius: RADIUS.control,
    alignItems: "center",
    justifyContent: "center",
  },
  lineBody: { flex: 1, gap: SPACE.hair },
  button: {
    minHeight: 48,
    paddingVertical: SPACE.small,
    paddingHorizontal: SPACE.wide,
    borderWidth: 1,
    borderRadius: RADIUS.card,
    alignItems: "center",
    justifyContent: "center",
  },
  buttonText: { textAlign: "center" },
  row: { flexDirection: "row", flexWrap: "wrap", gap: SPACE.small, alignItems: "center" },
  input: {
    minHeight: 48,
    paddingHorizontal: SPACE.base,
    paddingVertical: SPACE.small,
    borderWidth: 1,
    borderRadius: RADIUS.control,
    fontFamily: TEXT,
    fontSize: SIZE.body,
  },
  pick: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACE.small,
  },
  between: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACE.base,
  },
  chosenMark: { flexDirection: "row", alignItems: "center", gap: SPACE.hair },
  belowHead: { paddingLeft: SPACE.wide, paddingRight: SPACE.small, paddingTop: SPACE.wide },
  tag: { borderRadius: RADIUS.small, paddingHorizontal: 7, paddingVertical: 2 },
  notice: {
    borderLeftWidth: 3,
    padding: SPACE.base,
    borderRadius: RADIUS.card,
  },
  noticeRow: { flexDirection: "row", alignItems: "flex-start", gap: SPACE.small },
  empty: { gap: SPACE.base, paddingVertical: SPACE.wide, alignItems: "center" },
  centered: { textAlign: "center" },
});

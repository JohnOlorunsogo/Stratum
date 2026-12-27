/** A page that scrolls, and keeps what is being typed in sight of the keyboard. */
import {
  type ComponentRef,
  createContext,
  type ReactNode,
  use,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Dimensions,
  Keyboard,
  Platform,
  ScrollView,
  type ScrollViewProps,
  View,
} from "react-native";
import { SPACE } from "./look.ts";

type Placed = ComponentRef<typeof View>;

interface Kept {
  /** Brings this into sight, now and when the keyboard has come up. */
  show: (view: Placed | null) => void;
  /** It changed size, which matters only while it is the one kept in sight. */
  grew: (view: Placed | null) => void;
}

const Page = createContext<Kept>({ show: () => undefined, grew: () => undefined });
const Around = createContext<{ current: Placed | null } | null>(null);

export function Scroller({ contentContainerStyle, children, ...rest }: ScrollViewProps) {
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const box = useRef<Placed>(null);
  const at = useRef(0);
  const wanted = useRef<Placed | null>(null);
  const top = useRef<number | null>(null);
  const [keys, setKeys] = useState(0);

  const settle = useCallback(() => {
    const edge = top.current;
    if (edge === null || !wanted.current) return;
    box.current?.measureInWindow((_x, start) => {
      wanted.current?.measureInWindow((_left, y, _width, height) => {
        const over = y + height + SPACE.wide - edge;
        // Never so far that its own beginning leaves the page
        const by = Math.min(over, y - start - SPACE.wide);
        if (by > 0) scroll.current?.scrollTo({ y: at.current + by });
      });
    });
  }, []);
  useEffect(() => {
    const up = Keyboard.addListener("keyboardDidShow", (e) => {
      top.current = e.endCoordinates.screenY;
      setKeys(Math.max(0, Dimensions.get("screen").height - e.endCoordinates.screenY));
    });
    const down = Keyboard.addListener("keyboardDidHide", () => {
      top.current = null;
      wanted.current = null;
      setKeys(0);
    });
    return () => {
      up.remove();
      down.remove();
    };
  }, []);
  // Once there is room below to scroll into
  useEffect(() => {
    if (keys === 0) return;
    const soon = setTimeout(settle, 50);
    return () => clearTimeout(soon);
  }, [keys, settle]);

  const page = useMemo(
    () => ({
      show: (view: Placed | null) => {
        wanted.current = view;
        settle();
      },
      grew: (view: Placed | null) => {
        if (view && wanted.current === view) settle();
      },
    }),
    [settle],
  );
  return (
    <Page value={page}>
      <View ref={box} collapsable={false} style={{ flex: 1 }}>
        <ScrollView
          ref={scroll}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode={Platform.OS === "ios" ? "interactive" : "on-drag"}
          {...rest}
          scrollEventThrottle={16}
          onScroll={(e) => {
            at.current = e.nativeEvent.contentOffset.y;
          }}
          contentContainerStyle={contentContainerStyle}
        >
          {children}
          {keys > 0 && <View style={{ height: keys }} />}
        </ScrollView>
      </View>
    </Page>
  );
}

/** A field with what belongs to it, such as its button: they stay in sight as one. */
export function Together({ children, gap }: { children: ReactNode; gap: number }) {
  const all = useRef<Placed>(null);
  const { grew } = use(Page);
  return (
    <Around value={all}>
      <View
        ref={all}
        collapsable={false}
        style={{ gap }}
        // Names to choose from appear while typing
        onLayout={() => grew(all.current)}
      >
        {children}
      </View>
    </Around>
  );
}

/** For a field: its place, and what to call when typing begins. */
export function useInSight() {
  const own = useRef<Placed>(null);
  const around = use(Around);
  const { show } = use(Page);
  return { own, begin: () => show((around ?? own).current) };
}

import { useQuery } from "@tanstack/react-query";
import { Tabs } from "expo-router";
import { Platform, StyleSheet, View } from "react-native";
import { Glyph, type GlyphName } from "../../../../art.tsx";
import { useHere } from "../../../../here.ts";
import { TEXT, useColors } from "../../../../look.ts";
import { unreadQuery, useOrg } from "../../../../queries.ts";
import { TimerBar } from "../../../../timer.tsx";
import { Words } from "../../../../ui.tsx";

function TabGlyph({ name, color, focused }: { name: GlyphName; color: unknown; focused: boolean }) {
  const colors = useColors();
  const ink = typeof color === "string" ? color : colors.ink3;
  return (
    <View
      aria-hidden
      accessible={false}
      style={{
        width: 56,
        height: 30,
        borderRadius: 15,
        backgroundColor: focused ? colors.accentWash : "transparent",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <Glyph
        name={name}
        size={24}
        color={ink}
        plateColor={colors.accent}
        plateOpacity={focused ? 0.34 : 0.14}
      />
    </View>
  );
}

export default function TabsLayout() {
  const colors = useColors();
  const org = useHere();
  const { data: unread } = useQuery(unreadQuery(org));
  const client = useOrg(org)?.role === "guest";
  // Said here, because the library also counts the tab that a client does not have
  const said = (name: string, place: number) =>
    Platform.OS === "ios"
      ? `${name}, tab, ${client && place > 1 ? place - 1 : place} of ${client ? 3 : 4}`
      : name;
  return (
    <Tabs
      // Between the page and the tabs, in reach of a thumb
      screenLayout={({ children }) => (
        <View style={{ flex: 1 }}>
          <View style={{ flex: 1 }}>{children}</View>
          {!client && <TimerBar org={org} />}
        </View>
      )}
      screenOptions={{
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.ink3,
        tabBarStyle: {
          backgroundColor: colors.paneSolid,
          borderTopWidth: StyleSheet.hairlineWidth,
          borderColor: colors.line,
        },
        tabBarLabelStyle: { fontFamily: TEXT, fontSize: 12 },
        tabBarBadgeStyle: {
          backgroundColor: colors.accent,
          color: colors.onAccent,
          fontSize: 11,
        },
        headerTitleAlign: "left",
        // The bar does not grow with the words, and they are large already
        headerTitle: ({ children }) => (
          <Words size="title" strong accessibilityRole="header" maxFontSizeMultiplier={1.3}>
            {children}
          </Words>
        ),
        headerStyle: { backgroundColor: colors.canvas },
        headerShadowVisible: false,
        sceneStyle: { backgroundColor: colors.canvas },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: client ? "Projects" : "My Work",
          tabBarAccessibilityLabel: said(client ? "Projects" : "My Work", 1),
          tabBarIcon: ({ color, focused }) => (
            <TabGlyph name={client ? "projects" : "my-work"} color={color} focused={focused} />
          ),
        }}
      />
      <Tabs.Screen
        name="time"
        options={{
          title: "Time",
          tabBarAccessibilityLabel: said("Time", 2),
          ...(client ? { href: null } : {}),
          tabBarIcon: ({ color, focused }) => (
            <TabGlyph name="my-time" color={color} focused={focused} />
          ),
        }}
      />
      <Tabs.Screen
        name="notices"
        options={{
          title: "Notifications",
          tabBarAccessibilityLabel: said(
            unread ? `Notifications, ${unread} unread` : "Notifications",
            3,
          ),
          ...(unread ? { tabBarBadge: unread > 99 ? "99+" : unread } : {}),
          tabBarIcon: ({ color, focused }) => (
            <TabGlyph name="notifications" color={color} focused={focused} />
          ),
        }}
      />
      <Tabs.Screen
        name="more"
        options={{
          title: "More",
          tabBarAccessibilityLabel: said("More", 4),
          tabBarIcon: ({ color, focused }) => (
            <TabGlyph name="more" color={color} focused={focused} />
          ),
        }}
      />
    </Tabs>
  );
}

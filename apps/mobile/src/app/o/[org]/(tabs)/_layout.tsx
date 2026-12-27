import { useQuery } from "@tanstack/react-query";
import { Tabs } from "expo-router";
import { Platform, View } from "react-native";
import { useHere } from "../../../../here.ts";
import { TEXT, useColors } from "../../../../look.ts";
import { Icon } from "../../../../marks.tsx";
import { unreadQuery, useOrg } from "../../../../queries.ts";
import { TimerBar } from "../../../../timer.tsx";
import { Words } from "../../../../ui.tsx";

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
        tabBarActiveTintColor: colors.blueprint,
        tabBarInactiveTintColor: colors.graphite3,
        tabBarStyle: { backgroundColor: colors.sheet, borderColor: colors.ruleStrong },
        tabBarLabelStyle: { fontFamily: TEXT, fontSize: 12 },
        tabBarBadgeStyle: {
          backgroundColor: colors.blueprint,
          color: colors.onBlueprint,
          fontSize: 11,
        },
        headerTitleAlign: "left",
        // The bar does not grow with the words, and they are large already
        headerTitle: ({ children }) => (
          <Words size="title" strong accessibilityRole="header" maxFontSizeMultiplier={1.3}>
            {children}
          </Words>
        ),
        headerStyle: { backgroundColor: colors.vellum },
        headerShadowVisible: false,
        sceneStyle: { backgroundColor: colors.vellum },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: client ? "Projects" : "My Work",
          tabBarAccessibilityLabel: said(client ? "Projects" : "My Work", 1),
          tabBarIcon: ({ color }) => <Icon name="work" color={color as string} />,
        }}
      />
      <Tabs.Screen
        name="time"
        options={{
          title: "Time",
          tabBarAccessibilityLabel: said("Time", 2),
          ...(client ? { href: null } : {}),
          tabBarIcon: ({ color }) => <Icon name="time" color={color as string} />,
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
          tabBarIcon: ({ color }) => <Icon name="notices" color={color as string} />,
        }}
      />
      <Tabs.Screen
        name="more"
        options={{
          title: "More",
          tabBarAccessibilityLabel: said("More", 4),
          tabBarIcon: ({ color }) => <Icon name="more" color={color as string} />,
        }}
      />
    </Tabs>
  );
}

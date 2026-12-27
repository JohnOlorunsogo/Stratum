/** The same drawing sheet as on the web: vellum, graphite, blueprint ink. A test holds these against
 * the web's style sheet, which stays the one place to change them. */
import { useColorScheme } from "react-native";

export const LIGHT = {
  vellum: "#eff5f5",
  sheet: "#fafdfd",
  lifted: "#ffffff",
  well: "#e9f0f0",
  graphite: "#192329",
  graphite2: "#434f55",
  graphite3: "#5a656b",
  rule: "#1824291a",
  ruleStrong: "#18242933",
  ruleControl: "#788288",
  blueprint: "#00579a",
  blueprintWash: "#00579a14",
  onBlueprint: "#fafcfc",
  redline: "#af2c22",
  redlineWash: "#af2c2214",
  stamp: "#0e653f",
};
export type Colors = typeof LIGHT;
export const DARK: Colors = {
  vellum: "#0f1619",
  sheet: "#161e22",
  lifted: "#1f282c",
  well: "#0a1013",
  graphite: "#e7eced",
  graphite2: "#b0b9bb",
  graphite3: "#909a9d",
  rule: "#e4edee17",
  ruleStrong: "#e4edee2e",
  ruleControl: "#6c777b",
  blueprint: "#6fbaed",
  blueprintWash: "#6fbaed24",
  onBlueprint: "#061520",
  redline: "#f69183",
  redlineWash: "#f6918321",
  stamp: "#73ca99",
};

export const useColors = (): Colors => (useColorScheme() === "dark" ? DARK : LIGHT);

export const TEXT = "Atkinson";
export const STRONG = "Atkinson-SemiBold";
export const CODE = "AtkinsonMono";

/** A phone is read at arm's length, so one step larger than on the web. The same ratio, 1.25. */
export const SIZE = { note: 13, body: 16, lead: 20, title: 25 } as const;
export const SPACE = { hair: 4, small: 8, base: 12, wide: 16, section: 28 } as const;
export const RADIUS = { control: 4, panel: 8 } as const;
/** The smallest thing a thumb can be asked to hit. */
export const TOUCH = 44;

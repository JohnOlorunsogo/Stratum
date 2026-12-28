/** Written by scripts/art.py build. Static requires so Metro bundles paired WebP scenes. */
import type { ImageSourcePropType } from "react-native";

export type MobileSceneName =
  | "door-core"
  | "work-clear"
  | "time-none"
  | "approvals-none"
  | "notices-none"
  | "portal-none"
  | "gone"
  | "problem";

export const MOBILE_SCENES: Partial<
  Record<MobileSceneName, { light: ImageSourcePropType; dark: ImageSourcePropType }>
> = {
  "door-core": {
    light:
      require("../../../packages/ui/src/art/scenes/door-core-light.webp") as ImageSourcePropType,
    dark: require("../../../packages/ui/src/art/scenes/door-core-dark.webp") as ImageSourcePropType,
  },
};

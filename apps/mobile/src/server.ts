/** Where the server is, and how this app introduces itself. */
import Constants from "expo-constants";
import { Platform } from "react-native";

export const SERVER = Constants.expoConfig?.extra?.server as string;

const system =
  Platform.OS === "ios" ? `iPhone; iOS ${Platform.Version}` : `Android ${Platform.Version}`;
export const AGENT = `Stratum/${Constants.expoConfig?.version ?? "1"} (${system})`;

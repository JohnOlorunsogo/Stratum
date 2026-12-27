jest.mock("expo-secure-store", () => {
  const kept = new Map<string, string>();
  return {
    AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY: 1,
    getItemAsync: async (name: string) => kept.get(name) ?? null,
    setItemAsync: async (name: string, value: string) => void kept.set(name, value),
    deleteItemAsync: async (name: string) => void kept.delete(name),
  };
});
jest.mock("expo-crypto", () => {
  const node = jest.requireActual<typeof import("node:crypto")>("node:crypto");
  return {
    CryptoDigestAlgorithm: { SHA256: "SHA-256" },
    CryptoEncoding: { BASE64: "base64" },
    digestStringAsync: async (_: string, text: string) =>
      node.createHash("sha256").update(text).digest("base64"),
  };
});
jest.mock("expo-web-browser", () => ({
  openAuthSessionAsync: jest.fn(),
  openBrowserAsync: jest.fn(),
}));
jest.mock("react-native/Libraries/Settings/Settings", () => {
  const kept: Record<string, unknown> = {};
  return {
    __esModule: true,
    default: { get: (k: string) => kept[k], set: (all: object) => Object.assign(kept, all) },
  };
});

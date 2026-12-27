module.exports = {
  preset: "jest-expo",
  setupFiles: ["./test/setup.ts"],
  testMatch: ["**/test/**/*.test.ts?(x)"],
  // The workspace's own packages are TypeScript, and pnpm keeps the others in its store
  transformIgnorePatterns: [
    "/node_modules/(?!(.pnpm|(jest-)?react-native|@react-native|@react-navigation|expo|@expo|@stratum|openapi-fetch|openapi-typescript-helpers|standard-navigation))",
    "/node_modules/.pnpm/(?!((jest-)?react-native|@react-native|@react-navigation|expo|@expo|openapi-fetch|openapi-typescript-helpers|standard-navigation))",
  ],
};

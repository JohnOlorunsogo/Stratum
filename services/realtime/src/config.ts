export interface Config {
  host: string;
  port: number;
  valkeyUrl: string;
  coreUrl: string;
  coreSecret: string;
  origins: string[];
  /** The access token's cookie. Browsers take a __Host- cookie only over https. */
  cookie: string;
  /** How often each open screen's access is checked again. */
  recheckMs: number;
  /** How long a connection may stay that was never let in anywhere. */
  unusedMs: number;
  /** How long a screen may keep listening while Core cannot confirm its access. */
  unconfirmedMs: number;
  otlpEndpoint: string | null;
}

export function fromEnv(env: NodeJS.ProcessEnv = process.env): Config {
  const hosted = env.REALTIME_ENV === "staging" || env.REALTIME_ENV === "production";
  const secret = env.REALTIME_CORE_SECRET ?? "";
  if (hosted && (secret.startsWith("dev-") || secret.length < 32)) {
    throw new Error("REALTIME_CORE_SECRET must be set outside local use");
  }
  return {
    host: env.REALTIME_HOST ?? "127.0.0.1",
    port: Number(env.REALTIME_PORT ?? 58001),
    valkeyUrl: env.REALTIME_VALKEY_URL ?? "redis://127.0.0.1:56380/0",
    coreUrl: env.REALTIME_CORE_URL ?? "http://127.0.0.1:58000",
    coreSecret: env.REALTIME_CORE_SECRET ?? "dev-realtime-secret",
    origins: (env.REALTIME_ORIGINS ?? "http://localhost:55173").split(","),
    cookie: hosted ? "__Host-access" : "access",
    recheckMs: 25_000,
    unusedMs: 60_000,
    unconfirmedMs: 45_000,
    otlpEndpoint: hosted ? (env.REALTIME_OTLP ?? null) : "http://127.0.0.1:54318",
  };
}

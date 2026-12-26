import { OTLPTraceExporter } from "@opentelemetry/exporter-trace-otlp-http";
import { resourceFromAttributes } from "@opentelemetry/resources";
import { BatchSpanProcessor, NodeTracerProvider } from "@opentelemetry/sdk-trace-node";
import { fromEnv } from "./config.ts";
import { start } from "./server.ts";

const config = fromEnv();
if (config.otlpEndpoint) {
  new NodeTracerProvider({
    resource: resourceFromAttributes({ "service.name": "realtime" }),
    spanProcessors: [
      new BatchSpanProcessor(new OTLPTraceExporter({ url: `${config.otlpEndpoint}/v1/traces` })),
    ],
  }).register();
}
const running = await start(config);
console.log(JSON.stringify({ level: "info", message: "realtime started", port: running.port }));
for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.once(signal, () => void running.close().then(() => process.exit(0)));
}

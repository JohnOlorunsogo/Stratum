import { createServer, type IncomingMessage, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { WebSocketServer } from "ws";
import type { Config } from "./config.ts";
import { Feed } from "./feed.ts";
import { SIGNED_OUT } from "./protocol.ts";
import { Screen } from "./screen.ts";

function cookie(request: IncomingMessage, name: string): string | null {
  const pair = request.headers.cookie?.split(/;\s*/).find((c) => c.startsWith(`${name}=`));
  return pair ? pair.slice(name.length + 1) : null;
}

export interface Running {
  port: number;
  feed: Feed;
  close: () => Promise<void>;
}

export async function start(config: Config): Promise<Running> {
  const screens = new Set<Screen>();
  const feed = new Feed(
    config.valkeyUrl,
    () => {
      for (const s of screens) s.send({ op: "reload" });
    },
    (subject) => {
      for (const s of screens) if (s.concerns(subject)) void s.check();
    },
  );
  const http: Server = createServer((request, response) => {
    // For Prometheus. The proxy in front lets only /v1/realtime through
    if (request.url === "/metrics") {
      response.writeHead(200, { "content-type": "text/plain; version=0.0.4" });
      return response.end(
        [
          "# TYPE stratum_screens gauge",
          `stratum_screens ${screens.size}`,
          "# TYPE stratum_feed_connected gauge",
          `stratum_feed_connected ${feed.connected ? 1 : 0}`,
          "",
        ].join("\n"),
      );
    }
    const found = request.url === "/health";
    response.writeHead(found ? 200 : 404, { "content-type": "application/json" });
    response.end(JSON.stringify(found ? { status: "ok", screens: screens.size } : {}));
  });
  const sockets = new WebSocketServer({ noServer: true, maxPayload: 4096 });

  http.on("upgrade", (request, socket, head) => {
    const refuse = (status: string) =>
      socket.end(`HTTP/1.1 ${status}\r\nConnection: close\r\n\r\n`);
    // Browsers send cookies from any page, so the page's origin must be ours
    if (!config.origins.includes(request.headers.origin ?? "")) return refuse("403 Forbidden");
    if (request.url !== "/v1/realtime") return refuse("404 Not Found");
    const access = cookie(request, config.cookie);
    sockets.handleUpgrade(request, socket, head, (ws) => {
      // Said this way because a page cannot see why a connection was refused
      if (!access) return ws.close(SIGNED_OUT, "sign in");
      const screen = new Screen(ws, access, config, feed);
      screens.add(screen);
      ws.on("close", () => screens.delete(screen));
    });
  });

  await new Promise<void>((resolve) => http.listen(config.port, config.host, resolve));
  return {
    port: (http.address() as AddressInfo).port,
    feed,
    close: async () => {
      for (const ws of sockets.clients) ws.close(1001, "restarting");
      setTimeout(() => {
        for (const ws of sockets.clients) ws.terminate();
      }, 1_000).unref();
      await new Promise((resolve) => http.close(resolve));
      feed.close();
    },
  };
}

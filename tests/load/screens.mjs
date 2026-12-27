// Many open pages in one process. Says "ready", then the id of each thing a page hears about.
import { createRequire } from "node:module";

const WebSocket = createRequire(new URL("../../services/realtime/package.json", import.meta.url))(
  "ws",
);
const [url, origin] = process.argv.slice(2);
let input = "";
for await (const part of process.stdin) input += part;
const wanted = JSON.parse(input);
let listening = 0;
const open = ({ org, project, access }) =>
  new Promise((done, failed) => {
    const ws = new WebSocket(url, { origin, headers: { cookie: `access=${access}` } });
    ws.on("open", () => ws.send(JSON.stringify({ op: "listen", org, project })));
    ws.on("message", (raw) => {
      const m = JSON.parse(String(raw));
      if (m.op === "listening") {
        listening += 1;
        done();
      } else if (m.op === "change") console.log(m.subject);
    });
    ws.on("error", failed);
    ws.on("close", (code) => {
      console.error(`a screen was closed: ${code}`);
      process.exit(1);
    });
  });
// Not all in the same moment
for (let i = 0; i < wanted.length; i += 40) await Promise.all(wanted.slice(i, i + 40).map(open));
if (listening === wanted.length) console.log("ready");

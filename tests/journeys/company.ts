import { createHash, createSign, generateKeyPairSync, randomUUID } from "node:crypto";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";

const b64 = (value: string | Buffer) => Buffer.from(value).toString("base64url");

/** The sign-in system of a company, where whoever `who` names is already signed in. */
export async function company() {
  const { publicKey, privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
  const secret = randomUUID();
  const waiting = new Map<string, URLSearchParams>();
  const it = { address: "", secret, who: { sub: "", email: "", name: "" }, close: () => {} };
  const server = createServer(async (request, response) => {
    const url = new URL(request.url ?? "/", it.address);
    const json = (body: unknown, status = 200) =>
      response.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(body));
    if (url.pathname === "/.well-known/openid-configuration")
      return json({
        issuer: it.address,
        authorization_endpoint: `${it.address}/authorize`,
        token_endpoint: `${it.address}/token`,
        jwks_uri: `${it.address}/keys`,
      });
    if (url.pathname === "/keys")
      return json({
        keys: [{ ...publicKey.export({ format: "jwk" }), kid: "one", use: "sig", alg: "RS256" }],
      });
    if (url.pathname === "/authorize") {
      const code = randomUUID();
      waiting.set(code, url.searchParams);
      const back = new URL(url.searchParams.get("redirect_uri") ?? "");
      back.searchParams.set("code", code);
      back.searchParams.set("state", url.searchParams.get("state") ?? "");
      return response.writeHead(302, { location: back.href }).end();
    }
    let sent = "";
    for await (const part of request) sent += part;
    const form = new URLSearchParams(sent);
    const asked = waiting.get(form.get("code") ?? "");
    const given = Buffer.from(request.headers.authorization?.split(" ")[1] ?? "", "base64");
    const proof = createHash("sha256").update(form.get("code_verifier") ?? "");
    if (
      !given.toString().endsWith(`:${secret}`) ||
      asked?.get("code_challenge") !== proof.digest("base64url")
    )
      return json({ error: "invalid_grant" }, 400);
    const now = Math.floor(Date.now() / 1000);
    const claims = { iss: it.address, aud: asked.get("client_id"), iat: now, exp: now + 60 };
    const token = `${b64(JSON.stringify({ alg: "RS256", kid: "one" }))}.${b64(
      JSON.stringify({ ...claims, nonce: asked.get("nonce"), ...it.who }),
    )}`;
    const signed = createSign("RSA-SHA256").update(token).sign(privateKey, "base64url");
    json({ id_token: `${token}.${signed}`, access_token: "x" });
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  it.address = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  it.close = () => server.close();
  return it;
}

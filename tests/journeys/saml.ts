import { execFileSync } from "node:child_process";
import { createHash, createSign, randomUUID } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { inflateRawSync } from "node:zlib";

const NS = "urn:oasis:names:tc:SAML:2.0";
const DS = "http://www.w3.org/2000/09/xmldsig#";
const C14N = "http://www.w3.org/2001/10/xml-exc-c14n#";

function certificate() {
  const dir = mkdtempSync(join(tmpdir(), "saml-"));
  const [key, cert] = [join(dir, "key.pem"), join(dir, "cert.pem")];
  execFileSync(
    "openssl",
    ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "400", "-subj", "/CN=firm"].concat([
      "-keyout",
      key,
      "-out",
      cert,
    ]),
    { stdio: "ignore" },
  );
  const made = {
    key: readFileSync(key, "utf8"),
    cert: readFileSync(cert, "utf8").replace(/-----[^-]+-----|\s/g, ""),
  };
  rmSync(dir, { recursive: true });
  return made;
}

/** A company's sign-in system that speaks SAML, where whoever `who` names is signed in. It writes
 * canonical XML right away, so signing needs no library. */
export async function samlCompany() {
  const { key, cert } = certificate();
  const it = {
    metadata: "",
    entity: `https://${randomUUID()}.example/saml`,
    who: { sub: "", email: "", firstName: "", lastName: "" },
    close: () => {},
  };
  const answer = (request: string) => {
    const [to, acs] = [/ ID="([^"]+)"/, / AssertionConsumerServiceURL="([^"]+)"/].map(
      (what) => what.exec(request)?.[1] ?? "",
    );
    const at = (minutes: number) =>
      `${new Date(Date.now() + minutes * 60_000).toISOString().slice(0, 19)}Z`;
    const id = `_${randomUUID()}`;
    const { sub, ...said } = it.who;
    const head =
      `<saml:Assertion xmlns:saml="${NS}:assertion" ID="${id}" IssueInstant="${at(0)}"` +
      ` Version="2.0"><saml:Issuer>${it.entity}</saml:Issuer>`;
    const audience = new URL(acs as string).origin;
    const rest =
      `<saml:Subject><saml:NameID Format="${NS}:nameid-format:persistent">${sub}</saml:NameID>` +
      `<saml:SubjectConfirmation Method="${NS}:cm:bearer"><saml:SubjectConfirmationData` +
      ` InResponseTo="${to}" NotOnOrAfter="${at(5)}" Recipient="${acs}">` +
      "</saml:SubjectConfirmationData></saml:SubjectConfirmation></saml:Subject>" +
      `<saml:Conditions NotBefore="${at(-1)}" NotOnOrAfter="${at(5)}"><saml:AudienceRestriction>` +
      `<saml:Audience>${audience}</saml:Audience></saml:AudienceRestriction></saml:Conditions>` +
      `<saml:AttributeStatement>${Object.entries(said)
        .map(
          ([name, value]) =>
            `<saml:Attribute Name="${name}"><saml:AttributeValue>${value}` +
            "</saml:AttributeValue></saml:Attribute>",
        )
        .join("")}</saml:AttributeStatement></saml:Assertion>`;
    const digest = createHash("sha256")
      .update(head + rest)
      .digest("base64");
    const info = (xmlns: string) =>
      `<ds:SignedInfo${xmlns}><ds:CanonicalizationMethod Algorithm="${C14N}">` +
      "</ds:CanonicalizationMethod><ds:SignatureMethod" +
      ' Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"></ds:SignatureMethod>' +
      `<ds:Reference URI="#${id}"><ds:Transforms><ds:Transform` +
      ` Algorithm="${DS}enveloped-signature"></ds:Transform><ds:Transform Algorithm="${C14N}">` +
      "</ds:Transform></ds:Transforms><ds:DigestMethod" +
      ' Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"></ds:DigestMethod>' +
      `<ds:DigestValue>${digest}</ds:DigestValue></ds:Reference></ds:SignedInfo>`;
    const value = createSign("RSA-SHA256")
      .update(info(` xmlns:ds="${DS}"`))
      .sign(key, "base64");
    const signature =
      `<ds:Signature xmlns:ds="${DS}">${info("")}<ds:SignatureValue>${value}</ds:SignatureValue>` +
      `<ds:KeyInfo><ds:X509Data><ds:X509Certificate>${cert}</ds:X509Certificate></ds:X509Data>` +
      "</ds:KeyInfo></ds:Signature>";
    const xml =
      `<samlp:Response xmlns:samlp="${NS}:protocol" xmlns:saml="${NS}:assertion"` +
      ` Destination="${acs}" ID="_${randomUUID()}" InResponseTo="${to}" IssueInstant="${at(0)}"` +
      ` Version="2.0"><saml:Issuer>${it.entity}</saml:Issuer><samlp:Status><samlp:StatusCode` +
      ` Value="${NS}:status:Success"></samlp:StatusCode></samlp:Status>${head}${signature}${rest}` +
      "</samlp:Response>";
    return { acs, xml: Buffer.from(xml).toString("base64") };
  };
  const server = createServer((request, response) => {
    const asked = new URL(request.url ?? "/", "http://127.0.0.1").searchParams;
    if (!asked.has("SAMLRequest")) return response.writeHead(404).end();
    const { acs, xml } = answer(
      inflateRawSync(Buffer.from(asked.get("SAMLRequest") as string, "base64")).toString(),
    );
    response
      .writeHead(200, { "content-type": "text/html" })
      .end(
        `<!doctype html><title>Firm</title><form method="post" action="${acs}">` +
          `<input type="hidden" name="SAMLResponse" value="${xml}">` +
          `<input type="hidden" name="RelayState" value="${asked.get("RelayState")}">` +
          "</form><script>document.forms[0].submit()</script>",
      );
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  it.metadata =
    `<EntityDescriptor xmlns="${NS}:metadata" entityID="${it.entity}"><IDPSSODescriptor` +
    ` protocolSupportEnumeration="${NS}:protocol"><KeyDescriptor use="signing"><KeyInfo` +
    ` xmlns="${DS}"><X509Data><X509Certificate>${cert}</X509Certificate></X509Data></KeyInfo>` +
    `</KeyDescriptor><SingleSignOnService Binding="${NS}:bindings:HTTP-Redirect"` +
    ` Location="http://127.0.0.1:${(server.address() as AddressInfo).port}/login"/>` +
    "</IDPSSODescriptor></EntityDescriptor>";
  it.close = () => server.close();
  return it;
}

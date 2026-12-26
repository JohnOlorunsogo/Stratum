/** Passkeys, using what every browser has built in. The API speaks JSON, the browser speaks bytes. */

const toBytes = (text: string) =>
  Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const toText = (bytes: ArrayBuffer) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");

type Json = Record<string, unknown>;
type Known = { id: string; type: "public-key" };

export const passkeysWork = () => "PublicKeyCredential" in window;

/** The person closed the browser's window, or the device had nothing to offer. */
export class NoPasskey extends Error {}

function explain(e: unknown): never {
  if (e instanceof DOMException && e.name === "InvalidStateError") {
    throw new NoPasskey("This device already has a passkey for your account");
  }
  if (e instanceof DOMException) throw new NoPasskey("No passkey was used. You can try again");
  throw e;
}

const known = (list: unknown) =>
  ((list as Known[] | undefined) ?? []).map((c) => ({ ...c, id: toBytes(c.id) }));

function reply(credential: PublicKeyCredential, response: Json): Json {
  return {
    id: credential.id,
    rawId: toText(credential.rawId),
    type: credential.type,
    response,
    clientExtensionResults: credential.getClientExtensionResults(),
  };
}

export async function createPasskey(options: Json): Promise<Json> {
  const user = options.user as { id: string; name: string; displayName: string };
  const publicKey = {
    ...options,
    challenge: toBytes(options.challenge as string),
    user: { ...user, id: toBytes(user.id) },
    excludeCredentials: known(options.excludeCredentials),
  } as unknown as PublicKeyCredentialCreationOptions;
  const made = (await navigator.credentials
    .create({ publicKey })
    .catch(explain)) as PublicKeyCredential | null;
  if (!made) throw new NoPasskey("No passkey was made. You can try again");
  const response = made.response as AuthenticatorAttestationResponse;
  return reply(made, {
    clientDataJSON: toText(response.clientDataJSON),
    attestationObject: toText(response.attestationObject),
  });
}

export async function askPasskey(options: Json): Promise<Json> {
  const publicKey = {
    ...options,
    challenge: toBytes(options.challenge as string),
    allowCredentials: known(options.allowCredentials),
  } as unknown as PublicKeyCredentialRequestOptions;
  const used = (await navigator.credentials
    .get({ publicKey })
    .catch(explain)) as PublicKeyCredential | null;
  if (!used) throw new NoPasskey("No passkey was used. You can try again");
  const response = used.response as AuthenticatorAssertionResponse;
  return reply(used, {
    clientDataJSON: toText(response.clientDataJSON),
    authenticatorData: toText(response.authenticatorData),
    signature: toText(response.signature),
    ...(response.userHandle ? { userHandle: toText(response.userHandle) } : {}),
  });
}

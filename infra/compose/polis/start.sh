#!/bin/sh
# Polis with keys made anew at each start, unless they are given. Local use only needs that much:
# Core reads the public one again when it meets a key it does not know.
set -e
if [ -z "$OPENID_RSA_PRIVATE_KEY" ]; then
  eval "$(node -e '
    const { privateKey, publicKey } = require("crypto").generateKeyPairSync("rsa", {
      modulusLength: 2048,
      publicKeyEncoding: { type: "spki", format: "pem" },
      privateKeyEncoding: { type: "pkcs8", format: "pem" },
    });
    const say = (name, key) =>
      console.log(`export ${name}=${Buffer.from(key).toString("base64")}`);
    say("OPENID_RSA_PRIVATE_KEY", privateKey);
    say("OPENID_RSA_PUBLIC_KEY", publicKey);
  ')"
fi
sh ./migrate.sh
exec node server.js

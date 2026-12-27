/** The part of the web's crypto that the API client uses. Phones do not bring it. */
import { getRandomValues, randomUUID } from "expo-crypto";

globalThis.crypto ??= {} as Crypto;
globalThis.crypto.getRandomValues ??= getRandomValues as Crypto["getRandomValues"];
globalThis.crypto.randomUUID ??= randomUUID as Crypto["randomUUID"];

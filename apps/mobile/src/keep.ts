/** The phone's own safe place: the keychain, or its like on Android. Never leaves the phone. */
import * as Safe from "expo-secure-store";

const options = {
  keychainAccessible: Safe.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY,
};

export async function read<T>(name: string): Promise<T | null> {
  const kept = await Safe.getItemAsync(name, options);
  if (kept === null) return null;
  try {
    return JSON.parse(kept) as T;
  } catch {
    return null;
  }
}
export const write = (name: string, what: unknown) =>
  Safe.setItemAsync(name, JSON.stringify(what), options);
export const forget = (name: string) => Safe.deleteItemAsync(name, options);

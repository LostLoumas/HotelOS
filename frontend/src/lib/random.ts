/** A random key. `crypto.randomUUID` is missing on plain-HTTP pages, such as a LAN preview. */
export function randomKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

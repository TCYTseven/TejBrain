// Text helpers for the TejBrain function: chunking and hashing.

/** Split text into chunks of roughly `size` characters on paragraph / sentence
 * boundaries, with a small overlap so facts that straddle a boundary are not
 * lost. Short text comes back as a single chunk. */
export function chunkText(text: string, size = 1200, overlap = 150): string[] {
  const clean = text.replace(/\r\n/g, "\n").trim();
  if (clean.length <= size) return [clean];

  const pieces = clean.split(/(?<=\n\n)|(?<=[.!?])\s+/).filter((p) => p.trim());
  const chunks: string[] = [];
  let current = "";
  for (const piece of pieces) {
    if (piece.length > size) {
      if (current.trim()) chunks.push(current.trim());
      for (let i = 0; i < piece.length; i += size - overlap) chunks.push(piece.slice(i, i + size).trim());
      current = "";
      continue;
    }
    if ((current + " " + piece).length > size && current.trim()) {
      chunks.push(current.trim());
      current = current.slice(Math.max(0, current.length - overlap));
    }
    current += (current ? " " : "") + piece;
  }
  if (current.trim()) chunks.push(current.trim());
  return chunks.filter(Boolean);
}

export async function sha256(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Same limits as the backend (orchestrator/app.py: MAX_PHOTO_BYTES, MAX_PHOTO_FILES, PHOTO_TYPES),
// checked before upload so the user hears about it at once instead of after a 413/415.
export const MAX_PHOTO_BYTES = 8 * 1024 * 1024;
export const MAX_PHOTO_FILES = 6;
export const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;
export const PHOTO_ACCEPT = PHOTO_TYPES.join(",");
/** app.py MAX_COMPLAINT_CHARS: a longer complaint is refused with 422. */
export const MAX_COMPLAINT_CHARS = 1000;

type FileLike = { name: string; type: string; size: number };
export type Rejection<F> = { file: F; reason: "type" | "size" | "count" };

export function checkPhotos<F extends FileLike>(
  alreadyPicked: number,
  incoming: F[],
): { accepted: F[]; rejected: Rejection<F>[] } {
  const accepted: F[] = [];
  const rejected: Rejection<F>[] = [];
  for (const file of incoming) {
    if (!(PHOTO_TYPES as readonly string[]).includes(file.type))
      rejected.push({ file, reason: "type" });
    else if (file.size > MAX_PHOTO_BYTES)
      rejected.push({ file, reason: "size" });
    else if (alreadyPicked + accepted.length >= MAX_PHOTO_FILES)
      rejected.push({ file, reason: "count" });
    else accepted.push(file);
  }
  return { accepted, rejected };
}

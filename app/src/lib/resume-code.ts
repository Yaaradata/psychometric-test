/** Look-alike-free alphabet, same as the contract's ResumeCode pattern (no 0 O 1 I L). */
export const CODE_PATTERN = /^[ABCDEFGHJKMNPQRSTUVWXYZ2-9]{6}$/;

export type CodeCheck = "ok" | "tooShort" | "badChars";

export function normalizeCode(raw: string): string {
  return raw.replace(/\s+/g, "").toUpperCase();
}

export function checkCode(code: string): CodeCheck {
  if (code.length < 6) return "tooShort";
  return CODE_PATTERN.test(code) ? "ok" : "badChars";
}

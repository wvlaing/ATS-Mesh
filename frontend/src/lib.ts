export const fmt = new Intl.NumberFormat();

/** The URL if it is a normal web link, else null (never javascript: and co). */
export function safeUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const u = new URL(value);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
}

export const byText = (a: string, b: string) =>
  a.localeCompare(b, undefined, { sensitivity: "base" });

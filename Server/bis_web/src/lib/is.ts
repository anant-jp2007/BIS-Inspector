// Canonical IS number form, mirrored exactly in bis_api/main.py (normalize_is).
// "IS 1356 (Part_1):1972", "IS1356(PART1):1972" -> "IS 1356 (Part 1):1972"
const PARSE =
  /^IS\s*[/-]?\s*(?:(ISO|IEC)\s*[/-]?\s*)?(\d{1,6})(?:\s*[([]?\s*(?:PART|PT)[\s.-]*(\d+[A-Z]?)(?:\s*[/,]?\s*(?:SEC(?:TION)?)[\s.-]*(\d+))?\s*[)\]]?)?(?:\s*[:\s]\s*(\d{4}))?$/i;

export function normalizeIs(value: string): string {
  const s = String(value || "").replace(/ /g, " ").replace(/_/g, " ").replace(/\s+/g, " ").trim();
  const m = PARSE.exec(s);
  if (!m) return s.replace(/\s*:\s*/g, ":").replace(/^is\b\s*/i, "IS ");
  const [, pre, num, part, sec, year] = m;
  let out = (pre ? `IS/${pre.toUpperCase()} ` : "IS ") + num;
  if (part) out += ` (Part ${part.toUpperCase()}${sec ? `/Sec ${sec}` : ""})`;
  if (year) out += `:${year}`;
  return out;
}

export function looksLikeIs(value: string): boolean {
  return /\bIS\s*[/-]?\s*(?:ISO|IEC)?\s*[/-]?\s*\d{2,6}/i.test(value || "");
}

/** Link to the standard detail page. Query-string based so ':' and '/' never break routing. */
export function standardHref(isNumber: string): string {
  return `/standard?id=${encodeURIComponent(normalizeIs(isNumber))}`;
}

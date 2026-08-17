import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Strip any "[doc:..." marker fragment that doesn't have a matching closing "]".
 *
 * The drafter LLM sometimes hit max_output_tokens mid-marker; the postprocess re-grounding
 * then appended a corrected marker right after. Older memos created before that fix have
 * both the truncated fragment AND the corrected marker side-by-side. We clean it on render
 * so the cards/preview text don't show a wall of UUID hex.
 */
export function stripIncompleteMarkers(text: string): string {
  if (!text) return text;
  const out: string[] = [];
  let i = 0;
  while (i < text.length) {
    if (text.startsWith("[doc:", i)) {
      const end = text.indexOf("]", i);
      const nextOpen = text.indexOf("[doc:", i + 1);
      if (end < 0 || (nextOpen !== -1 && nextOpen < end)) {
        // truncated/orphan marker — skip until next whitespace or marker boundary
        let stop = i + 5;
        while (stop < text.length && !" \t\n.,;)([".includes(text[stop])) stop++;
        i = stop;
        continue;
      }
    }
    out.push(text[i]);
    i++;
  }
  return out.join("");
}

/**
 * Parse a server timestamp. The FastAPI side stores `datetime.utcnow()` and Pydantic
 * serialises it WITHOUT a timezone marker (e.g. "2026-05-15T17:00:00"). Browsers interpret
 * naive ISO strings as **local time**, which makes timestamps look ~5.5h off in IST.
 * Append a `Z` when no offset is present so the date is anchored to UTC.
 */
function parseServerDate(iso: string): Date {
  const hasTz = /[zZ]$|[+\-]\d{2}:?\d{2}$/.test(iso);
  return new Date(hasTz ? iso : iso + "Z");
}

export function relativeTime(iso?: string | null) {
  if (!iso) return "";
  const d = parseServerDate(iso);
  let diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 0) diff = 0; // clock skew → clamp to "just now"
  if (diff < 60) return `${Math.max(1, Math.floor(diff))}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return d.toLocaleDateString();
}

export function absoluteTime(iso?: string | null) {
  if (!iso) return "";
  return parseServerDate(iso).toLocaleString();
}

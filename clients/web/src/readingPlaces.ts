import type { Outline, SourceLines } from "./api";

export type Reading = { src: SourceLines; outline: Outline; line: number };
export type Place = { file: string; scope: string; offset: number; digest: string };
export type Places = { bookmarks: Place[]; history: Place[] };
export const LIMIT = 20;

// ソース API の 1 回の上限に合わせ、根拠への移動と再開で同じ範囲を読む。
export function sourceStart(line = 1) {
  return line > 3000 ? Math.floor((line - 1) / 3000) * 3000 + 1 : undefined;
}

export function parsePlaces(value: unknown): Places {
  if (value === undefined) return { bookmarks: [], history: [] };
  function valid(list: unknown): list is Place[] {
    return Array.isArray(list) && list.every(p => p && typeof p.file === "string" && p.file &&
      typeof p.scope === "string" && Number.isSafeInteger(p.offset) && p.offset >= 0 &&
      typeof p.digest === "string" && /^[a-f0-9]{64}$/.test(p.digest));
  }
  const data = value as Places;
  if (!valid(data?.bookmarks) || !valid(data?.history)) throw new Error();
  return { bookmarks: data.bookmarks, history: data.history.slice(0, LIMIT) };
}

export function same(a: Place, b: Place) {
  return a.file === b.file && a.scope === b.scope && a.offset === b.offset && a.digest === b.digest;
}

export function visit(history: Place[], place: Place) {
  if (history[0] && same(history[0], place)) return history;
  return [place, ...history.filter(p => !same(p, place))].slice(0, LIMIT);
}

// 関数の先頭からの相対位置。関数の外ではファイル全体を照合する。
export async function locate({ src, outline, line }: Reading): Promise<Place | undefined> {
  if (src.file !== outline.file || line < src.start || line > src.end || !Number.isInteger(line)) return;
  const scope = outline.defs.filter(d => d.line <= line && line <= d.line_end)
    .sort((a, b) => (a.line_end - a.line) - (b.line_end - b.line))[0];
  const start = scope?.line ?? 1;
  const end = scope?.line_end ?? src.total;
  if (start < src.start || end > src.end) return;
  if (scope && outline.defs.filter(d => d.id === scope.id).length !== 1) return;
  const rows = src.lines.slice(start - src.start, end - src.start + 1);
  const bytes = new TextEncoder().encode(rows.join("\n"));
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  const digest = Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, "0")).join("");
  return { file: src.file, scope: scope?.id ?? "", offset: line - start, digest };
}

export async function resolve(place: Place, src: SourceLines, outline: Outline) {
  if (src.file !== place.file) return;
  const start = place.scope ? outline.defs.find(d => d.id === place.scope)?.line : 1;
  if (!start) return;
  const line = start + place.offset;
  const found = await locate({ src, outline, line });
  if (found && same(found, place)) return line;
}

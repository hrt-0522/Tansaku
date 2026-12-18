// 画面の状態は URL（#）に持つ。戻る・進む・共有で同じ画面になる（docs/design/ui.md の 3.1）。

export const VIEWS = ["overview", "guide", "roadmap", "arch", "features", "entries", "flow", "io", "quiz", "code", "gaps", "changes", "settings"] as const;
export type ViewId = (typeof VIEWS)[number];
export type Zoom = 1 | 2 | 3;
export type Route = { mapId?: string; view: ViewId; entry?: string; zoom: Zoom; file?: string; line?: number; tab?: string; chapter?: string };

export function parseRoute(hash: string): Route {
  if (/^#\/settings\/?$/.test(hash)) return { view: "settings", zoom: 2 };
  const m = /^#\/m\/([^/?]+)(?:\/([^?]*))?(?:\?(.*))?$/.exec(hash);
  if (!m) return { view: "overview", zoom: 2 };
  const view = (VIEWS as readonly string[]).includes(m[2] ?? "") ? (m[2] as ViewId) : "overview";
  const params = new URLSearchParams(m[3] ?? "");
  const z = Number(params.get("zoom"));
  const route: Route = { mapId: decodeURIComponent(m[1]), view, zoom: z === 1 || z === 3 ? z : 2 };
  const entry = params.get("entry");
  if (entry) route.entry = entry;
  const file = params.get("file");
  if (file) route.file = file;
  const line = Number(params.get("line"));
  if (line > 0) route.line = line;
  const tab = params.get("tab");
  if (tab) route.tab = tab;
  const chapter = params.get("chapter");
  if (chapter) route.chapter = chapter;
  return route;
}

export function formatRoute(r: Route): string {
  if (!r.mapId) return r.view === "settings" ? "#/settings" : "#/";
  const params = new URLSearchParams();
  if (r.entry) params.set("entry", r.entry);
  if (r.zoom !== 2) params.set("zoom", String(r.zoom));
  if (r.file) params.set("file", r.file);
  if (r.line) params.set("line", String(r.line));
  if (r.tab) params.set("tab", r.tab);
  if (r.chapter) params.set("chapter", r.chapter);
  const qs = params.toString();
  return `#/m/${encodeURIComponent(r.mapId)}/${r.view}${qs ? `?${qs}` : ""}`;
}

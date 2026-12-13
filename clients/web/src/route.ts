// 画面の状態は URL（#）に持つ。戻る・進む・共有で同じ画面になる（docs/design/ui.md の 3.1）。

export const VIEWS = ["guide", "roadmap", "arch", "features", "entries", "flow", "io", "quiz", "settings"] as const;
export type ViewId = (typeof VIEWS)[number];
export type Zoom = 1 | 2 | 3;
export type Route = { mapId?: string; view: ViewId; entry?: string; zoom: Zoom };

export function parseRoute(hash: string): Route {
  if (/^#\/settings\/?$/.test(hash)) return { view: "settings", zoom: 2 };
  const m = /^#\/m\/([^/?]+)(?:\/([^?]*))?(?:\?(.*))?$/.exec(hash);
  if (!m) return { view: "guide", zoom: 2 };
  const view = (VIEWS as readonly string[]).includes(m[2] ?? "") ? (m[2] as ViewId) : "guide";
  const params = new URLSearchParams(m[3] ?? "");
  const z = Number(params.get("zoom"));
  const route: Route = { mapId: decodeURIComponent(m[1]), view, zoom: z === 1 || z === 3 ? z : 2 };
  const entry = params.get("entry");
  if (entry) route.entry = entry;
  return route;
}

export function formatRoute(r: Route): string {
  if (!r.mapId) return r.view === "settings" ? "#/settings" : "#/";
  const params = new URLSearchParams();
  if (r.entry) params.set("entry", r.entry);
  if (r.zoom !== 2) params.set("zoom", String(r.zoom));
  const qs = params.toString();
  return `#/m/${encodeURIComponent(r.mapId)}/${r.view}${qs ? `?${qs}` : ""}`;
}

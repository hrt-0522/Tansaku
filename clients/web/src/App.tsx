import { useEffect, useState } from "react";
import { api, type MapHead } from "./api";
import { ChatPane } from "./components/ChatPane";
import { NAV, Nav } from "./components/Nav";
import { TopBar } from "./components/TopBar";
import { formatRoute, parseRoute, type Route } from "./route";
import { ArchView } from "./views/ArchView";
import { EntriesView } from "./views/EntriesView";
import { FeaturesView } from "./views/FeaturesView";
import { FlowView } from "./views/FlowView";
import { IoView } from "./views/IoView";
import { SettingsView } from "./views/SettingsView";
import { RoadmapView } from "./views/RoadmapView";
import { StartView } from "./views/StartView";

function useRoute(): [Route, (r: Route) => void] {
  const [route, set] = useState(() => parseRoute(location.hash));
  useEffect(() => {
    const on = () => set(parseRoute(location.hash));
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  return [route, (r) => (location.hash = formatRoute(r))];
}

export function App() {
  const [route, go] = useRoute();
  const [head, setHead] = useState<MapHead>();
  const [lost, setLost] = useState(false);
  useEffect(() => {
    setLost(false);
    if (!route.mapId) return setHead(undefined);
    if (head?.id === route.mapId) return;
    api.map(route.mapId).then(setHead, () => setLost(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route.mapId]);

  const home = () => go({ view: "roadmap", zoom: 2 });
  if (!route.mapId && route.view === "settings")
    return (
      <div className="app">
        <TopBar onHome={home} onSettings={() => go({ view: "settings", zoom: 2 })} />
        <main className="main">
          <SettingsView />
        </main>
      </div>
    );
  if (!route.mapId || lost)
    return (
      <div className="app">
        <TopBar onHome={home} onSettings={() => go({ view: "settings", zoom: 2 })} />
        {lost && <p className="error pad">地図が見つかりません（サーバーを立て直したときは、もう一度作ってください）。</p>}
        <StartView onOpen={(h) => (setHead(h), go({ mapId: h.id, view: "roadmap", zoom: 2 }))} />
      </div>
    );

  const flow = (entry: string) => go({ ...route, view: "flow", entry });
  const label = NAV.find((n) => n.id === route.view)?.label ?? "設定";
  const context = route.entry && (route.view === "flow" || route.view === "io") ? `${route.entry} › 段 ${route.zoom}` : label;

  return (
    <div className="app">
      <TopBar head={head} onHome={home} onSettings={() => go({ ...route, view: "settings" })} />
      <div className="body">
        <Nav current={route.view} onSelect={(view) => go({ ...route, view })} />
        <main className="main">
          {route.view === "roadmap" && <RoadmapView mapId={route.mapId} onFlow={flow} />}
          {route.view === "arch" && <ArchView mapId={route.mapId} />}
          {route.view === "features" && <FeaturesView mapId={route.mapId} onFlow={flow} />}
          {route.view === "entries" && head && <EntriesView head={head} onFlow={flow} />}
          {route.view === "flow" && (
            <FlowView
              mapId={route.mapId}
              entry={route.entry}
              zoom={route.zoom}
              onZoom={(zoom) => go({ ...route, zoom })}
              onPick={() => go({ ...route, view: "entries" })}
            />
          )}
          {route.view === "io" && (
            <IoView mapId={route.mapId} entry={route.entry} onPick={() => go({ ...route, view: "entries" })} onFlow={flow} />
          )}
          {route.view === "settings" && (
            <SettingsView />
          )}
        </main>
        <ChatPane
          mapId={route.mapId}
          label={context}
          context={{ view: route.view, entry: route.entry, zoom: route.zoom }}
          onSettings={() => go({ ...route, view: "settings" })}
        />
      </div>
    </div>
  );
}

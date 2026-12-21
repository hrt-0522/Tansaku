import { useEffect, useState } from "react";
import { api, type MapHead } from "./api";
import { ChatPane } from "./components/ChatPane";
import { OpenCode } from "./components/Loc";
import { GUIDE, NAV, Nav, OVERVIEW } from "./components/Nav";
import { Splitter, usePaneWidth } from "./components/Splitter";
import { TopBar } from "./components/TopBar";
import { formatRoute, parseRoute, type Route } from "./route";
import { ArchView } from "./views/ArchView";
import { EntriesView } from "./views/EntriesView";
import { FeaturesView } from "./views/FeaturesView";
import { CodeView } from "./views/CodeView";
import { CourseView } from "./views/CourseView";
import { FlowView } from "./views/FlowView";
import { OverviewView } from "./views/OverviewView";
import { useChatOpen } from "./useChatOpen";
import { GapsView } from "./views/GapsView";
import { GuideView } from "./views/GuideView";
import { IoView } from "./views/IoView";
import { SettingsView } from "./views/SettingsView";
import { ReadingChangesView } from "./views/ReadingChangesView";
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

const NAV_W = { initial: 240, min: 180, max: 360 };
const CHAT_W = { initial: 340, min: 260, max: 640 };

export function App() {
  const [route, go] = useRoute();
  const [navW, setNavW] = usePaneWidth("nav", NAV_W.initial, NAV_W.min, NAV_W.max);
  const [chatW, setChatW] = usePaneWidth("chat", CHAT_W.initial, CHAT_W.min, CHAT_W.max);
  const [chatOpen, showChat] = useChatOpen();
  const [head, setHead] = useState<MapHead>();
  const [lost, setLost] = useState(false);
  useEffect(() => {
    setLost(false);
    if (!route.mapId) return setHead(undefined);
    if (head?.id === route.mapId) return;
    api.map(route.mapId).then(setHead, () => setLost(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route.mapId]);

  const home = () => go({ view: "guide", zoom: 2 });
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
        {lost && <p className="error pad">このリポジトリの読み込みが見つかりません。はじめの画面から、もう一度読み込んでください。</p>}
        <StartView onOpen={(h, to) => (setHead(h), go({ mapId: h.id, view: to?.view ?? "overview", zoom: 2, chapter: to?.chapter }))} />
      </div>
    );

  const flow = (entry: string) => go({ ...route, view: "flow", entry });
  const openCode = (file: string, line?: number) => go({ mapId: route.mapId, view: "code", zoom: 2, file, line });
  const label = [OVERVIEW, GUIDE, ...NAV, { id: "changes", label: "前回からの変更" }, { id: "quiz", label: "問題モード" }, { id: "code", label: "コードを読む" }, { id: "gaps", label: "たどれないところ" }].find((n) => n.id === route.view)?.label ?? "設定";
  const context = route.entry && (route.view === "flow" || route.view === "io") ? `${route.entry} › レベル ${route.zoom}` : label;

  return (
    <div className="app">
      <TopBar
        head={head}
        onHome={home}
        onSettings={() => go({ ...route, view: "settings" })}
        onGaps={(tab) => go({ mapId: route.mapId, view: "gaps", zoom: 2, tab })}
      />
      <div className="body">
        <div className="pane" style={{ width: navW }}>
          <Nav current={route.view} onSelect={(view) => go({ ...route, view })} />
        </div>
        <Splitter label="左の見方の幅" value={navW} min={NAV_W.min} max={NAV_W.max} onChange={setNavW} />
        <OpenCode.Provider value={openCode}>
        <main className={`main${route.view === "code" ? " main-code" : ""}`}>
          {route.view === "changes" && <ReadingChangesView key={route.mapId} mapId={route.mapId} onGo={openCode} />}
          {route.view === "code" && <CodeView mapId={route.mapId} file={route.file} line={route.line} onGo={openCode} />}
          {route.view === "gaps" && (
            <GapsView mapId={route.mapId} tab={route.tab} onTab={(tab) => go({ ...route, tab })} onGo={openCode} />
          )}
          {route.view === "guide" && (
            <CourseView
              key={route.mapId}
              mapId={route.mapId}
              chapter={route.chapter}
              onChapter={(chapter) => go({ mapId: route.mapId, view: "guide", zoom: 2, chapter })}
              onOpen={(view, entry) => go({ mapId: route.mapId, view, zoom: 2, entry })}
            />
          )}
          {route.view === "quiz" && (
            <GuideView key={`q-${route.mapId}`} mapId={route.mapId} quiz onOpen={(view, entry) => go({ ...route, view, entry })} />
          )}
          {route.view === "overview" && (
            <OverviewView
              mapId={route.mapId}
              onOpen={(view, entry) => go({ ...route, view, entry })}
              onChapter={(chapter) => go({ mapId: route.mapId, view: "guide", zoom: 2, chapter })}
            />
          )}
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
              onPick={(entry) => go({ ...route, entry })}
              onClear={() => go({ ...route, entry: undefined })}
            />
          )}
          {route.view === "io" && (
            <IoView
              mapId={route.mapId}
              entry={route.entry}
              onPick={(entry) => go({ ...route, entry })}
              onFlow={flow}
              onClear={() => go({ ...route, entry: undefined })}
            />
          )}
          {route.view === "settings" && (
            <SettingsView />
          )}
        </main>
        </OpenCode.Provider>
        {chatOpen ? (
          <>
            <Splitter label="右のチャットの幅" value={chatW} min={CHAT_W.min} max={CHAT_W.max} onChange={setChatW} reverse />
            <div className="pane" style={{ width: chatW }}>
              <ChatPane key={route.mapId}
                mapId={route.mapId}
                label={context}
                context={{ view: route.view, entry: route.entry, zoom: route.zoom }}
                onSettings={route.view === "settings" ? undefined : () => go({ ...route, view: "settings" })}
                onClose={() => showChat(false)}
              />
            </div>
          </>
        ) : (
          <button className="chat-fab" onClick={() => showChat(true)} aria-label="チャットを開く" title="チャット">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="M4 5h16v11H9l-5 4z" strokeLinejoin="round" />
            </svg>
          </button>
        )}
      </div>
    </div>
  );
}

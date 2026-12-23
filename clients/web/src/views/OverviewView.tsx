// 概要（Issue #137・#159）：読み始める前に、全体をひと目で見るページ。
// ① 何のためのものか：教科書の第 0 章の解説（目的・解決する課題・使う人・主な使い方・技術）。無ければ insights の overview
// ② 全体の形：層の依存の図（ADR 0045・0051）
// ③ おすすめの読み方：ロードマップの第 0 章から
import { api } from "../api";
import { AiNote, InsightsBar, useInsights } from "../components/InsightsBar";
import { LayerDiagram } from "../components/LayerDiagram";
import { rich } from "../components/Prose";
import { Term } from "../components/Term";
import type { ViewId } from "../route";
import { Status, useAsync } from "../useAsync";

type Props = { mapId: string; onOpen: (view: ViewId, entry?: string) => void; onChapter?: (chapter: string) => void };

const BAD = new Set(["skip", "reverse"]);

export function OverviewView({ mapId, onOpen, onChapter }: Props) {
  const insights = useInsights(mapId);
  const graph = useAsync(() => api.layerGraph(mapId), [mapId]);
  const ov = insights.data?.overview ?? null;
  // 第 0 章の解説は、裏の仕事が終わるたびに読み直す。
  const intro = useAsync(() => api.chapter(mapId, "intro"), [mapId, insights.data?.status]);
  const ai = intro.data?.ai ?? null;
  const product = ai?.product ?? null;
  const toChapter = (id: string) => (onChapter ? onChapter(id) : onOpen("guide"));
  return (
    <div className="read-page">
      <div className="view-head">
        <h1>概要</h1>
        <p className="read-lead">読み始める前に、このリポジトリが何のためのもので、どんな形をしていて、どこから読むとよいかを、ひと目で見るページです。</p>
      </div>
      <InsightsBar mapId={mapId} state={insights} onSettings={() => onOpen("settings")} />

      <section className="read-sec">
        <h2>① 何のためのものか</h2>
        {product && ai ? (
          <AiNote title="このプロダクトについて" previous={ai.previous} unverified={ai.unverified}>
            <dl className="product">
              <dt>目的</dt>
              <dd>{rich(product.purpose)}</dd>
              <dt>解決する課題</dt>
              <dd>{rich(product.problem)}</dd>
              <dt>使う人</dt>
              <dd>{rich(product.users)}</dd>
            </dl>
            {(ai.use_cases ?? []).length > 0 && (
              <>
                <h3>主な使い方</h3>
                <ul className="use-cases">
                  {(ai.use_cases ?? []).map((u) => (
                    <li key={u.title}>
                      <button
                        className="use-case"
                        onClick={() => (u.chapter ? toChapter(u.chapter) : onOpen("flow", u.entry))}
                      >
                        <span className="uc-title">{u.title}</span>
                        <span className="uc-story">{rich(u.story)}</span>
                        <span className="uc-go">{u.chapter ? "教科書の章で読む →" : "流れを見る →"}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
            {(ai.stack ?? []).length > 0 && (
              <>
                <h3>使っている技術</h3>
                <dl className="stack">
                  {(ai.stack ?? []).map((t) => (
                    <div key={t.name}>
                      <dt>{t.name}</dt>
                      <dd>{rich(t.role)}</dd>
                    </div>
                  ))}
                </dl>
              </>
            )}
          </AiNote>
        ) : ov ? (
          <AiNote title="このリポジトリのあらまし" previous={ov.previous} unverified={ov.unverified}>
            <p>{rich(ov.purpose)}</p>
          </AiNote>
        ) : (
          <p className="small muted">AI の説明はまだありません。上で作ると、ここに目的・解決する課題・使う人が出ます。</p>
        )}
      </section>

      <section className="read-sec">
        <h2>② 全体の形</h2>
        <p className="small muted">
          <Term k="module" />を、<Term k="entry" />と名前から<Term k="layer" />に分けた図です。上の層が下の層を使うのがふつうの向きです。赤い矢印は、層を飛び越すつながりか、逆向きのつながりで、読むときに気を付けるところです。数字はつながりの本数です。
        </p>
        <Status s={graph}>
          {(g) => {
            const layers = g.layers.filter((l) => l.rank !== null).sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
            const edges = g.edges.filter((e) => e.direction !== "free");
            const bad = edges.filter((e) => BAD.has(e.direction)).length;
            return (
              <div className="overview-graph">
                <LayerDiagram layers={layers} edges={edges} />
                <p className="small">
                  層 {layers.length}・つながり {edges.length} 本{bad > 0 ? `（気を付ける赤い矢印 ${bad} 本）` : ""}。{" "}
                  <button className="linklike" onClick={() => onOpen("arch")}>
                    層ごとのモジュールと、矢印の中身を見る
                  </button>
                </p>
              </div>
            );
          }}
        </Status>
      </section>

      <section className="read-sec">
        <h2>③ おすすめの読み方</h2>
        <p>
          ロードマップの第 0 章から、順に読みます。第 0 章でこのプロダクトの目的と言葉をつかみ、第 1 章で全体の作り、そのあと機能ごとの章で、入口から呼ばれる順にコードを追います。
        </p>
        {ov && ov.start_at.length > 0 && (
          <div className="start-at">
            <span className="small muted">
              先に流れだけ見たいときの<Term k="entry" />：
            </span>
            {ov.start_at.map((id) => (
              <button key={id} className="chip mono" onClick={() => onOpen("flow", id)} title={id}>
                {id.split(".").slice(-2).join(".")}
              </button>
            ))}
          </div>
        )}
        <div>
          <button className="primary" onClick={() => toChapter("intro")}>
            ロードマップの第 0 章から読む
          </button>
        </div>
      </section>
    </div>
  );
}

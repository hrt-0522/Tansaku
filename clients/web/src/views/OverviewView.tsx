// 概要（Issue #137）：読み始める前に、全体をひと目で見るページ。新しい API は足さず、
// 裏の設計読み役の解説（insights の overview、ADR 0044）と、層の依存の図（ADR 0045）から組む。
// ① 何のためのものか（AI）→ ② 全体の形（プログラムの図）→ ③ おすすめの読み方（AI ＋ ガイドへ）
import { api } from "../api";
import { AiNote, InsightsBar, useInsights } from "../components/InsightsBar";
import { LayerDiagram } from "../components/LayerDiagram";
import { Term } from "../components/Term";
import type { ViewId } from "../route";
import { Status, useAsync } from "../useAsync";

type Props = { mapId: string; onOpen: (view: ViewId, entry?: string) => void };

const BAD = new Set(["skip", "reverse"]);

export function OverviewView({ mapId, onOpen }: Props) {
  const insights = useInsights(mapId);
  const graph = useAsync(() => api.layerGraph(mapId), [mapId]);
  const ov = insights.data?.overview ?? null;
  return (
    <div className="read-page">
      <div className="view-head">
        <h1>概要</h1>
        <p className="read-lead">読み始める前に、このリポジトリが何のためのもので、どんな形をしていて、どこから読むとよいかを、ひと目で見るページです。</p>
      </div>
      <InsightsBar mapId={mapId} state={insights} onSettings={() => onOpen("settings")} />

      <section className="read-sec">
        <h2>① 何のためのものか</h2>
        {ov ? (
          <AiNote title="このリポジトリのあらまし" unverified={ov.unverified}>
            <p>{ov.purpose}</p>
          </AiNote>
        ) : (
          <p className="small muted">AI の説明はまだありません。上で作ると、ここに「何のためのものか」が出ます。</p>
        )}
      </section>

      <section className="read-sec">
        <h2>② 全体の形</h2>
        <p className="small muted">
          <Term k="module" />を、<Term k="entry" />と名前の決まりで<Term k="layer" />に分けた図です（プログラム）。上の層が下の層を使うのがふつうの向きです。赤い矢印は、層を飛び越すつながりか、逆向きのつながりで、読むときに気を付けるところです。数字はつながりの本数です。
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
        {ov ? (
          <AiNote title="読み方のすすめ" unverified={ov.unverified}>
            <p>{ov.how_to_read}</p>
            {ov.start_at.length > 0 && (
              <div className="start-at">
                <span className="small muted">
                  始める<Term k="entry" />（押すと流れを開く）：
                </span>
                {ov.start_at.map((id) => (
                  <button key={id} className="chip mono" onClick={() => onOpen("flow", id)} title={id}>
                    {id.split(".").slice(-2).join(".")}
                  </button>
                ))}
              </div>
            )}
          </AiNote>
        ) : (
          <p className="small muted">AI のすすめはまだありません。ロードマップは、どのリポジトリでも同じ 6 つの段で進みます。</p>
        )}
        <div>
          <button className="primary" onClick={() => onOpen("guide")}>
            ロードマップで始める
          </button>
        </div>
      </section>
    </div>
  );
}

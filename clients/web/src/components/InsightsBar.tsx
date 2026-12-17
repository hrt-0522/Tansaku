// 裏の設計読み役が作る解説（Issue #117、ADR 0044）。許可を一度だけ聞き、作っている間は進み具合を出す。
// 解説は LLM が書いたものなので、いつも「AI が書いた」の印を付け、地図で確かめられなかった名前も出す。
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Insights, type InsightStep } from "../api";

const POLL_MS = 3000;

export type InsightsState = { data?: Insights; error?: string; set: (d: Insights) => void; reload: () => void };

export function useInsights(mapId: string, enabled = true): InsightsState {
  const [data, setData] = useState<Insights>();
  const [error, setError] = useState<string>();
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    api.insights(mapId).then(
      (d) => {
        if (!alive) return;
        setData(d);
        setError(undefined);
      },
      (e: Error) => alive && setError(e.message),
    );
    return () => {
      alive = false;
    };
  }, [mapId, tick, enabled]);
  // 作っている間だけ、数秒おきに読み直す。
  useEffect(() => {
    if (!enabled || data?.status !== "running") return;
    const t = setTimeout(reload, POLL_MS);
    return () => clearTimeout(t);
  }, [data, reload, enabled]);
  return { data, error, set: setData, reload };
}

const MARK: Record<InsightStep["status"], string> = { done: "済", running: "実行中", waiting: "待ち", failed: "失敗" };
const ICON: Record<InsightStep["status"], string> = { done: "✓", running: "●", waiting: "○", failed: "✕" };

// 裏の仕事の手順（Issue #129）。並びと文はサーバーのプログラムが決め、ここはそのまま出す。
export function InsightSteps({ steps }: { steps?: InsightStep[] }) {
  if (!steps?.length) return null;
  const now = steps.find((s) => s.status === "failed") ?? steps.find((s) => s.status === "running");
  const head = now ? `${now.status === "failed" ? "止まった手順" : "いまの手順"}：${now.label}` : "手順を見る";
  return (
    <details className="insight-steps">
      <summary className="small">{head}</summary>
      <ol>
        {steps.map((s) => (
          <li key={s.id} className={`step-${s.status}`}>
            <span className="step-icon" aria-hidden="true">
              {ICON[s.status]}
            </span>
            <span className="step-label">{s.label}</span>
            <span className={`pill step-pill ${s.status}`}>{MARK[s.status]}</span>
            {s.total != null && (
              <span className="small mono">
                {s.done ?? 0} / {s.total}
              </span>
            )}
            {s.note && <span className="small step-note">{s.note}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}

const SKIP = (mapId: string) => `tansaku:insights-skip:${mapId}`;

export function InsightsBar({ mapId, state, onSettings }: { mapId: string; state: InsightsState; onSettings: () => void }) {
  const d = state.data;
  const provider = d?.provider ?? "claude";
  const destination = provider === "codex" ? "Codex（OpenAI）" : "Claude（Anthropic）";
  const skipKey = SKIP(provider + ":" + mapId);
  const [skipped, setSkipped] = useState<string>();

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string>();
  const [noKey, setNoKey] = useState(false);
  const idle = d && d.consent !== null && d.status === "idle" && !d.overview;
  useEffect(() => {
    if (!idle) return;
    api.llm().then(
      (s) => setNoKey(!s.configured),
      () => setNoKey(true),
    );
  }, [idle]);
  if (!d) return null;
  const run = async (f: () => Promise<Insights>) => {
    setBusy(true);
    setErr(undefined);
    try {
      state.set(await f());
    } catch (e) {
      if (e instanceof ApiError && e.code === "no_credential") setNoKey(true);
      else setErr((e as Error).message);
      // 許可は残っているかもしれないので、今の状態を読み直す。
      state.reload();
    } finally {
      setBusy(false);
    }
  };
  const settings = (
    <button className="secondary small" onClick={onSettings}>
      設定を開く
    </button>
  );
  if (d.consent === null) {
    if (skipped === skipKey || sessionStorage.getItem(skipKey) === "1") return null;
    return (
      <div className="insights-bar ask" role="region" aria-label="AI の解説">
        <p className="ask-q">
          <strong>このリポジトリ向けの解説を、{destination}に作らせますか？</strong>
          <span className="small muted">章ごとに「このリポジトリでは」の説明が付きます。</span>
        </p>
        <div className="row">
          <button className="primary" disabled={busy} onClick={() => run(() => api.insightsConsent(mapId, false, provider))}>
            名前とつながりだけで作る
          </button>
          <button className="secondary" disabled={busy} onClick={() => run(() => api.insightsConsent(mapId, true, provider))}>
            中身も読ませて作る
          </button>
          <button
            className="linklike small"
            onClick={() => {
              sessionStorage.setItem(skipKey, "1");
              setSkipped(skipKey);
            }}
          >
            今は決めない
          </button>
        </div>
        <details className="ask-more small">
          <summary>送るものの違い</summary>
          <ul>
            <li>名前とつながりだけ（おすすめ）：送るのはモジュール名・関数名・つながりだけです。ソースの本文は送りません。</li>
            <li>コードの中身も読ませる：説明がくわしくなります。ソースが {destination} に送られます。</li>
            <li>一度決めると、次からは開くたびに裏で作ります。</li>
          </ul>
        </details>
        {err && <p className="error small">{err}</p>}
      </div>
    );
  }
  if (d.status === "running") {
    const { done, total } = d.progress;
    return (
      <div className="insights-bar with-steps" role="status">
        <div className="insights-row">
          <span className="spinner" aria-hidden="true" />
          <span>
            AI がこのリポジトリの解説を作っています（{done} / {total}）。数分かかります。できたところから画面に出ます。
          </span>
          <progress max={total || 1} value={done} />
        </div>
        <InsightSteps steps={d.steps} />
      </div>
    );
  }
  if (d.status === "failed") {
    return (
      <div className="insights-bar warn with-steps" role="status">
        <div className="insights-row">
          <span>解説を作れませんでした：{d.error ?? "理由が分かりません"}</span>
          <button className="secondary small" disabled={busy} onClick={() => run(() => api.startInsights(mapId, provider))}>
            作り直す
          </button>
          {settings}
        </div>
        <InsightSteps steps={d.steps} />
      </div>
    );
  }
  if (d.status === "partial") {
    const ch = d.chapters;
    return (
      <div className="insights-bar" role="status">
        <span>
          教科書の AI の説明は、途中までできています{ch ? `（${ch.total} 章のうち ${ch.done} 章）` : ""}。
        </span>
        <button className="secondary small" disabled={busy} onClick={() => run(() => api.startInsights(mapId, provider))}>
          続きを作る
        </button>
        {err && <span className="error small">{err}</span>}
      </div>
    );
  }
  if (idle) {
    return (
      <div className="insights-bar" role="status">
        {noKey ? (
          <>
            <span>AI の解説を作るには、設定で {destination} とつなぐことが要ります。</span>
            {settings}
          </>
        ) : (
          <>
            <span>AI の解説はまだありません。</span>
            <button className="secondary small" disabled={busy} onClick={() => run(() => api.startInsights(mapId, provider))}>
              作る
            </button>
          </>
        )}
        {err && <span className="error small">{err}</span>}
      </div>
    );
  }
  return null;
}

// LLM が書いた解説の囲み。いつも印を付け、地図で確かめられなかった名前を出す。
export function AiNote({ title, unverified = [], children }: { title: string; unverified?: string[]; children: ReactNode }) {
  return (
    <div className="ai-note">
      <div className="ai-note-head">
        <span className="pill point">ポイント</span>
        <strong className="small">{title}</strong>
      </div>
      {children}
      {unverified.length > 0 && (
        <p className="small ai-unverified">
          このリポジトリに見当たらない名前：<span className="mono">{unverified.join("、")}</span>
        </p>
      )}
    </div>
  );
}

// 裏の設計読み役が作る解説（Issue #117、ADR 0044）。許可を一度だけ聞き、作っている間は進み具合を出す。
// 解説は LLM が書いたものなので、いつも「AI が書いた」の印を付け、地図で確かめられなかった名前も出す。
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Insights } from "../api";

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

const SKIP = (mapId: string) => `tansaku:insights-skip:${mapId}`;

export function InsightsBar({ mapId, state, onSettings }: { mapId: string; state: InsightsState; onSettings: () => void }) {
  const d = state.data;
  const [skipped, setSkipped] = useState(() => sessionStorage.getItem(SKIP(mapId)) === "1");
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
    if (skipped) return null;
    return (
      <div className="insights-bar ask" role="region" aria-label="AI の解説">
        <p>
          <strong>このリポジトリ向けの解説を、Claude に作らせますか？</strong>
          作ると、段ごとに「このリポジトリでは」の説明が足されます（AI が書いた印つき）。一度決めると、次からは開くたびに裏で作ります。
        </p>
        <ul className="small">
          <li>コードの中身も読ませる：説明がくわしくなります。ソースが Claude（Anthropic）に送られます。</li>
          <li>地図の情報だけ（おすすめ）：送るのはモジュール名・関数名・つながりだけです。ソースの本文は送りません。</li>
        </ul>
        <div className="row">
          <button className="primary" disabled={busy} onClick={() => run(() => api.insightsConsent(mapId, false))}>
            地図の情報だけで作る
          </button>
          <button className="secondary" disabled={busy} onClick={() => run(() => api.insightsConsent(mapId, true))}>
            コードの中身も Claude に読ませて作る
          </button>
          <button
            className="linklike small"
            onClick={() => {
              sessionStorage.setItem(SKIP(mapId), "1");
              setSkipped(true);
            }}
          >
            今は決めない
          </button>
        </div>
        {err && <p className="error small">{err}</p>}
      </div>
    );
  }
  if (d.status === "running") {
    const { done, total } = d.progress;
    return (
      <div className="insights-bar" role="status">
        <span className="spinner" aria-hidden="true" />
        <span>
          AI がこのリポジトリの解説を作っています（{done} / {total}）。数分かかります。できたところから段に出ます。
        </span>
        <progress max={total || 1} value={done} />
      </div>
    );
  }
  if (d.status === "failed") {
    return (
      <div className="insights-bar warn" role="status">
        <span>解説を作れませんでした：{d.error ?? "理由が分かりません"}</span>
        <button className="secondary small" disabled={busy} onClick={() => run(() => api.startInsights(mapId))}>
          作り直す
        </button>
        {settings}
      </div>
    );
  }
  if (idle) {
    return (
      <div className="insights-bar" role="status">
        {noKey ? (
          <>
            <span>AI の解説を作るには、LLM の認証（setup token か API キー）が要ります。</span>
            {settings}
          </>
        ) : (
          <>
            <span>AI の解説はまだありません。</span>
            <button className="secondary small" disabled={busy} onClick={() => run(() => api.startInsights(mapId))}>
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
        <span className="pill ai">AI が書いた</span>
        <strong className="small">{title}</strong>
      </div>
      {children}
      {unverified.length > 0 && (
        <p className="small ai-unverified">
          地図で確かめられなかった名前：<span className="mono">{unverified.join("、")}</span>（AI の書き違いかもしれません）
        </p>
      )}
    </div>
  );
}

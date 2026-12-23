// 裏の設計読み役が作る解説（Issue #117、ADR 0044）。許可を一度だけ聞き、作っている間は進み具合を出す。
// 解説は LLM が書いたものなので、いつも「AI が書いた」の印を付け、地図で確かめられなかった名前も出す。
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type InsightConcurrency, type Insights, type InsightStep } from "../api";
import { ScriptSelection } from "./ScriptSelection";

const POLL_MS = 3000;

export type InsightsState = { data?: Insights; error?: string; set: (d: Insights) => void; reload: () => void };

export function useInsights(mapId: string, enabled = true): InsightsState {
  const [result, setResult] = useState<{ mapId: string; data?: Insights; error?: string }>();
  const { data, error } = result?.mapId === mapId ? result : {};
  const set = useCallback((data: Insights) => setResult({ mapId, data }), [mapId]);
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    api.insights(mapId).then(
      (d) => { if (alive) set(d); },
      (e: Error) => {
        if (!alive) return;
        setResult((prev) => ({ mapId, data: prev?.mapId === mapId ? prev.data : undefined, error: e.message }));
      },
    );
    return () => {
      alive = false;
    };
  }, [mapId, tick, enabled, set]);
  // 通信失敗が続いても、実行中は応答ごとに次の取得を予約する。
  useEffect(() => {
    if (!enabled || data?.status !== "running") return;
    const t = setTimeout(reload, POLL_MS);
    return () => clearTimeout(t);
  }, [result, data, reload, enabled]);
  return { data, error, set, reload };
}

const MARK: Record<InsightStep["status"], string> = { done: "済", running: "実行中", waiting: "待ち", failed: "失敗" };
const ICON: Record<InsightStep["status"], string> = { done: "✓", running: "●", waiting: "○", failed: "✕" };

function StepProgress({ step, number }: { step: InsightStep; number: number }) {
  const { status, done, total } = step;
  const max = total != null && total > 0 ? total : undefined;
  const unit = step.id === "chapters" ? " 章" : "";
  const count = done == null ? "" : `${done}${max ? ` / ${max}` : ""}${unit}`;
  const label = `ステップ${number} ${step.label}（${MARK[status]}）`;
  // 件数のない完了・待ちは状態だけで満了・空を示す。失敗時に不定バーを動かさない。
  const measured = max ? done ?? 0 : undefined;
  const value = status === "done" ? max ?? 1 : status === "waiting" ? 0 : measured;
  return (
    <span className={`step-progress ${status}`}>
      {status === "failed" && !max ? (
        <span className="step-stopped" role="progressbar" aria-label={label} aria-valuetext={count || "失敗"} />
      ) : (
        <progress aria-label={label} max={max} value={value} />
      )}
      {count && <span className="step-count">{count}</span>}
    </span>
  );
}

function limitReason(c: InsightConcurrency) {
  if (c.reason === "ai") return "AI の混雑・利用制限で送信を調整中";
  if (c.reason !== "memory" || c.memory_limit !== c.limit) return null;
  if (c.memory_pressure !== "warning" && c.memory_pressure !== "critical") return null;
  return c.limit === 0 ? "メモリ不足で新規送信を停止中" : "メモリの負荷により送信を制限中";
}

function ChapterConcurrency({ step }: { step: InsightStep }) {
  const c = step.concurrency;
  if (step.id !== "chapters" || step.status !== "running" || !c) return null;
  // 上限の縮小前に始めた送信は続く。現在値を上限で切り詰めない。
  if (!Number.isSafeInteger(c.running) || c.running < 0 || !Number.isSafeInteger(c.limit) || c.limit < 0) return null;
  const reason = limitReason(c);
  return (
    <span className="chapter-concurrency">
      <span>実行中 {c.running}件・上限 {c.limit}件</span>
      {Number.isSafeInteger(c.waiting) && c.waiting > 0 && <span>待機中 {c.waiting}件</span>}
      {reason && <span>{reason}</span>}
    </span>
  );
}

function ChapterParts({ step }: { step: InsightStep }) {
  if (step.id !== "chapters" || step.status !== "running") return null;
  return step.active_chapters?.filter((ch) => ch.total > 1).map(({ id, title, done, total }) => {
    const count = `${done} / ${total} パート完了`;
    return (
      <span key={id} className="chapter-parts">
        <span>処理中：<b>{title}</b>（{id}）</span>
        <span className="step-progress">
          <progress aria-label={`${title}（${id}）のパート進捗`} aria-valuetext={count} value={done} max={total} />
          <span>{count}</span>
        </span>
      </span>
    );
  });
}

// 裏の仕事の手順（Issue #129）。並びと文はサーバーのプログラムが決め、ここはそのまま出す。
export function InsightSteps({ steps, showLiveProgress, failedStep }: {
  steps?: InsightStep[];
  showLiveProgress: boolean;
  failedStep?: string | null;
}) {
  if (!steps?.length) return null;
  const now = failedStep === undefined
    ? steps.find((s) => s.status === "failed") ?? steps.find((s) => s.status === "running")
    : steps.find((s) => s.id === failedStep && s.status === "failed");
  const number = now ? steps.indexOf(now) + 1 : 0;
  return (
    <details className="insight-steps small">
      <summary>
        {now ? (
          <>
            <strong>ステップ{number} / {steps.length}</strong>{" "}
            <span>{now.status === "failed" ? "止まった手順" : "いまの手順"}：{now.label}</span>
            <StepProgress step={now} number={number} />
            {showLiveProgress && (
              <>
                <ChapterConcurrency step={now} />
                <ChapterParts step={now} />
              </>
            )}
          </>
        ) : "手順を見る"}
      </summary>
      <ol>
        {steps.map((s, i) => (
          <li key={s.id} className={`step-${s.status}`}>
            <span className="step-number">
              <span className="step-icon" aria-hidden="true">{ICON[s.status]}</span> ステップ{i + 1}
            </span>
            <span className="step-label">{s.label}</span>
            <span className={`pill step-pill ${s.status}`}>{MARK[s.status]}</span>
            <StepProgress step={s} number={i + 1} />
            {s.status !== "failed" && s.note && <span className="step-note">{s.note}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}

// 旧版と現行版の定型案内から、再開時刻だけを取り出す。原因の判断には使わない。
const RESUME = /^(?:AI の利用上限に達しました|解説を作れませんでした|AI の利用上限に達したか、混み合っています)。((?:\d{1,2}\/\d{1,2}（[月火水木金土日]）)?(?:[01]\d|2[0-3]):[0-5]\d) に自動で続きを作ります（アプリを開いている間。「続きを作る」でも始められます）$/;

type Recovery = { message: string; retry?: string; settings?: boolean };

function recovery(d: Insights): Recovery {
  const provider = d.provider === "codex" ? "Codex" : "Claude";
  const retry = d.retryable === true ? "再試行" : undefined;
  switch (d.error_code) {
    case "authentication":
      return {
        message: provider === "Codex"
          ? "Codex の認証に失敗しました。設定で ChatGPT のログイン状態を確認してください。"
          : "Claude の認証に失敗しました。設定でセットアップトークンまたは API キーを確認してください。",
        settings: true,
      };
    case "model_unavailable":
      return { message: provider + " のモデルを利用できません。設定で送信先と利用できるモデルを確認してください。", settings: true };
    case "network":
      return { message: "通信に失敗しました。ネットワーク接続を確認してください。", retry };
    case "idle_timeout":
      return { message: "Codex から 110 秒間応答がありませんでした。少し時間をおいてください。", retry };
    case "rate_limit":
      return {
        message: retry
          ? provider + " の利用上限に達しました。利用枠が戻るまでお待ちください。"
          : provider + " の利用上限に達しました。契約先で利用枠と予算を確認してください。",
        retry,
      };
    case "input_too_large":
      return { message: "入力が上限を超えました。対象を小さなフォルダに絞って読み込み直してください。" };
    default:
      return {
        message: "理由が分かりません。設定を確認してください。",
        retry: d.retryable === false ? undefined : "作り直す",
        settings: true,
      };
  }
}

const SKIP = (mapId: string) => `tansaku:insights-skip:${mapId}`;

type BarProps = { mapId: string; state: InsightsState; onSettings: () => void };

export function InsightsBar(props: BarProps) {
  const d = props.state.data;
  const bar = <GenerationBar {...props} />;
  if (!d?.scripts || d.status === "running") return bar;
  return (
    <ScriptSelection key={JSON.stringify([props.mapId, d.provider, d.scripts.excluded])}
      mapId={props.mapId} provider={d.provider ?? "claude"} scope={d.scripts} onSave={props.state.set}>
      {bar}
    </ScriptSelection>
  );
}

function GenerationBar({ mapId, state, onSettings }: BarProps) {
  const d = state.data;
  const provider = d?.provider ?? "claude";
  const destination = provider === "codex" ? "Codex（OpenAI）" : "Claude（Anthropic）";
  const skipKey = SKIP(provider + ":" + mapId);
  const [skipped, setSkipped] = useState<string>();

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string>();
  const [noKey, setNoKey] = useState(false);
  const idle = d && d.consent !== null && d.status === "idle" && (!d.overview || d.previous || !!d.scripts);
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
      else setErr(d.status === "failed" ? "再試行を開始できませんでした。" : "解説の作成を開始できませんでした。");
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
            <li>{d.scripts ? "次回も生成ボタンを押すまで送信しません。" : "一度決めると、次からは開くたびに裏で作ります。"}</li>
          </ul>
        </details>
        {err && <p className="error small">{err}</p>}
      </div>
    );
  }
  // 失敗に変わると全体バーが消える。手順は同じ key で開閉状態を引き継ぐ。
  if (d.status === "running") {
    const { done, total } = d.progress ?? {};
    const known = total > 0;
    return (
      <div className="insights-bar with-steps" role="status">
        <div className="insights-row generating">
          <span className="spinner" aria-hidden="true" />
          <span>AI が解説を作っています。数分かかります。できたところから画面に出ます。</span>
        </div>
        <div className="insights-total small">
          <span>全体</span>
          <progress aria-label="解説全体の進捗" max={known ? total : undefined} value={known ? done : undefined} />
          {known && <span>{done} / {total}</span>}
        </div>
        <InsightSteps key="steps" steps={d.steps} showLiveProgress={state.error === undefined} />
      </div>
    );
  }
  if (d.status === "failed") {
    const advice = recovery(d);
    const resume = advice.retry && RESUME.exec(d.error ?? "")?.[1];
    return (
      <div className="insights-bar warn with-steps" role="status">
        <div className="insights-row">
          <span>
            <strong>解説を作れませんでした。</strong>{advice.message}
            {resume && <>アプリを開いたままにすると、{resume} ごろに自動で再開します。</>}
          </span>
          {advice.retry && !noKey && (
            <button className="secondary small" disabled={busy} onClick={() => run(() => api.startInsights(mapId, provider))}>
              {advice.retry}
            </button>
          )}
          {(advice.settings || noKey) && settings}
        </div>
        {noKey && <span className="error small">設定で認証を確認してください。</span>}
        {err && <span className="error small">{err}</span>}
        <InsightSteps key="steps" steps={d.steps} failedStep={d.failed_step} showLiveProgress={false} />
      </div>
    );
  }
  if (d.status === "done" && d.consent !== null) {
    return (
      <div className="insights-bar" role="status">
        {d.generation && <span>再利用 {d.generation.reused} 件・新規生成 {d.generation.generated} 件</span>}
        <button
          className="secondary small"
          disabled={busy || noKey}
          title={`今の送信設定で ${destination} にすべての解説を頼み直します`}
          onClick={() => run(() => api.startInsights(mapId, provider, true))}
        >
          すべて再生成
        </button>
        {noKey && settings}
        {err && <span className="error small">{err}</span>}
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
        {d.previous && <span>以前の解説を表示しています。今の指示で作り直すこともできます。</span>}
        {noKey ? (
          <>
            <span>AI の解説を作るには、設定で {destination} とつなぐことが要ります。</span>
            {settings}
          </>
        ) : (
          <>
            {!d.previous && <span>{d.scripts ? "選択した範囲で解説を作れます。" : "AI の解説はまだありません。"}</span>}
            <button className="secondary small" disabled={busy} onClick={() => run(() => api.startInsights(mapId, provider))}>
              {d.previous ? "今の指示で作る" : "作る"}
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
export function AiNote({ title, previous, unverified = [], children }: { title: string; previous?: boolean; unverified?: string[]; children: ReactNode }) {
  return (
    <div className="ai-note">
      <div className="ai-note-head">
        <span className="pill point">ポイント</span>
        <strong className="small">{title}</strong>
        {previous && <span className="pill warn">以前の解説</span>}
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

// 右のペイン：Claude と話す（ADR 0035）。答えは地図への問い合わせから作り、送る許可があればコードの中身も読む（Issue #263）
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, type ChatAnswer, type ChatContext, type ChatTurn, type LlmStatus } from "../api";
import { Loc } from "./Loc";

type Msg = { role: "user"; text: string } | { role: "assistant"; text: string; a: ChatAnswer } | { role: "error"; text: string; code: string };

const HISTORY = 6;

type Props = { mapId: string; label: string; context: ChatContext; onSettings?: () => void; onClose?: () => void };

export function ChatPane({ mapId, label, context, onSettings, onClose }: Props) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [auth, setAuth] = useState<LlmStatus>();
  useEffect(() => {
    api.llm().then(setAuth, () => setAuth({ configured: false, kind: null, last4: null }));
  }, []);
  const name = auth?.provider === "codex" ? "Codex" : "Claude";
  const noAuth = auth !== undefined && !auth.configured;
  // このリポジトリのコードを送る許可があるか。分からないあいだは何も言わない
  const [reads, setReads] = useState<boolean>();
  useEffect(() => {
    api.insights(mapId).then(
      (i) => setReads(i.source_sent),
      () => setReads(undefined),
    );
  }, [mapId]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [msgs, busy]);

  const send = async (ev: FormEvent) => {
    ev.preventDefault();
    const question = q.trim();
    if (!question || busy || !auth?.configured) return;
    const history: ChatTurn[] = msgs
      .filter((m): m is Exclude<Msg, { role: "error" }> => m.role !== "error")
      .slice(-HISTORY)
      .map((m) => ({ role: m.role, text: m.text }));
    setQ("");
    setMsgs((m) => [...m, { role: "user", text: question }]);
    setBusy(true);
    try {
      const a = await api.chat(mapId, { question, context, history, provider: auth.provider ?? "claude" });
      setMsgs((m) => [...m, { role: "assistant", text: a.answer, a }]);
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "unknown";
      setMsgs((m) => [...m, { role: "error", text: (e as Error).message, code }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="chat" aria-label={name + " と話す"}>
      <div className="chat-head">
        <div className="row">
          <strong>{name} と話す</strong>
          {auth?.model && <span className="small muted">{auth.model}</span>}
          {onClose && (
            <button className="icon-btn" onClick={onClose} aria-label="チャットを閉じる" title="閉じる">
              ×
            </button>
          )}
        </div>
        <span className="muted small">今見ているもの</span>
        <span className="ctx mono">{label}</span>
      </div>
      <div className="chat-body">
        {noAuth && (
          <div className="notice">
            <p className="small">{name === "Codex" ? auth?.setup : "まだ Claude とつながっていません。設定で、Claude の setup token か API キーを入れると話せます。"}</p>
            {onSettings && (
              <button className="secondary" onClick={onSettings}>
                設定を開く
              </button>
            )}
          </div>
        )}
        {msgs.length === 0 && !noAuth && (
          <p className="muted small">
            今見ているものについて聞けます。
            {reads === true && "このリポジトリのコードの中身も読んで答えます。"}
            {reads === false && "コードの中身は読みません。名前とつながりから答えます。"}
          </p>
        )}
        {msgs.map((m, i) => (
          <Bubble key={i} m={m} onSettings={onSettings} />
        ))}
        {busy && <p className="small muted">考えています…</p>}
        <div ref={end} />
      </div>
      <form className="chat-form" onSubmit={(e) => void send(e)}>
        <label className="sr-only" htmlFor="q">
          質問
        </label>
        <input
          id="q"
          placeholder={noAuth ? "認証を入れると使えます" : "この画面について聞く"}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          maxLength={2000}
          disabled={noAuth}
        />
        <button type="submit" disabled={busy || !auth?.configured || q.trim() === ""}>
          送る
        </button>
      </form>
    </aside>
  );
}

function Bubble({ m, onSettings }: { m: Msg; onSettings?: () => void }) {
  if (m.role === "user") return <div className="msg user">{m.text}</div>;
  if (m.role === "error")
    return (
      <div className="msg error-msg">
        <p className="small">{m.text}</p>
        {m.code === "no_credential" && onSettings && (
          <button className="secondary" onClick={onSettings}>
            設定で認証を入れる
          </button>
        )}
      </div>
    );
  const { a } = m;
  return (
    <div className="msg bot">
      <p className="answer">{m.text}</p>
      {a.cited.length > 0 && (
        <div className="cited">
          {a.cited.map((c) =>
            c.known ? (
              <Loc key={`${c.file}:${c.line}`} file={c.file} line={c.line} />
            ) : (
              <span key={`${c.file}:${c.line}`} className="pill warn mono" title="このリポジトリに無いファイルです">
                {c.file}:{c.line}（見当たらない）
              </span>
            ),
          )}
        </div>
      )}
      <details className="small muted">
        <summary>使った問い合わせ {a.queries.length}</summary>
        <ul className="plain">
          {a.queries.map((x, i) => (
            <li key={i} className="mono">
              {x.tool}({Object.values(x.args).map(String).join(", ")})
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

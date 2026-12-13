// 右のペイン：Claude と話す（ADR 0035）。答えるのは #72 で作る。今は何を添えて聞くかだけを出す
export function ChatPane({ context }: { context: string }) {
  return (
    <aside className="chat" aria-label="Claude と話す">
      <div className="chat-head">
        <strong>Claude と話す</strong>
        <span className="muted small">今見ているもの</span>
        <span className="ctx mono">{context}</span>
      </div>
      <div className="chat-body">
        <p className="muted small">
          地図への問い合わせだけから答えます。コードの本文は送りません。チャットはもうすぐ使えます。
        </p>
      </div>
      <form className="chat-form" onSubmit={(e) => e.preventDefault()}>
        <label className="sr-only" htmlFor="q">
          質問
        </label>
        <input id="q" placeholder="この流れについて聞く" disabled />
        <button type="submit" disabled>
          送る
        </button>
      </form>
    </aside>
  );
}

import { useEffect, useState, type FormEvent } from "react";
import { api, type Provider, type LlmKind, type LlmStatus } from "../api";

const KINDS: { kind: LlmKind; label: string; how: string }[] = [
  {
    kind: "setup_token",
    label: "セットアップトークン",
    how: "ターミナルで claude setup-token を実行して発行したもの。本人のサブスクリプションで動くので、自分の Mac で使うときだけにしてください。",
  },
  {
    kind: "api_key",
    label: "API キー",
    how: "Claude Console で Tansaku 用に発行したもの。使った分だけ課金されます。",
  },
];
const NAME: Record<LlmKind, string> = { setup_token: "セットアップトークン", api_key: "API キー" };

export function SettingsView() {
  const [status, setStatus] = useState<LlmStatus>();
  const [kind, setKind] = useState<LlmKind>("setup_token");
  const [value, setValue] = useState("");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.llm().then(
      (s) => (setStatus(s), s.kind && setKind(s.kind)),
      (e: Error) => setError(e.message),
    );
  }, []);

  const login = async () => {
    setBusy(true);
    setError(undefined);
    try {
      const result = await api.loginCodex();
      setStatus(result);
      if (result.configured) window.location.reload();
      else setError("ログインが完了しませんでした。もう一度お試しください。");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const codex = status?.provider === "codex";
  const select = async (provider: Provider) => {
    setValue("");
    setBusy(true);
    setError(undefined);
    try {
      setStatus(await api.selectProvider(provider));
      // 古い会話・章・ポーリングを残さない。
      window.location.reload();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const save = async (ev: FormEvent) => {
    ev.preventDefault();
    const v = value;
    setValue(""); // 送ったら、ブラウザに残さない
    setBusy(true);
    setError(undefined);
    try {
      setStatus(await api.saveLlm(kind, v));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setError(undefined);
    try {
      setStatus(await api.deleteLlm());
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <>
      <div className="view-head">
        <h1>設定</h1>
        <label className="field">
          <span>送信先</span>
          <select disabled={busy} value={codex ? "codex" : "claude"}
            onChange={(e) => void select(e.target.value as Provider)}>
            <option value="claude">Claude Opus 5.5（既定）</option>
            <option value="codex">Codex（ChatGPT・gpt-6.2-sol）</option>
          </select>
        </label>
        <p className="muted">チャットと自動解説に使います。切り替えると会話を閉じます。コードを送る許可は送信先ごとに確認します。</p>
        {error && <p className="error">{error}</p>}
      </div>
      {codex ? (
        <section className="card settings">
          <h2>Codex（OpenAI・{status?.model ?? "gpt-6.2-sol"}）</h2>
          <p>ChatGPT の利用枠を使います。API キーは使用しません。利用できない場合は、他のモデルに切り替えず停止します。</p>
          <p>{status?.configured ? "ChatGPT にログイン済みです" : status?.setup}</p>
          {status?.can_login && (
            <>
              <p>ボタンを押したらブラウザでログインし、この画面に戻ってください。キーやトークンを貼り付ける必要はありません。</p>
              <button disabled={busy} onClick={() => void login()}>
                {busy ? "ブラウザでのログインを待っています…" : "ChatGPT でログイン"}
              </button>
            </>
          )}
          <button className="secondary" disabled={busy} onClick={() => window.location.reload()}>接続を再確認</button>
        </section>
      ) : (
        <>
          <div className="view-head">
            <h2>Claude とつなぐ</h2>
            <p className="muted">
              Tansaku 用に発行したものを入れます。手元の Claude のログインは使いません。値は OS のキーチェーンに残し、画面には末尾 4 文字だけ出します。
            </p>
          </div>
          <section className="card settings">
            <div className="card-title">
              <h2>今の認証</h2>
            </div>
            {status === undefined && !error && <p className="small muted">読んでいます…</p>}
            {status === undefined && error && <p className="small muted">今の認証を確かめられませんでした。下で入れ直すと、使えるようになることがあります。</p>}
            {status && !status.configured && <p>まだ入っていません。入れるまで、チャットや AI の解説は使えません。</p>}
            {status?.configured && status.kind && (
              <div className="row">
                <span className="mono">
                  {NAME[status.kind]} …{status.last4}
                </span>
                <span className="small muted">を使っています</span>
                <button className="secondary" onClick={() => void remove()}>
                  消す
                </button>
              </div>
            )}
          </section>
          <form className="card settings" onSubmit={(e) => void save(e)}>
            <div className="card-title">
              <h2>{status?.configured ? "入れ直す" : "入れる"}</h2>
            </div>
            <fieldset className="kinds">
              <legend className="small muted">種類</legend>
              {KINDS.map((k) => (
                <label key={k.kind} className="kind-opt">
                  <input type="radio" name="kind" value={k.kind} checked={kind === k.kind} onChange={() => setKind(k.kind)} />
                  <span>
                    <strong>{k.label}</strong>
                    <span className="small muted block">{k.how}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            <label className="field">
              <span className="small muted">値</span>
              <input
                aria-label="値"
                type="password"
                autoComplete="off"
                spellCheck={false}
                className="mono"
                value={value}
                onChange={(e) => setValue(e.target.value)}
                placeholder="sk-ant-…"
              />
            </label>
            <div>
              <button type="submit" disabled={busy || value.trim() === ""}>
                保存
              </button>
            </div>
          </form>
        </>
      )}
    </>
  );
}

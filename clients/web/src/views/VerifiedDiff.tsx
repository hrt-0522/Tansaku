import { useState } from "react";
import { api, ApiError, type DiffAnswer, type DiffPreview, type DiffRow, type ReadingChanges } from "../api";
import { AiDot } from "../components/AiDot";
import { useAsync } from "../useAsync";

type Props = {
  mapId: string; file: string; data: ReadingChanges; allowed: boolean;
  onGo: (file: string, line?: number) => void;
};

function Lines({ rows, old, open }: { rows: DiffRow[]; old: boolean; open: (line: number) => void }) {
  return (
    <div className="diff-lines">
      <strong>{old ? "変更前" : "変更後"}</strong>
      {!rows.length && <span>　ファイルなし</span>}
      {rows.map(({ line, quote, changed }) => (
        <div key={line} className={changed ? (old ? "diff-minus" : "diff-plus") : ""}>
          <code>{changed ? (old ? "−" : "+") : " "} </code>
          {old ? <code>{line}</code> : <button className="linklike" onClick={() => open(line)}>{line}</button>}
          <code>　{quote}</code>
        </div>
      ))}
    </div>
  );
}

function Panel({ mapId, file, data, allowed, onGo }: Props) {
  const { previous, current, provider } = data;
  const destination = provider === "claude" ? "Claude（Anthropic）" : "Codex（OpenAI）";
  const [consent, setConsent] = useState(false);
  const [answer, setAnswer] = useState<DiffAnswer>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const request = { file, previous: previous!, current: current!, provider };
  const state = useAsync(() => api.previewChange(mapId, request), [mapId, file, previous, current, provider]);
  const diff = state.data;
  if (state.loading) return <p>Git の内容を照合中…</p>;
  if (state.error) return <p>変更一覧を開き直して、比較する内容を確認してください。</p>;
  if (!diff?.verified) return (
    <p>{diff?.reason === "mismatch"
        ? "読み込み時の内容と Git の指紋が一致しません。未コミットの編集などが考えられます。"
        : "Git の履歴が手元にないか、比較できる変更行を取り出せませんでした。"}
      {data.items.find(i => i.file === file)?.readable ? "解説は今回のコードだけが対象です。" : "削除前の挙動は説明できません。"}</p>
  );
  async function send(preview: Extract<DiffPreview, { verified: true }>) {
    setBusy(true);
    setError("");
    try {
      setAnswer(await api.compareChange(mapId, { ...request, preview: preview.token, allow_previous: consent }));
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "";
      setError(code === "insufficient_evidence" ? "引用と変更行の一致を確認できませんでした。" :
        code === "no_credential" ? "設定で認証を確認してください。" : "比較できませんでした。一覧を開き直してください。");
    } finally {
      setConsent(false);
      setBusy(false);
    }
  }
  return (
    <>
      <p>Git と照合済み　{previous?.fingerprint.slice(0, 12)} → {current?.fingerprint.slice(0, 12)}</p>
      <Lines old rows={diff.before} open={() => {}} />
      <Lines old={false} rows={diff.after} open={line => onGo(file, line)} />
      {diff.truncated && <p>上限を超えたため、一部の行を省略しています。</p>}
      {answer ? <>
        <p><AiDot /> <strong>挙動の変化</strong>　{answer.change}</p>
        {answer.impact && <p><strong>影響の推測</strong>　{answer.impact}</p>}
        {answer.before && <p>変更前の根拠　{answer.before.line} 行目　<code>{answer.before.quote}</code></p>}
        {answer.after && <button className="linklike" onClick={() => onGo(file, answer.after!.line)}>
          変更後の根拠　{answer.after.line} 行目　<code>{answer.after.quote}</code>
        </button>}
      </> : allowed && <>
        <p>送信先は {destination} です。送るのは {file} の名前、変更の種類、上に表示した行番号とコードです。</p>
        {diff.before.length > 0 && <label>
          <input type="checkbox" disabled={busy} checked={consent} onChange={e => setConsent(e.target.checked)} />
          今回に限り、上の変更前のコードも送信することに同意します
        </label>}
        <button className="secondary small" disabled={busy || (diff.before.length > 0 && !consent)} onClick={() => send(diff)}>
          {busy ? "比較中…" : (provider === "claude" ? "Claude" : "Codex") + " に送って変化を解説"}
        </button>
        {error && <p role="status" className="error">{error}</p>}
      </>}
    </>
  );
}

export function VerifiedDiff(props: Props) {
  const [open, setOpen] = useState(false);
  if (!props.data.previous || !props.data.current) return null;
  return (
    <>
      <button className="secondary small" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "変更行を閉じる" : "変更行を確認"}
      </button>
      {open && <div className="reading-answer"><Panel {...props} /></div>}
    </>
  );
}

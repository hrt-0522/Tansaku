import { useState, type ReactNode } from "react";
import { api, type Insights, type ScriptScope } from "../api";

type Props = {
  mapId: string;
  data: Insights;
  scope: ScriptScope;
  onSave: (d: Insights) => void;
  children: ReactNode;
};

export function ScriptSelection({ mapId, data, scope, onSave, children }: Props) {
  const [editing, setEditing] = useState(scope.pending);
  const [draft, setDraft] = useState(scope);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const provider = data.provider ?? "claude";

  async function update(excluded?: string[]) {
    setBusy(true);
    setError(false);
    try {
      if (excluded) {
        setDraft(await api.previewScripts(mapId, excluded, provider));
      } else {
        onSave(await api.saveScripts(mapId, draft.excluded, provider));
        setEditing(false);
      }
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  if (!editing) return (
    <>
      <div className="insights-bar small">
        {scope.pending || scope.empty ? "生成を保留中" : `補助スクリプト ${scope.excluded.length} 件を除外中`}
        <button className="secondary small" onClick={() => { setDraft(scope); setError(false); setEditing(true); }}>
          生成対象を変更
        </button>
      </div>
      {!scope.pending && !scope.empty && children}
    </>
  );

  return (
    <section className="insights-bar ask" aria-label="解説の生成対象">
      <strong>解説に含める補助スクリプトを選んでください</strong>
      <p className="small">外した入口も処理の流れとコードを確認できます。共通処理を含むファイルは送信対象に残ります。あとで「生成対象を変更」から戻せます。</p>
      {scope.items.map(({ id, file, steps }) => (
        <label key={id} style={{ overflowWrap: "anywhere" }}>
          <input type="checkbox" disabled={busy} checked={!draft.excluded.includes(id)}
            onChange={e => update(e.target.checked ? draft.excluded.filter(x => x !== id) : [...draft.excluded, id])} />
          {" "}{file}（全件時 {steps.toLocaleString("ja-JP")} ステップ）
        </label>
      ))}
      <div aria-live="polite">
        {draft.empty ? "対象がないため生成を保留します" :
          `対象は ${draft.chapters} 機能章・${draft.steps.toLocaleString("ja-JP")} ステップ（除外 ${draft.excluded.length} 件）`}
      </div>
      {data.consent !== null && !draft.empty && (
        <p className="small">{provider === "codex" ? "Codex" : "Claude"} に{data.consent ? "本文を含めて" : "名前とつながりだけを"}送ります。</p>
      )}
      <div className="row">
        <button className="primary" disabled={busy} onClick={() => update()}>
          {draft.empty ? "保存して保留" : data.consent === null ? "この範囲で次へ" : "この範囲で生成"}
        </button>
        <button className="linklike small" disabled={busy} onClick={() => setEditing(false)}>
          {scope.pending ? "今は決めない" : "キャンセル"}
        </button>
      </div>
      {error && <p role="alert">生成対象を更新できませんでした。画面を読み直してください。</p>}
    </section>
  );
}

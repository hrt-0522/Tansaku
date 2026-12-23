import { useState, type ReactNode } from "react";
import { api, type Insights, type Provider, type ScriptScope } from "../api";

type Props = {
  mapId: string;
  provider: Provider;
  scope: ScriptScope;
  onSave: (d: Insights) => void;
  children: ReactNode;
};

export function ScriptSelection({ mapId, provider, scope, onSave, children }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(scope);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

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

  const summary = (s: ScriptScope) =>
    `補助スクリプト ${s.items.length} 件中 ${s.excluded.length} 件を除外 ・ ${s.chapters} 機能章・${s.steps.toLocaleString("ja-JP")} ステップ`;

  if (!editing) return (
    <>
      <div className="insights-bar small">
        <span>次回の生成　{summary(scope)}</span>
        <button className="secondary small" onClick={() => { setDraft(scope); setError(false); setEditing(true); }}>
          詳細設定
        </button>
        {scope.empty && <span>生成対象がありません。詳細設定で補助スクリプトを含めてください。</span>}
      </div>
      {!scope.empty && children}
    </>
  );

  return (
    <section className="insights-bar ask" aria-label="解説の生成対象">
      <strong>次回の解説に含める補助スクリプト</strong>
      <p className="small">設定を保存しても生成は始まりません。除外した入口の保存済み解説も読めます。共通処理を含むファイルは送信対象に残ります。</p>
      {scope.items.map(({ id, file, steps }) => (
        <label key={id} style={{ overflowWrap: "anywhere" }}>
          <input type="checkbox" disabled={busy} checked={!draft.excluded.includes(id)}
            onChange={e => update(e.target.checked ? draft.excluded.filter(x => x !== id) : [...draft.excluded, id])} />
          {" "}{file}（全件時 {steps.toLocaleString("ja-JP")} ステップ）
        </label>
      ))}
      <div aria-live="polite">
        {summary(draft)}
        {draft.empty && <p>生成対象がありません。生成するには入口を選んでください。</p>}
      </div>
      <div className="row">
        <button className="primary" disabled={busy} onClick={() => update()}>
          設定を保存
        </button>
        <button className="linklike small" disabled={busy} onClick={() => setEditing(false)}>
          キャンセル
        </button>
      </div>
      {error && <p role="alert">生成対象を更新できませんでした。画面を読み直してください。</p>}
    </section>
  );
}

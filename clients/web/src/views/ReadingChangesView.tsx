import { VerifiedDiff } from "./VerifiedDiff";
import { useState } from "react";
import { api, ApiError, type ChangeExplanation, type ReadingChanges, type ReadingVersion } from "../api";
import { AiDot } from "../components/AiDot";
import { More } from "../components/More";
import { useAsync } from "../useAsync";

type Props = { mapId: string; onGo: (file: string, line?: number) => void };
const labels = { added: "追加", modified: "変更", deleted: "削除" };
const page = 50;

function Version({ label, value }: { label: string; value: ReadingVersion }) {
  return (
    <div>
      <strong>{label}</strong>{" "}
      <code title={value.fingerprint}>内容 {value.fingerprint.slice(0, 12)}</code>{" "}
      <span className="small muted" title={value.commit ?? undefined}>
        {value.commit ? "Git " + value.commit.slice(0, 10) : "Git 情報なし"}
      </span>
    </div>
  );
}

function Explanation({ mapId, onGo, data, file }: Props & { data: ReadingChanges; file: string }) {
  const [answer, setAnswer] = useState<ChangeExplanation>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { previous, current, provider } = data;
  async function explain() {
    if (!previous || !current) return;
    setBusy(true);
    setError("");
    try {
      setAnswer(await api.explainChange(mapId, { provider, previous, current, file }));
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "";
      setError(code === "insufficient_evidence" ? "抜粋から根拠を確認できませんでした。" :
        code === "no_credential" ? "設定で AI の認証を確認してください。" :
        code === "map_changed" || code === "provider_changed" || code === "consent_required"
          ? "変更一覧を開き直して、送信先と許可を確認してください。" : "解説できませんでした。");
    } finally {
      setBusy(false);
    }
  }
  if (!answer) return (
    <>
      <button className="secondary small" disabled={busy} onClick={explain}>
        {busy ? "解説中…" : (provider === "claude" ? "Claude" : "Codex") + " で解説（今回のみ）"}
      </button>
      {error && <span className="error small" role="status">{error}</span>}
    </>
  );
  return (
    <div className="reading-answer">
      <p><AiDot /> <strong>今回の挙動</strong>　{answer.behavior}</p>
      {answer.impact && <p><strong>影響の推測</strong>　{answer.impact}</p>}
      <button className="linklike" onClick={() => onGo(file, answer.line)}>
        根拠　{answer.function} {file}:{answer.line}
      </button>
      <code>{answer.quote}</code>
      {answer.source_sent && <span className="small muted">今回のコードを送信済み</span>}
    </div>
  );
}

function Comparison({ data, ...props }: Props & { data: ReadingChanges }) {
  const [shown, setShown] = useState(page);
  const [granting, setGranting] = useState(false);
  const [failed, setFailed] = useState(false);
  const [allowed, setAllowed] = useState(data.consent === true);
  const { previous, current, items, provider } = data;
  const destination = provider === "claude" ? "Claude" : "Codex";
  if (!current) return <p>比較の記録がありません。保存を有効にして読み込んでください。</p>;
  async function grant() {
    setGranting(true);
    setFailed(false);
    try {
      const result = await api.insightsConsent(props.mapId, true, provider);
      setAllowed(result.consent === true);
    } catch {
      setFailed(true);
    } finally {
      setGranting(false);
    }
  }
  return (
    <>
      <section className="card">
        {previous && <Version label="前回" value={previous} />}
        <Version label="今回" value={current} />
        {!previous ? <p>初回のため、比較できる記録がまだありません。</p> :
          !items.length ? <p>解析対象のファイルに差分はありません。</p> :
          <p className="muted">「変更行を確認」で、読み込み時の内容と一致する Git の変更箇所を手元で確認できます。</p>}
      </section>
      {items.length > 0 && (
        <section className="card">
          <p>「今回のみ」はファイルの先頭部分を {destination} に送ります。ファイル名と行番号を含めて最大 2,000 文字、200 行までです。</p>
          {!allowed && <>
            <p>本文送信を許可すると、概要や章の解説も作ります。補助スクリプトがある場合、次回の読み込みでは生成ボタンを押すまで送信しません。</p>
            <button className="secondary" disabled={granting} onClick={grant}>{destination} への本文送信を許可して自動解説を開始</button>
            {failed && <p className="error">許可を確認できませんでした。画面を開き直してください。</p>}
          </>}
        </section>
      )}
      {items.length > 0 && <section className="card">
        <div className="card-title">
          {Object.entries(labels).map(([kind, label]) =>
            <strong key={kind}>{label} {items.filter(item => item.kind === kind).length} 件</strong>)}
        </div>
        {items.slice(0, shown).map(({ file, kind, readable }) => (
          <div className="reading-file" key={file}>
            <span className="pill">{labels[kind]}</span>
            {readable ? <button className="linklike" onClick={() => props.onGo(file)}>{file}</button> :
              <><code>{file}</code><span className="small muted">{kind === "deleted" ? "削除済み" : "コード表示の対象外"}</span></>}
            {(readable || kind === "deleted") && <VerifiedDiff {...props} data={data} file={file} allowed={allowed} />}
            {readable && allowed && <Explanation {...props} data={data} file={file} />}
          </div>
        ))}
        <More total={items.length} shown={shown} onMore={() => setShown(shown + page)} />
      </section>}
    </>
  );
}

export function ReadingChangesView(props: Props) {
  const state = useAsync(() => api.readingChanges(props.mapId), [props.mapId]);
  return (
    <>
      <div className="view-head">
        <h1>前回からの変更</h1>
        <p>解析に成功した直近の異なるバージョンを比較します。</p>
      </div>
      {state.loading && <p>比較を読み込み中…</p>}
      {state.error && <p>比較を読み込めませんでした。ほかの画面でコードを読めます。</p>}
      {state.data && <Comparison {...props} data={state.data} />}
    </>
  );
}

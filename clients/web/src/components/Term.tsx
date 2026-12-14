// 言葉に添えるやさしい説明（Issue #142）。点線の言葉を押すと説明が開き、もう一度押すと閉じる。
import { useState, type ReactNode } from "react";
import { GLOSSARY, type TermKey } from "../glossary";

export function Term({ k, children, className }: { k: TermKey; children?: ReactNode; className?: string }) {
  const [open, setOpen] = useState(false);
  const t = GLOSSARY[k];
  return (
    <span className="term-wrap">
      <button type="button" className={`term${className ? ` ${className}` : ""}`} title={t.short} aria-expanded={open} onClick={() => setOpen(!open)}>
        {children ?? t.word}
      </button>
      {open && (
        <span role="note" className="term-note">
          <strong>{t.word}</strong>：{t.long}
        </span>
      )}
    </span>
  );
}

// ページの頭に置く「このページの言葉」。既定で畳む。
export function TermList({ keys }: { keys: TermKey[] }) {
  return (
    <details className="term-list">
      <summary className="small">このページの言葉（はじめての人向け）</summary>
      <dl>
        {keys.map((k) => (
          <div key={k}>
            <dt>{GLOSSARY[k].word}</dt>
            <dd>{GLOSSARY[k].long}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

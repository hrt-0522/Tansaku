import type { ReactNode } from "react";
import { highlightPython } from "../highlight";

// ```python … ``` の囲み（言葉の札は無くてもよい）。前後の改行は飲み込む
const FENCE = /\n?```[^\n`]*\n([\s\S]*?)\n?```\n?/;
// ただの名前（a.b.c・ファイルのパス）。それ以外（式・呼び出し）は色付けする
const NAME = /^[\w./-]+$/;

function inline(text: string, key: string): ReactNode[] {
  const parts = text.split(/`([^`\n]+)`/);
  return parts.map((p, i) => {
    if (i % 2 === 0) return p;
    if (NAME.test(p))
      return (
        <code key={`${key}-${i}`} className="ic">
          {p}
        </code>
      );
    return (
      <code
        key={`${key}-${i}`}
        className="ic expr hljs-light"
        dangerouslySetInnerHTML={{ __html: highlightPython(p) }}
      />
    );
  });
}

/**
 * AI の文を出す。`名前` はコードの書体の札に、`式` は色付けし（Issue #202）、
 * ``` で囲んだ数行のコードは、エディターのようなコード欄にする（Issue #253）。閉じていない ` はそのまま。
 */
export function rich(text: string | null | undefined): ReactNode {
  if (!text) return text ?? null;
  if (!text.includes("`")) return text;
  const out: ReactNode[] = [];
  let rest = text;
  let n = 0;
  for (let m = FENCE.exec(rest); m; m = FENCE.exec(rest)) {
    out.push(...inline(rest.slice(0, m.index), `t${n}`));
    out.push(
      <code
        key={`b${n}`}
        className="code-quote hljs-light"
        dangerouslySetInnerHTML={{ __html: highlightPython(m[1]) }}
      />,
    );
    rest = rest.slice(m.index + m[0].length);
    n += 1;
  }
  out.push(...inline(rest, `t${n}`));
  return out;
}

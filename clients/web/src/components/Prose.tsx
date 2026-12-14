import type { ReactNode } from "react";

/** AI の文の `名前` を、記号を消してコードの書体で出す（Issue #202）。閉じていない ` はそのまま。 */
export function rich(text: string | null | undefined): ReactNode {
  if (!text) return text ?? null;
  const parts = text.split(/`([^`\n]+)`/);
  if (parts.length === 1) return text;
  return parts.map((p, i) =>
    i % 2 === 1 ? (
      <code key={i} className="ic">
        {p}
      </code>
    ) : (
      p
    ),
  );
}

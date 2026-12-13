// ファイルと行（FR-FL-06）。onOpen があれば押すとそれを呼ぶ。無ければ、コードの見方（エディター）で開く。
// どちらも無いところ（地図の外）では、場所をコピーする。
import { createContext, useContext } from "react";

export const OpenCode = createContext<((file: string, line: number) => void) | undefined>(undefined);

export function Loc({ file, line, onOpen }: { file: string; line: number; onOpen?: (file: string, line: number) => void }) {
  const open = useContext(OpenCode);
  if (!file) return null;
  const short = file.split("/").slice(-1)[0];
  const text = `${file}:${line}`;
  const go = onOpen ?? open;
  return (
    <button
      className="loc mono"
      title={go ? `${text}（押すとコードを開く）` : `${text}（押すとコピー）`}
      onClick={() => (go ? go(file, line) : navigator.clipboard?.writeText(text))}
    >
      {short}:{line}
    </button>
  );
}

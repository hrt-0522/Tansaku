// ファイルと行（FR-FL-06）。onOpen があれば押すとそれを呼ぶ。無ければ、コードの見方（エディター）で開く。
// どちらも無いところ（地図の外）では、場所をコピーする。
import { createContext, useContext } from "react";

export const OpenCode = createContext<((file: string, line: number) => void) | undefined>(undefined);

export function Loc({ file, line, onOpen, depth = 1 }: { file: string; line: number; onOpen?: (file: string, line: number) => void; depth?: number }) {
  const open = useContext(OpenCode);
  if (!file) return null;
  const short = file.split("/").slice(-depth).join("/"); // depth：出すパスの段の数（1 ならファイル名だけ）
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

// 入口の見出し：関数の名前を大きく、場所（点の id）を小さく出す（Issue #133）
export function Title({ entry }: { entry: string }) {
  return (
    <div className="read-title">
      <span className="small muted">入口</span>
      <h1 className="mono">{entry.split(".").slice(-1)[0]}</h1>
      <span className="mono small muted">{entry}</span>
    </div>
  );
}

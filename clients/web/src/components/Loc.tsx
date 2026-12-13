// ファイルと行（FR-FL-06）。onOpen があれば押すとソースを出し、無ければ場所をコピーする
export function Loc({ file, line, onOpen }: { file: string; line: number; onOpen?: (file: string, line: number) => void }) {
  if (!file) return null;
  const short = file.split("/").slice(-1)[0];
  const text = `${file}:${line}`;
  return (
    <button
      className="loc mono"
      title={onOpen ? `${text}（押すとソースを出す）` : `${text}（押すとコピー）`}
      onClick={() => (onOpen ? onOpen(file, line) : navigator.clipboard?.writeText(text))}
    >
      {short}:{line}
    </button>
  );
}

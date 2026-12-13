// ファイルと行（FR-FL-06）。画面の中のコードの表示はまだ無いので、場所を出してコピーできるようにする
export function Loc({ file, line }: { file: string; line: number }) {
  if (!file) return null;
  const short = file.split("/").slice(-1)[0];
  const text = `${file}:${line}`;
  return (
    <button className="loc mono" title={`${text}（押すとコピー）`} onClick={() => navigator.clipboard?.writeText(text)}>
      {short}:{line}
    </button>
  );
}

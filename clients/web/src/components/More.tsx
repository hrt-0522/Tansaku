// 一覧は上限で出し、残りを「ほか N 件」と出す。黙って落とさない（docs/design/ui.md の 4）。
export function More({ total, shown, onMore }: { total: number; shown: number; onMore: () => void }) {
  const rest = total - shown;
  if (rest <= 0) return null;
  return (
    <button className="more" onClick={onMore}>
      ほか {rest} 件を見る
    </button>
  );
}

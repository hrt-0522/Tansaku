// 入口の種類を、使う人の言葉で出す（Issue #163）。どのリポジトリでも同じなので、決まった表で置きかえる。
const FRAMEWORK: Record<string, string> = {
  fastapi: "Web API",
  click: "コマンド",
  typer: "コマンド",
  project_scripts: "コマンド",
  script: "スクリプト",
  pytest: "テスト",
  alembic: "DB の移行",
  pydantic: "データの検査",
  library: "公開している関数",
};

export const frameworkLabel = (fw: string) => FRAMEWORK[fw] ?? fw;

// 一覧の見出しの頭が「<フレームワーク> <種類>」のときは、言葉 1 つに置きかえる。
export function entryLabel(label: string) {
  const m = label.match(/^(\w+) (\w+)(?: (.*))?$/);
  if (!m || !(m[1] in FRAMEWORK)) return label;
  const name = frameworkLabel(m[1]);
  const fixed = m[1] === "project_scripts" ? "コマンド" : name;
  return m[3] ? `${fixed} · ${m[3]}` : fixed;
}

const KIND: Record<string, string> = {
  route: "URL",
  main: "main",
  test: "テスト",
  fixture: "テストの準備",
  migration: "移行",
  env: "移行の設定",
  public_api: "公開関数",
  command: "コマンド",
  script: "コマンド",
  validator: "検査",
};

export const kindLabel = (k: string) => KIND[k] ?? k;

// つまみの並び（Issue #174）。読む人が先に見たいものを前に、量の多いテストを最後に
const ORDER = ["Web API", "コマンド", "スクリプト", "公開している関数", "DB の移行", "データの検査", "テスト"];

/** 入口の種類を、言葉ごとにまとめて決まった順に並べる。知らない種類は最後に、名前のまま */
export function frameworkGroups(counts: Record<string, number>): { label: string; frameworks: string[]; count: number }[] {
  const by = new Map<string, { label: string; frameworks: string[]; count: number }>();
  for (const [fw, n] of Object.entries(counts)) {
    const label = frameworkLabel(fw);
    const g = by.get(label) ?? { label, frameworks: [], count: 0 };
    g.frameworks.push(fw);
    g.count += n;
    by.set(label, g);
  }
  const rank = (l: string) => (ORDER.includes(l) ? ORDER.indexOf(l) : ORDER.length);
  return [...by.values()].sort((a, b) => rank(a.label) - rank(b.label) || a.label.localeCompare(b.label));
}

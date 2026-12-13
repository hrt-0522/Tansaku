// ソースの色付け（Python だけ）。highlight.js でファイル全体に色を付け、行ごとに切る。
// 行をまたぐ色（複数行の文字列など）は、行の終わりで閉じて次の行で開き直す。
import hljs from "highlight.js/lib/core";
import python from "highlight.js/lib/languages/python";

hljs.registerLanguage("python", python);

const escape = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function highlightLines(lines: string[], file: string): string[] {
  if (!file.endsWith(".py")) return lines.map(escape);
  const html = hljs.highlight(lines.join("\n"), { language: "python", ignoreIllegals: true }).value;
  const out: string[] = [];
  const open: string[] = []; // 開いている <span ...> の並び
  let cur = "";
  const re = /(<span[^>]*>)|(<\/span>)|(\n)|([^<\n]+)/g;
  for (const m of html.matchAll(re)) {
    if (m[1]) {
      open.push(m[1]);
      cur += m[1];
    } else if (m[2]) {
      open.pop();
      cur += m[2];
    } else if (m[3]) {
      out.push(cur + "</span>".repeat(open.length));
      cur = open.join("");
    } else {
      cur += m[4];
    }
  }
  out.push(cur + "</span>".repeat(open.length));
  return out;
}

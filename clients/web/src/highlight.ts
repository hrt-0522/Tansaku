// ソースの色付け。highlight.js でファイル全体に色を付け、行ごとに切る。
// 行をまたぐ色（複数行の文字列など）は、行の終わりで閉じて次の行で開き直す。
import hljs from "highlight.js/lib/core";
import python from "highlight.js/lib/languages/python";
import go from "highlight.js/lib/languages/go";
import rust from "highlight.js/lib/languages/rust";
import typescript from "highlight.js/lib/languages/typescript";

hljs.registerLanguage("python", python);
hljs.registerLanguage("go", go);
hljs.registerLanguage("rust", rust);
hljs.registerLanguage("typescript", typescript);

const escape = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function highlightLines(lines: string[], file: string): string[] {
  const language = file.endsWith(".py") ? "python" : /\.tsx?$/.test(file) ? "typescript" : file.endsWith(".go") ? "go" : file.endsWith(".rs") ? "rust" : null;
  if (!language) return lines.map(escape);
  const html = hljs.highlight(lines.join("\n"), { language, ignoreIllegals: true }).value;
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

// 色付けした 1 行の HTML の中で、タグの外にある word（名前として一続きのもの）の最初の 1 つを <a> で包む。
// 呼び出しの名前を押して定義へ飛べるようにするため。見つからなければそのまま返す。
export function linkify(html: string, word: string, attrs: string): string {
  if (!word) return html;
  const re = new RegExp(`(^|[^A-Za-z0-9_])(${word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})(?![A-Za-z0-9_])`);
  const parts = html.split(/(<[^>]+>)/);
  for (let i = 0; i < parts.length; i++) {
    if (parts[i].startsWith("<")) continue;
    const m = re.exec(parts[i]);
    if (m) {
      const at = m.index + m[1].length;
      parts[i] = `${parts[i].slice(0, at)}<a ${attrs}>${word}</a>${parts[i].slice(at + word.length)}`;
      return parts.join("");
    }
  }
  return html;
}

/** Python のコード片を色付けした HTML にする（教科書の文の中のコード。Issue #253）。中身はエスケープ済み。 */
export function highlightPython(code: string): string {
  return hljs.highlight(code, { language: "python", ignoreIllegals: true }).value;
}

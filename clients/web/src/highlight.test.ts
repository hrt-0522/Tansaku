import { highlightLines, linkify } from "./highlight";

test("行ごとに色の付いた HTML を返し、行をまたぐ文字列も閉じ直す", () => {
  const out = highlightLines(['def f():', '    """一行目', '    二行目"""', "    return 1"], "a.py");
  expect(out).toHaveLength(4);
  expect(out[0]).toContain('<span class="hljs-keyword">def</span>');
  // 2 行目と 3 行目は、どちらも文字列の色の中にある
  expect(out[1]).toMatch(/<span class="hljs-string">.*一行目<\/span>$/);
  expect(out[2]).toMatch(/^<span class="hljs-string">.*二行目/);
  expect(out[3]).toContain('<span class="hljs-keyword">return</span>');
});

test("HTML の文字は逃がす", () => {
  const [line] = highlightLines(["x = '<b>'"], "a.py");
  expect(line).toContain("&lt;b&gt;");
  expect(line).not.toContain("<b>");
});

test("Python でないファイルは色を付けず、逃がすだけ", () => {
  expect(highlightLines(["a < b"], "pyproject.toml")).toEqual(["a &lt; b"]);
});

test("linkify は、タグの外の名前の最初の 1 つだけを押せる印にする", () => {
  const html = '<span class="hljs-keyword">return</span> svc.place(payload) <span class="hljs-comment"># place</span>';
  const out = linkify(html, "place", 'data-i="0" class="xref"');
  expect(out).toBe('<span class="hljs-keyword">return</span> svc.<a data-i="0" class="xref">place</a>(payload) <span class="hljs-comment"># place</span>');
  expect(linkify("replace(x)", "place", "")).toBe("replace(x)");
});

test("TSX の呼び出しを移動先に変え、タグは実行しない", () => {
  const [line] = highlightLines(["const x = <div>{go()}</div>"], "view.tsx");
  expect(line).toContain("hljs-keyword");
  expect(line).not.toContain("<div>");
  expect(linkify(line, "go", 'href="#"')).toContain('<a href="#">go</a>');
});

test("Go のキーワードを色付けし、コメント内のタグを逃がす", () => {
  const [line] = highlightLines(["func Run() {} // <img>"], "run.go");
  expect(line).toContain("hljs-keyword");
  expect(line).not.toContain("<img>");
});
test("Rust のキーワードを色付けし、コメント内のタグを逃がす", () => {
  const [line] = highlightLines(["fn run() {} // <img>"], "run.rs");
  expect(line).toContain("hljs-keyword");
  expect(line).not.toContain("<img>");
});

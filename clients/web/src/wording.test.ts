// 画面の文に、作りの話を書かない（Issue #149）。
// 使う人に要るのは「何が分かるか・何をすればよいか」で、「プログラムが決めた」「地図と照らした」は関係がない。
const files = import.meta.glob(["./**/*.{ts,tsx}", "!./**/*.test.{ts,tsx}", "!./setupTests.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

// コメントを除いた、画面に出うる文だけを見る。
const visible = (src: string) =>
  src
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\{\/\*[\s\S]*?\*\/\}/g, "")
    .split("\n")
    .map((l) => l.replace(/(^|\s)\/\/.*$/, ""))
    .join("\n");

const BANNED = ["プログラム", "機械的", "アダプター", "LLM", "地図", "決まった手順", "tree-sitter", "決まりで分けた"];

test.each(BANNED)("画面の文に「%s」を書かない", (word) => {
  const hits = Object.entries(files)
    .filter(([, src]) => visible(src).includes(word))
    .map(([f]) => f);
  expect(hits).toEqual([]);
});

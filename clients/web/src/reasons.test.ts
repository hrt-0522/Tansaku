import { reasonLabel, reasonNote } from "./reasons";

test("知っている理由は短い言葉と説明にする", () => {
  expect(reasonLabel("parameter")).toBe("引数の型が無い");
  expect(reasonNote("parameter")).toMatch(/引数/);
});

test("知らない理由は、言葉を作らずに「理由不明」とし、元の名前は説明に回す", () => {
  expect(reasonLabel("zzz")).toBe("理由不明");
  expect(reasonNote("zzz")).toContain("zzz");
});

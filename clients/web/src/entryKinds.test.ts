// 入口の種類を、使う人の言葉で出す（Issue #163）。
import { frameworkLabel, entryLabel } from "./entryKinds";

test("作りの名前を、使う人の言葉にする", () => {
  expect(frameworkLabel("fastapi")).toBe("Web API");
  expect(frameworkLabel("project_scripts")).toBe("コマンド");
  expect(frameworkLabel("pytest")).toBe("テスト");
  expect(frameworkLabel("alembic")).toBe("DB の移行");
  expect(frameworkLabel("unknown_fw")).toBe("unknown_fw");
});

test("入口の見出しの頭の「fastapi route」などを、言葉に置きかえる", () => {
  expect(entryLabel("fastapi route DELETE /api/settings/git/{host}")).toBe("Web API · DELETE /api/settings/git/{host}");
  expect(entryLabel("project_scripts script")).toBe("コマンド");
  expect(entryLabel("pytest test")).toBe("テスト");
  expect(entryLabel("ほかの文")).toBe("ほかの文");
});

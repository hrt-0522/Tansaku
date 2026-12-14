import { formatRoute, parseRoute } from "./route";

test("空なら地図を選ぶ画面", () => {
  expect(parseRoute("")).toEqual({ view: "overview", zoom: 2 });
});

test("地図・見方・入口・段を読む", () => {
  expect(parseRoute("#/m/abc/flow?entry=app.users.create%40L21&zoom=1")).toEqual({
    mapId: "abc",
    view: "flow",
    entry: "app.users.create@L21",
    zoom: 1,
  });
});

test("知らない見方はガイドにする", () => {
  expect(parseRoute("#/m/abc/nope").view).toBe("overview");
});

test("書いて読むと同じになる", () => {
  const r = { mapId: "x", view: "io" as const, entry: "a.b@L3", zoom: 3 as const };
  expect(parseRoute(formatRoute(r))).toEqual(r);
});

test("地図が無くても設定は開ける", () => {
  expect(parseRoute("#/settings")).toEqual({ view: "settings", zoom: 2 });
  expect(formatRoute({ view: "settings", zoom: 2 })).toBe("#/settings");
});

test("コードの見方はファイルと行を URL に持つ（ブラウザの戻る・進むで行き来できる）", () => {
  const r = { mapId: "x", view: "code" as const, file: "app/main.py", line: 12, zoom: 2 as const };
  expect(formatRoute(r)).toBe("#/m/x/code?file=app%2Fmain.py&line=12");
  expect(parseRoute(formatRoute(r))).toEqual(r);
});

test("地図の穴の見方は、開くタブを持つ", () => {
  const r = { mapId: "x", view: "gaps" as const, tab: "unresolved", zoom: 2 as const };
  expect(parseRoute(formatRoute(r))).toEqual(r);
});

test("ロードマップの章を持つ", () => {
  const r = { mapId: "abc", view: "guide" as const, zoom: 2 as const, chapter: "f3" };
  expect(formatRoute(r)).toBe("#/m/abc/guide?chapter=f3");
  expect(parseRoute(formatRoute(r))).toEqual(r);
});

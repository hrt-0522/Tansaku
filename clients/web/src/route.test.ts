import { formatRoute, parseRoute } from "./route";

test("空なら地図を選ぶ画面", () => {
  expect(parseRoute("")).toEqual({ view: "roadmap", zoom: 2 });
});

test("地図・見方・入口・段を読む", () => {
  expect(parseRoute("#/m/abc/flow?entry=app.users.create%40L21&zoom=1")).toEqual({
    mapId: "abc",
    view: "flow",
    entry: "app.users.create@L21",
    zoom: 1,
  });
});

test("知らない見方はロードマップにする", () => {
  expect(parseRoute("#/m/abc/nope").view).toBe("roadmap");
});

test("書いて読むと同じになる", () => {
  const r = { mapId: "x", view: "io" as const, entry: "a.b@L3", zoom: 3 as const };
  expect(parseRoute(formatRoute(r))).toEqual(r);
});

test("地図が無くても設定は開ける", () => {
  expect(parseRoute("#/settings")).toEqual({ view: "settings", zoom: 2 });
  expect(formatRoute({ view: "settings", zoom: 2 })).toBe("#/settings");
});

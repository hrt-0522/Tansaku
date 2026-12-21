// サーバーの architecture.LAYERS と同じ表示名。未知の層の扱いと表示順は画面ごとに決める。
export const LAYER_LABELS: Readonly<Record<string, string>> = {
  api: "API（受け口）",
  deps: "依存の注入",
  service: "処理",
  model: "モデル",
  infra: "基盤",
  migration: "DB の移行",
  test: "テスト",
  unclassified: "まだ分けていない",
};

// サーバーの API（docs/design/api.md）。画面はこの API だけを呼ぶ（ADR 0015）。

export type Page<T> = { total: number; offset: number; limit: number | null; items: T[] };

export type Summary = {
  files: number;
  nodes: Record<string, number>;
  calls: Record<string, number>;
  entry_points: number;
  frameworks: Record<string, number>;
  unreached_functions: number;
};

// origin.source：読み込んだ元（URL か手元のフォルダ）。root は Tansaku が持つコピーの場所
export type MapHead = { id: string; root: string; name: string; summary: Summary; origin?: { kind: string; source: string; ref?: string | null } };

export type Entry = {
  node_id: string;
  framework: string;
  kind: string;
  method: string | null;
  path: string | null;
  file: string;
  line: number;
};

export type NodeInfo = { id: string; kind: string; name: string; file: string; line: number; line_end: number };

export type FlowRow = {
  depth: number;
  src: string;
  via?: string | null; // 段 1 で飛ばした、本当に呼んでいる点
  dst: string | null;
  kind: string;
  status: string;
  reason: string | null;
  raw: string | null;
  line: number;
  origin: string;
  confidence: string | null;
};

export type FlowView = {
  entry: NodeInfo;
  zoom: number;
  hidden: number;
  collapsed: Record<string, number>;
  rows: FlowRow[];
  nodes: Record<string, NodeInfo>;
};

export type Unreached = { node_id: string; hint: string; file: string; line: number };

export type RoadmapItem = {
  order: number;
  node_id: string;
  label: string;
  file: string;
  line: number;
  metrics: Record<string, number>;
  target: string | null;
};

export type RoadmapStep = {
  id: string;
  order: number;
  title: string;
  why: string;
  how: string;
  items: RoadmapItem[];
  omitted: number;
};

export type Roadmap = { functions: number; reachable: number; covered: number; steps: RoadmapStep[] };

export type Feature = {
  id: string;
  name: string;
  module: string;
  framework: string;
  entries: string[];
  reach: number;
  named_by: string;
  aside: boolean; // テスト・使い方の見本・スパイクの機能
};

export type Layer = { id: string; title: string; role: string; rank: number | null; modules: string[]; by: string };
export type Violation = { src: string; dst: string; src_layer: string; dst_layer: string; line: number };
export type LayersView = { layers: Layer[]; violations: Violation[] };

export type LlmKind = "setup_token" | "api_key";
export type Provider = "claude" | "codex";
export type LlmStatus = { provider?: Provider; model?: string; setup?: string; can_login?: boolean; configured: boolean; kind: LlmKind | null; last4: string | null };
export type Received = {
  kind: "body" | "depends";
  id: string | null;
  raw: string | null;
  depth: number;
  status: string;
  line: number;
  node: NodeInfo | null;
};
export type ModuleUse = { module: string; layer: string; functions: number; file: string | null };
export type ExternalUse = { package: string; calls: number; names: string[] };
export type EntryOutput = { kind: "returns" | "response_model" | "raises"; raw: string; line: number; methods?: string[]; path?: string };
export type IoView = { entry: NodeInfo; outputs?: EntryOutput[]; receives: Received[]; modules: ModuleUse[]; externals: ExternalUse[]; unresolved: number };

export type Folder = {
  path: string;
  depth: number;
  files: number;
  functions: number;
  classes: number;
  all_files: number;
  all_functions: number;
  layer: string | null;
};
export type ModuleDef = { id: string; kind: string; name: string; line: number; line_end: number; methods: number; callers: number };
export type ModuleUseEdge = { module: string; layer: string; edges: number };
export type ModuleCard = {
  id: string;
  file: string;
  line_end: number;
  layer: string;
  defs: ModuleDef[];
  entries: string[];
  uses: ModuleUseEdge[];
  used_by: ModuleUseEdge[];
  externals: { package: string; calls: number }[];
};
export type DepExample = { src: string; dst: string; file: string; line: number };
export type DepPair = { src: string; dst: string; edges: number; examples: DepExample[] };
export type Reflexion = {
  matches: DepPair[];
  divergences: DepPair[];
  absences: { src: string; dst: string }[];
  unassigned_modules: number;
};
export type FileEntry = { path: string; module: string; functions: number; classes: number; aside: boolean };
export type CallRef = {
  line: number;
  src: string;
  raw: string | null;
  dst: string | null;
  status: string;
  reason: string | null;
  kind: string;
  target: string | null;
  origin: string;
  dst_file: string | null;
  dst_line: number | null;
};
export type Outline = {
  file: string;
  module: string;
  defs: { id: string; kind: string; name: string; line: number; line_end: number; parent: string | null }[];
  calls: CallRef[];
};
export type Links = {
  node: { id: string; kind: string; name: string; file: string; line: number; line_end: number; module: string };
  callers: { src: string; name: string; file: string; line: number; status: string }[];
  callees: CallRef[];
};
export type UnresolvedCall = { src: string; raw: string | null; reason: string | null; explain: string; file: string; line: number };
export type LayerGraph = {
  layers: { id: string; title: string; role: string; rank: number | null; modules: number }[];
  edges: { src: string; dst: string; count: number; direction: "down" | "skip" | "reverse" | "side" | "free"; examples: DepExample[] }[];
};
export type Progress = { items: Record<string, unknown>; updated_at: Record<string, string> };
export type ModuleInsight = { previous?: boolean; role: string; detail: string; layer?: string | null; key_defs: string[]; unverified: string[]; origin: "llm" };
export type ScopeVar = {
  name: string;
  kind: string;
  line: number;
  annotation: string | null;
  default: string | null;
  assigned: number[];
  used: number[];
  node?: string | null;
};
type InsideHead = { id: string; kind: string; name: string; file: string; line: number; line_end: number };
export type Inside =
  | {
      kind: "function";
      node: InsideHead;
      owner: string | null;
      params: ScopeVar[];
      locals: ScopeVar[];
      attrs: { name: string; assigned: number[]; used: number[]; method: string | null }[];
      returns: number[];
    }
  | {
      kind: "class";
      node: InsideHead;
      bases: string[];
      methods: { id: string; name: string; line: number; line_end: number; params: string[] }[];
      class_vars: ScopeVar[];
      attrs: { name: string; annotation: string | null; set_in: { line: number; method: string }[]; used: number[] }[];
    };
// 章数とは独立した、AI への送信状況（ADR 0083）。
export type InsightConcurrency = {
  running: number;
  waiting: number;
  limit: number;
  ai_limit: number;
  memory_limit: number | null;
  memory_pressure: "normal" | "warning" | "critical" | "unknown" | "unsupported";
  reason: "ai" | "memory" | "ramping_up" | "recovering" | "capacity" | "no_waiting";
};
export type InsightStep = {
  id: string;
  label: string;
  status: "done" | "running" | "waiting" | "failed";
  note: string | null;
  done: number | null;
  total: number | null;
  concurrency?: InsightConcurrency;
  active_chapters?: { id: string; title: string; done: number; total: number }[];
};
export type ScriptScope = {
  items: { id: string; file: string; steps: number }[];
  excluded: string[];
  pending: boolean;
  empty: boolean;
  chapters: number;
  steps: number;
};
export type Insights = {
  previous?: boolean;
  scripts?: ScriptScope;
  generation?: { reused: number; generated: number } | null;
  provider?: Provider;
  consent: boolean | null;
  status: "idle" | "running" | "done" | "partial" | "failed";
  steps?: InsightStep[];
  // 失敗時のみ。旧版では省略される（ADR 0081）。
  failed_step?: string | null;
  error_code?: string;
  retryable?: boolean;
  progress: { done: number; total: number };
  // 教科書の章の文がいくつできているか（本の前半を 1 と数える）。許可を決める前と作っている間は null
  chapters?: { done: number; total: number } | null;
  error: string | null;
  overview: { previous?: boolean; purpose: string; how_to_read: string; start_at: string[]; unverified: string[]; origin: "llm" } | null;
  modules: Record<string, ModuleInsight>;
  features: Record<string, { name: string; summary: string; unverified: string[]; origin: "llm" }>;
  dropped: number;
  omitted: number;
  source_sent: boolean;
  prompt_version?: string;
};
export type DirList = { path: string; parent: string | null; items: { name: string; path: string; repo: boolean }[] };
export type SourceLines = { file: string; start: number; end: number; total: number; lines: string[] };

export type ChatContext = { view: string; entry?: string; zoom?: number };
export type ChatTurn = { role: "user" | "assistant"; text: string };
export type ChatAnswer = {
  answer: string;
  origin: "llm";
  queries: { tool: string; args: Record<string, unknown> }[];
  nodes: string[];
  cited: { file: string; line: number; known: boolean }[];
  // 送る許可があり、コードの中身も読める状態で答えたか（Issue #263）
  source_sent: boolean;
};


// ロードマップの教科書（Issue #139・#144・#145、docs/design/course.md）
// 説明する歩は what・why・tip。ほかの章で説明した歩は、その章の説明の 1 文目（recap）だけ
export type StepAi = { what?: string; why?: string; tip?: string; recap?: string };
export type ChapterAi = {
  previous?: boolean;
  unverified: string[];
  origin: "llm";
  // 機能の章
  intro?: string;
  access?: string; // 誰が使えるか
  prerequisites?: { term: string; explain: string }[];
  flow?: string;
  pitfalls?: string[];
  questions?: { q: string; a: string }[];
  // 第 0 章
  product?: { purpose: string; problem: string; users: string };
  use_cases?: { title: string; story: string; entry: string; chapter: string | null }[];
  glossary?: { term: string; meaning: string }[];
  stack?: { name: string; role: string }[];
  // 第 1 章
  design?: { idea: string; journey: string; where_to_add: string; cautions: string[] };
  // 第 2 章
  data?: { class: string; represents: string; fields: string; lifecycle: string }[];
};
export type CourseStep = {
  order: number;
  node_id: string;
  kind: string;
  depth: number;
  via: string | null;
  edge?: string | null;
  call_line: number;
  file: string;
  line: number;
  line_end: number;
  status: "explain" | "explained" | "shared" | "repeat";
  ref: string | null;
  outside: { raw: string; status: string; line: number; target: string | null; reason: string | null }[];
  blocks?: { kind: string; line: number; line_end: number; depth: number; label: string }[];
  exits?: { kind: string; line: number; text: string; depth?: number }[];
  branch?: { kind: string; line: number; label: string } | null;
  ai?: StepAi;
};
export type CourseItem = {
  order: number;
  node_id: string;
  label: string;
  file: string;
  line: number;
  metrics: Record<string, number>;
  members: string[];
};
export type ChapterKind = "intro" | "architecture" | "data" | "feature" | "shared" | "gaps";
export type ChapterHead = {
  id: string;
  order: number;
  kind: ChapterKind;
  title: string;
  part: string | null;
  entry: string | null;
  entries?: string[]; // この章で読む入口（DB の移行はバージョンごとに upgrade と downgrade）
  steps: number;
  metrics: Record<string, number>;
};
export type CoursePart = { previous?: boolean; id: string; name: string; named_by: string; summary?: string; chapters: string[]; same_shape: string[] };
export type Course = {
  functions: number;
  reachable: number;
  explained: number;
  unexplained: string[];
  parts: CoursePart[];
  chapters: ChapterHead[];
};
// 章の終わりの確認の問題（Issue #224）。answer は正解の choices の番号（画面は選ぶまで隠す）
export type CourseCheck = {
  id: string;
  kind: "impact" | "uses" | "branch" | "exit" | "order";
  prompt: string;
  choices: string[];
  answer: number[];
  multi: boolean;
  step: number;
  explain: string;
};
export type CourseChapter = Omit<ChapterHead, "steps"> & {
  steps: CourseStep[];
  items: CourseItem[];
  ai?: ChapterAi;
  checks?: CourseCheck[];
};

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { headers: { "content-type": "application/json" }, ...init });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = body?.error ?? {};
    throw new ApiError(res.status, err.code ?? "unknown", err.message ?? res.statusText);
  }
  return body as T;
}

const q = (params: Record<string, string | number | undefined>) => {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined) s.set(k, String(v));
  const t = s.toString();
  return t ? `?${t}` : "";
};

export type ImpactSite = { id: string; file: string; line: number };
export type ImpactCaller = { id: string; depth: number; paths: (ImpactSite & { status: "resolved" | "candidate" })[][] };
export type Impact = { callers: ImpactCaller[]; entries: Omit<Entry, "file" | "line">[]; unresolved: ImpactSite[]; truncated: boolean };

export type ReadingVersion = { commit: string | null; fingerprint: string };
export type ReadingChanges = {
  previous: ReadingVersion | null;
  current: ReadingVersion | null;
  provider: Provider;
  consent: boolean | null;
  items: { file: string; kind: "added" | "modified" | "deleted"; readable: boolean }[];
};
export type ChangeExplanation = {
  behavior: string; impact: string; line: number; quote: string; function: string | null; source_sent: boolean;
};

type ChangeRequest = { provider: Provider; file: string; previous: ReadingVersion; current: ReadingVersion };
type Proof = { line: number; quote: string };
export type DiffRow = Proof & { changed: boolean };
export type DiffPreview = { verified: false; reason: "mismatch" | "unavailable" } | {
  verified: true; token: string; before: DiffRow[]; after: DiffRow[]; truncated: boolean;
};
export type DiffAnswer = { change: string; impact: string; before: Proof | null; after: Proof | null };

export const api = {
  previewChange: (id: string, body: ChangeRequest) =>
    call<DiffPreview>(`/api/maps/${id}/reading-changes/preview`, { method: "POST", body: JSON.stringify(body) }),
  compareChange: (id: string, body: ChangeRequest & { preview: string; allow_previous: boolean }) =>
    call<DiffAnswer>(`/api/maps/${id}/reading-changes`, { method: "POST", body: JSON.stringify(body) }),
  readingChanges: (id: string) => call<ReadingChanges>(`/api/maps/${id}/reading-changes`),
  explainChange: (id: string, body: ChangeRequest) =>
    call<ChangeExplanation>(`/api/maps/${id}/reading-changes`, { method: "POST", body: JSON.stringify(body) }),
  // source は GitHub の URL か手元のフォルダ。今のサーバーは path を読むので両方を送る（Issue #94）
  createMap: (source: string) =>
    call<MapHead>("/api/maps", { method: "POST", body: JSON.stringify({ source, path: source }) }),
  listMaps: () => call<Page<MapHead>>("/api/maps"),
  // 読み込んだリポジトリについて Tansaku が持つものをまとめて消す（Issue #190）
  deleteMap: (id: string) => call<{ deleted: string }>(`/api/maps/${id}`, { method: "DELETE" }),
  chooseFolder: (start?: string) =>
    call<{ path: string | null }>("/api/fs/choose", { method: "POST", body: JSON.stringify({ start: start ?? null }) }),
  dirs: (path?: string) => call<DirList>(`/api/fs/dirs${q({ path })}`),
  map: (id: string) => call<MapHead>(`/api/maps/${id}`),
  entries: (id: string, p: { framework?: string; offset?: number; limit?: number } = {}) =>
    call<Page<Entry>>(`/api/maps/${id}/entries${q(p)}`),
  flow: (id: string, entry: string, o: { zoom?: number; external?: boolean; depth?: number } = {}) =>
    call<FlowView>(`/api/maps/${id}/flow${q({ entry, zoom: o.zoom, external: o.external ? "true" : undefined, depth: o.depth })}`),
  io: (id: string, entry: string) => call<IoView>(`/api/maps/${id}/io${q({ entry })}`),
  unreachable: (id: string, p: { offset?: number; limit?: number } = {}) => call<Page<Unreached>>(`/api/maps/${id}/unreachable${q(p)}`),
  course: (id: string) => call<Course>(`/api/maps/${id}/course`),
  chapter: (id: string, chapter: string) => call<CourseChapter>(`/api/maps/${id}/course/${encodeURIComponent(chapter)}`),
  roadmap: (id: string, all?: boolean) => call<Roadmap>(`/api/maps/${id}/roadmap${all ? "?all=true" : ""}`),
  features: (id: string) => call<Page<Feature>>(`/api/maps/${id}/features`),
  layers: (id: string) => call<LayersView>(`/api/maps/${id}/layers`),
  tree: (id: string) => call<{ items: Folder[] }>(`/api/maps/${id}/tree`),
  module: (id: string, module: string) => call<ModuleCard>(`/api/maps/${id}/module${q({ id: module })}`),
  files: (id: string) => call<{ items: FileEntry[] }>(`/api/maps/${id}/files`),
  outline: (id: string, file: string) => call<Outline>(`/api/maps/${id}/outline${q({ file })}`),
  links: (id: string, node: string) => call<Links>(`/api/maps/${id}/links${q({ node })}`),
  impact: (id: string, node: string) => call<Impact>(`/api/maps/${id}/impact${q({ node })}`),
  inside: (id: string, node: string) => call<Inside>(`/api/maps/${id}/inside${q({ node })}`),
  unresolved: (id: string, p: { offset?: number; limit?: number } = {}) => call<Page<UnresolvedCall>>(`/api/maps/${id}/unresolved${q(p)}`),
  layerGraph: (id: string) => call<LayerGraph>(`/api/maps/${id}/layer-graph`),
  reflexion: (id: string, body: { groups: { name: string; places: string[] }[]; arrows: { src: string; dst: string }[] }) =>
    call<Reflexion>(`/api/maps/${id}/reflexion`, { method: "POST", body: JSON.stringify(body) }),
  source: (id: string, file: string, start?: number) => call<SourceLines>(`/api/maps/${id}/source${q({ file, start })}`),
  chat: (id: string, body: { provider?: Provider; question: string; context: ChatContext; history: ChatTurn[] }) =>
    call<ChatAnswer>(`/api/maps/${id}/chat`, { method: "POST", body: JSON.stringify(body) }),
  progress: (id: string) => call<Progress>(`/api/maps/${id}/progress`),
  putProgress: (id: string, key: string, value: unknown) =>
    call<Progress>(`/api/maps/${id}/progress/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify({ value }) }),
  insights: (id: string) => call<Insights>(`/api/maps/${id}/insights`),
  previewScripts: (id: string, excluded: string[], provider: Provider) =>
    call<ScriptScope>(`/api/maps/${id}/insights/scripts?preview=true`, { method: "PUT", body: JSON.stringify({ excluded, provider }) }),
  saveScripts: (id: string, excluded: string[], provider: Provider) =>
    call<Insights>(`/api/maps/${id}/insights/scripts`, { method: "PUT", body: JSON.stringify({ excluded, provider }) }),
  insightsConsent: (id: string, allow: boolean, provider: Provider = "claude") =>
    call<Insights>(`/api/maps/${id}/insights/consent`, { method: "PUT", body: JSON.stringify({ allow, provider }) }),
  startInsights: (id: string, provider: Provider = "claude", force = false) =>
    call<Insights>(`/api/maps/${id}/insights?provider=${provider}${force ? "&force=true" : ""}`, { method: "POST" }),
  loginCodex: () => call<LlmStatus>("/api/settings/codex/login", { method: "POST" }),
  selectProvider: (provider: Provider) => call<LlmStatus>("/api/settings/provider", { method: "PUT", body: JSON.stringify({ provider }) }),
  llm: () => call<LlmStatus>("/api/settings/llm"),
  saveLlm: (kind: LlmKind, value: string) =>
    call<LlmStatus>("/api/settings/llm", { method: "PUT", body: JSON.stringify({ kind, value }) }),
  deleteLlm: () => call<LlmStatus>("/api/settings/llm", { method: "DELETE" }),
};

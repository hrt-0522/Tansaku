// ガイドの段 1：推測した構造（まとまりと使う向き）を組み、実際の依存と比べる（reflexion model。
// docs/design/reading-practice.md の 6.2）。比べるのはプログラムで、LLM は使わない。
import { useState } from "react";
import { api, type DepPair, type Folder, type Reflexion } from "../api";
import { Loc } from "./Loc";

export type Structure = { groups: string[]; assign: Record<string, string>; arrows: string[] };
export const EMPTY_STRUCTURE: Structure = { groups: ["", "", ""], assign: {}, arrows: [] };

const ARROW = " → ";
const MAX_FOLDERS = 12;

type Props = {
  mapId: string;
  folders: Folder[];
  value: Structure;
  onChange: (s: Structure) => void;
  onSource: (file: string, line: number) => void;
};

export function StructureCheck({ mapId, folders, value, onChange, onSource }: Props) {
  const [result, setResult] = useState<Reflexion>();
  const [error, setError] = useState<string>();
  const names = value.groups.map((g) => g.trim()).filter(Boolean);
  // 大きい順に、浅いフォルダを選べるようにする
  // 中にフォルダが 1 つだけでファイルを持たない「通り道」のフォルダは選ばせない
  const passThrough = (f: Folder) =>
    f.files === 0 && folders.filter((g) => g.depth === f.depth + 1 && g.path.startsWith(f.path)).length === 1;
  const choices = folders
    .filter((f) => f.depth <= 3 && f.all_files > 0 && !passThrough(f))
    .sort((a, b) => b.all_functions - a.all_functions)
    .slice(0, MAX_FOLDERS)
    .sort((a, b) => a.path.localeCompare(b.path));
  const used = names.filter((n) => Object.values(value.assign).includes(n));
  const pairs = used.flatMap((a) => used.filter((b) => b !== a).map((b) => `${a}${ARROW}${b}`));

  const setGroup = (i: number, name: string) => {
    const old = value.groups[i];
    const groups = value.groups.map((g, j) => (j === i ? name : g));
    const assign = Object.fromEntries(Object.entries(value.assign).map(([p, g]) => [p, g === old ? name : g]));
    const arrows = value.arrows.filter((a) => !a.split(ARROW).includes(old));
    onChange({ groups, assign, arrows });
  };
  const assign = (path: string, group: string) => {
    const next = { ...value.assign };
    if (group) next[path] = group;
    else delete next[path];
    onChange({ ...value, assign: next });
  };
  const toggle = (arrow: string) =>
    onChange({ ...value, arrows: value.arrows.includes(arrow) ? value.arrows.filter((a) => a !== arrow) : [...value.arrows, arrow] });

  const check = async () => {
    setError(undefined);
    const groups = used.map((name) => ({
      name,
      places: Object.entries(value.assign)
        .filter(([, g]) => g === name)
        .map(([p]) => p),
    }));
    const arrows = value.arrows
      .filter((a) => pairs.includes(a))
      .map((a) => {
        const [src, dst] = a.split(ARROW);
        return { src, dst };
      });
    try {
      setResult(await api.reflexion(mapId, { groups, arrows }));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <section className="card structure">
      <h3>推測を組んで、実際の依存と比べる</h3>
      <p className="small muted">① まとまりに名前を付ける ② フォルダをまとまりに入れる ③ 使う向きを選ぶ。比べるのはプログラムです。</p>
      <div className="group-names">
        {value.groups.map((g, i) => (
          <input
            key={i}
            aria-label={`まとまり ${i + 1} の名前`}
            placeholder={["例：受け口", "例：処理", "例：データ"][i] ?? "名前"}
            value={g}
            onChange={(e) => setGroup(i, e.target.value)}
          />
        ))}
        <button className="linklike small" onClick={() => onChange({ ...value, groups: [...value.groups, ""] })}>
          ＋ まとまりを足す
        </button>
      </div>
      <table className="assign">
        <tbody>
          {choices.map((f) => (
            <tr key={f.path}>
              <td className="mono small wrap">{f.path}</td>
              <td className="small muted num">関数 {f.all_functions}</td>
              <td>
                <select aria-label={`${f.path} のまとまり`} value={value.assign[f.path] ?? ""} onChange={(e) => assign(f.path, e.target.value)}>
                  <option value="">（入れない）</option>
                  {names.map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {pairs.length > 0 && (
        <fieldset className="arrows">
          <legend className="small">使う向き（A → B は「A が B を使う」）</legend>
          {pairs.map((a) => (
            <label key={a} className="small">
              <input type="checkbox" checked={value.arrows.includes(a)} onChange={() => toggle(a)} /> {a}
            </label>
          ))}
        </fieldset>
      )}
      <button className="primary" disabled={used.length < 2} onClick={() => void check()}>
        実際の依存と比べる
      </button>
      {used.length < 2 && <p className="small muted">フォルダを 2 つ以上のまとまりに入れると比べられます。</p>}
      {error && <p className="error small">{error}</p>}
      {result && <Result r={result} onSource={onSource} />}
    </section>
  );
}

function Result({ r, onSource }: { r: Reflexion; onSource: (file: string, line: number) => void }) {
  return (
    <div className="reflexion">
      <span className="pill prog">地図の答え（プログラム）</span>
      <Pairs title="合う" note="推測の矢印があり、実際の依存もある" items={r.matches} kind="ok" onSource={onSource} />
      <Pairs title="食い違う" note="推測に無い向きの依存が、実際にある" items={r.divergences} kind="warn" onSource={onSource} />
      <div>
        <h4>無い</h4>
        <p className="small muted">推測の矢印があるのに、実際の依存が無い</p>
        {r.absences.length === 0 ? (
          <p className="small">なし</p>
        ) : (
          <ul className="plain small">
            {r.absences.map((a) => (
              <li key={`${a.src}-${a.dst}`}>
                {a.src}
                {ARROW}
                {a.dst}
              </li>
            ))}
          </ul>
        )}
      </div>
      {r.unassigned_modules > 0 && <p className="small muted">まとまりに入れていないモジュール {r.unassigned_modules}（比べていません）</p>}
    </div>
  );
}

function Pairs(p: { title: string; note: string; items: DepPair[]; kind: string; onSource: (file: string, line: number) => void }) {
  return (
    <div>
      <h4>
        {p.title} <span className={`badge ${p.kind}`}>{p.items.length}</span>
      </h4>
      <p className="small muted">{p.note}</p>
      {p.items.length === 0 ? (
        <p className="small">なし</p>
      ) : (
        <ul className="plain small">
          {p.items.map((x) => (
            <li key={`${x.src}-${x.dst}`}>
              <strong>
                {x.src}
                {ARROW}
                {x.dst}
              </strong>{" "}
              <span className="muted">つながり {x.edges}</span>
              {x.examples.length > 0 && (
                <span className="examples">
                  {x.examples.map((e) => (
                    <Loc key={`${e.file}:${e.line}:${e.dst}`} file={e.file} line={e.line} onOpen={p.onSource} />
                  ))}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

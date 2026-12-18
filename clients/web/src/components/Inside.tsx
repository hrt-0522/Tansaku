// 関数・クラスの中身（Issue #131、ADR 0048）。サーバーのプログラムが tree-sitter で取り出したものを出す。
// にぎやかにならないよう、関数の中身は畳んでおき、開いたときだけ出す。行番号を押すとその行へ飛ぶ。
import type { Inside, ScopeVar } from "../api";

type Go = (line: number) => void;

const KIND: Record<string, string> = {
  param: "引数",
  "*args": "引数（*）",
  "**kwargs": "引数（**）",
  assign: "代入",
  for: "for",
  with: "with",
  except: "except",
  import: "import",
  def: "中の関数",
  class: "中のクラス",
  walrus: ":=",
};

function Lines({ label, lines, onGo }: { label: string; lines: number[]; onGo: Go }) {
  if (lines.length === 0) return null;
  return (
    <span className="var-lines">
      <span className="muted">{label}</span>
      {lines.map((n) => (
        <button key={n} className="linklike mono" onClick={() => onGo(n)} title={`${n} 行へ`}>
          {n}
        </button>
      ))}
    </span>
  );
}

function VarRow({ v, onGo }: { v: ScopeVar; onGo: Go }) {
  const isParam = v.kind === "param" || v.kind.startsWith("*");
  return (
    <li className="var-row">
      <span className="var-head">
        <button className="linklike mono var-name" onClick={() => onGo(v.line)} title={`${v.line} 行へ`}>
          {v.kind === "*args" ? "*" : v.kind === "**kwargs" ? "**" : ""}
          {v.name}
        </button>
        {v.annotation && <span className="mono small var-type">{v.annotation}</span>}
        {v.default && <span className="mono small muted">= {v.default}</span>}
        {!isParam && <span className="pill small">{KIND[v.kind] ?? v.kind}</span>}
      </span>
      <span className="small var-where">
        {!isParam && <Lines label="入れる" lines={v.assigned} onGo={onGo} />}
        <Lines label="使う" lines={v.used} onGo={onGo} />
        {v.used.length === 0 && <span className="muted">この中では使っていない</span>}
      </span>
    </li>
  );
}

// 関数・メソッドの中身。既定で畳む。
export function FunctionInside({ d, onGo }: { d: Extract<Inside, { kind: "function" }>; onGo: Go }) {
  const python = d.node.file.endsWith(".py");
  const params = d.params.filter((p, i) => !(python && i === 0 && d.owner && p.kind === "param"));
  const self = d.owner ? (python ? d.params[0]?.name ?? "self" : "this") : null;
  const attrs = d.attrs.filter((a) => !a.method);
  const calls = d.attrs.filter((a) => a.method);
  return (
    <details className="inside">
      <summary>
        中身：引数 {params.length}・変数 {d.locals.length}
        {self && `・${self} の属性 ${attrs.length}`}
      </summary>
      <p className="small muted">行の番号を押すと、その行へ移ります。</p>
      <h4>引数 {params.length}</h4>
      {params.length === 0 ? (
        <p className="small muted">引数はありません。</p>
      ) : (
        <ul className="plain vars">
          {params.map((v) => (
            <VarRow key={v.name} v={v} onGo={onGo} />
          ))}
        </ul>
      )}
      <h4>中で作る変数 {d.locals.length}</h4>
      {d.locals.length === 0 ? (
        <p className="small muted">中で作る変数はありません。</p>
      ) : (
        <ul className="plain vars">
          {d.locals.map((v) => (
            <VarRow key={v.name} v={v} onGo={onGo} />
          ))}
        </ul>
      )}
      {self && (
        <>
          <h4>
            {self} の属性 {attrs.length}
          </h4>
          {attrs.length === 0 ? (
            <p className="small muted">{self} の属性は書きも読みもしません。</p>
          ) : (
            <ul className="plain vars">
              {attrs.map((a) => (
                <li key={a.name} className="var-row">
                  <span className="mono">
                    {self}.{a.name}
                  </span>
                  <span className="small var-where">
                    <Lines label="書く" lines={a.assigned} onGo={onGo} />
                    <Lines label="読む" lines={a.used} onGo={onGo} />
                  </span>
                </li>
              ))}
            </ul>
          )}
          {calls.length > 0 && (
            <p className="small muted">
              同じクラスのメソッドを呼ぶ：
              {calls.map((a) => (
                <span key={a.name} className="mono">
                  {" "}
                  {self}.{a.name}
                </span>
              ))}
              （呼ぶ先の一覧から定義へ移れます）
            </p>
          )}
        </>
      )}
      {d.returns.length > 0 && (
        <p className="small">
          <Lines label="return" lines={d.returns} onGo={onGo} />
        </p>
      )}
    </details>
  );
}

// クラスの中身。メソッドを開いた形で出し、属性は畳む。
export function ClassInside({ d, onGo }: { d: Extract<Inside, { kind: "class" }>; onGo: Go }) {
  return (
    <>
      <span className="small muted">いるクラス</span>
      <h3 className="mono">{d.node.name}</h3>
      {d.bases.length > 0 && <span className="mono small muted">継ぐもの：{d.bases.join(", ")}</span>}
      <section>
        <h4>メソッド {d.methods.length}</h4>
        <ul className="plain">
          {d.methods.map((m) => (
            <li key={m.id}>
              <button className="linklike mono small" onClick={() => onGo(m.line)}>
                {m.name}({m.params.join(", ")})
              </button>
            </li>
          ))}
        </ul>
      </section>
      <details className="inside">
        <summary>
          属性：クラスの属性 {d.class_vars.length}・self の属性 {d.attrs.length}
        </summary>
        <h4>クラスの属性 {d.class_vars.length}</h4>
        {d.class_vars.length === 0 ? (
          <p className="small muted">ありません。</p>
        ) : (
          <ul className="plain vars">
            {d.class_vars.map((v) => (
              <VarRow key={v.name} v={v} onGo={onGo} />
            ))}
          </ul>
        )}
        <h4>self の属性 {d.attrs.length}</h4>
        <p className="small muted">メソッドの中で self.○○ に値を入れているもの。どのメソッドで入れ、どこで読むか。</p>
        <ul className="plain vars">
          {d.attrs.map((a) => (
            <li key={a.name} className="var-row">
              <span className="var-head">
                <span className="mono">self.{a.name}</span>
                {a.annotation && <span className="mono small var-type">{a.annotation}</span>}
              </span>
              <span className="small var-where">
                <span className="var-lines">
                  <span className="muted">入れる</span>
                  {a.set_in.map((s) => (
                    <button key={s.line} className="linklike mono" onClick={() => onGo(s.line)} title={`${s.method} の ${s.line} 行`}>
                      {s.line}
                      <span className="muted">（{s.method}）</span>
                    </button>
                  ))}
                </span>
                <Lines label="読む" lines={a.used} onGo={onGo} />
              </span>
            </li>
          ))}
        </ul>
      </details>
    </>
  );
}

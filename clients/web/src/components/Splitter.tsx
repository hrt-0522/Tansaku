// ペインの仕切り。つかんで動かすか、矢印キーで幅を変える。幅は localStorage に覚えておく
import { useState, type KeyboardEvent, type PointerEvent } from "react";

const STEP = 16;
const store = (key: string) => `tansaku:pane:${key}`;

export function usePaneWidth(key: string, initial: number, min: number, max: number): [number, (w: number) => void] {
  const [w, setW] = useState(() => {
    const saved = Number(localStorage.getItem(store(key)));
    return saved >= min && saved <= max ? saved : initial;
  });
  const set = (next: number) => {
    const v = Math.round(Math.min(max, Math.max(min, next)));
    setW(v);
    localStorage.setItem(store(key), String(v));
  };
  return [w, set];
}

type Props = {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (w: number) => void;
  // 右のペインの仕切りは、右へ動かすと狭くなる
  reverse?: boolean;
  // 横向き（上下に動かして高さを変える）。既定は縦向き（左右に動かして幅を変える）。Issue #216
  orientation?: "vertical" | "horizontal";
};

export function Splitter({ label, value, min, max, onChange, reverse, orientation = "vertical" }: Props) {
  const sign = reverse ? -1 : 1;
  const across = orientation === "horizontal";
  const onKey = (e: KeyboardEvent) => {
    const [more, less] = across ? ["ArrowDown", "ArrowUp"] : ["ArrowRight", "ArrowLeft"];
    const keys: Record<string, number> = { [more]: value + STEP * sign, [less]: value - STEP * sign, Home: min, End: max };
    if (!(e.key in keys)) return;
    e.preventDefault();
    onChange(keys[e.key]);
  };
  const onDown = (e: PointerEvent) => {
    e.preventDefault();
    const at = (ev: { clientX: number; clientY: number }) => (across ? ev.clientY : ev.clientX);
    const x0 = at(e);
    const w0 = value;
    const move = (ev: globalThis.PointerEvent) => onChange(w0 + (at(ev) - x0) * sign);
    const up = () => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", up);
      document.body.classList.remove("resizing");
    };
    document.body.classList.add("resizing");
    addEventListener("pointermove", move);
    addEventListener("pointerup", up);
  };
  return (
    <div
      className={`splitter${across ? " splitter-h" : ""}`}
      role="separator"
      aria-orientation={orientation}
      title={across ? "ドラッグで高さを変えられます" : "ドラッグで幅を変えられます"}
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      onKeyDown={onKey}
      onPointerDown={onDown}
    >
      <span className="splitter-grip" aria-hidden="true" />
    </div>
  );
}

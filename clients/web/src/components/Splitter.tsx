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
};

export function Splitter({ label, value, min, max, onChange, reverse }: Props) {
  const sign = reverse ? -1 : 1;
  const onKey = (e: KeyboardEvent) => {
    const keys: Record<string, number> = { ArrowRight: value + STEP * sign, ArrowLeft: value - STEP * sign, Home: min, End: max };
    if (!(e.key in keys)) return;
    e.preventDefault();
    onChange(keys[e.key]);
  };
  const onDown = (e: PointerEvent) => {
    e.preventDefault();
    const x0 = e.clientX;
    const w0 = value;
    const move = (ev: globalThis.PointerEvent) => onChange(w0 + (ev.clientX - x0) * sign);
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
      className="splitter"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      onKeyDown={onKey}
      onPointerDown={onDown}
    />
  );
}

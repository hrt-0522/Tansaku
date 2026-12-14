// 右のチャットを開いて始めるか（Issue #161）。
// 一度選んだら、その選び方を守る。まだ選んでいなくて Claude とつながっていない（確かめられない）ときは、畳んで始める（真ん中を広く使う）。
import { useEffect, useState } from "react";
import { api } from "./api";

const KEY = "tansaku:chat";

export function useChatOpen(): [boolean, (open: boolean) => void] {
  const saved = localStorage.getItem(KEY);
  const [open, setOpen] = useState(saved !== "closed");
  useEffect(() => {
    if (saved !== null) return;
    let alive = true;
    api.llm().then(
      (s) => alive && !s.configured && setOpen(false),
      () => alive && setOpen(false),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const choose = (v: boolean) => {
    setOpen(v);
    localStorage.setItem(KEY, v ? "open" : "closed");
  };
  return [open, choose];
}

// 学んだ記録（ガイドの進み具合・答え・たどった道、ロードマップの読んだ印）を、サーバーに残す（Issue #115）。
// サーバーの裏の DuckDB が正本。前にブラウザ（localStorage）へ残した記録は、サーバーに無ければ一度だけ移して消す。
// 打つたびに送らないよう、変えてから少し待ってまとめて送る。送れないときは黙って捨てず、エラーを返す。
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

const WAIT_MS = 400;

function readLegacy<T>(legacyKey: string): T | undefined {
  try {
    const raw = localStorage.getItem(legacyKey);
    return raw === null ? undefined : (JSON.parse(raw) as T);
  } catch {
    return undefined;
  }
}

export function useProgress<T>(
  mapId: string,
  key: string,
  legacyKey: string,
  initial: T,
): [T, (v: T | ((prev: T) => T)) => void, string | null] {
  const [value, setValue] = useState<T>(() => readLegacy<T>(legacyKey) ?? initial);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(value);
  const dirty = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const send = useCallback(() => {
    timer.current = undefined;
    api.putProgress(mapId, key, latest.current).then(
      () => setError(null),
      () => setError("記録をサーバーに残せません。サーバーが動いているか確かめてください（この画面では使い続けられます）。"),
    );
  }, [mapId, key]);

  useEffect(() => {
    let alive = true;
    api.progress(mapId).then(
      (p) => {
        if (!alive) return;
        const legacy = readLegacy<T>(legacyKey);
        if (key in p.items) {
          if (!dirty.current) {
            latest.current = p.items[key] as T;
            setValue(p.items[key] as T);
          }
          if (legacy !== undefined) localStorage.removeItem(legacyKey);
        } else if (legacy !== undefined) {
          api.putProgress(mapId, key, legacy).then(
            () => localStorage.removeItem(legacyKey),
            () => setError("前の記録をサーバーへ移せませんでした。"),
          );
        }
      },
      () => alive && setError("記録をサーバーから読めません。"),
    );
    return () => {
      alive = false;
    };
  }, [mapId, key, legacyKey]);

  // 画面を離れるときは、待っている分をすぐ送る。
  useEffect(
    () => () => {
      if (timer.current) {
        clearTimeout(timer.current);
        send();
      }
    },
    [send],
  );

  const set = useCallback(
    (v: T | ((prev: T) => T)) => {
      const next = typeof v === "function" ? (v as (prev: T) => T)(latest.current) : v;
      latest.current = next;
      dirty.current = true;
      setValue(next);
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(send, WAIT_MS);
    },
    [send],
  );

  return [value, set, error];
}

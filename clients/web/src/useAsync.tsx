import { useEffect, useState } from "react";

export type Async<T> = { data?: T; error?: Error; loading: boolean };

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): Async<T> {
  const [state, setState] = useState<Async<T>>({ loading: true });
  useEffect(() => {
    let alive = true;
    setState({ loading: true });
    fn().then(
      (data) => alive && setState({ data, loading: false }),
      (error: Error) => alive && setState({ error, loading: false }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

export function Status<T>({ s, children }: { s: Async<T>; children: (d: T) => React.ReactNode }) {
  if (s.loading) return <p className="muted">読み込み中…</p>;
  if (s.error) return <p className="error">読めなかった：{s.error.message}</p>;
  return <>{children(s.data as T)}</>;
}

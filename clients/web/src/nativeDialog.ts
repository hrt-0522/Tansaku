// アプリ（Tansaku Desktop）の中で動くときだけ、アプリの選択の窓でフォルダを選ぶ（ADR 0056）。
// Tauri の withGlobalTauri が window.__TAURI__ を入れる。ブラウザでは null を返し、今の形を使う。

type TauriDialog = {
  open: (o: { directory: boolean; multiple: boolean; defaultPath?: string }) => Promise<string | string[] | null>;
};

export function nativeFolderPicker(): ((start: string | undefined) => Promise<string | null>) | null {
  const dialog = (window as { __TAURI__?: { dialog?: TauriDialog } }).__TAURI__?.dialog;
  if (!dialog) return null;
  return async (start) => {
    const got = await dialog.open({ directory: true, multiple: false, defaultPath: start });
    return typeof got === "string" ? got : null;
  };
}

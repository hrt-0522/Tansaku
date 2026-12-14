//! Tansaku Desktop（ADR 0056）：Engine を子として起こし、準備ができたら窓に画面を出す。
//! 終わるときは、自分で起こした Engine を止める。

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use engine_link::{
    data_dir_for, engine_args, parse_line, pid_alive, read_runfile, reusable, session_url,
    EngineEvent,
};
use tauri::{AppHandle, Manager, RunEvent, Url};

/// 自分で起こした Engine。
struct Engine(Mutex<Option<Child>>);

const READY_TIMEOUT: Duration = Duration::from_secs(60);
const STOP_WAIT: Duration = Duration::from_secs(5);

fn data_dir(app: &AppHandle) -> PathBuf {
    let home = app.path().home_dir().unwrap_or_else(|_| PathBuf::from("."));
    let app_data = app.path().app_data_dir().unwrap_or_else(|_| home.join(".tansaku"));
    data_dir_for(std::env::consts::OS, &home, &app_data)
}

/// Engine の実行ファイル：TANSAKU_ENGINE（開発用）か、アプリに入れたもの。
fn engine_program(app: &AppHandle) -> PathBuf {
    if let Some(p) = std::env::var_os("TANSAKU_ENGINE") {
        return PathBuf::from(p);
    }
    let res = app.path().resource_dir().unwrap_or_else(|_| PathBuf::from("."));
    res.join("engine").join("tansaku-engine")
}

/// 動いている Engine を使うか、起こして ready を待つ。窓に開く URL を返す。
fn start_engine(app: &AppHandle) -> Result<String, String> {
    let dir = data_dir(app);
    if let Some(info) = read_runfile(&dir) {
        if reusable(&info, pid_alive) {
            return Ok(session_url(info.port, &info.token));
        }
    }
    let program = engine_program(app);
    let mut child = Command::new(&program)
        .args(engine_args(&dir))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .map_err(|e| format!("起動できませんでした（{}）：{e}", program.display()))?;
    let stdout = child.stdout.take().ok_or("起動の知らせを読めませんでした")?;
    *app.state::<Engine>().0.lock().unwrap() = Some(child);

    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            if let Some(ev) = parse_line(&line) {
                let _ = tx.send(ev);
            }
        }
    });
    let deadline = Instant::now() + READY_TIMEOUT;
    loop {
        let left = deadline.saturating_duration_since(Instant::now());
        match rx.recv_timeout(left) {
            Ok(EngineEvent::Ready { port, token }) => return Ok(session_url(port, &token)),
            Ok(EngineEvent::AlreadyRunning { .. }) => {
                return Err("ほかの Tansaku が同じデータを使っています。そちらを閉じてから開き直してください".into())
            }
            Err(_) => return Err("準備が終わりませんでした。アプリを開き直してください".into()),
        }
    }
}

/// 自分で起こした Engine を止める：標準入力を閉じて待ち、止まらなければ切る。
fn stop_engine(app: &AppHandle) {
    let Some(mut child) = app.state::<Engine>().0.lock().unwrap().take() else {
        return;
    };
    drop(child.stdin.take());
    let deadline = Instant::now() + STOP_WAIT;
    while Instant::now() < deadline {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        thread::sleep(Duration::from_millis(100));
    }
    let _ = child.kill();
    let _ = child.wait();
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(Engine(Mutex::new(None)))
        .setup(|app| {
            let handle = app.handle().clone();
            thread::spawn(move || {
                let Some(window) = handle.get_webview_window("main") else {
                    return;
                };
                match start_engine(&handle) {
                    Ok(url) => match Url::parse(&url) {
                        Ok(u) => {
                            let _ = window.navigate(u);
                        }
                        Err(e) => {
                            let _ = window.eval(format!("tansakuFailed({:?})", e.to_string()));
                        }
                    },
                    Err(msg) => {
                        let _ = window.eval(format!("tansakuFailed({msg:?})"));
                    }
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Tansaku Desktop を組み立てられませんでした");
    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            stop_engine(handle);
        }
    });
}

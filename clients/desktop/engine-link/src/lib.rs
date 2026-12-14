//! Tansaku Desktop と Engine のつなぎ方（ADR 0056、docs/design/clients/desktop.md）。
//!
//! Tauri に頼らないので、CI の Linux で単体テストを回せる。
//! - `engine.json` を読み、動いている Engine を使えるか決める
//! - Engine の標準出力の 1 行（ready など）を読む
//! - 起こすときの引数と、窓に開く URL を作る

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::time::Duration;

use serde::Deserialize;

/// 置き場の `engine.json` の中身。
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct RunInfo {
    pub pid: u32,
    pub port: u16,
    pub token: String,
    pub version: String,
}

/// Engine が標準出力に出す知らせ。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EngineEvent {
    Ready { port: u16, token: String },
    AlreadyRunning { port: u16 },
}

#[derive(Deserialize)]
struct RawEvent {
    event: String,
    port: Option<u16>,
    token: Option<String>,
}

/// 標準出力の 1 行を読む。知らせでない行は None。
pub fn parse_line(line: &str) -> Option<EngineEvent> {
    let raw: RawEvent = serde_json::from_str(line.trim()).ok()?;
    match raw.event.as_str() {
        "ready" => Some(EngineEvent::Ready {
            port: raw.port?,
            token: raw.token?,
        }),
        "already_running" => Some(EngineEvent::AlreadyRunning { port: raw.port? }),
        _ => None,
    }
}

pub fn read_runfile(data_dir: &Path) -> Option<RunInfo> {
    let text = std::fs::read_to_string(data_dir.join("engine.json")).ok()?;
    serde_json::from_str(&text).ok()
}

/// 動いている Engine を使えるか：プロセスが動いていて、合い言葉で `/api/health` に 200 で答える。
pub fn reusable(info: &RunInfo, alive: impl Fn(u32) -> bool) -> bool {
    alive(info.pid) && health_ok(info.port, &info.token)
}

/// `GET /api/health` に合い言葉付きで 200 が返るか。
pub fn health_ok(port: u16, token: &str) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut s) = TcpStream::connect_timeout(&addr, Duration::from_secs(2)) else {
        return false;
    };
    let _ = s.set_read_timeout(Some(Duration::from_secs(3)));
    let req = format!(
        "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\nConnection: close\r\n\r\n"
    );
    if s.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut head = [0u8; 16];
    let mut got = 0;
    while got < head.len() {
        match s.read(&mut head[got..]) {
            Ok(0) | Err(_) => break,
            Ok(n) => got += n,
        }
    }
    let line = String::from_utf8_lossy(&head[..got]);
    line.starts_with("HTTP/1.1 200") || line.starts_with("HTTP/1.0 200")
}

/// 窓が最初に開く URL：合い言葉をクッキーにしてもらう。
pub fn session_url(port: u16, token: &str) -> String {
    format!("http://127.0.0.1:{port}/session?token={}", encode(token))
}

fn encode(s: &str) -> String {
    s.bytes()
        .map(|b| match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                (b as char).to_string()
            }
            _ => format!("%{b:02X}"),
        })
        .collect()
}

/// Engine を起こすときの引数。
pub fn engine_args(data_dir: &Path) -> Vec<String> {
    vec![
        "engine".into(),
        "--data-dir".into(),
        data_dir.to_string_lossy().into_owned(),
        "--watch-stdin".into(),
    ]
}

/// データの置き場：Mac は `~/Library/Application Support/Tansaku`、ほかは OS のアプリの置き場。
pub fn data_dir_for(os: &str, home: &Path, app_data: &Path) -> PathBuf {
    if os == "macos" {
        home.join("Library")
            .join("Application Support")
            .join("Tansaku")
    } else {
        app_data.to_path_buf()
    }
}

/// そのプロセスが動いているか（Unix はシグナル 0 で確かめる）。
#[cfg(unix)]
pub fn pid_alive(pid: u32) -> bool {
    std::process::Command::new("kill")
        .args(["-0", &pid.to_string()])
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

#[cfg(not(unix))]
pub fn pid_alive(_pid: u32) -> bool {
    true
}

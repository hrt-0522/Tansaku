//! Engine とのつなぎ方の単体テスト（ADR 0056、docs/design/clients/desktop.md）。

use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::PathBuf;
use std::thread;

use engine_link::{
    data_dir_for, engine_args, parse_line, read_runfile, reusable, session_url, EngineEvent,
    RunInfo,
};

fn tmp(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("engine-link-{}-{}", name, std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

#[test]
fn ready_の行を読む() {
    let ev = parse_line(r#"{"event": "ready", "port": 51234, "token": "abc", "version": "0.0.1"}"#);
    assert_eq!(
        ev,
        Some(EngineEvent::Ready {
            port: 51234,
            token: "abc".into()
        })
    );
}

#[test]
fn already_running_の行を読む() {
    let ev = parse_line(r#"{"event": "already_running", "port": 5, "pid": 9}"#);
    assert_eq!(ev, Some(EngineEvent::AlreadyRunning { port: 5 }));
}

#[test]
fn ほかの行は無視する() {
    assert_eq!(parse_line("INFO: started"), None);
    assert_eq!(parse_line(r#"{"event": "other"}"#), None);
}

#[test]
fn engine_json_を読む() {
    let d = tmp("read");
    std::fs::write(
        d.join("engine.json"),
        r#"{"pid": 1, "port": 2, "token": "t", "version": "0.0.1", "started_at": "x"}"#,
    )
    .unwrap();
    assert_eq!(
        read_runfile(&d),
        Some(RunInfo {
            pid: 1,
            port: 2,
            token: "t".into(),
            version: "0.0.1".into()
        })
    );
}

#[test]
fn engine_json_が無いか壊れていれば_none() {
    let d = tmp("none");
    assert_eq!(read_runfile(&d), None);
    std::fs::write(d.join("engine.json"), "{").unwrap();
    assert_eq!(read_runfile(&d), None);
}

#[test]
fn 合い言葉付きの_url() {
    assert_eq!(
        session_url(51234, "a b"),
        "http://127.0.0.1:51234/session?token=a%20b"
    );
}

#[test]
fn engine_の起こし方() {
    let args = engine_args(&PathBuf::from(
        "/Users/u/Library/Application Support/Tansaku",
    ));
    assert_eq!(
        args,
        vec![
            "engine".to_string(),
            "--data-dir".into(),
            "/Users/u/Library/Application Support/Tansaku".into(),
            "--watch-stdin".into(),
        ]
    );
}

#[test]
fn mac_の置き場() {
    assert_eq!(
        data_dir_for("macos", &PathBuf::from("/Users/u"), &PathBuf::from("/x")),
        PathBuf::from("/Users/u/Library/Application Support/Tansaku")
    );
    assert_eq!(
        data_dir_for(
            "linux",
            &PathBuf::from("/home/u"),
            &PathBuf::from("/home/u/.local/share/dev.tansaku")
        ),
        PathBuf::from("/home/u/.local/share/dev.tansaku")
    );
}

/// 1 回だけ答える小さな HTTP のサーバー。受けた要求を返す。
fn one_shot(status: &'static str) -> (u16, thread::JoinHandle<String>) {
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = l.local_addr().unwrap().port();
    let h = thread::spawn(move || {
        let (mut s, _) = l.accept().unwrap();
        let mut buf = [0u8; 2048];
        let n = s.read(&mut buf).unwrap();
        let body = r#"{"status":"ok"}"#;
        write!(
            s,
            "HTTP/1.1 {status}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        )
        .unwrap();
        String::from_utf8_lossy(&buf[..n]).to_string()
    });
    (port, h)
}

#[test]
fn 合い言葉で_health_に答えれば使える() {
    let (port, h) = one_shot("200 OK");
    let info = RunInfo {
        pid: 1,
        port,
        token: "tok".into(),
        version: "0.0.1".into(),
    };
    assert!(reusable(&info, |_| true));
    let req = h.join().unwrap();
    assert!(req.starts_with("GET /api/health HTTP/1.1"));
    assert!(req.contains("Authorization: Bearer tok"));
    assert!(req.contains(&format!("Host: 127.0.0.1:{port}")));
}

#[test]
fn health_が_401_なら使わない() {
    let (port, h) = one_shot("401 Unauthorized");
    let info = RunInfo {
        pid: 1,
        port,
        token: "tok".into(),
        version: "0.0.1".into(),
    };
    assert!(!reusable(&info, |_| true));
    h.join().unwrap();
}

#[test]
fn プロセスが止まっていれば使わない() {
    let info = RunInfo {
        pid: 1,
        port: 1,
        token: "t".into(),
        version: "0".into(),
    };
    assert!(!reusable(&info, |_| false));
}

#[test]
fn つながらなければ使わない() {
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = l.local_addr().unwrap().port();
    drop(l);
    let info = RunInfo {
        pid: 1,
        port,
        token: "t".into(),
        version: "0".into(),
    };
    assert!(!reusable(&info, |_| true));
}

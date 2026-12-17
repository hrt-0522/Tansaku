//! Engine とのつなぎ方の単体テスト（ADR 0056、docs/design/clients/desktop.md）。

use std::io::{self, BufReader, Read, Write};
use std::net::TcpListener;
use std::path::PathBuf;
use std::thread;
use std::time::Duration;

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

fn read_headers(reader: impl Read) -> io::Result<String> {
    let mut buf = [0u8; 2048];
    let mut reader = BufReader::new(reader.take(buf.len() as u64));
    for end in 1..=buf.len() {
        reader.read_exact(&mut buf[end - 1..end])?;
        if buf[..end].ends_with(b"\r\n\r\n") {
            return Ok(String::from_utf8_lossy(&buf[..end]).into_owned());
        }
    }
    Err(io::Error::new(
        io::ErrorKind::InvalidData,
        "要求ヘッダが長すぎます",
    ))
}

#[test]
fn ヘッダと終端が分割されても最後まで読む() {
    let first = "GET /api/health HTTP/1.1\r\nAuthor";
    let second = "ization: Bearer tok\r\n\r";
    let input = first.as_bytes().chain(second.as_bytes()).chain(&b"\n"[..]);
    assert_eq!(read_headers(input).unwrap(), format!("{first}{second}\n"));
}

#[test]
fn ヘッダ途中の切断は失敗する() {
    let input = "GET /api/health HTTP/1.1\r\n";
    assert_eq!(
        read_headers(input.as_bytes()).unwrap_err().kind(),
        io::ErrorKind::UnexpectedEof
    );
}

#[test]
fn 終端のない要求は上限で失敗する() {
    assert_eq!(
        read_headers(&[b'x'; 2049][..]).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );
}

/// 1 回だけ答える小さな HTTP のサーバー。受けた要求を返す。
fn one_shot(status: &'static str) -> (u16, thread::JoinHandle<String>) {
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = l.local_addr().unwrap().port();
    let h = thread::spawn(move || {
        let (mut s, _) = l.accept().unwrap();
        s.set_read_timeout(Some(Duration::from_secs(3))).unwrap();
        let request = read_headers(&mut s).unwrap();
        let body = r#"{"status":"ok"}"#;
        // クライアントは先頭 16 バイトで判定して閉じるので、応答をまとめて送る。
        let response = format!(
            "HTTP/1.1 {status}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        );
        s.write_all(response.as_bytes()).unwrap();
        request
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
    let usable = reusable(&info, |_| true);
    let req = h.join().unwrap();
    assert!(usable);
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
    let usable = reusable(&info, |_| true);
    let req = h.join().unwrap();
    assert!(!usable);
    assert!(req.starts_with("GET /api/health HTTP/1.1"));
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

//! Silent background Python backend supervisor for Tauri v2.
//!
//! Spawns `nova_launcher.py --role backend` with `CREATE_NO_WINDOW` (zero visible
//! CMD/PowerShell windows), passes an ephemeral CSPRNG `NOVA_IPC_TOKEN`, polls
//! `/health`, performs bounded crash recovery, and shuts down gracefully.

use serde::Serialize;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use std::thread;
use std::time::{Duration, Instant};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Debug, Clone, Serialize)]
pub struct BackendStatus {
    pub running: bool,
    pub healthy: bool,
    pub status: String,
    pub port: u16,
    pub restarts: u32,
    pub last_error: Option<String>,
}

struct BackendInner {
    child: Option<Child>,
    status: String,
    healthy: bool,
    restarts: u32,
    last_error: Option<String>,
    port: u16,
    ipc_token: String,
}

pub struct BackendSupervisor {
    inner: Arc<Mutex<BackendInner>>,
    stopping: Arc<AtomicBool>,
}

fn generate_ipc_token() -> String {
    let mut bytes = [0u8; 32];
    #[cfg(windows)]
    {
        use windows_sys::Win32::Security::Cryptography::{
            BCryptGenRandom, BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        };
        unsafe {
            let _ = BCryptGenRandom(
                std::ptr::null_mut(),
                bytes.as_mut_ptr(),
                bytes.len() as u32,
                BCRYPT_USE_SYSTEM_PREFERRED_RNG,
            );
        }
    }
    #[cfg(not(windows))]
    {
        use std::time::{SystemTime, UNIX_EPOCH};
        let seed = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        for (i, b) in bytes.iter_mut().enumerate() {
            *b = ((seed >> ((i % 16) * 8)) as u8).wrapping_add(i as u8);
        }
    }
    bytes.iter().map(|b| format!("{:02x}", b)).collect()
}

fn probe_health(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(600)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(600)));
    let req = format!(
        "GET /health HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n",
        port
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 1024];
    match stream.read(&mut buf) {
        Ok(n) if n > 0 => {
            let text = String::from_utf8_lossy(&buf[..n]);
            (text.starts_with("HTTP/1.1 200") || text.starts_with("HTTP/1.0 200"))
                && (text.contains("\"agentStatus\"") || text.contains("\"livekitConfigured\"") || text.contains("\"hasLiveKit\""))
        }
        _ => false,
    }
}

fn locate_launcher_script() -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("nova_launcher.py"));
            candidates.push(dir.join("resources").join("nova_launcher.py"));
            candidates.push(dir.join("..").join("nova_launcher.py"));
            candidates.push(dir.join("..").join("..").join("nova_launcher.py"));
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd.join("nova_launcher.py"));
        candidates.push(cwd.join("nova_ui").join("nova_launcher.py"));
    }
    candidates.into_iter().find(|p| p.is_file())
}

fn locate_python_exe(script: &PathBuf) -> String {
    let mut cands: Vec<PathBuf> = Vec::new();
    if let Some(p1) = script.parent() {
        cands.push(p1.join(".venv").join("Scripts").join("pythonw.exe"));
        cands.push(p1.join(".venv").join("Scripts").join("python.exe"));
        if let Some(p2) = p1.parent() {
            cands.push(p2.join(".venv").join("Scripts").join("pythonw.exe"));
            cands.push(p2.join(".venv").join("Scripts").join("python.exe"));
        }
    }
    for c in cands {
        if c.is_file() {
            return c.to_string_lossy().to_string();
        }
    }
    if cfg!(windows) {
        "pythonw".to_string()
    } else {
        "python3".to_string()
    }
}

fn locate_bundled_backend_exe() -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("backend").join("NovaBackend.exe"));
            candidates.push(dir.join("NovaBackend.exe"));
            candidates.push(dir.join("resources").join("NovaBackend.exe"));
        }
    }
    candidates.into_iter().find(|p| p.is_file())
}

fn spawn_backend_child(port: u16, ipc_token: &str) -> Result<Child, String> {
    let (mut cmd, label) = if let Some(backend_exe) = locate_bundled_backend_exe() {
        let mut c = Command::new(&backend_exe);
        if let Some(dir) = backend_exe.parent() {
            c.current_dir(dir);
        }
        (c, backend_exe.to_string_lossy().to_string())
    } else {
        let script =
            locate_launcher_script().ok_or_else(|| "NovaBackend.exe and nova_launcher.py not found".to_string())?;
        let python = locate_python_exe(&script);
        let mut c = Command::new(&python);
        c.arg(&script);
        if let Some(dir) = script.parent() {
            c.current_dir(dir);
        }
        (c, python)
    };
    cmd.arg("--role")
        .arg("backend")
        .env("HOST", "127.0.0.1")
        .env("PORT", port.to_string())
        .env("NO_BROWSER", "1")
        .env("NOVA_IPC_TOKEN", ipc_token)
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd.spawn()
        .map_err(|e| format!("failed to spawn silent backend ({}): {}", label, e))
}

fn terminate_child(child: &mut Child) {
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(b"QUIT\n");
        let _ = stdin.flush();
    }
    let deadline = Instant::now() + Duration::from_secs(3);
    while Instant::now() < deadline {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        thread::sleep(Duration::from_millis(120));
    }
    let _ = child.kill();
    let _ = child.wait();
}

impl BackendSupervisor {
    pub fn start(port: u16) -> Arc<Self> {
        let sup = Arc::new(Self {
            inner: Arc::new(Mutex::new(BackendInner {
                child: None,
                status: "starting".to_string(),
                healthy: false,
                restarts: 0,
                last_error: None,
                port,
                ipc_token: generate_ipc_token(),
            })),
            stopping: Arc::new(AtomicBool::new(false)),
        });

        let inner = sup.inner.clone();
        let stopping = sup.stopping.clone();
        thread::spawn(move || {
            let mut healthy_since: Option<Instant> = None;
            loop {
                if stopping.load(Ordering::SeqCst) {
                    break;
                }
                let healthy = probe_health(port);
                let mut need_spawn = false;
                let mut backoff_ms = 0u64;
                {
                    let mut guard = inner.lock().unwrap_or_else(|e| e.into_inner());
                    guard.healthy = healthy;
                    if healthy {
                        guard.status = "healthy".to_string();
                        if healthy_since.is_none() {
                            healthy_since = Some(Instant::now());
                        } else if guard.restarts > 0
                            && healthy_since.unwrap().elapsed() >= Duration::from_secs(60)
                        {
                            guard.restarts = 0;
                        }
                    } else {
                        healthy_since = None;
                        let exited = match guard.child.as_mut() {
                            Some(c) => match c.try_wait() {
                                Ok(Some(st)) => {
                                    guard.last_error = Some(format!("backend exited: {}", st));
                                    guard.child = None;
                                    true
                                }
                                Ok(None) => false,
                                Err(_) => false,
                            },
                            None => true,
                        };
                        if exited {
                            if guard.restarts < 5 {
                                need_spawn = true;
                                backoff_ms = if guard.restarts == 0 {
                                    0
                                } else {
                                    (guard.restarts as u64).min(5) * 1500
                                };
                                guard.restarts += 1;
                                guard.status = "restarting".to_string();
                            } else {
                                guard.status = "error".to_string();
                            }
                        } else {
                            guard.status = "starting".to_string();
                        }
                    }
                }
                if need_spawn {
                    if backoff_ms > 0 {
                        thread::sleep(Duration::from_millis(backoff_ms));
                    }
                    if stopping.load(Ordering::SeqCst) {
                        break;
                    }
                    let token_opt = {
                        let guard = inner.lock().unwrap_or_else(|e| e.into_inner());
                        if guard.child.is_some() {
                            None
                        } else {
                            Some(guard.ipc_token.clone())
                        }
                    };
                    if let Some(token) = token_opt {
                        match spawn_backend_child(port, &token) {
                            Ok(child) => {
                                let mut guard = inner.lock().unwrap_or_else(|e| e.into_inner());
                                if guard.child.is_none() {
                                    guard.child = Some(child);
                                    guard.status = "starting".to_string();
                                    guard.last_error = None;
                                } else {
                                    let mut extra = child;
                                    terminate_child(&mut extra);
                                }
                            }
                            Err(err) => {
                                let mut guard = inner.lock().unwrap_or_else(|e| e.into_inner());
                                guard.status = "error".to_string();
                                guard.last_error = Some(err);
                            }
                        }
                    }
                }
                thread::sleep(Duration::from_secs(2));
            }
        });
        sup
    }

    pub fn ipc_token(&self) -> String {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).ipc_token.clone()
    }

    pub fn port(&self) -> u16 {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).port
    }

    pub fn status(&self) -> BackendStatus {
        let mut guard = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        let running = match guard.child.as_mut() {
            Some(c) => matches!(c.try_wait(), Ok(None)),
            None => guard.healthy,
        };
        BackendStatus {
            running,
            healthy: guard.healthy,
            status: guard.status.clone(),
            port: guard.port,
            restarts: guard.restarts,
            last_error: guard.last_error.clone(),
        }
    }

    pub fn restart(&self) -> BackendStatus {
        let old_child = {
            let mut guard = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            guard.restarts = 0;
            guard.healthy = false;
            guard.last_error = None;
            guard.status = "restarting".to_string();
            guard.ipc_token = generate_ipc_token();
            guard.child.take()
        };
        if let Some(mut c) = old_child {
            terminate_child(&mut c);
        }
        let (port, token) = {
            let guard = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            (guard.port, guard.ipc_token.clone())
        };
        let spawned = spawn_backend_child(port, &token);
        let mut guard = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        match spawned {
            Ok(child) => {
                guard.child = Some(child);
                guard.status = "starting".to_string();
            }
            Err(err) => {
                guard.status = "error".to_string();
                guard.last_error = Some(err);
            }
        }
        BackendStatus {
            running: guard.child.is_some(),
            healthy: false,
            status: guard.status.clone(),
            port: guard.port,
            restarts: guard.restarts,
            last_error: guard.last_error.clone(),
        }
    }

    pub fn shutdown(&self) {
        self.stopping.store(true, Ordering::SeqCst);
        let old_child = {
            let mut guard = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            guard.status = "stopped".to_string();
            guard.healthy = false;
            guard.child.take()
        };
        if let Some(mut c) = old_child {
            terminate_child(&mut c);
        }
    }
}

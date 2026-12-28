use std::sync::{
    atomic::{AtomicBool, AtomicU8, Ordering},
    Arc,
};

#[derive(Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum WidgetState {
    Idle = 0,
    Hearing = 1,
    Thinking = 2,
    Speaking = 3,
    Paused = 4,
}

impl WidgetState {
    pub fn from_str(s: &str) -> Self {
        match s {
            "hearing" | "follow" | "listening" => Self::Hearing,
            "thinking" => Self::Thinking,
            "speaking" => Self::Speaking,
            "paused" => Self::Paused,
            _ => Self::Idle,
        }
    }
}

pub struct OrbWidgetHandle {
    visible: Arc<AtomicBool>,
    state: Arc<AtomicU8>,
    accent_rgb: Arc<AtomicU8>, // theme index 0..6
}

impl OrbWidgetHandle {
    pub fn set_visible(&self, vis: bool) {
        self.visible.store(vis, Ordering::Relaxed);
    }

    pub fn is_visible(&self) -> bool {
        self.visible.load(Ordering::Relaxed)
    }

    pub fn set_state(&self, st: WidgetState) {
        self.state.store(st as u8, Ordering::Relaxed);
    }

    pub fn set_theme(&self, theme: &str) {
        let idx = match theme {
            "neon" => 1,
            "arc" => 2,
            "crimson" => 3,
            "gold" => 4,
            "emerald" => 5,
            "violet" => 6,
            _ => 0,
        };
        self.accent_rgb.store(idx, Ordering::Relaxed);
    }
}

#[cfg(windows)]
pub fn spawn_orb_widget<F>(on_open_ultron: F) -> OrbWidgetHandle
where
    F: Fn() + Send + Sync + 'static,
{
    use std::time::{Duration, Instant};
    use windows_sys::Win32::Foundation::{COLORREF, HWND, LPARAM, LRESULT, POINT, SIZE, WPARAM};
    use windows_sys::Win32::Graphics::Gdi::{
        CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, GetDC, ReleaseDC,
        SelectObject, AC_SRC_ALPHA, AC_SRC_OVER, BI_RGB, BITMAPINFO, BITMAPINFOHEADER,
        BLENDFUNCTION, DIB_RGB_COLORS,
    };
    use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
    use windows_sys::Win32::UI::HiDpi::GetDpiForSystem;
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::ReleaseCapture;
    use windows_sys::Win32::UI::WindowsAndMessaging::*;

    let visible = Arc::new(AtomicBool::new(true));
    let state = Arc::new(AtomicU8::new(WidgetState::Idle as u8));
    let accent_rgb = Arc::new(AtomicU8::new(0));

    let vis_clone = visible.clone();
    let st_clone = state.clone();
    let acc_clone = accent_rgb.clone();
    let cb = Arc::new(on_open_ultron);

    std::thread::spawn(move || unsafe {
        static mut OPEN_CB: Option<Arc<dyn Fn() + Send + Sync>> = None;
        static mut VIS_REF: Option<Arc<AtomicBool>> = None;
        OPEN_CB = Some(cb.clone());
        VIS_REF = Some(vis_clone.clone());

        unsafe extern "system" fn wnd_proc(
            hwnd: HWND,
            msg: u32,
            wparam: WPARAM,
            lparam: LPARAM,
        ) -> LRESULT {
            match msg {
                WM_LBUTTONDBLCLK => {
                    if let Some(ref f) = OPEN_CB {
                        f();
                    }
                    0
                }
                WM_LBUTTONDOWN => {
                    ReleaseCapture();
                    SendMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION as WPARAM, 0);
                    0
                }
                WM_RBUTTONUP => {
                    let menu = CreatePopupMenu();
                    let open_txt: Vec<u16> = "Open Nova\0".encode_utf16().collect();
                    let hide_txt: Vec<u16> = "Hide this widget\0".encode_utf16().collect();
                    AppendMenuW(menu, MF_STRING, 1001, open_txt.as_ptr());
                    AppendMenuW(menu, MF_STRING, 1002, hide_txt.as_ptr());
                    let mut pt: POINT = std::mem::zeroed();
                    GetCursorPos(&mut pt);
                    SetForegroundWindow(hwnd);
                    let cmd = TrackPopupMenu(
                        menu,
                        TPM_RETURNCMD | TPM_NONOTIFY,
                        pt.x,
                        pt.y,
                        0,
                        hwnd,
                        std::ptr::null(),
                    );
                    DestroyMenu(menu);
                    if cmd == 1001 {
                        if let Some(ref f) = OPEN_CB {
                            f();
                        }
                    } else if cmd == 1002 {
                        if let Some(ref v) = VIS_REF {
                            v.store(false, Ordering::Relaxed);
                        }
                        ShowWindow(hwnd, SW_HIDE);
                    }
                    0
                }
                _ => DefWindowProcW(hwnd, msg, wparam, lparam),
            }
        }

        let hinst = GetModuleHandleW(std::ptr::null());
        let cls_name: Vec<u16> = "NovaUltronOrbWidget\0".encode_utf16().collect();
        let wc = WNDCLASSEXW {
            cbSize: std::mem::size_of::<WNDCLASSEXW>() as u32,
            style: CS_DBLCLKS,
            lpfnWndProc: Some(wnd_proc),
            cbClsExtra: 0,
            cbWndExtra: 0,
            hInstance: hinst,
            hIcon: std::ptr::null_mut(),
            hCursor: LoadCursorW(std::ptr::null_mut(), IDC_HAND),
            hbrBackground: std::ptr::null_mut(),
            lpszMenuName: std::ptr::null(),
            lpszClassName: cls_name.as_ptr(),
            hIconSm: std::ptr::null_mut(),
        };
        RegisterClassExW(&wc);

        let dpi = GetDpiForSystem().max(96) as f32 / 96.0;
        let size_px = (96.0 * dpi).round() as i32;
        let sw = GetSystemMetrics(SM_CXSCREEN);
        let sh = GetSystemMetrics(SM_CYSCREEN);
        let x0 = sw - size_px - (24.0 * dpi).round() as i32;
        let y0 = sh - size_px - (64.0 * dpi).round() as i32;

        let hwnd = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
            cls_name.as_ptr(),
            cls_name.as_ptr(),
            WS_POPUP,
            x0,
            y0,
            size_px,
            size_px,
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            hinst,
            std::ptr::null(),
        );
        if hwnd.is_null() {
            return;
        }
        ShowWindow(hwnd, SW_SHOWNOACTIVATE);

        let screen_dc = GetDC(std::ptr::null_mut());
        let mem_dc = CreateCompatibleDC(screen_dc);
        let bmi = BITMAPINFO {
            bmiHeader: BITMAPINFOHEADER {
                biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: size_px,
                biHeight: -size_px,
                biPlanes: 1,
                biBitCount: 32,
                biCompression: BI_RGB,
                biSizeImage: 0,
                biXPelsPerMeter: 0,
                biYPelsPerMeter: 0,
                biClrUsed: 0,
                biClrImportant: 0,
            },
            bmiColors: [std::mem::zeroed(); 1],
        };
        let mut bits_ptr: *mut std::ffi::c_void = std::ptr::null_mut();
        let hbmp = CreateDIBSection(mem_dc, &bmi, DIB_RGB_COLORS, &mut bits_ptr, std::ptr::null_mut(), 0);
        let old_bmp = SelectObject(mem_dc, hbmp);

        let start = Instant::now();
        let themes: [(u8, u8, u8); 7] = [
            (255, 42, 31),   // ultron
            (47, 155, 255),  // neon
            (62, 230, 255),  // arc
            (255, 77, 94),   // crimson
            (255, 194, 71),  // gold
            (61, 255, 168),  // emerald
            (179, 136, 255), // violet
        ];

        loop {
            let mut msg_win: MSG = std::mem::zeroed();
            while PeekMessageW(&mut msg_win, std::ptr::null_mut(), 0, 0, PM_REMOVE) != 0 {
                TranslateMessage(&msg_win);
                DispatchMessageW(&msg_win);
            }

            if !vis_clone.load(Ordering::Relaxed) {
                ShowWindow(hwnd, SW_HIDE);
                std::thread::sleep(Duration::from_millis(120));
                continue;
            }
            ShowWindow(hwnd, SW_SHOWNOACTIVATE);

            if !bits_ptr.is_null() {
                let buf = std::slice::from_raw_parts_mut(
                    bits_ptr as *mut u32,
                    (size_px * size_px) as usize,
                );
                let t = start.elapsed().as_secs_f32();
                let st = st_clone.load(Ordering::Relaxed);
                let (ar, ag, ab) = themes[(acc_clone.load(Ordering::Relaxed) as usize).min(6)];
                let pulse_spd = match st {
                    2 => 6.0,
                    3 => 4.5,
                    1 => 3.2,
                    4 => 0.6,
                    _ => 1.6,
                };
                let pulse = 0.5 + 0.5 * (t * pulse_spd).sin();
                let half = size_px as f32 * 0.5;

                for py in 0..size_px {
                    for px in 0..size_px {
                        let dx = (px as f32 + 0.5 - half) / half;
                        let dy = (py as f32 + 0.5 - half) / half;
                        let r = (dx * dx + dy * dy).sqrt();
                        if r > 0.96 {
                            buf[(py * size_px + px) as usize] = 0;
                            continue;
                        }
                        let ang = dy.atan2(dx);
                        let ring = (-((r - (0.68 + 0.05 * pulse)) * 12.0).powi(2)).exp()
                            * (0.55 + 0.45 * (ang * 3.0 + t * pulse_spd).sin());
                        let core = (-((r * 2.2).powi(2))).exp() * (0.45 + 0.55 * pulse);
                        let bg_disc = if r < 0.84 { 0.82 } else { 0.0 };
                        let a = ((bg_disc + ring * 0.9 + core * 0.8).clamp(0.0, 1.0) * 255.0) as u32;

                        let rf = (12.0 * bg_disc + ar as f32 * (ring + core * 0.85) + 255.0 * core * 0.35).clamp(0.0, 255.0) as u32;
                        let gf = (4.0 * bg_disc + ag as f32 * (ring + core * 0.85) + 240.0 * core * 0.35).clamp(0.0, 255.0) as u32;
                        let bf = (6.0 * bg_disc + ab as f32 * (ring + core * 0.85) + 235.0 * core * 0.35).clamp(0.0, 255.0) as u32;

                        // Premultiplied ARGB
                        let pr = (rf * a) / 255;
                        let pg = (gf * a) / 255;
                        let pb = (bf * a) / 255;
                        buf[(py * size_px + px) as usize] = (a << 24) | (pr << 16) | (pg << 8) | pb;
                    }
                }

                let dst_size = SIZE { cx: size_px, cy: size_px };
                let src_pt = POINT { x: 0, y: 0 };
                let blend = BLENDFUNCTION {
                    BlendOp: AC_SRC_OVER as u8,
                    BlendFlags: 0,
                    SourceConstantAlpha: 255,
                    AlphaFormat: AC_SRC_ALPHA as u8,
                };
                UpdateLayeredWindow(
                    hwnd,
                    screen_dc,
                    std::ptr::null(),
                    &dst_size,
                    mem_dc,
                    &src_pt,
                    0 as COLORREF,
                    &blend,
                    ULW_ALPHA,
                );
            }

            std::thread::sleep(Duration::from_millis(33));
        }

        #[allow(unreachable_code)]
        {
            SelectObject(mem_dc, old_bmp);
            DeleteObject(hbmp);
            DeleteDC(mem_dc);
            ReleaseDC(std::ptr::null_mut(), screen_dc);
        }
    });

    OrbWidgetHandle {
        visible,
        state,
        accent_rgb,
    }
}

#[cfg(not(windows))]
pub fn spawn_orb_widget<F>(_on_open_ultron: F) -> OrbWidgetHandle
where
    F: Fn() + Send + Sync + 'static,
{
    OrbWidgetHandle {
        visible: Arc::new(AtomicBool::new(false)),
        state: Arc::new(AtomicU8::new(0)),
        accent_rgb: Arc::new(AtomicU8::new(0)),
    }
}

use std::sync::{Arc, Mutex};

#[derive(Clone, Debug)]
pub struct PilotPillData {
    pub visible: bool,
    pub state: String, // "ready" | "busy" | "done" | "halt"
    pub step: u32,
    pub status: String,
    pub elapsed_s: f32,
}

impl Default for PilotPillData {
    fn default() -> Self {
        Self {
            visible: false,
            state: "ready".to_string(),
            step: 1,
            status: "ready".to_string(),
            elapsed_s: 0.0,
        }
    }
}

pub struct PilotPillHandle {
    data: Arc<Mutex<PilotPillData>>,
}

impl PilotPillHandle {
    pub fn update(&self, patch: PilotPillData) {
        if let Ok(mut guard) = self.data.lock() {
            *guard = patch;
        }
    }
}

#[cfg(windows)]
pub fn spawn_pilot_pill<F>(on_double_esc: F) -> PilotPillHandle
where
    F: Fn() + Send + Sync + 'static,
{
    use std::time::{Duration, Instant};
    use windows_sys::Win32::Foundation::{COLORREF, HWND, LPARAM, LRESULT, POINT, RECT, SIZE, WPARAM};
    use windows_sys::Win32::Graphics::Gdi::{
        CreateCompatibleDC, CreateDIBSection, CreateFontW, DeleteDC, DeleteObject, DrawTextW,
        GetDC, ReleaseDC, SelectObject, SetBkMode, SetTextColor, AC_SRC_ALPHA, AC_SRC_OVER,
        BI_RGB, BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION, DIB_RGB_COLORS, DT_LEFT,
        DT_SINGLELINE, DT_VCENTER, TRANSPARENT,
    };
    use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
    use windows_sys::Win32::UI::HiDpi::GetDpiForSystem;
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::VK_ESCAPE;
    use windows_sys::Win32::UI::WindowsAndMessaging::*;

    let data = Arc::new(Mutex::new(PilotPillData::default()));
    let data_clone = data.clone();
    let esc_cb = Arc::new(on_double_esc);

    // Global WH_KEYBOARD_LL hook for Esc x2 abort
    std::thread::spawn(move || unsafe {
        static mut LAST_ESC: Option<Instant> = None;
        static mut ESC_CB: Option<Arc<dyn Fn() + Send + Sync>> = None;
        static mut DATA_REF: Option<Arc<Mutex<PilotPillData>>> = None;
        ESC_CB = Some(esc_cb);
        DATA_REF = Some(data_clone.clone());

        unsafe extern "system" fn ll_kb_proc(
            code: i32,
            wparam: WPARAM,
            lparam: LPARAM,
        ) -> LRESULT {
            if code >= 0 && wparam as u32 == WM_KEYDOWN {
                let kb = &*(lparam as *const KBDLLHOOKSTRUCT);
                if kb.vkCode == VK_ESCAPE as u32 {
                    let now = Instant::now();
                    let is_double = LAST_ESC
                        .map(|prev| now.duration_since(prev) <= Duration::from_millis(600))
                        .unwrap_or(false);
                    LAST_ESC = Some(now);
                    if is_double {
                        if let Some(ref d) = DATA_REF {
                            if let Ok(mut g) = d.lock() {
                                if g.visible {
                                    g.state = "halt".to_string();
                                    g.status = "halted".to_string();
                                    if let Some(ref cb) = ESC_CB {
                                        cb();
                                    }
                                }
                            }
                        }
                    }
                }
            }
            CallNextHookEx(std::ptr::null_mut(), code, wparam, lparam)
        }

        let hook = SetWindowsHookExW(WH_KEYBOARD_LL, Some(ll_kb_proc), std::ptr::null_mut(), 0);
        let mut msg: MSG = std::mem::zeroed();
        while GetMessageW(&mut msg, std::ptr::null_mut(), 0, 0) > 0 {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        if !hook.is_null() {
            UnhookWindowsHookEx(hook);
        }
    });

    // Pill renderer thread (440x44 logical px * DPI, 3x supersampled)
    let data_render = data.clone();
    std::thread::spawn(move || unsafe {
        unsafe extern "system" fn wnd_proc(
            hwnd: HWND,
            msg: u32,
            wparam: WPARAM,
            lparam: LPARAM,
        ) -> LRESULT {
            DefWindowProcW(hwnd, msg, wparam, lparam)
        }

        let hinst = GetModuleHandleW(std::ptr::null());
        let cls: Vec<u16> = "NovaUltronPilotPill\0".encode_utf16().collect();
        let wc = WNDCLASSEXW {
            cbSize: std::mem::size_of::<WNDCLASSEXW>() as u32,
            style: 0,
            lpfnWndProc: Some(wnd_proc),
            cbClsExtra: 0,
            cbWndExtra: 0,
            hInstance: hinst,
            hIcon: std::ptr::null_mut(),
            hCursor: std::ptr::null_mut(),
            hbrBackground: std::ptr::null_mut(),
            lpszMenuName: std::ptr::null(),
            lpszClassName: cls.as_ptr(),
            hIconSm: std::ptr::null_mut(),
        };
        RegisterClassExW(&wc);

        let dpi = GetDpiForSystem().max(96) as f32 / 96.0;
        let win_w = (440.0 * dpi).round() as i32;
        let win_h = (44.0 * dpi).round() as i32;
        let ss = 3i32; // 3x supersampled surface
        let ss_w = win_w * ss;
        let ss_h = win_h * ss;
        let sw = GetSystemMetrics(SM_CXSCREEN);
        let x0 = (sw - win_w) / 2;
        let y0 = (14.0 * dpi).round() as i32;

        let hwnd = CreateWindowExW(
            WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            cls.as_ptr(),
            cls.as_ptr(),
            WS_POPUP,
            x0,
            y0,
            win_w,
            win_h,
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            hinst,
            std::ptr::null(),
        );
        if hwnd.is_null() {
            return;
        }

        let screen_dc = GetDC(std::ptr::null_mut());
        let mem_ss = CreateCompatibleDC(screen_dc);
        let mem_out = CreateCompatibleDC(screen_dc);

        let make_dib = |dc: windows_sys::Win32::Graphics::Gdi::HDC, w: i32, h: i32| {
            let bmi = BITMAPINFO {
                bmiHeader: BITMAPINFOHEADER {
                    biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
                    biWidth: w,
                    biHeight: -h,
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
            let mut ptr: *mut std::ffi::c_void = std::ptr::null_mut();
            let hbmp = CreateDIBSection(dc, &bmi, DIB_RGB_COLORS, &mut ptr, std::ptr::null_mut(), 0);
            (hbmp, ptr)
        };

        let (hbmp_ss, ptr_ss) = make_dib(mem_ss, ss_w, ss_h);
        let (hbmp_out, ptr_out) = make_dib(mem_out, win_w, win_h);
        SelectObject(mem_ss, hbmp_ss);
        SelectObject(mem_out, hbmp_out);

        let bahn_name: Vec<u16> = "Bahnschrift SemiBold Condensed\0".encode_utf16().collect();
        let mono_name: Vec<u16> = "Cascadia Mono\0".encode_utf16().collect();
        let font_title = CreateFontW(
            -(14.0 * dpi) as i32,
            0, 0, 0, 600, 0, 0, 0, 0, 0, 0, 5, 0,
            bahn_name.as_ptr(),
        );
        let font_mono = CreateFontW(
            -(11.5 * dpi) as i32,
            0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 5, 0,
            mono_name.as_ptr(),
        );

        let t0 = Instant::now();

        loop {
            let mut msg_win: MSG = std::mem::zeroed();
            while PeekMessageW(&mut msg_win, std::ptr::null_mut(), 0, 0, PM_REMOVE) != 0 {
                TranslateMessage(&msg_win);
                DispatchMessageW(&msg_win);
            }

            let snap = data_render.lock().map(|g| g.clone()).unwrap_or_default();
            if !snap.visible {
                ShowWindow(hwnd, SW_HIDE);
                std::thread::sleep(Duration::from_millis(80));
                continue;
            }
            ShowWindow(hwnd, SW_SHOWNOACTIVATE);

            let (ar, ag, ab): (f32, f32, f32) = match snap.state.as_str() {
                "done" => (46.0, 229.0, 157.0), // #2ee59d
                "halt" => (255.0, 176.0, 46.0), // #ffb02e
                _ => (255.0, 59.0, 59.0),       // #ff3b3b busy/ready
            };

            let t = t0.elapsed().as_secs_f32();
            if !ptr_ss.is_null() && !ptr_out.is_null() {
                let ss_buf = std::slice::from_raw_parts_mut(ptr_ss as *mut u32, (ss_w * ss_h) as usize);
                let rad = ss_h as f32 * 0.5;
                let cx_ret = (24.0 * dpi) * ss as f32;
                let cy_ret = rad;
                let r_ret = (11.0 * dpi) * ss as f32;
                let scan_x = ((t * 0.7) % 1.0) * ss_w as f32;

                for y in 0..ss_h {
                    let yf = y as f32 / ss_h as f32;
                    for x in 0..ss_w {
                        // Rounded capsule SDF
                        let lx = (x as f32 - rad).min(0.0);
                        let rx = (x as f32 - (ss_w as f32 - rad)).max(0.0);
                        let dx = if x < rad as i32 { lx } else if x > ss_w - rad as i32 { rx } else { 0.0 };
                        let dy = y as f32 - rad;
                        let dist = (dx * dx + dy * dy).sqrt() - (rad - 1.5);

                        if dist > 1.0 {
                            ss_buf[(y * ss_w + x) as usize] = 0;
                            continue;
                        }

                        // Dark glass gradient rgb(22,25,31) -> rgb(9,10,14)
                        let mut r = 22.0 + (9.0 - 22.0) * yf;
                        let mut g = 25.0 + (10.0 - 25.0) * yf;
                        let mut b = 31.0 + (14.0 - 31.0) * yf;
                        let mut a = 238.0;

                        // Accent rim
                        if dist > -2.6 {
                            let rim = ((dist + 2.6) / 2.6).clamp(0.0, 1.0);
                            r = r * (1.0 - rim * 0.85) + ar * rim * 0.85;
                            g = g * (1.0 - rim * 0.85) + ag * rim * 0.85;
                            b = b * (1.0 - rim * 0.85) + ab * rim * 0.85;
                        }

                        // Bottom sweeping accent scanline
                        if y >= ss_h - 4 {
                            let scan_glow = (-((x as f32 - scan_x) / (45.0 * ss as f32)).powi(2)).exp();
                            r = r * (1.0 - scan_glow) + ar * scan_glow;
                            g = g * (1.0 - scan_glow) + ag * scan_glow;
                            b = b * (1.0 - scan_glow) + ab * scan_glow;
                        }

                        // Left 4-arc rotating reticle + pulsing core (cx=24, r=11)
                        let rdx = x as f32 - cx_ret;
                        let rdy = y as f32 - cy_ret;
                        let rr = (rdx * rdx + rdy * rdy).sqrt();
                        if rr < r_ret + 4.0 {
                            let ang = (rdy.atan2(rdx) + t * 2.4).rem_euclid(std::f32::consts::TAU);
                            let sector = (ang * 4.0 / std::f32::consts::TAU).fract();
                            let arc = (-((rr - r_ret) * 0.35).powi(2)).exp() * if sector < 0.65 { 1.0 } else { 0.0 };
                            let core = (-((rr / (r_ret * 0.42)).powi(2))).exp() * (0.65 + 0.35 * (t * 4.0).sin());
                            let k = (arc + core).clamp(0.0, 1.0);
                            r = r * (1.0 - k) + ar * k;
                            g = g * (1.0 - k) + ag * k;
                            b = b * (1.0 - k) + ab * k;
                        }

                        // Vertical divider after PILOT
                        let div_x = (96.0 * dpi * ss as f32) as i32;
                        if (x - div_x).abs() <= 1 && y > ss_h / 4 && y < (ss_h * 3) / 4 {
                            r = 90.0; g = 96.0; b = 108.0;
                        }

                        if dist > 0.0 {
                            a *= (1.0 - dist).clamp(0.0, 1.0);
                        }
                        let au = a as u32;
                        let pr = ((r.clamp(0.0, 255.0) as u32) * au) / 255;
                        let pg = ((g.clamp(0.0, 255.0) as u32) * au) / 255;
                        let pb = ((b.clamp(0.0, 255.0) as u32) * au) / 255;
                        ss_buf[(y * ss_w + x) as usize] = (au << 24) | (pr << 16) | (pg << 8) | pb;
                    }
                }

                // Downsample 3x3 box filter into output DIB
                let out_buf = std::slice::from_raw_parts_mut(ptr_out as *mut u32, (win_w * win_h) as usize);
                for oy in 0..win_h {
                    for ox in 0..win_w {
                        let mut sa = 0u32;
                        let mut sr = 0u32;
                        let mut sg = 0u32;
                        let mut sb = 0u32;
                        for sy in 0..ss {
                            for sx in 0..ss {
                                let p = ss_buf[((oy * ss + sy) * ss_w + (ox * ss + sx)) as usize];
                                sa += (p >> 24) & 255;
                                sr += (p >> 16) & 255;
                                sg += (p >> 8) & 255;
                                sb += p & 255;
                            }
                        }
                        out_buf[(oy * win_w + ox) as usize] =
                            ((sa / 9) << 24) | ((sr / 9) << 16) | ((sg / 9) << 8) | (sb / 9);
                    }
                }

                // Draw crisp native GDI text over downsampled pill
                SetBkMode(mem_out, TRANSPARENT as i32);
                SetTextColor(mem_out, 0x00EAEAEA);
                SelectObject(mem_out, font_title as _);
                let pilot_txt: Vec<u16> = "P I L O T\0".encode_utf16().collect();
                let mut rc_pilot = RECT {
                    left: (42.0 * dpi) as i32,
                    top: 0,
                    right: (94.0 * dpi) as i32,
                    bottom: win_h,
                };
                DrawTextW(mem_out, pilot_txt.as_ptr(), -1, &mut rc_pilot, DT_LEFT | DT_VCENTER | DT_SINGLELINE);

                SelectObject(mem_out, font_mono as _);
                let badge_part = if snap.state == "busy" { "  [ESC×2]" } else { "" };
                let line = format!(
                    "{:02}  {}{}",
                    snap.step.max(1),
                    snap.status.chars().take(24).collect::<String>(),
                    badge_part
                );
                let line_w: Vec<u16> = line.encode_utf16().chain(std::iter::once(0)).collect();
                let mut rc_status = RECT {
                    left: (106.0 * dpi) as i32,
                    top: 0,
                    right: (win_w as f32 - 58.0 * dpi) as i32,
                    bottom: win_h,
                };
                DrawTextW(mem_out, line_w.as_ptr(), -1, &mut rc_status, DT_LEFT | DT_VCENTER | DT_SINGLELINE);

                let elapsed_txt: Vec<u16> = format!("{:.1}s\0", snap.elapsed_s).encode_utf16().collect();
                let mut rc_el = RECT {
                    left: (win_w as f32 - 54.0 * dpi) as i32,
                    top: 0,
                    right: win_w - (14.0 * dpi) as i32,
                    bottom: win_h,
                };
                DrawTextW(mem_out, elapsed_txt.as_ptr(), -1, &mut rc_el, DT_LEFT | DT_VCENTER | DT_SINGLELINE);

                // Ensure alpha on drawn text pixels isn't 0 (GDI clears alpha byte on glyph AA)
                for p in out_buf.iter_mut() {
                    if (*p & 0x00FFFFFF) != 0 && (*p >> 24) < 220 {
                        *p |= 0xFF000000;
                    }
                }

                let dst_size = SIZE { cx: win_w, cy: win_h };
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
                    mem_out,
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
            DeleteObject(font_title);
            DeleteObject(font_mono);
            DeleteObject(hbmp_ss);
            DeleteObject(hbmp_out);
            DeleteDC(mem_ss);
            DeleteDC(mem_out);
            ReleaseDC(std::ptr::null_mut(), screen_dc);
        }
    });

    PilotPillHandle { data }
}

#[cfg(not(windows))]
pub fn spawn_pilot_pill<F>(_on_double_esc: F) -> PilotPillHandle
where
    F: Fn() + Send + Sync + 'static,
{
    PilotPillHandle {
        data: Arc::new(Mutex::new(PilotPillData::default())),
    }
}

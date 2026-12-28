use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc,
};
use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Emitter,
};

use crate::{
    audio_devices::list_physical_microphones,
    autostart::{is_autostart_enabled, set_autostart_enabled},
    backend::BackendSupervisor,
    orb_widget::OrbWidgetHandle,
    pilot_pill::{PilotPillData, PilotPillHandle},
    restore_and_focus_main,
};

pub fn setup_tray(
    app: &AppHandle,
    orb: Arc<OrbWidgetHandle>,
    pill: Arc<PilotPillHandle>,
    backend: Arc<BackendSupervisor>,
    exiting: Arc<AtomicBool>,
) -> tauri::Result<()> {
    let open_item = MenuItem::with_id(app, "open_ultron", "Open Nova", true, None::<&str>)?;
    let diag_item = MenuItem::with_id(app, "open_diagnostics", "Diagnostics & Logs", true, None::<&str>)?;
    let mission_item = MenuItem::with_id(app, "open_mission_control", "Mission Control", true, None::<&str>)?;
    let float_item = CheckMenuItem::with_id(app, "floating_widget", "Floating widget", true, true, None::<&str>)?;
    let listen_item = CheckMenuItem::with_id(app, "listening_wake", "Listening (\"Hey Nova\" / Double-Clap)", true, true, None::<&str>)?;
    let priv_voice_item = CheckMenuItem::with_id(app, "private_voice", "Private voice (offline)", true, false, None::<&str>)?;

    let mics = list_physical_microphones();
    let mic_sub = Submenu::new(app, "Microphone", true)?;
    if mics.is_empty() {
        let none = CheckMenuItem::with_id(app, "mic_default", "Default Microphone", true, true, None::<&str>)?;
        mic_sub.append(&none)?;
    } else {
        for (i, m) in mics.iter().enumerate() {
            let item = CheckMenuItem::with_id(
                app,
                format!("mic_{}", m.id),
                &m.name,
                true,
                i == 0,
                None::<&str>,
            )?;
            mic_sub.append(&item)?;
        }
    }

    let autostart_item = CheckMenuItem::with_id(
        app,
        "start_windows",
        "Start with Windows",
        true,
        is_autostart_enabled(),
        None::<&str>,
    )?;
    let pilot_item = CheckMenuItem::with_id(
        app,
        "pilot_mode",
        "Pilot mode (I drive the PC)",
        true,
        false,
        None::<&str>,
    )?;
    let sep = PredefinedMenuItem::separator(app)?;
    let restart_backend_item = MenuItem::with_id(app, "restart_backend", "Restart AI Backend", true, None::<&str>)?;
    let support_item = MenuItem::with_id(app, "support_ultron", "About Nova", true, None::<&str>)?;
    let quit_item = MenuItem::with_id(app, "quit_ultron", "Quit Nova", true, None::<&str>)?;

    let menu = Menu::with_items(
        app,
        &[
            &open_item,
            &mission_item,
            &diag_item,
            &float_item,
            &listen_item,
            &priv_voice_item,
            &mic_sub,
            &autostart_item,
            &pilot_item,
            &sep,
            &restart_backend_item,
            &support_item,
            &quit_item,
        ],
    )?;

    let orb_c = orb.clone();
    let pill_c = pill.clone();
    let backend_c = backend.clone();
    let exiting_c = exiting.clone();
    let float_c = float_item.clone();
    let listen_c = listen_item.clone();
    let priv_c = priv_voice_item.clone();
    let auto_c = autostart_item.clone();
    let pilot_c = pilot_item.clone();

    let mut builder = TrayIconBuilder::new()
        .menu(&menu)
        .tooltip("Nova Voice Assistant · Standby");
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }

    builder
        .on_tray_icon_event(|tray, event| match event {
            TrayIconEvent::DoubleClick {
                button: MouseButton::Left,
                ..
            }
            | TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } => {
                restore_and_focus_main(tray.app_handle());
            }
            _ => {}
        })
        .on_menu_event(move |app, event| {
            let id = event.id().as_ref();
            match id {
                "open_ultron" => {
                    restore_and_focus_main(app);
                }
                "open_mission_control" => {
                    restore_and_focus_main(app);
                    let _ = app.emit("open-mission-control", ());
                }
                "open_diagnostics" => {
                    restore_and_focus_main(app);
                    let _ = app.emit("open-diagnostics", ());
                }
                "floating_widget" => {
                    let next = !orb_c.is_visible();
                    orb_c.set_visible(next);
                    let _ = float_c.set_checked(next);
                }
                "listening_wake" => {
                    if let Ok(cur) = listen_c.is_checked() {
                        let _ = app.emit("tray-toggle", serde_json::json!({ "key": "wakeWord", "value": cur }));
                    }
                }
                "private_voice" => {
                    if let Ok(cur) = priv_c.is_checked() {
                        let _ = app.emit("tray-toggle", serde_json::json!({ "key": "privateVoice", "value": cur }));
                    }
                }
                "start_windows" => {
                    if let Ok(cur) = auto_c.is_checked() {
                        set_autostart_enabled(cur);
                    }
                }
                "pilot_mode" => {
                    if let Ok(cur) = pilot_c.is_checked() {
                        pill_c.update(PilotPillData {
                            visible: cur,
                            state: if cur { "busy" } else { "halt" }.to_string(),
                            step: 1,
                            status: if cur { "ready" } else { "halted" }.to_string(),
                            elapsed_s: 0.0,
                        });
                        let _ = app.emit("tray-toggle", serde_json::json!({ "key": "pilot", "value": cur }));
                    }
                }
                "restart_backend" => {
                    let b = backend_c.clone();
                    std::thread::spawn(move || {
                        b.restart();
                    });
                }
                "support_ultron" => {
                    restore_and_focus_main(app);
                    let _ = app.emit("open-support", ());
                }
                "quit_ultron" => {
                    exiting_c.store(true, Ordering::SeqCst);
                    backend_c.shutdown();
                    app.exit(0);
                }
                _ if id.starts_with("mic_") => {
                    let _ = app.emit("tray-mic", id);
                }
                _ => {}
            }
        })
        .build(app)?;

    Ok(())
}

use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Emitter, Manager,
};

use crate::{
    audio_devices::list_physical_microphones,
    autostart::{is_autostart_enabled, set_autostart_enabled},
    orb_widget::OrbWidgetHandle,
    pilot_pill::{PilotPillData, PilotPillHandle},
};

pub fn setup_tray(
    app: &AppHandle,
    orb: std::sync::Arc<OrbWidgetHandle>,
    pill: std::sync::Arc<PilotPillHandle>,
) -> tauri::Result<()> {
    let open_item = MenuItem::with_id(app, "open_ultron", "Open Nova", true, None::<&str>)?;
    let float_item = CheckMenuItem::with_id(app, "floating_widget", "Floating widget", true, true, None::<&str>)?;
    let listen_item = CheckMenuItem::with_id(app, "listening_wake", "Listening (\"Nova\")", true, true, None::<&str>)?;
    let priv_voice_item = CheckMenuItem::with_id(app, "private_voice", "Private voice (offline, robotic)", true, false, None::<&str>)?;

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
    let support_item = MenuItem::with_id(app, "support_ultron", "About Nova", true, None::<&str>)?;
    let quit_item = MenuItem::with_id(app, "quit_ultron", "Quit Nova", true, None::<&str>)?;

    let menu = Menu::with_items(
        app,
        &[
            &open_item,
            &float_item,
            &listen_item,
            &priv_voice_item,
            &mic_sub,
            &autostart_item,
            &pilot_item,
            &sep,
            &support_item,
            &quit_item,
        ],
    )?;

    let orb_c = orb.clone();
    let pill_c = pill.clone();
    let float_c = float_item.clone();
    let listen_c = listen_item.clone();
    let priv_c = priv_voice_item.clone();
    let auto_c = autostart_item.clone();
    let pilot_c = pilot_item.clone();

    let mut builder = TrayIconBuilder::new().menu(&menu).tooltip("Nova Voice Assistant · Built by Sachin");
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }

    builder
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::DoubleClick {
                button: MouseButton::Left,
                ..
            } = event
            {
                if let Some(win) = tray.app_handle().get_webview_window("main") {
                    let _ = win.show();
                    let _ = win.set_focus();
                }
            } else if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                if let Some(win) = tray.app_handle().get_webview_window("main") {
                    let _ = win.show();
                    let _ = win.set_focus();
                }
            }
        })
        .on_menu_event(move |app, event| {
            let id = event.id().as_ref();
            match id {
                "open_ultron" => {
                    if let Some(win) = app.get_webview_window("main") {
                        let _ = win.show();
                        let _ = win.set_focus();
                    }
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
                "support_ultron" => {
                    if let Some(win) = app.get_webview_window("main") {
                        let _ = win.show();
                        let _ = win.set_focus();
                    }
                    let _ = app.emit("open-support", ());
                }
                "quit_ultron" => {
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

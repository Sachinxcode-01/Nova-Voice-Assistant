mod audio_devices;
mod autostart;
mod orb_widget;
mod pilot_pill;
mod tray;

use std::sync::Arc;
use tauri::{Emitter, Manager, State};

use orb_widget::{spawn_orb_widget, OrbWidgetHandle, WidgetState};
use pilot_pill::{spawn_pilot_pill, PilotPillData, PilotPillHandle};

struct AppNativeState {
    orb: Arc<OrbWidgetHandle>,
    pill: Arc<PilotPillHandle>,
}

#[tauri::command]
fn sync_ui_state(
    state: State<'_, AppNativeState>,
    theme: String,
    wake_word: bool,
    pilot_active: bool,
    phase: String,
) {
    state.orb.set_theme(&theme);
    let wst = if !wake_word && phase == "idle" {
        WidgetState::Paused
    } else {
        WidgetState::from_str(&phase)
    };
    state.orb.set_state(wst);
    if !pilot_active {
        state.pill.update(PilotPillData::default());
    }
}

#[tauri::command]
fn update_pilot_pill(
    state: State<'_, AppNativeState>,
    visible: bool,
    status: String,
    pill_state: String,
    step: u32,
    elapsed_s: f32,
) {
    state.pill.update(PilotPillData {
        visible,
        state: pill_state,
        step,
        status,
        elapsed_s,
    });
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            let handle = app.handle().clone();
            let h_orb = handle.clone();
            let orb = Arc::new(spawn_orb_widget(move || {
                if let Some(win) = h_orb.get_webview_window("main") {
                    let _ = win.show();
                    let _ = win.set_focus();
                }
            }));

            let h_pill = handle.clone();
            let pill = Arc::new(spawn_pilot_pill(move || {
                let _ = h_pill.emit("pilot-halted", ());
            }));

            tray::setup_tray(&handle, orb.clone(), pill.clone())?;
            app.manage(AppNativeState { orb, pill });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![sync_ui_state, update_pilot_pill])
        .run(tauri::generate_context!())
        .expect("error while running Nova Voice Assistant");
}

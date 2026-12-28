mod audio_devices;
mod autostart;
mod backend;
mod orb_widget;
mod pilot_pill;
mod single_instance;
mod tray;

use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc,
};
use tauri::{Emitter, Manager, State, WindowEvent};

use audio_devices::{list_physical_microphones, MicDevice};
use autostart::{is_autostart_enabled, set_autostart_enabled};
use backend::{BackendStatus, BackendSupervisor};
use orb_widget::{spawn_orb_widget, OrbWidgetHandle, WidgetState};
use pilot_pill::{spawn_pilot_pill, PilotPillData, PilotPillHandle};

const DEFAULT_BACKEND_PORT: u16 = 8787;

pub struct AppNativeState {
    pub orb: Arc<OrbWidgetHandle>,
    pub pill: Arc<PilotPillHandle>,
    pub backend: Arc<BackendSupervisor>,
    pub exiting: Arc<AtomicBool>,
}

pub fn restore_and_focus_main(app: &tauri::AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_always_on_top(true);
        let _ = win.set_focus();
        let _ = win.set_always_on_top(false);
    }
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

#[tauri::command]
fn restore_and_focus_window(app: tauri::AppHandle) {
    restore_and_focus_main(&app);
}

#[tauri::command]
fn hide_to_tray(app: tauri::AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.hide();
    }
}

#[tauri::command]
fn get_backend_status(state: State<'_, AppNativeState>) -> BackendStatus {
    state.backend.status()
}

#[tauri::command]
fn get_ipc_token(state: State<'_, AppNativeState>) -> String {
    state.backend.ipc_token()
}

#[tauri::command]
fn get_backend_port(state: State<'_, AppNativeState>) -> u16 {
    state.backend.port()
}

#[tauri::command]
fn restart_backend(state: State<'_, AppNativeState>) -> BackendStatus {
    state.backend.restart()
}

#[tauri::command]
fn get_autostart_state() -> bool {
    is_autostart_enabled()
}

#[tauri::command]
fn set_autostart_state(enable: bool) -> bool {
    set_autostart_enabled(enable)
}

#[tauri::command]
fn list_microphones() -> Vec<MicDevice> {
    list_physical_microphones()
}

#[tauri::command]
fn quit_app(app: tauri::AppHandle, state: State<'_, AppNativeState>) {
    state.exiting.store(true, Ordering::SeqCst);
    state.backend.shutdown();
    app.exit(0);
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let _instance_guard = match single_instance::acquire_or_focus_existing() {
        Some(g) => g,
        None => return,
    };

    let backend = BackendSupervisor::start(DEFAULT_BACKEND_PORT);
    let backend_on_exit = backend.clone();
    let exiting = Arc::new(AtomicBool::new(false));
    let exiting_for_win = exiting.clone();

    tauri::Builder::default()
        .setup(move |app| {
            let handle = app.handle().clone();
            let h_orb = handle.clone();
            let orb = Arc::new(spawn_orb_widget(move || {
                restore_and_focus_main(&h_orb);
            }));

            let h_pill = handle.clone();
            let pill = Arc::new(spawn_pilot_pill(move || {
                let _ = h_pill.emit("pilot-halted", ());
            }));

            tray::setup_tray(&handle, orb.clone(), pill.clone(), backend.clone(), exiting.clone())?;
            app.manage(AppNativeState {
                orb,
                pill,
                backend: backend.clone(),
                exiting: exiting.clone(),
            });
            Ok(())
        })
        .on_window_event(move |window, event| {
            // Minimize-to-tray on close so offline wake-word & clap standby keep running.
            if let WindowEvent::CloseRequested { api, .. } = event {
                if !exiting_for_win.load(Ordering::SeqCst) {
                    api.prevent_close();
                    let _ = window.hide();
                } else {
                    backend_on_exit.shutdown();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            sync_ui_state,
            update_pilot_pill,
            restore_and_focus_window,
            hide_to_tray,
            get_backend_status,
            get_ipc_token,
            get_backend_port,
            restart_backend,
            get_autostart_state,
            set_autostart_state,
            list_microphones,
            quit_app,
        ])
        .run(tauri::generate_context!())
        .expect("error while running Nova Voice Assistant");
}

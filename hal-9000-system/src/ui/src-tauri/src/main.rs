#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::Manager;

#[tauri::command]
fn set_console_expanded(window: tauri::Window, expanded: bool) -> Result<(), String> {
    if expanded {
        window
            .set_size(tauri::LogicalSize::new(1180.0, 760.0))
            .map_err(|e| e.to_string())?;
        window.set_always_on_top(false).map_err(|e| e.to_string())?;
    } else {
        window
            .set_size(tauri::LogicalSize::new(256.0, 360.0))
            .map_err(|e| e.to_string())?;
        window.set_always_on_top(true).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![set_console_expanded])
        .setup(|app| {
            if let Some(win) = app.get_webview_window("hal-eye") {
                let _ = win.set_always_on_top(true);
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running HAL 9000 Tauri shell");
}

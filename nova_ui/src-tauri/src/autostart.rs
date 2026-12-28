#[cfg(windows)]
use windows_sys::Win32::System::Registry::{
    RegCloseKey, RegDeleteValueW, RegOpenKeyExW, RegQueryValueExW, RegSetValueExW, HKEY,
    HKEY_CURRENT_USER, KEY_READ, KEY_WRITE, REG_SZ,
};

const RUN_SUBKEY: &str = "Software\\Microsoft\\Windows\\CurrentVersion\\Run";
const VALUE_NAME: &str = "NovaUltronAssistant";

#[cfg(windows)]
fn to_wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

#[cfg(windows)]
pub fn is_autostart_enabled() -> bool {
    unsafe {
        let mut hkey: HKEY = std::ptr::null_mut();
        let sub = to_wide(RUN_SUBKEY);
        if RegOpenKeyExW(HKEY_CURRENT_USER, sub.as_ptr(), 0, KEY_READ, &mut hkey) != 0 {
            return false;
        }
        let val = to_wide(VALUE_NAME);
        let mut size: u32 = 0;
        let exists = RegQueryValueExW(
            hkey,
            val.as_ptr(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            &mut size,
        ) == 0;
        RegCloseKey(hkey);
        exists
    }
}

#[cfg(windows)]
pub fn set_autostart_enabled(enable: bool) -> bool {
    unsafe {
        let mut hkey: HKEY = std::ptr::null_mut();
        let sub = to_wide(RUN_SUBKEY);
        if RegOpenKeyExW(HKEY_CURRENT_USER, sub.as_ptr(), 0, KEY_WRITE, &mut hkey) != 0 {
            return false;
        }
        let val = to_wide(VALUE_NAME);
        let ok = if enable {
            let Some(exe) = std::env::current_exe()
                .ok()
                .map(|p| format!("\"{}\"", p.display()))
            else {
                RegCloseKey(hkey);
                return false;
            };
            let wide_exe = to_wide(&exe);
            let bytes_len = (wide_exe.len() * 2) as u32;
            RegSetValueExW(
                hkey,
                val.as_ptr(),
                0,
                REG_SZ,
                wide_exe.as_ptr() as *const u8,
                bytes_len,
            ) == 0
        } else {
            RegDeleteValueW(hkey, val.as_ptr()) == 0
        };
        RegCloseKey(hkey);
        ok
    }
}

#[cfg(not(windows))]
pub fn is_autostart_enabled() -> bool {
    false
}

#[cfg(not(windows))]
pub fn set_autostart_enabled(_enable: bool) -> bool {
    false
}

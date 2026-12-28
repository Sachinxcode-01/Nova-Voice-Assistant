#[derive(Clone, Debug, serde::Serialize)]
pub struct MicDevice {
    pub id: u32,
    pub name: String,
}

#[cfg(windows)]
pub fn list_physical_microphones() -> Vec<MicDevice> {
    use windows_sys::Win32::Media::Audio::{waveInGetDevCapsW, waveInGetNumDevs, WAVEINCAPSW};

    let virtual_keywords = [
        "stereo mix",
        "loopback",
        "virtual",
        "cable",
        "voicemeeter",
        "what u hear",
        "wave out",
        "steam streaming",
        "broadcast",
    ];

    let mut out = Vec::new();
    unsafe {
        let count = waveInGetNumDevs();
        for id in 0..count {
            let mut caps: WAVEINCAPSW = std::mem::zeroed();
            if waveInGetDevCapsW(id as usize, &mut caps, std::mem::size_of::<WAVEINCAPSW>() as u32)
                == 0
            {
                let pname = caps.szPname;
                let end = pname.iter().position(|&c| c == 0).unwrap_or(pname.len());
                let name = String::from_utf16_lossy(&pname[..end]).trim().to_string();
                let lower = name.to_lowercase();
                if !name.is_empty() && !virtual_keywords.iter().any(|k| lower.contains(k)) {
                    out.push(MicDevice { id, name });
                }
            }
        }
    }
    out
}

#[cfg(not(windows))]
pub fn list_physical_microphones() -> Vec<MicDevice> {
    Vec::new()
}

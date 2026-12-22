#[cfg(windows)]
use base64::engine::general_purpose::STANDARD as BASE64;
#[cfg(windows)]
use base64::Engine;

pub fn available() -> bool {
    true
}

#[cfg(windows)]
fn transform(data: &[u8], protect: bool) -> Result<Vec<u8>, String> {
    use windows_sys::Win32::Foundation::LocalFree;
    use windows_sys::Win32::Security::Cryptography::{
        CryptProtectData, CryptUnprotectData, CRYPT_INTEGER_BLOB,
    };
    let mut input = data.to_vec();
    let input_blob = CRYPT_INTEGER_BLOB {
        cbData: input.len() as u32,
        pbData: input.as_mut_ptr(),
    };
    let mut output_blob = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: std::ptr::null_mut(),
    };
    let ok = unsafe {
        if protect {
            CryptProtectData(
                &input_blob,
                std::ptr::null(),
                std::ptr::null(),
                std::ptr::null_mut(),
                std::ptr::null(),
                0,
                &mut output_blob,
            )
        } else {
            CryptUnprotectData(
                &input_blob,
                std::ptr::null_mut(),
                std::ptr::null(),
                std::ptr::null_mut(),
                std::ptr::null(),
                0,
                &mut output_blob,
            )
        }
    };
    if ok == 0 {
        return Err("系统凭据加密不可用，无法安全保存设备凭据".to_string());
    }
    let result = unsafe {
        std::slice::from_raw_parts(output_blob.pbData, output_blob.cbData as usize).to_vec()
    };
    unsafe {
        LocalFree(output_blob.pbData as *mut core::ffi::c_void);
    }
    Ok(result)
}

#[cfg(not(windows))]
const KEYRING_SERVICE: &str = "deepclaw-desktop";
#[cfg(not(windows))]
const KEYRING_USER: &str = "device-credentials";
#[cfg(not(windows))]
const KEYRING_MARKER: &str = "keyring:v1";

#[cfg(not(windows))]
fn keyring_entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new(KEYRING_SERVICE, KEYRING_USER)
        .map_err(|_| "系统凭据存储不可用，无法安全保存设备凭据".to_string())
}

/// Windows 使用 DPAPI；Linux/macOS 使用系统凭据库（Secret Service / Keychain）。
pub fn encrypt(plain: &str) -> Result<String, String> {
    #[cfg(windows)]
    {
        transform(plain.as_bytes(), true).map(|bytes| BASE64.encode(bytes))
    }
    #[cfg(not(windows))]
    {
        keyring_entry()?
            .set_password(plain)
            .map_err(|_| "系统凭据存储不可用，无法安全保存设备凭据".to_string())?;
        Ok(KEYRING_MARKER.to_string())
    }
}

pub fn decrypt(encoded: &str) -> Result<String, String> {
    #[cfg(windows)]
    {
        let bytes = BASE64
            .decode(encoded)
            .map_err(|_| "设备凭据无法读取，请重新配对".to_string())?;
        let plain = transform(&bytes, false)?;
        String::from_utf8(plain).map_err(|_| "设备凭据无法读取，请重新配对".to_string())
    }
    #[cfg(not(windows))]
    {
        if encoded != KEYRING_MARKER {
            return Err("设备凭据无法读取，请重新配对".to_string());
        }
        keyring_entry()?
            .get_password()
            .map_err(|_| "设备凭据无法读取，请重新配对".to_string())
    }
}

/// 解绑时清除系统凭据库中的设备令牌。
pub fn clear() {
    #[cfg(windows)]
    {
        // Windows 凭据存放在 device.db 的 DPAPI 密文中，由调用方删除该记录。
    }
    #[cfg(not(windows))]
    {
        if let Ok(entry) = keyring_entry() {
            let _ = entry.delete_credential();
        }
    }
}

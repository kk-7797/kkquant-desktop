use serde::Serialize;
use std::io::Write;

#[derive(Debug, Serialize)]
struct CrashReport {
    timestamp: String,
    os_type: String,
    os_version: String,
    arch: String,
    app_version: String,
    stack_trace: String,
}

fn get_crash_report_path() -> Option<std::path::PathBuf> {
    let app_data = dirs::data_dir()?;
    let dir = app_data.join("com.kk.desktop").join("logs");
    std::fs::create_dir_all(&dir).ok()?;
    Some(dir.join("crash-report.json"))
}

pub fn register_panic_hook(app_version: String) {
    let version = app_version;
    std::panic::set_hook(Box::new(move |info| {
        let os = os_info::get();
        let report = CrashReport {
            timestamp: iso8601_timestamp(),
            os_type: os.os_type().to_string(),
            os_version: os.version().to_string(),
            arch: std::env::consts::ARCH.to_string(),
            app_version: version.clone(),
            stack_trace: format!("{}", info),
        };

        if let Some(path) = get_crash_report_path() {
            if let Ok(json) = serde_json::to_string_pretty(&report) {
                if let Ok(mut file) = std::fs::File::create(&path) {
                    let _ = file.write_all(json.as_bytes());
                }
            }
        }

        eprintln!("[crash] 应用发生 panic，崩溃报告已写入。详情请查看 crash-report.json");
    }));
}

/// 将 Unix 时间戳转换为 ISO 8601 字符串（UTC），精确计算年月日（含闰年）
fn iso8601_timestamp() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);

    let days = secs / 86400;
    let remainder = secs % 86400;
    let hours = remainder / 3600;
    let minutes = (remainder % 3600) / 60;
    let seconds = remainder % 60;

    let (year, month, day) = days_to_ymd(days as i64);
    format!("{}-{:02}-{:02}T{:02}:{:02}:{:02}Z", year, month, day, hours, minutes, seconds)
}

/// 将自 1970-01-01 起的天数转换为 (年, 月, 日)，使用 Howard Hinnant 算法
fn days_to_ymd(days: i64) -> (i64, u32, u32) {
    let z = days + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = (z - era * 146097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn crash_report_serializes_to_json() {
        let report = CrashReport {
            timestamp: "2026-09-26T12:00:00Z".to_string(),
            os_type: "windows".to_string(),
            os_version: "11".to_string(),
            arch: "x86_64".to_string(),
            app_version: "1.0.0".to_string(),
            stack_trace: "panic at src/main.rs:10".to_string(),
        };
        let json = serde_json::to_string(&report).unwrap();
        assert!(json.contains("stack_trace"));
        assert!(json.contains("app_version"));
        assert!(json.contains("arch"));
    }

    #[test]
    fn crash_report_path_is_under_logs() {
        let path = get_crash_report_path().unwrap();
        assert!(path.to_string_lossy().ends_with("crash-report.json"));
        assert!(path.to_string_lossy().contains("logs"));
    }

    #[test]
    fn timestamp_is_non_empty() {
        let ts = iso8601_timestamp();
        assert!(!ts.is_empty());
        assert!(ts.contains('T'));
        assert!(ts.contains('Z'));
    }

    #[test]
    fn days_to_ymd_epoch() {
        assert_eq!(days_to_ymd(0), (1970, 1, 1));
    }

    #[test]
    fn days_to_ymd_known_dates() {
        assert_eq!(days_to_ymd(1), (1970, 1, 2));
        assert_eq!(days_to_ymd(31), (1970, 2, 1));
        assert_eq!(days_to_ymd(365), (1971, 1, 1));
        assert_eq!(days_to_ymd(20635), (2026, 7, 1));
    }
}
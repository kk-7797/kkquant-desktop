//! 自检工具：打印本机许可路径与校验结果。
//!
//! 用法：
//!   cargo run --example license_status
//!   set KKQUANT_LICENSE_FILE=C:\path\to\license.json  # 临时换文件（运维排查）
//!
//! 退出码：0 = 已授权，1 = 未授权（原因见输出）。

fn main() {
    let path = k_desktop_unified_lib::license::license_path();
    match &path {
        Some(p) => println!("license file = {}", p.display()),
        None => println!("license file = <无法确定>"),
    }

    let status = k_desktop_unified_lib::license::license_status();
    println!("authorized   = {}", status.authorized);
    println!("reason       = {}", status.reason);
    println!("detail       = {}", status.detail);
    println!("edition      = {:?}", status.edition);
    println!("licensee     = {:?}", status.licensee);
    println!("features     = {:?}", status.features);
    println!("expires_at   = {:?}", status.expires_at);
    println!("days_left    = {:?}", status.days_left);
    println!("fingerprint  = {}", status.fingerprint);
    println!("weak_binding = {}", status.weak_binding);

    if !status.authorized {
        std::process::exit(1);
    }
}

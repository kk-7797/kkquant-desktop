//! 运维/签发侧的小工具：直接打印本机设备指纹。
//!
//! 用途是把用户报上来的"设备指纹"和自己机器对照排查，或给离线签发脚本做参数
//! 取样；打包产物不包含这个 example。
//!
//! 用法：`cargo run --example device_fingerprint`

fn main() {
    match k_desktop_unified_lib::fingerprint::device_fingerprint() {
        Ok(fp) => {
            println!("fingerprint = {}", fp.fingerprint);
            println!("components  = {}", fp.components);
            println!("weak        = {}", fp.weak);
        }
        Err(err) => {
            eprintln!("读取失败：{err}");
            std::process::exit(1);
        }
    }
}

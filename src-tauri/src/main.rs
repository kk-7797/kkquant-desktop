// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
// 发行版不弹出控制台窗口：Windows 子系统标记缺失时，安装包启动会带一个
// 黑底终端窗口（Tauri 2 不会自动加），用户会误以为是安装出错。
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    k_desktop_unified_lib::run()
}
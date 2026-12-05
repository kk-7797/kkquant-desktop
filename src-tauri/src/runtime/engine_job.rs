//! Windows：把引擎进程挂进一个「随壳进程一起回收」的 Job Object。
//!
//! 为什么需要它：`taskkill /F`、崩溃、任务管理器结束进程都**不会**触发
//! `RunEvent::Exit`，lib.rs 里那条 `child.kill()` 根本跑不到，于是 python 引擎
//! 留在 18788 上继续跑——用户看到的是“窗口关了、引擎还在”，下次启动还会复用
//! 这个野生实例（2026-12-01 真机复现：kill 掉 k-desktop-unified 后引擎仍在监听）。
//!
//! Job 设 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`：壳进程一死，系统关掉最后一个 job
//! 句柄，引擎被一并收走，不依赖任何“正常退出”路径。
//!
//! 句柄必须活到进程结束（存 static，故意不 CloseHandle）：提前关闭 = 立刻杀引擎。
//!
//! P2 拆分：原样从 runtime.rs 的 `mod engine_job` 搬出，零行为变更。

use std::ffi::c_void;
use std::os::windows::io::AsRawHandle;
use std::process::Child;
use std::sync::Mutex;

#[repr(C)]
struct BasicLimit {
    per_process_user_time: i64,
    per_job_user_time: i64,
    limit_flags: u32,
    minimum_working_set: usize,
    maximum_working_set: usize,
    active_process_limit: u32,
    affinity: usize,
    priority_class: u32,
    scheduling_class: u32,
}

#[repr(C)]
struct IoCounters {
    read_operations: u64,
    write_operations: u64,
    other_operations: u64,
    read_bytes: u64,
    write_bytes: u64,
    other_bytes: u64,
}

#[repr(C)]
struct ExtLimit {
    basic: BasicLimit,
    io: IoCounters,
    process_memory_limit: usize,
    job_memory_limit: usize,
    peak_process_memory: usize,
    peak_job_memory: usize,
}

#[link(name = "kernel32")]
extern "system" {
    fn CreateJobObjectW(attributes: *mut c_void, name: *const u16) -> *mut c_void;
    fn SetInformationJobObject(job: *mut c_void, class: i32, info: *mut c_void, len: u32) -> i32;
    fn AssignProcessToJobObject(job: *mut c_void, process: *mut c_void) -> i32;
    fn CloseHandle(handle: *mut c_void) -> i32;
}

const JOB_OBJECT_EXTENDED_LIMIT_INFORMATION: i32 = 9;
const JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: u32 = 0x0000_2000;

/// job 句柄（0 = 还没创建）。故意泄漏到进程结束，见上面的注释。
static JOB: Mutex<usize> = Mutex::new(0);

pub fn adopt(child: &Child) -> Result<(), String> {
    let mut guard = JOB.lock().unwrap_or_else(|e| e.into_inner());
    if *guard == 0 {
        let job = unsafe { CreateJobObjectW(std::ptr::null_mut(), std::ptr::null()) };
        if job.is_null() {
            return Err("CreateJobObjectW 失败".to_string());
        }
        let mut info: ExtLimit = unsafe { std::mem::zeroed() };
        info.basic.limit_flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let ok = unsafe {
            SetInformationJobObject(
                job,
                JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                &mut info as *mut ExtLimit as *mut c_void,
                std::mem::size_of::<ExtLimit>() as u32,
            )
        };
        if ok == 0 {
            unsafe { CloseHandle(job) };
            return Err("SetInformationJobObject 失败".to_string());
        }
        *guard = job as usize;
    }
    let job = *guard as *mut c_void;
    let process = child.as_raw_handle() as *mut c_void;
    let ok = unsafe { AssignProcessToJobObject(job, process) };
    if ok == 0 {
        return Err("AssignProcessToJobObject 失败（可能已被别的 job 独占）".to_string());
    }
    Ok(())
}

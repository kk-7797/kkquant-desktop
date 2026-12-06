"""离线许可校验（引擎侧实盘准入）。

与桌面端 ``src-tauri/src/license.rs`` 同格式、同公钥、同指纹算法：

- 许可文件 ``{"format": "kkquant-license-file-v1", "payload": "<b64>", "sig": "<b64>"}``，
  ``payload`` 解码后是 ``kkquant-license-v1`` JSON，签名对象是 payload 的原始字节。
- 指纹 = SHA-256(盐 + "\\n" + canonical) 前 16 字节，8 组 4 位大写十六进制；
  canonical 由 MachineGuid、系统盘卷序列号、SMBIOS Type-1 UUID 组成。
- 判定顺序：格式 → 签名 → 绑定指纹 → 签发时间（允许 2 天时钟偏差）→ 到期。

为什么引擎也要验：桌面端闸门可被拆包绕过，本机引擎 HTTP 端口也能直连。
引擎在 ``POST /api/runs`` 收到 ``mode=live`` 时再验一次，才算"双端都拦"。
这只抬高门槛，不替代 kktrade 的下单令牌：端口仍在本机，能改 Python 的人照样能绕。
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PUBLIC_KEY_B64 = "2aBVXnx0xewZaiA2vTTH9vzzYE6zZbTRB2V8uDc4noc="
LICENSE_FORMAT = "kkquant-license-v1"
LICENSE_FILE_FORMAT = "kkquant-license-file-v1"
LICENSE_FILE_NAME = "license.json"
APP_DATA_DIR = "com.kk.desktop"
FINGERPRINT_SALT = b"KKQuant/device-fingerprint/v1/2026-12"
CLOCK_SKEW_SECS = 2 * 86400

LIVE_FEATURE = "live"


class LicenseError(Exception):
    """许可不可用；``code`` 与桌面端 reason 取值保持一致。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class LicenseStatus:
    authorized: bool
    reason: str
    detail: str
    licensee: str | None = None
    edition: str | None = None
    features: list[str] = field(default_factory=list)
    expires_at: str | None = None
    days_left: int | None = None
    license_id: str | None = None
    fingerprint: str = ""

    def has(self, feature: str) -> bool:
        return feature in self.features


# --- 设备指纹 -----------------------------------------------------------------


def normalize_component(raw: str | None) -> str | None:
    """去空白/大括号/连字符并转小写；全 0 或全 f 视为厂商未写入。"""
    if not raw:
        return None
    cleaned = "".join(
        ch for ch in raw.strip().strip("{}").lower() if not ch.isspace() and ch != "-"
    )
    if not cleaned or set(cleaned) <= {"0", "f"}:
        return None
    return cleaned


def _machine_guid() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            return str(value)
    except OSError:
        return None


def _volume_serial() -> int | None:
    if sys.platform != "win32":
        return None
    try:
        drive = os.environ.get("SYSTEMDRIVE") or "C:"
        root = ctypes.c_wchar_p(drive + "\\")
        serial = ctypes.c_uint()
        max_len = ctypes.c_uint()
        flags = ctypes.c_uint()
        fs_name = ctypes.create_unicode_buffer(256)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(  # type: ignore[attr-defined]
            root,
            None,
            0,
            ctypes.byref(serial),
            ctypes.byref(max_len),
            ctypes.byref(flags),
            fs_name,
            len(fs_name),
        )
        return int(serial.value) if ok else None
    except Exception:  # pragma: no cover - 环境相关
        return None


def _smbios_uuid() -> str | None:
    """读 SMBIOS Type-1 的 UUID；全 0 / 全 FF 视为未写入。"""
    if sys.platform != "win32":
        return None
    try:
        rsmb = 0x52534D42  # 'RSMB'
        size = ctypes.windll.kernel32.GetSystemFirmwareTable(  # type: ignore[attr-defined]
            rsmb, 0, None, 0
        )
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ctypes.windll.kernel32.GetSystemFirmwareTable(  # type: ignore[attr-defined]
            rsmb, 0, buf, size
        ):
            return None
        table = buf.raw[:size]
        pos = 8  # 8 字节头（含 SMBIOS 版本与长度）
        while pos + 4 <= len(table):
            stype = table[pos]
            length = table[pos + 1]
            if length < 4:
                break
            if stype == 1 and length >= 0x19 and pos + 0x18 <= len(table):
                raw = table[pos + 0x08 : pos + 0x18]
                if all(b == 0 for b in raw) or all(b == 0xFF for b in raw):
                    return None
                h = raw.hex()
                return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"
            # 跳过格式化区 + 字符串表（以两个连续 NUL 结束）
            nxt = pos + length
            while nxt + 1 < len(table) and not (table[nxt] == 0 and table[nxt + 1] == 0):
                nxt += 1
            pos = nxt + 2
        return None
    except Exception:  # pragma: no cover - 环境相关
        return None


def fingerprint_from_parts(
    machine_guid: str | None, volume_serial: int | None, smbios_uuid: str | None
) -> tuple[str, int] | None:
    """纯函数：组件 → (指纹, 组件数)；便于单测。0 个组件返回 None。"""
    guid = normalize_component(machine_guid)
    serial = volume_serial if volume_serial else None
    uuid = normalize_component(smbios_uuid)
    components = sum(x is not None for x in (guid, serial, uuid))
    if components == 0:
        return None
    canonical = ""
    if guid:
        canonical += f"machine_guid={guid}\n"
    if serial:
        canonical += f"volume_serial={serial:08x}\n"
    if uuid:
        canonical += f"smbios_uuid={uuid}\n"
    digest = hashlib.sha256(FINGERPRINT_SALT + b"\n" + canonical.encode()).digest()
    hexed = digest[:16].hex().upper()
    grouped = "-".join(hexed[i : i + 4] for i in range(0, len(hexed), 4))
    return grouped, components


_fp_cache: tuple[str, int] | None = None
_fp_loaded = False


def device_fingerprint() -> tuple[str, int] | None:
    global _fp_cache, _fp_loaded
    if _fp_loaded:
        return _fp_cache
    _fp_cache = fingerprint_from_parts(_machine_guid(), _volume_serial(), _smbios_uuid())
    _fp_loaded = True
    return _fp_cache


# --- 许可文件 -----------------------------------------------------------------


def license_path() -> Path | None:
    override = os.environ.get("KKQUANT_LICENSE_FILE")
    if override:
        return Path(override)
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if not appdata:
            return None
        return Path(appdata) / APP_DATA_DIR / LICENSE_FILE_NAME
    return None


def _b64decode(value: Any, what: str) -> bytes:
    try:
        return base64.b64decode(str(value), validate=True)
    except Exception as exc:  # noqa: BLE001
        raise LicenseError("bad_format", f"{what} 不是合法 base64") from exc


def verify_license_bytes(raw: bytes) -> dict[str, Any]:
    """验签名并返回 payload；不校验绑定与到期。"""
    try:
        doc = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise LicenseError("bad_format", "许可文件不是合法 JSON") from exc
    if not isinstance(doc, dict) or doc.get("format") != LICENSE_FILE_FORMAT:
        raise LicenseError("bad_format", "许可文件格式不支持")
    payload_bytes = _b64decode(doc.get("payload"), "payload")
    sig = _b64decode(doc.get("sig"), "sig")

    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBLIC_KEY_B64))
        key.verify(sig, payload_bytes)
    except (InvalidSignature, ValueError) as exc:
        raise LicenseError("bad_signature", "许可签名校验失败（文件被改动或非本产品签发）") from exc

    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise LicenseError("bad_format", "许可 payload 不是合法 JSON") from exc
    if not isinstance(payload, dict) or payload.get("format") != LICENSE_FORMAT:
        raise LicenseError("bad_format", "许可内容格式不支持")
    return payload


def _norm_fp(value: str) -> str:
    return "".join(ch for ch in value.upper() if ch.isalnum())


def evaluate(
    payload: dict[str, Any], local_fp: str, now: float | None = None
) -> LicenseStatus:
    """绑定 / 签发时间 / 到期判定；签名与格式已在 ``verify_license_bytes`` 通过。"""
    now = time.time() if now is None else now
    licensee = payload.get("licensee")
    edition = payload.get("edition")
    features = [str(f) for f in payload.get("features") or []]
    expires_at = payload.get("expires_at")
    license_id = payload.get("license_id")

    def status(authorized: bool, reason: str, detail: str,
               days_left: int | None = None) -> LicenseStatus:
        return LicenseStatus(
            authorized=authorized,
            reason=reason,
            detail=detail,
            licensee=licensee,
            edition=edition,
            features=features,
            expires_at=expires_at,
            days_left=days_left,
            license_id=license_id,
            fingerprint=local_fp,
        )

    bound = str(payload.get("fingerprint") or "")
    if _norm_fp(bound) != _norm_fp(local_fp):
        return status(False, "fingerprint_mismatch", "许可与本机设备指纹不匹配")

    issued = int(payload.get("issued_epoch") or 0)
    if issued > now + CLOCK_SKEW_SECS:
        return status(False, "not_yet_valid", "许可签发时间晚于本机时间，请校准系统时钟")

    expires = int(payload.get("expires_epoch") or 0)
    days_left = int((expires - now) // 86400)
    if expires <= now:
        return status(False, "expired", f"许可已于 {expires_at or expires} 到期", days_left)

    return status(True, "ok", "已授权", days_left)


def license_status(now: float | None = None) -> LicenseStatus:
    """读本机许可并判定；任何失败都返回结构化 reason，不抛异常。"""
    file_path = license_path()
    fp = device_fingerprint()
    local_fp = fp[0] if fp else ""
    if fp is None:
        return LicenseStatus(False, "fingerprint_unavailable",
                             "读不到设备指纹，无法校验许可", fingerprint="")
    if file_path is None or not file_path.exists():
        return LicenseStatus(False, "no_license", f"未找到许可文件（{file_path}）",
                             fingerprint=local_fp)
    try:
        payload = verify_license_bytes(file_path.read_bytes())
    except LicenseError as exc:
        return LicenseStatus(False, exc.code, exc.message, fingerprint=local_fp)
    except OSError as exc:
        return LicenseStatus(False, "no_license", f"许可文件读取失败：{exc}",
                             fingerprint=local_fp)
    return evaluate(payload, local_fp, now)


REASON_TEXT = {
    "no_license": "未导入许可文件",
    "bad_signature": "许可签名校验失败（文件被改动或非本产品签发）",
    "bad_format": "许可文件格式不支持",
    "fingerprint_mismatch": "许可与本机设备指纹不匹配",
    "fingerprint_unavailable": "读不到本机设备指纹，无法校验许可",
    "not_yet_valid": "许可签发时间晚于本机时间，请校准系统时钟",
    "expired": "许可已到期",
}


def live_entitlement(now: float | None = None) -> tuple[bool, str]:
    """实盘准入：已授权且许可含 ``live``。返回 (是否允许, 拒绝原因)。"""
    status = license_status(now)
    if not status.authorized:
        reason = REASON_TEXT.get(status.reason) or status.detail or "未授权"
        return False, f"实盘需要有效许可：{reason}"
    if not status.has(LIVE_FEATURE):
        return False, "当前许可未包含「实盘交易」权限"
    return True, ""


def enforcement_enabled() -> bool:
    """发行版策略：默认不强制（普通用户安装即用）。

    受控发行版启动引擎时设置 ``KKQUANT_LICENSE_ENFORCE=1`` 才拦实盘；
    与桌面端 ``src/license/policy.ts`` 的开关语义一致。
    """
    return os.environ.get("KKQUANT_LICENSE_ENFORCE", "").strip().lower() in {"1", "true", "yes", "on"}


def live_allowed(now: float | None = None) -> tuple[bool, str]:
    """实盘入口最终判定：未开启强制时一律放行，开启后才走许可校验。"""
    if not enforcement_enabled():
        return True, ""
    return live_entitlement(now)

"""KKQuant 离线许可签发工具（发布者本地使用，不进客户端）。

用法：
  # 1) 生成一对密钥：私钥写到仓库外的 .security/，公钥贴进
  #    src-tauri/src/license.rs 的 PUBLIC_KEY_B64（只需一次）
  python scripts/license_tool.py keygen --out D:\\IdeaProjects\\.security\\kkquant-license.pem

  # 2) 给用户报上来的设备指纹签发许可
  python scripts/license_tool.py issue \
      --key D:\\IdeaProjects\\.security\\kkquant-license.pem \
      --fingerprint "2CA1-8C57-57D1-C98D-B398-5339-E6DD-48CD" \
      --licensee "张三 / 13800000000" \
      --edition pro --features sim,live,cloud \
      --expires 2027-12-31 \
      --out license.json

  # 3) 查看/自检
  python scripts/license_tool.py inspect license.json

许可文件结构（客户端只认这个）：
  { "format": "kkquant-license-v1", "payload": "<base64 原始字节>", "sig": "<base64 Ed25519 签名>" }

签名对象是 **payload 的原始字节**（签发时 json.dumps 一次定稿），不是重新序列化后的
JSON——这样验签端不需要做 JSON 规范化，也不会因为键顺序/空格差异导致验签失败。
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import sys
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

FORMAT = "kkquant-license-v1"
FILE_FORMAT = "kkquant-license-file-v1"
CST = dt.timezone(dt.timedelta(hours=8))


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def warn(msg: str) -> None:
    print(f"[warn] {msg}", file=sys.stderr)


def cmd_keygen(args: argparse.Namespace) -> int:
    out = Path(args.out)
    if out.exists() and not args.force:
        print(f"拒绝覆盖已有私钥：{out}（确需重签所有许可请加 --force）", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    out.write_bytes(pem)
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass
    pub_raw = key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    print(f"私钥已写入：{out}")
    print("公钥（base64 raw，贴到 src-tauri/src/license.rs 的 PUBLIC_KEY_B64）：")
    print(b64(pub_raw))
    print("\nRust 常量片段：")
    print(f'const PUBLIC_KEY_B64: &str = "{b64(pub_raw)}";')
    return 0


def parse_expires(value: str) -> tuple[int, str]:
    """接受 2027-12-31 / 2027-12-31T23:59:59 / ISO8601；无时区按 +08:00。"""
    raw = value.strip()
    if "T" not in raw:
        parsed = dt.datetime.strptime(raw, "%Y-%m-%d").replace(
            hour=23, minute=59, second=59, tzinfo=CST
        )
    else:
        parsed = dt.datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=CST)
    return int(parsed.timestamp()), parsed.isoformat()


def cmd_issue(args: argparse.Namespace) -> int:
    key_path = Path(args.key)
    if not key_path.exists():
        print(f"私钥不存在：{key_path}", file=sys.stderr)
        return 2
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        print("私钥不是 Ed25519", file=sys.stderr)
        return 2

    fingerprint = args.fingerprint.strip().upper()
    if not fingerprint:
        print("必须提供设备指纹", file=sys.stderr)
        return 2
    if fingerprint.count("-") != 7:
        warn("指纹不是 8 组格式，确认没有抄错？")

    issued_epoch = int(time.time())
    issued_at = dt.datetime.now(CST).isoformat(timespec="seconds")
    expires_epoch, expires_at = parse_expires(args.expires)

    features = [f.strip() for f in (args.features or "").split(",") if f.strip()]
    payload = {
        "format": FORMAT,
        "license_id": args.license_id or uuid.uuid4().hex,
        "fingerprint": fingerprint,
        "licensee": args.licensee,
        "edition": args.edition,
        "features": features,
        "issued_epoch": issued_epoch,
        "issued_at": issued_at,
        "expires_epoch": expires_epoch,
        "expires_at": expires_at,
    }
    payload_bytes = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    sig = key.sign(payload_bytes)

    doc = {
        "format": FILE_FORMAT,
        "payload": b64(payload_bytes),
        "sig": b64(sig),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"许可已签发：{out}")
    print(f"license_id = {payload['license_id']}")
    print(f"fingerprint = {fingerprint}")
    print(f"licensee = {args.licensee} / edition={args.edition} / features={features}")
    print(f"有效期至 {expires_at}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    doc = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if doc.get("format") != FILE_FORMAT:
        print("不是 KKQuant 许可文件", file=sys.stderr)
        return 2
    payload_bytes = base64.b64decode(doc["payload"])
    payload = json.loads(payload_bytes)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    exp = payload.get("expires_epoch")
    if exp:
        left = exp - int(time.time())
        print(f"剩余 {left // 86400} 天（{payload.get('expires_at')}）")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KKQuant 离线许可签发")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_keygen = sub.add_parser("keygen", help="生成 Ed25519 密钥对")
    p_keygen.add_argument("--out", required=True)
    p_keygen.add_argument("--force", action="store_true")
    p_keygen.set_defaults(func=cmd_keygen)

    p_issue = sub.add_parser("issue", help="给设备指纹签发许可")
    p_issue.add_argument("--key", required=True)
    p_issue.add_argument("--fingerprint", required=True)
    p_issue.add_argument("--licensee", default="")
    p_issue.add_argument("--edition", default="pro")
    p_issue.add_argument("--features", default="sim,live,cloud")
    p_issue.add_argument("--expires", required=True)
    p_issue.add_argument("--license-id", default="")
    p_issue.add_argument("--out", required=True)
    p_issue.set_defaults(func=cmd_issue)

    p_inspect = sub.add_parser("inspect", help="查看许可内容")
    p_inspect.add_argument("file")
    p_inspect.set_defaults(func=cmd_inspect)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

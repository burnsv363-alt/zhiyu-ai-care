"""演示数据准备（一次性）：上传自编 KB 稿并人审通过。仅对演示库操作。"""
import json
import mimetypes
import sys
import urllib.request
import uuid
from http.cookiejar import CookieJar
from pathlib import Path

BASE = "http://127.0.0.1:3000"
ROOT = Path(__file__).resolve().parents[1]

jar = CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def post_json(path: str, body: dict) -> dict:
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with opener.open(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def get_json(path: str) -> dict:
    req = urllib.request.Request(BASE + path)
    with opener.open(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def multipart(fields: dict[str, str], file_path: Path, file_field="file") -> tuple[bytes, str]:
    boundary = "----zhiyu" + uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
    ctype = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    out.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{file_path.name}\"\r\n"
               f"Content-Type: {ctype}\r\n\r\n".encode("utf-8"))
    out.append(file_path.read_bytes())
    out.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(out), boundary


def main() -> None:
    post_json("/api/auth/login", {"username": "admin", "password": "zhiyu-dev-2026"})
    docs = get_json("/api/admin/kb/documents")["documents"]
    existing = [d for d in docs if d["title"] == "护理知识自编稿v1"]
    if existing:
        print("已存在文档：", [(d["id"], d["status"]) for d in existing])
        did = existing[0]["id"]
    else:
        body, boundary = multipart({
            "title": "护理知识自编稿v1",
            "category": "日常护理",
            "license_note": "团队自编·待专业审查",
            "simulated": "false",
        }, ROOT / "docs" / "kb_draft" / "护理知识自编稿v1.md")
        req = urllib.request.Request(BASE + "/api/admin/kb/documents", data=body, method="POST",
                                     headers={"Content-Type": "multipart/form-data; boundary=" + body.split(b"\r\n")[0].decode()[2:]})
        with opener.open(req, timeout=120) as r:
            res = json.loads(r.read().decode("utf-8"))
        did = res["document_id"]
        print("上传成功：", res)
    r = post_json(f"/api/admin/kb/documents/{did}/review", {"status": "confirmed", "reviewed": True})
    print("人审：", r)


if __name__ == "__main__":
    sys.exit(main())
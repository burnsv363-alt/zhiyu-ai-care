"""老人档案：护理员可查，管理员可建/改。授权状态（consent）S4 加入。"""
import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from core import db
from core.audit import audit, new_id, now
from core.auth import get_account, require_admin, require_password_changed

router = APIRouter(prefix="/api/persons", tags=["persons"])


PROFILE_FIELDS = ("gender", "birth_year", "care_level", "mobility", "diet_texture",
                  "allergies", "communication", "emergency_name", "emergency_phone", "admitted_on",
                  "dysphagia", "diet_taboo")
DYSPHAGIA_LEVELS = ("无", "轻度", "中度", "重度")


class CreateReq(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    preferred_name: str | None = Field(default=None, max_length=64)
    bed_no: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=500)
    gender: str | None = Field(default=None, max_length=16)
    birth_year: int | None = Field(default=None, ge=1900, le=2026)
    care_level: str | None = Field(default=None, max_length=32)
    mobility: str | None = Field(default=None, max_length=100)
    diet_texture: str | None = Field(default=None, max_length=100)
    allergies: str | None = Field(default=None, max_length=200)
    communication: str | None = Field(default=None, max_length=200)
    emergency_name: str | None = Field(default=None, max_length=64)
    emergency_phone: str | None = Field(default=None, max_length=32)
    admitted_on: str | None = Field(default=None, max_length=10)
    history: list[str] = Field(default_factory=list, max_length=20)
    dysphagia: str | None = Field(default=None, pattern=r"^(无|轻度|中度|重度)?$")
    diet_taboo: str | None = Field(default=None, max_length=200)


class PatchReq(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    preferred_name: str | None = Field(default=None, max_length=64)
    bed_no: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=500)
    gender: str | None = Field(default=None, max_length=16)
    birth_year: int | None = Field(default=None, ge=1900, le=2026)
    care_level: str | None = Field(default=None, max_length=32)
    mobility: str | None = Field(default=None, max_length=100)
    diet_texture: str | None = Field(default=None, max_length=100)
    allergies: str | None = Field(default=None, max_length=200)
    communication: str | None = Field(default=None, max_length=200)
    emergency_name: str | None = Field(default=None, max_length=64)
    emergency_phone: str | None = Field(default=None, max_length=32)
    admitted_on: str | None = Field(default=None, max_length=10)
    history: list[str] | None = Field(default=None, max_length=20)
    dysphagia: str | None = Field(default=None, pattern=r"^(无|轻度|中度|重度)?$")
    diet_taboo: str | None = Field(default=None, max_length=200)


def _clean_history(items: list[str]) -> list[str]:
    out = []
    for it in items:
        t = it.strip()[:32]
        if t and t not in out:
            out.append(t)
    return out[:20]


def _public(row) -> dict:
    base = {"id": row["id"], "name": row["name"], "preferred_name": row["preferred_name"],
            "bed_no": row["bed_no"], "note": row["note"], "status": row["status"],
            "created_at": row["created_at"]}
    for k in PROFILE_FIELDS:
        base[k] = row[k]
    base["history"] = json.loads(row["history_tags"] or "[]")
    return base


@router.get("")
def list_persons(account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM person WHERE status = 'active' ORDER BY bed_no, name").fetchall()
        return {"persons": [_public(r) for r in rows]}
    finally:
        conn.close()


@router.post("")
def create_person(body: CreateReq, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        pid = new_id("p")
        cols = ("id", "name", "preferred_name", "bed_no", "note") + PROFILE_FIELDS + \
               ("history_tags", "created_by", "created_at", "updated_at")
        vals = (pid, body.name, body.preferred_name, body.bed_no, body.note) + \
               tuple(getattr(body, k) for k in PROFILE_FIELDS) + \
               (json.dumps(_clean_history(body.history), ensure_ascii=False),
                admin["username"], now(), now())
        conn.execute(f"INSERT INTO person ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
        audit(conn, admin["username"], "admin", "person_create", f"person/{pid}", None, body.name)
        conn.commit()
        row = conn.execute("SELECT * FROM person WHERE id = ?", (pid,)).fetchone()
        return {"person": _public(row)}
    finally:
        conn.close()


@router.get("/{person_id}")
def get_person(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
        if row is None:
            raise LookupError("档案不存在")
        return {"person": _public(row)}
    finally:
        conn.close()


@router.patch("/{person_id}")
def patch_person(person_id: str, body: PatchReq, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
        if row is None:
            raise LookupError("档案不存在")
        dump = body.model_dump()
        history = dump.pop("history")
        updates = {}
        for k, v in dump.items():
            if k in body.model_fields_set:
                if k == "name" and (v is None or not str(v).strip()):
                    raise ValueError("姓名不能为空")
                updates[k] = v
            elif v is not None:
                updates[k] = v
        if history is not None:
            updates["history_tags"] = json.dumps(_clean_history(history), ensure_ascii=False)
        if not updates:
            raise ValueError("没有要修改的字段")
        before = {k: row[k] for k in updates}
        sets = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE person SET {sets}, updated_at = ? WHERE id = ?",
                     (*updates.values(), now(), person_id))
        audit(conn, admin["username"], "admin", "person_update", f"person/{person_id}",
              json.dumps(before, ensure_ascii=False), json.dumps(updates, ensure_ascii=False))
        conn.commit()
        row = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
        return {"person": _public(row)}
    finally:
        conn.close()


class ContactReq(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    relation: str = Field(default="", max_length=32)
    phone: str = Field(default="", max_length=32)
    is_primary: bool = False
    note: str = Field(default="", max_length=200)


def _contact_public(row) -> dict:
    return {"id": row["id"], "name": row["name"], "relation": row["relation"], "phone": row["phone"],
            "is_primary": bool(row["is_primary"]), "note": row["note"], "created_at": row["created_at"]}


@router.get("/{person_id}/contacts")
def list_contacts(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM person_contact WHERE person_id = ? ORDER BY is_primary DESC, created_at",
            (person_id,)).fetchall()
        return {"contacts": [_contact_public(r) for r in rows]}
    finally:
        conn.close()


@router.post("/{person_id}/contacts")
def add_contact(person_id: str, body: ContactReq, admin: dict = Depends(require_admin)) -> dict:
    name = body.name.strip()
    if not name:
        raise ValueError("联系人姓名不能为空")
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        cid = new_id("pc")
        if body.is_primary:
            conn.execute("UPDATE person_contact SET is_primary = 0 WHERE person_id = ?", (person_id,))
        conn.execute(
            "INSERT INTO person_contact (id, person_id, name, relation, phone, is_primary, note, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (cid, person_id, name, body.relation.strip(), body.phone.strip(),
             1 if body.is_primary else 0, body.note.strip(), now()))
        audit(conn, admin["username"], "admin", "person_contact_add", f"person/{person_id}", None,
              f"{name}（{body.relation.strip() or '未填关系'}）")
        conn.commit()
        rows = conn.execute(
            "SELECT * FROM person_contact WHERE person_id = ? ORDER BY is_primary DESC, created_at",
            (person_id,)).fetchall()
        return {"contacts": [_contact_public(r) for r in rows]}
    finally:
        conn.close()


@router.delete("/{person_id}/contacts/{contact_id}")
def drop_contact(person_id: str, contact_id: str, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM person_contact WHERE id = ? AND person_id = ?",
                           (contact_id, person_id)).fetchone()
        if row is None:
            raise LookupError("联系人不存在")
        conn.execute("DELETE FROM person_contact WHERE id = ?", (contact_id,))
        audit(conn, admin["username"], "admin", "person_contact_remove", f"person/{person_id}",
              row["name"], None)
        conn.commit()
        rows = conn.execute(
            "SELECT * FROM person_contact WHERE person_id = ? ORDER BY is_primary DESC, created_at",
            (person_id,)).fetchall()
        return {"contacts": [_contact_public(r) for r in rows]}
    finally:
        conn.close()
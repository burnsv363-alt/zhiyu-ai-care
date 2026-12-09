"""S1 档案红线：护理员可查不可建；管理员建/改留痕；未知 404。"""


def test_caregiver_can_list_but_not_create(seeded, login):
    login(seeded, "huli")
    assert seeded.get("/api/persons").status_code == 200
    r = seeded.post("/api/persons", json={"name": "测试老人"})
    assert r.status_code == 403


def test_admin_create_and_audit(seeded, login):
    login(seeded, "admin")
    r = seeded.post("/api/persons", json={"name": "王阿姨", "preferred_name": "王阿姨", "bed_no": "307"})
    assert r.status_code == 200
    pid = r.json()["person"]["id"]
    assert seeded.get(f"/api/persons/{pid}").status_code == 200
    audit = seeded.get("/api/admin/audit").json()["audit"]
    assert any(a["action"] == "person_create" and a["target"] == f"person/{pid}" for a in audit)


def test_patch_leaves_before_after(seeded, login):
    login(seeded, "admin")
    pid = seeded.post("/api/persons", json={"name": "王阿姨", "bed_no": "307"}).json()["person"]["id"]
    r = seeded.patch(f"/api/persons/{pid}", json={"bed_no": "308"})
    assert r.status_code == 200
    assert r.json()["person"]["bed_no"] == "308"
    audit = seeded.get("/api/admin/audit").json()["audit"]
    entry = next(a for a in audit if a["action"] == "person_update")
    assert "307" in entry["before"] and "308" in entry["after"]


def test_unknown_person_404(seeded, login):
    login(seeded, "huli")
    assert seeded.get("/api/persons/p-nope").status_code == 404


def test_persons_require_login(seeded):
    assert seeded.get("/api/persons").status_code == 401


def test_empty_patch_rejected(seeded, login):
    login(seeded, "admin")
    pid = seeded.post("/api/persons", json={"name": "王阿姨"}).json()["person"]["id"]
    assert seeded.patch(f"/api/persons/{pid}", json={}).status_code == 400

def test_profile_fields_create_patch_public(seeded, login):
    login(seeded, "admin")
    r = seeded.post("/api/persons", json={
        "name": " profile 老人", "bed_no": "902", "gender": "女", "birth_year": 1948,
        "care_level": "二级照护", "mobility": "助行器慢行", "diet_texture": "软食",
        "allergies": "青霉素过敏", "communication": "耳背靠右大声",
        "emergency_name": "张三", "emergency_phone": "13800000000", "admitted_on": "2026-01-05"})
    assert r.status_code == 200, r.text
    p = r.json()["person"]
    assert p["birth_year"] == 1948 and p["allergies"] == "青霉素过敏"
    pid = p["id"]
    r = seeded.patch(f"/api/persons/{pid}", json={"diet_texture": "糊状", "care_level": "一级照护"})
    assert r.status_code == 200, r.text
    assert r.json()["person"]["diet_texture"] == "糊状"
    login(seeded, "huli")
    got = seeded.get(f"/api/persons/{pid}").json()["person"]
    assert got["mobility"] == "助行器慢行" and got["emergency_phone"] == "13800000000"
    tv = seeded.get(f"/api/persons/{pid}/takeover").json()
    assert tv["person"]["care_level"] == "一级照护"


def test_profile_birth_year_range_rejected(seeded, login):
    login(seeded, "admin")
    r = seeded.post("/api/persons", json={"name": "x", "birth_year": 1800})
    assert r.status_code == 422 or r.status_code == 400

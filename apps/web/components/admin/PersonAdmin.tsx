"use client";

import { useCallback, useEffect, useState } from "react";
import { api, errText, type Person, type PersonContact } from "../../lib/api";
import { IconClose } from "../Icon";
import { ConfirmDialog, StatusBadge } from "../ui";
import FamilyVoicePanel from "./FamilyVoicePanel";

const HISTORY_PRESET = ["高血压", "糖尿病", "阿尔茨海默症", "冠心病", "脑卒中后遗症",
  "慢阻肺", "骨质疏松", "帕金森", "抑郁", "其他"] as const;
const DYSPHAGIA = ["无", "轻度", "中度", "重度"] as const;
const CARE_LEVELS = ["一级照护", "二级照护", "三级照护", "专护"] as const;
const MOBILITY = ["自主行走", "助行器慢行", "轮椅协助转移", "卧床"] as const;
const DIET_TEXTURE = ["普食", "软食", "糊状", "流质"] as const;
const GENDER = ["女", "男"] as const;

export interface PersonForm {
  name: string; preferred_name: string; bed_no: string; note: string;
  gender: string; birth_year: string; care_level: string; mobility: string; diet_texture: string;
  allergies: string; communication: string; emergency_name: string; emergency_phone: string;
  admitted_on: string; dysphagia: string; diet_taboo: string; history: string[];
}

export const EMPTY_FORM: PersonForm = {
  name: "", preferred_name: "", bed_no: "", note: "", gender: "", birth_year: "", care_level: "",
  mobility: "", diet_texture: "", allergies: "", communication: "", emergency_name: "",
  emergency_phone: "", admitted_on: "", dysphagia: "", diet_taboo: "", history: [],
};

export function formOf(p: Person): PersonForm {
  return {
    name: p.name, preferred_name: p.preferred_name ?? "", bed_no: p.bed_no ?? "", note: p.note ?? "",
    gender: p.gender ?? "", birth_year: p.birth_year != null ? String(p.birth_year) : "",
    care_level: p.care_level ?? "", mobility: p.mobility ?? "", diet_texture: p.diet_texture ?? "",
    allergies: p.allergies ?? "", communication: p.communication ?? "",
    emergency_name: p.emergency_name ?? "", emergency_phone: p.emergency_phone ?? "",
    admitted_on: p.admitted_on ?? "", dysphagia: p.dysphagia ?? "", diet_taboo: p.diet_taboo ?? "",
    history: p.history ?? [],
  };
}

function payloadOf(f: PersonForm, clearEmpty: boolean) {
  const opt = (v: string) => (clearEmpty ? v.trim() : v.trim() || undefined);
  return {
    name: f.name.trim(), preferred_name: opt(f.preferred_name), bed_no: opt(f.bed_no),
    note: opt(f.note), gender: opt(f.gender),
    birth_year: f.birth_year ? Number(f.birth_year) : (clearEmpty ? null : undefined),
    care_level: opt(f.care_level), mobility: opt(f.mobility),
    diet_texture: opt(f.diet_texture), allergies: opt(f.allergies),
    communication: opt(f.communication), emergency_name: opt(f.emergency_name),
    emergency_phone: opt(f.emergency_phone), admitted_on: opt(f.admitted_on),
    dysphagia: opt(f.dysphagia), diet_taboo: opt(f.diet_taboo), history: f.history,
  };
}

/** 分组卡：每组一个标题 + 说明，字段多也不至于晕。 */
function Group({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <fieldset className="adm-group">
      <legend className="adm-group-title">{title}</legend>
      {hint && <p className="adm-group-hint">{hint}</p>}
      <div className="form-grid">{children}</div>
    </fieldset>
  );
}

function Picker({ label, value, options, onChange }: {
  label: string; value: string; options: readonly string[]; onChange: (v: string) => void;
}) {
  return (
    <div>
      <div className="adm-field-label">{label}</div>
      <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
        {options.map((o) => (
          <button key={o} type="button" className="btn btn-ghost" data-on={value === o}
                  aria-pressed={value === o} style={{ minHeight: 32, padding: "3px 10px", fontSize: 13 }}
                  onClick={() => onChange(value === o ? "" : o)}>{o}</button>
        ))}
      </div>
    </div>
  );
}

function HistoryPicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const [custom, setCustom] = useState("");
  const toggle = (h: string) => onChange(value.includes(h) ? value.filter((x) => x !== h) : [...value, h]);
  const add = () => {
    const t = custom.trim().slice(0, 32);
    if (t && !value.includes(t)) onChange([...value, t]);
    setCustom("");
  };
  return (
    <div style={{ gridColumn: "1 / -1" }}>
      <div className="adm-field-label">既往病史（可多选，也可自己加）</div>
      <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
        {HISTORY_PRESET.map((h) => (
          <button key={h} type="button" className="btn btn-ghost" data-on={value.includes(h)}
                  aria-pressed={value.includes(h)} style={{ minHeight: 32, padding: "3px 10px", fontSize: 13 }}
                  onClick={() => toggle(h)}>{h}</button>
        ))}
        {value.filter((h) => !(HISTORY_PRESET as readonly string[]).includes(h)).map((h) => (
          <button key={h} type="button" className="btn btn-ghost" data-on aria-pressed
                  style={{ minHeight: 32, padding: "3px 10px", fontSize: 13 }}
                  onClick={() => toggle(h)}>{h} <IconClose size={13} /></button>
        ))}
      </div>
      <div className="row" style={{ marginTop: 8, gap: 8 }}>
        <input className="input" style={{ maxWidth: 240 }} placeholder="自定义病史（如：癫痫）" value={custom}
               onChange={(e) => setCustom(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
        <button type="button" className="btn btn-ghost" style={{ minHeight: 34, padding: "4px 12px", fontSize: 13 }}
                disabled={!custom.trim()} onClick={add}>加入</button>
      </div>
    </div>
  );
}

/** 家属/紧急联系人：可增删，谁主责一眼看得出。 */
function Contacts({ personId }: { personId: string }) {
  const [list, setList] = useState<PersonContact[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState({ name: "", relation: "", phone: "", is_primary: false, note: "" });

  const load = useCallback(async () => {
    try {
      const r = await api.contacts(personId);
      setList(r.contacts);
    } catch (e) {
      setErr(errText(e));
    }
  }, [personId]);
  useEffect(() => { void load(); }, [load]);

  async function add() {
    if (!draft.name.trim()) { setErr("联系人得有名字"); return; }
    setBusy(true);
    setErr("");
    try {
      await api.createContact(personId, {
        name: draft.name.trim(), relation: draft.relation.trim(), phone: draft.phone.trim(),
        is_primary: draft.is_primary, note: draft.note.trim(),
      });
      setDraft({ name: "", relation: "", phone: "", is_primary: false, note: "" });
      await load();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  const [confirmDel, setConfirmDel] = useState<PersonContact | null>(null);

  async function remove(id: string) {
    setBusy(true);
    try {
      await api.removeContact(personId, id);
      await load();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <fieldset className="adm-group">
      <legend className="adm-group-title">家属与紧急联系人（可增删）</legend>
      <p className="adm-group-hint">主联系人只留一个：通知先打给他/她。这里的人会出现在家属端与交班视图。</p>
      {list.length === 0 && <p className="muted text-sm mt-0 mb-2">还没有联系人。</p>}
      {list.length > 0 && (
        <div className="table-wrap mb-3">
          <table className="table">
            <thead><tr><th>称呼</th><th>关系</th><th>电话</th><th>备注</th><th>操作</th></tr></thead>
            <tbody>
              {list.map((c) => (
                <tr key={c.id}>
                  <td>{c.name}{c.is_primary ? <span className="ml-1"><StatusBadge tone="ok">主责</StatusBadge></span> : null}</td>
                  <td>{c.relation || "—"}</td>
                  <td>{c.phone || "—"}</td>
                  <td className="muted">{c.note || "—"}</td>
                  <td>
                    <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => setConfirmDel(c)}>
                      删除
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="row">
        <input className="input w-xs" placeholder="称呼（如：王建国）" value={draft.name}
               onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        <input className="input w-xs" placeholder="关系（女儿）" value={draft.relation}
               onChange={(e) => setDraft({ ...draft, relation: e.target.value })} />
        <input className="input w-xs" placeholder="电话" value={draft.phone}
               onChange={(e) => setDraft({ ...draft, phone: e.target.value })} />
        <input className="input w-xs" placeholder="备注（可空）" value={draft.note}
               onChange={(e) => setDraft({ ...draft, note: e.target.value })} />
        <button type="button" className="btn btn-ghost btn-sm" data-on={draft.is_primary}
                aria-pressed={draft.is_primary}
                onClick={() => setDraft({ ...draft, is_primary: !draft.is_primary })}>
          {draft.is_primary ? "设为主联系人" : "设为联系人"}
        </button>
        <button type="button" className="btn btn-main btn-sm" disabled={busy} onClick={() => void add()}>加一个</button>
      </div>
      {err && <p className="err-line mt-2" role="alert">{err}</p>}
      <ConfirmDialog
        open={confirmDel !== null}
        title={`确认删除联系人「${confirmDel?.name ?? ""}」？`}
        body="删除后该联系人将不再出现在紧急联系与交班视图中，操作会写入留痕。"
        confirmLabel="确认删除"
        danger
        busy={busy}
        onCancel={() => setConfirmDel(null)}
        onConfirm={() => {
          if (!confirmDel) return;
          const id = confirmDel.id;
          setConfirmDel(null);
          void remove(id);
        }}
      />
    </fieldset>
  );
}

export default function PersonAdmin({ person, onDone, onCancel }: {
  person?: Person; onDone: (msg: string) => void; onCancel?: () => void;
}) {
  const editing = Boolean(person);
  const [f, setF] = useState<PersonForm>(person ? formOf(person) : EMPTY_FORM);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { setF(person ? formOf(person) : EMPTY_FORM); }, [person]);

  const set = <K extends keyof PersonForm>(k: K, v: PersonForm[K]) => setF((old) => ({ ...old, [k]: v }));

  async function submit() {
    if (!f.name.trim()) { setErr("姓名必填"); return; }
    if (f.birth_year && !/^\d{4}$/.test(f.birth_year.trim())) { setErr("出生年份写四位数字，如 1948"); return; }
    setBusy(true);
    setErr("");
    try {
      if (person) {
        await api.patchPerson(person.id, payloadOf(f, true));
        onDone("档案改好了，改了什么都会留痕");
      } else {
        const r = await api.createPerson(payloadOf(f, false));
        onDone(`档案建好了：${r.person.name}（${r.person.bed_no || "未填床号"}）。接着可以加家属联系人。`);
        setF(EMPTY_FORM);
      }
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card" data-zone="admin">
      <div className="card-head">
        <div className="k">{editing ? `编辑 ${person?.name} 的档案（会留痕）` : "新建档案"}</div>
        <span className="chip">{editing ? "改完点保存" : "带 * 的必填"}</span>
      </div>

      <Group title="基础信息" hint="名字和床号要跟机构台账一致，称呼写老人自己认的那一个。">
        <div><div className="adm-field-label">姓名 *</div>
          <input className="input" value={f.name} onChange={(e) => set("name", e.target.value)} /></div>
        <div><div className="adm-field-label">她认可的称呼</div>
          <input className="input" placeholder="如：王阿姨" value={f.preferred_name}
                 onChange={(e) => set("preferred_name", e.target.value)} /></div>
        <div><div className="adm-field-label">床号</div>
          <input className="input" placeholder="如：307" value={f.bed_no} onChange={(e) => set("bed_no", e.target.value)} /></div>
        <div><div className="adm-field-label">出生年份</div>
          <input className="input" placeholder="如：1948" value={f.birth_year}
                 onChange={(e) => set("birth_year", e.target.value)} /></div>
        <Picker label="性别" value={f.gender} options={GENDER} onChange={(v) => set("gender", v)} />
        <div><div className="adm-field-label">入住日期</div>
          <input className="input" placeholder="YYYY-MM-DD" value={f.admitted_on}
                 onChange={(e) => set("admitted_on", e.target.value)} /></div>
        <div style={{ gridColumn: "1 / -1" }}><div className="adm-field-label">备注（可空）</div>
          <input className="input" value={f.note} onChange={(e) => set("note", e.target.value)} /></div>
      </Group>

      <Group title="照护与行动" hint="这几项决定系统给的做法能不能落地：能不能走、会不会呛。">
        <Picker label="照护等级" value={f.care_level} options={CARE_LEVELS} onChange={(v) => set("care_level", v)} />
        <Picker label="行动能力" value={f.mobility} options={MOBILITY} onChange={(v) => set("mobility", v)} />
        <Picker label="吞咽困难" value={f.dysphagia} options={DYSPHAGIA} onChange={(v) => set("dysphagia", v)} />
      </Group>

      <Group title="饮食与过敏" hint="写清楚性状和禁忌，配餐、喂食、家属问起来都靠这几行。">
        <Picker label="饮食性状" value={f.diet_texture} options={DIET_TEXTURE} onChange={(v) => set("diet_texture", v)} />
        <div><div className="adm-field-label">饮食禁忌</div>
          <input className="input" placeholder="如：低盐、忌辛辣" value={f.diet_taboo}
                 onChange={(e) => set("diet_taboo", e.target.value)} /></div>
        <div><div className="adm-field-label">过敏与用药禁忌</div>
          <input className="input" placeholder="如：青霉素过敏" value={f.allergies}
                 onChange={(e) => set("allergies", e.target.value)} /></div>
      </Group>

      <Group title="病史与沟通" hint="病史影响风险判断，沟通偏好影响她听不听得懂。">
        <HistoryPicker value={f.history} onChange={(v) => set("history", v)} />
        <div style={{ gridColumn: "1 / -1" }}><div className="adm-field-label">沟通偏好</div>
          <input className="input" placeholder="如：耳背，靠右边大声说；说河南话更放松" value={f.communication}
                 onChange={(e) => set("communication", e.target.value)} /></div>
      </Group>

      <Group title="紧急联系人（档案字段）" hint="与下面可增删的联系人表并存：这里是最优先的那一个。">
        <div><div className="adm-field-label">姓名</div>
          <input className="input" value={f.emergency_name} onChange={(e) => set("emergency_name", e.target.value)} /></div>
        <div><div className="adm-field-label">电话</div>
          <input className="input" value={f.emergency_phone} onChange={(e) => set("emergency_phone", e.target.value)} /></div>
      </Group>

      {editing && person && <Contacts personId={person.id} />}
      {editing && person && <FamilyVoicePanel personId={person.id} />}

      {err && <p className="err-line" role="alert">{err}</p>}
      <div className="row" style={{ marginTop: 14 }}>
        <button className="btn btn-main" disabled={busy} onClick={() => void submit()}>
          {busy ? "保存中…" : editing ? "保存" : "创建档案"}
        </button>
        {onCancel && <button className="btn btn-ghost" onClick={onCancel}>关闭</button>}
      </div>
    </div>
  );
}

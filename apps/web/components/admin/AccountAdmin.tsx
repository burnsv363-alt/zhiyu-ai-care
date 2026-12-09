"use client";

import { useState } from "react";
import { api, errText, type Account } from "../../lib/api";
import { ConfirmDialog, ElderAvatar, StatusBadge } from "../ui";

const USERNAME_RE = /^[a-zA-Z0-9_-]{2,64}$/;

export default function AccountAdmin({ accounts, me, onChanged }: {
  accounts: Account[]; me: Account | null; onChanged: (msg: string) => void;
}) {
  const [form, setForm] = useState({ username: "", display_name: "", role: "caregiver", password: "" });
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const [resetFor, setResetFor] = useState<Account | null>(null);
  const [resetPw, setResetPw] = useState("");
  const [disableFor, setDisableFor] = useState<Account | null>(null);

  const usernameOk = USERNAME_RE.test(form.username.trim());
  const passwordOk = form.password.length >= 8;

  async function create() {
    if (!form.username.trim()) { setErr("先填用户名（字母、数字、下划线或连字符，2–64 位）"); return; }
    if (!usernameOk) { setErr("用户名只能是 2–64 位字母、数字、下划线或连字符；中文名请填「显示名」"); return; }
    if (!passwordOk) { setErr("初始密码至少 8 位"); return; }
    setBusy(true);
    setErr("");
    setOk("");
    try {
      const r = await api.createAccount({
        username: form.username.trim(),
        display_name: form.display_name.trim() || form.username.trim(),
        role: form.role,
        password: form.password,
      });
      setForm({ username: "", display_name: "", role: "caregiver", password: "" });
      setOk(`已建好：${r.account.display_name}（${r.account.username}，${r.account.role === "admin" ? "管理员" : "护理员"}）。把用户名和初始密码交给本人，首次登录会强制改密。`);
      onChanged(`账号建好了：${r.account.display_name}（${r.account.username}）。把用户名和初始密码交给本人，首次登录会强制改密。`);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function act(fn: () => Promise<unknown>, msg: string) {
    setBusy(true);
    setErr("");
    try {
      await fn();
      onChanged(msg);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="k">新建账号</div>
          <span className="chip">管理员建号 → 本人首登改密</span>
        </div>
        <div className="form-grid">
          <div>
            <div className="adm-field-label">用户名 *（字母数字 _ -）</div>
            <input className="input" autoComplete="off" placeholder="如：liuhuli" value={form.username}
                   aria-invalid={form.username.length > 0 && !usernameOk}
                   onChange={(e) => setForm({ ...form, username: e.target.value })} />
            {form.username.length > 0 && !usernameOk && (
              <p className="adm-field-hint err">只能用字母、数字、下划线、连字符（2–64 位）</p>
            )}
          </div>
          <div>
            <div className="adm-field-label">显示名（别人看到的名字）</div>
            <input className="input" autoComplete="off" placeholder="如：刘护理" value={form.display_name}
                   onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
          </div>
          <div>
            <div className="adm-field-label">角色</div>
            <select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="caregiver">护理员</option>
              <option value="admin">管理员</option>
            </select>
          </div>
          <div>
            <div className="adm-field-label">初始密码 *（≥8 位）</div>
            <input className="input" type="password" autoComplete="new-password" placeholder="交给本人，首登会强制改" value={form.password}
                   onChange={(e) => setForm({ ...form, password: e.target.value })} />
            {form.password.length > 0 && !passwordOk && <p className="adm-field-hint err">至少 8 位</p>}
          </div>
        </div>
        <p className="muted" style={{ fontSize: 12, margin: "10px 0 0" }}>
          未改初始密码前，这个账号只能用改密功能——防止共用初始口令直接干活。
        </p>
        {err && <p className="err-line" role="alert">{err}</p>}
        {ok && <p className="adm-field-hint" role="status" style={{ color: "var(--ok, #3f7d5a)" }}>{ok}</p>}
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn btn-main" disabled={busy}
                  onClick={() => void create()}>{busy ? "处理中…" : "创建账号"}</button>
        </div>
      </div>

      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="k">账号列表</div>
          <span className="chip">{accounts.length} 个</span>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>用户名</th><th>显示名</th><th>角色</th><th>状态</th><th>操作</th></tr></thead>
            <tbody>
              {accounts.map((a) => (
                <tr key={a.id}>
                  <td><code>{a.username}</code></td>
                  <td>
                    <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
                      <ElderAvatar name={a.display_name || a.username} seed={a.username} size={28} />
                      <span>{a.display_name}</span>
                    </span>
                  </td>
                  <td>
                    <StatusBadge tone={a.role === "admin" ? "brand" : "muted"}>
                      {a.role === "admin" ? "管理员" : "护理员"}
                    </StatusBadge>
                  </td>
                  <td>
                    {a.status === "active"
                      ? <StatusBadge tone="ok">在用</StatusBadge>
                      : <StatusBadge tone="muted">已停用</StatusBadge>}
                    {a.must_change_password === 1 && <StatusBadge tone="warn">待首登改密</StatusBadge>}
                  </td>
                  <td className="row">
                    {a.id === me?.id ? (
                      <StatusBadge tone="brand">当前登录</StatusBadge>
                    ) : a.status === "active" ? (
                      <button className="btn btn-ghost btn-sm" disabled={busy}
                              onClick={() => setDisableFor(a)}>停用</button>
                    ) : (
                      <button className="btn btn-ghost btn-sm" disabled={busy}
                              onClick={() => void act(() => api.enableAccount(a.id), `已启用 ${a.display_name}`)}>启用</button>
                    )}
                    <button className="btn btn-ghost btn-sm"
                            onClick={() => { setResetFor(a); setResetPw(""); }}>重置密码</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ConfirmDialog
          open={disableFor !== null}
          title={`确认停用「${disableFor?.display_name ?? ""}」？`}
          body="停用后对方的登录态会立刻失效，无法再登录护理工作台或管理台；之后随时可以重新启用。"
          confirmLabel="确认停用"
          danger
          busy={busy}
          onCancel={() => setDisableFor(null)}
          onConfirm={() => {
            if (!disableFor) return;
            const target = disableFor;
            setDisableFor(null);
            void act(() => api.disableAccount(target.id), `已停用 ${target.display_name}，对方的登录态立刻失效`);
          }}
        />
        {resetFor && (
          <div style={{ marginTop: 14, background: "var(--surface-2)", borderRadius: 12, padding: 14 }}>
            <div className="k">重置 {resetFor.display_name} 的密码（对方所有会话失效）</div>
            <div className="row">
              <input className="input" type="password" placeholder="新密码（≥8位）" value={resetPw}
                     onChange={(e) => setResetPw(e.target.value)} style={{ maxWidth: 280 }} />
              <button className="btn btn-main" disabled={resetPw.length < 8 || busy} onClick={() => void act(async () => {
                await api.resetPassword(resetFor.id, resetPw);
                setResetFor(null);
              }, "密码已重置，把新密码当面交给本人")}>确认重置</button>
              <button className="btn btn-ghost" onClick={() => setResetFor(null)}>取消</button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}

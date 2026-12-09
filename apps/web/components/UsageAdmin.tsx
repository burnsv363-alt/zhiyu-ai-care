"use client";

import { useCallback, useEffect, useState } from "react";
import { api, errText, type UsageStats } from "../lib/api";
import { IconSpark } from "./Icon";

const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

type DayRow = UsageStats["by_day"][number];

/** 按日双柱：会话（蓝）与被纠正/低置信（浅）。纯 SVG，不引图表库。 */
function DayChart({ data }: { data: DayRow[] }) {
  const W = 720, H = 190, PAD_L = 30, PAD_B = 26, PAD_T = 12;
  const innerW = W - PAD_L - 8, innerH = H - PAD_B - PAD_T;
  const max = Math.max(1, ...data.map((d) => Math.max(d.sessions, d.feedback)));
  const slot = innerW / Math.max(1, data.length);
  const bw = Math.max(4, Math.min(26, slot / 3));
  const y = (v: number) => PAD_T + innerH - (v / max) * innerH;
  const ticks = max % 2 === 0 && max >= 4 ? [0, max / 2, max] : [0, max];

  return (
    <svg className="usage-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="按日会话与反馈">
      <defs>
        <linearGradient id="zy-day-bar" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#0ea5e9" />
          <stop offset="100%" stopColor="#1558c0" />
        </linearGradient>
      </defs>
      {ticks.map((v) => (
        <g key={v}>
          <line x1={PAD_L} x2={W - 8} y1={y(v)} y2={y(v)} stroke="var(--line-soft)" strokeWidth="1" strokeDasharray={v === 0 ? "" : "4 4"} />
          <text x={PAD_L - 6} y={y(v) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">{v}</text>
        </g>
      ))}
      {data.map((d, i) => {
        const cx = PAD_L + slot * i + slot / 2;
        return (
          <g key={d.day}>
            <rect x={cx - bw - 1} y={y(d.sessions)} width={bw} height={Math.max(1, PAD_T + innerH - y(d.sessions))}
                  rx="4" fill="url(#zy-day-bar)" opacity="0.92" />
            <rect x={cx + 1} y={y(d.feedback)} width={bw} height={Math.max(1, PAD_T + innerH - y(d.feedback))}
                  rx="4" fill="var(--sage)" opacity="0.88" />
            <text x={cx} y={H - 8} textAnchor="middle" fontSize="10" fill="var(--muted)">{d.day.slice(5)}</text>
          </g>
        );
      })}
    </svg>
  );
}

/** 横向条：类别/老人这类「谁多谁少」的问题，一眼就看出来。 */
function HBars({ rows }: { rows: Array<{ key: string; label: string; value: number; extra?: string }> }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="usage-hbars">
      {rows.map((r) => (
        <div className="hbar-row" key={r.key}>
          <span className="hbar-label" title={r.label}>{r.label}</span>
          <span className="hbar-track">
            <span className="hbar-fill" style={{ width: `${Math.round((r.value / max) * 100)}%` }} />
          </span>
          <span className="hbar-val">{r.value}{r.extra ? ` · ${r.extra}` : ""}</span>
        </div>
      ))}
    </div>
  );
}

const DONUT_COLORS = ["#1558c0", "#0ea5e9", "#047857", "#4338ca", "#d97706", "#64748b"];

/** 环形图：看占比（柱状看绝对量，环形看结构，两个角度互补）。 */
function DonutChart({ rows }: { rows: Array<{ key: string; label: string; value: number }> }) {
  const total = rows.reduce((s, r) => s + r.value, 0);
  const R = 62;
  const C = 2 * Math.PI * R;
  let acc = 0;
  return (
    <div className="donut-wrap">
      <svg viewBox="0 0 160 160" className="donut" role="img" aria-label="意图类别占比">
        <circle cx="80" cy="80" r={R} fill="none" stroke="var(--line)" strokeWidth="18" />
        {rows.map((r, i) => {
          const len = total ? (r.value / total) * C : 0;
          const seg = (
            <circle key={r.key} cx="80" cy="80" r={R} fill="none" stroke={DONUT_COLORS[i % DONUT_COLORS.length]}
                    strokeWidth="18" strokeDasharray={`${len} ${C - len}`} strokeDashoffset={-acc}
                    transform="rotate(-90 80 80)" />
          );
          acc += len;
          return seg;
        })}
        <text x="80" y="78" textAnchor="middle" fontSize="22" fontWeight="700" fill="var(--ink)">{total}</text>
        <text x="80" y="97" textAnchor="middle" fontSize="11" fill="var(--muted)">次会话</text>
      </svg>
      <ul className="donut-legend">
        {rows.map((r, i) => (
          <li key={r.key}>
            <span className="sw" style={{ background: DONUT_COLORS[i % DONUT_COLORS.length] }} />
            <span className="lb">{r.label}</span>
            <b>{r.value}</b>
            <i>{total ? Math.round((r.value / total) * 100) : 0}%</i>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 折线：看趋势（反馈率随日变化），柱子看量、线看走势。 */
function TrendLine({ data }: { data: DayRow[] }) {
  const W = 720, H = 190, PAD = 30;
  const innerW = W - PAD * 2, innerH = H - PAD * 2;
  const pts = data.map((d, i) => {
    const x = PAD + (data.length === 1 ? innerW / 2 : (i / (data.length - 1)) * innerW);
    const r = d.sessions ? Math.min(1, d.feedback / d.sessions) : 0;
    return { x, y: PAD + innerH - r * innerH, r, day: d.day };
  });
  const path = pts.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="usage-chart" role="img" aria-label="按日反馈率趋势">
      {[0, 0.5, 1].map((v) => (
        <g key={v}>
          <line x1={PAD} y1={PAD + innerH - v * innerH} x2={W - PAD} y2={PAD + innerH - v * innerH}
                stroke="var(--line)" strokeDasharray="4 6" />
          <text x={PAD - 6} y={PAD + innerH - v * innerH + 4} textAnchor="end" fontSize="10" fill="var(--muted)">
            {Math.round(v * 100)}%
          </text>
        </g>
      ))}
      <path d={path} fill="none" stroke="var(--brand)" strokeWidth="2.5" />
      {pts.map((p) => (
        <g key={p.day}>
          <circle cx={p.x} cy={p.y} r="4" fill="#fff" stroke="var(--brand)" strokeWidth="2" />
          <text x={p.x} y={H - 8} textAnchor="middle" fontSize="10" fill="var(--muted)">{p.day.slice(5)}</text>
        </g>
      ))}
    </svg>
  );
}

/** 使用概览：先给结论，再给明细。机构/老人/类别维度聚合，无账号维度（非员工考核）。 */
export default function UsageAdmin() {
  const [days, setDays] = useState(7);
  const [stats, setStats] = useState<UsageStats | null>(null);
  const [focus, setFocus] = useState("");
  const [err, setErr] = useState("");

  const load = useCallback(() => {
    setErr("");
    api.usageStats(days).then(setStats).catch((e) => setErr(errText(e)));
  }, [days]);

  useEffect(() => { load(); }, [load]);

  const t = stats?.totals;
  const minN = stats?.min_rate_n ?? 5;
  const rate = (v: number | null, n: number) =>
    v == null ? (n > 0 && n < minN ? `样本不足 n=${n}` : "—") : pct(v);

  /* 结论先行：一句话把窗口、会话、反馈缺口说完，指标表只负责对得上账。 */
  const gap = t ? Math.max(0, t.sessions - t.feedback) : 0;
  const verdict = !t ? "" : t.sessions === 0
    ? `最近 ${days} 天还没有老人说话的记录。护理员端开口说一句，这里就有数。`
    : `最近 ${days} 天，老人一共说了 ${t.sessions} 次话，其中 ${t.structured_records} 条确认入库。` +
      (t.feedback_rate == null
        ? `反馈只有 ${t.feedback} 条，还不够算比例。`
        : `反馈率 ${pct(t.feedback_rate)}，还有 ${gap} 次会话没人确认对错。`);
  const safety = !t ? "" : t.safety_hold === 0
    ? "窗口内没有危险词命中，安全门禁一次都没触发。"
    : `安全门禁触发 ${t.safety_hold} 次，都转了人工，这几条值得回看。`;

  return (
    <section className="rise rise-2">
      <div className="card" data-zone="admin">
        <div className="card-head">
          <div className="card-title">
            <span className="icon-badge ib-sky"><IconSpark /></span>
            <div className="k">使用概览（非考核）</div>
          </div>
          <div className="row" style={{ gap: 6 }}>
            {[7, 14, 30].map((d) => (
              <button key={d} className="btn btn-ghost" data-on={days === d} aria-pressed={days === d}
                      style={{ minHeight: 36, padding: "4px 14px", fontSize: 13 }}
                      onClick={() => setDays(d)}>{d} 天</button>
            ))}
            <button className="btn btn-ghost" style={{ minHeight: 36, padding: "4px 14px", fontSize: 13 }}
                    onClick={load}>刷新</button>
          </div>
        </div>
        <p className="muted" style={{ marginTop: 0 }}>{stats?.note ?? "仅机构/老人/类别维度聚合，不含账号维度计数，不作员工考核、评分或排名。"}</p>
        {stats && stats.days_with_data <= 1 && (
          <p className="clay" style={{ fontSize: 13, margin: "0 0 8px" }}>窗口内仅 {stats.days_with_data} 天有数据：7/14/30 天切换当前结果相同，属数据不足而非开关失效。</p>
        )}
        {err && <p className="err-line" role="alert">{err}</p>}
        {!stats && !err && <div className="skeleton" style={{ height: 120 }} />}
        {stats && t && (
          <>
            <div className="usage-summary">
              <div>
                <p className="usage-verdict">{verdict}</p>
                <p className="usage-note">{safety}</p>
                {stats.week_target.met != null && (
                  <p className="usage-target">
                    <span>一周真实交互门槛（≥{stats.week_target.target_n} 条）</span>
                    {stats.week_target.met
                      ? <span className="badge-ok">达标 · {stats.week_target.sessions_in_window} 条</span>
                      : <span className="chip" data-status="pending">未达标 · {stats.week_target.sessions_in_window} 条</span>}
                  </p>
                )}
              </div>
              <table className="usage-facts">
                <tbody>
                  <tr><th scope="row">交互会话</th><td>{t.sessions} 次</td><td>老人说话的次数</td></tr>
                  <tr><th scope="row">结构化记录</th><td>{t.structured_records} 条</td><td>确认入库的事件</td></tr>
                  <tr><th scope="row">反馈率</th><td>{rate(t.feedback_rate, t.sessions)}</td><td>{t.feedback} 条反馈 / {t.sessions} 次会话</td></tr>
                  <tr><th scope="row">安全门禁</th><td>{t.safety_hold} 次</td><td>{t.safety_hold === 0 ? "无危险词命中" : "命中后已转人工"}</td></tr>
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      {stats && t && (
        <>
          <div className="card" data-zone="admin">
            <div className="card-head">
              <div className="k">按日：会话（蓝）与反馈（绿）</div>
              <span className="chip">共 {stats.by_day.length} 天有数据</span>
            </div>
            {stats.by_day.length === 0
              ? <p className="muted">窗口内没有数据。</p>
              : <DayChart data={stats.by_day} />}
          </div>

          <div className="card" data-zone="admin">
            <div className="card-head">
              <div className="k">按日：反馈率趋势</div>
              <span className="chip">只看有会话的那天</span>
            </div>
            {stats.by_day.length === 0
              ? <p className="muted">窗口内没有数据。</p>
              : <TrendLine data={stats.by_day} />}
            <p className="muted text-xs mb-0">
              反馈率 = 当天被确认过的会话 / 当天会话数；柱子看量、这条线看走势，掉下来就是当天没人确认。
            </p>
          </div>

          <div className="usage-two">
            <div className="card" data-zone="admin">
              <div className="card-head"><div className="k">意图类别</div><span className="chip">{stats.by_category.length} 类</span></div>
              {stats.by_category.length === 0
                ? <p className="muted">还没有分类数据。</p>
                : <DonutChart rows={stats.by_category.map((c) => ({ key: c.category_id, label: c.label, value: c.sessions }))} />}
              {stats.by_category.length > 0 && <HBars rows={stats.by_category.map((c) => ({
                    key: c.category_id, label: c.label, value: c.sessions,
                    extra: c.corrections > 0 ? `被纠正 ${c.corrections}` : undefined,
                  }))} />}
            </div>

            <div className="card" data-zone="admin">
              <div className="card-head"><div className="k">按老人：会话数</div><span className="chip">{stats.by_person.length} 位</span></div>
              {stats.by_person.length === 0
                ? <p className="muted">还没有按老人的数据。</p>
                : <HBars rows={stats.by_person.map((p) => ({
                    key: p.person_id, label: p.name, value: p.sessions,
                    extra: `反馈率 ${rate(p.feedback_rate, p.sessions)}`,
                  }))} />}
            </div>
          </div>

          <div className="card" data-zone="admin">
            <div className="card-head">
              <div className="k">单看一位老人</div>
              <select className="input w-sm" value={focus} aria-label="按老人筛选统计"
                      onChange={(ev) => setFocus(ev.target.value)}>
                <option value="">全机构（默认）</option>
                {stats.by_person.map((p) => <option key={p.person_id} value={p.person_id}>{p.name}</option>)}
              </select>
            </div>
            {(() => {
              const p = stats.by_person.find((x) => x.person_id === focus);
              if (!p) {
                return (
                  <p className="muted mt-0">
                    上面几块都是全机构的数；选一位老人，这里就只看他：说过多少次、被确认过几次，和机构平均比一比。
                    想看具体说过什么，去「留痕」或档案里的个人知识库。
                  </p>
                );
              }
              const org = t.feedback_rate;
              return (
                <table className="usage-facts">
                  <tbody>
                    <tr><th scope="row">会话</th><td>{p.sessions} 次</td><td>{p.name} 说的话</td></tr>
                    <tr><th scope="row">被确认</th><td>{p.feedback_sessions} 次</td><td>护理员点过对/错</td></tr>
                    <tr><th scope="row">反馈率</th><td>{rate(p.feedback_rate, p.sessions)}</td>
                        <td>{org == null ? "机构均值暂无" : `机构均值 ${pct(org)}`}</td></tr>
                  </tbody>
                </table>
              );
            })()}
          </div>

          <details className="card" data-zone="admin">
            <summary className="k clickable">展开明细：各项率、案例库快照、逐日与逐人表</summary>
            <div className="form-grid mt-3">
              {[
                { label: "反馈率", v: t.feedback_rate, n: t.sessions, def: stats.definitions.feedback_rate },
                { label: "意图纠正率", v: t.correction_rate, n: t.feedback, def: stats.definitions.correction_rate },
                { label: "动作满意率", v: t.satisfied_rate, n: t.action_evals, def: stats.definitions.satisfied_rate },
                { label: "低置信占比", v: t.low_confidence_rate, n: t.sessions, def: stats.definitions.low_confidence_rate },
                { label: "检索命中率", v: t.ranked_hit_rate, n: t.ranked, def: stats.definitions.ranked_hit_rate },
                { label: "冷启动占比", v: t.cold_start_rate, n: t.sessions, def: stats.definitions.cold_start_rate },
                { label: "草稿→确认", v: t.confirm_conversion, n: t.cases_created, def: stats.definitions.confirm_conversion },
              ].map((x) => (
                <div className="tip-row" key={x.label} title={x.def}>
                  <div className="k">{x.label}</div>
                  <strong className="usage-kpi-num">{rate(x.v, x.n)}</strong>
                  <span className="muted">（n={x.n}）</span>
                </div>
              ))}
            </div>
            <p className="muted text-xs">
              率的分母&lt;{minN} 显示「样本不足」；0=未触发（如安全门禁 0 表示窗口内无危险词命中），—=无分母可算（如 ranked 0）。
              置信度缺失 {t.confidence_missing} 条会话（引擎不提供置信度时低置信占比恒 0，须逐字人核）。
            </p>
            <div className="k mt-2">案例库快照</div>
            <p className="muted mt-1 mb-0">
              已确认 {stats.library.confirmed} · 草稿 {stats.library.draft} · 已废弃 {stats.library.retired}
              {stats.library.zero_weight_confirmed > 0 && ` · 降权到 0 的已确认 ${stats.library.zero_weight_confirmed}（负例生效中）`}
            </p>
            <div className="k mt-3">按日明细</div>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>日期</th><th>会话</th><th>反馈</th><th>低置信</th><th>安全门禁</th></tr></thead>
                <tbody>
                  {stats.by_day.map((d) => (
                    <tr key={d.day}><td className="muted">{d.day}</td><td>{d.sessions}</td><td>{d.feedback}</td><td>{d.low_confidence}</td><td>{d.safety_hold}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="k mt-3">按老人明细</div>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>老人</th><th>会话</th><th>有反馈会话</th><th>反馈率</th></tr></thead>
                <tbody>
                  {stats.by_person.map((p) => (
                    <tr key={p.person_id}><td>{p.name}</td><td>{p.sessions}</td><td>{p.feedback_sessions}</td>
                      <td>{rate(p.feedback_rate, p.sessions)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  );
}

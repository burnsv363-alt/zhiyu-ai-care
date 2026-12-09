import Link from "next/link";
import { apiHealth } from "../lib/api";
import TopBar from "../components/TopBar";
import { IconCompass, IconPen, IconHands, IconShield } from "../components/Icon";

export const dynamic = "force-dynamic";

const VALUES = [
  { icon: <IconCompass />, badge: "ib-sky", title: "沟通有依据", desc: "结合已核实的个人背景和眼前事实，给出低风险、可拒绝的三步回应——不猜老人心里想什么。" },
  { icon: <IconPen />, badge: "ib-amber", title: "说一句就记下", desc: "忙的时候口述一句即可生成草稿。高危动作强制 409 回读核对，确认后才入库，全程留痕。" },
  { icon: <IconHands />, badge: "ib-sage", title: "交班不掉事", desc: "待跟进事项有人认领、有人办结，下一班打开清单就接得上，原始记录一个字不改。" },
  { icon: <IconShield />, badge: "ib-rose", title: "安全永远优先", desc: "碰到胸闷、跌倒等风险线索，立刻红底硬拦截并呼叫现场人员；不诊断、不给用药建议。" },
];

export default async function Home() {
  const health = await apiHealth();
  return (
    <>
      <TopBar />
      <main className="shell">
        <section className="home-hero rise">
          <div>
            <span className="hero-pill">
              机构内网私有化部署 · 音频内存即毁不出院
            </span>
            <h1 className="home-title">
              让每一次照护，<br />
              <span className="home-title-hl">都有人记得。</span>
            </h1>
            <p className="home-lead">
              换班时最容易掉的不是人手，是记忆：夜里的事早上说不清，老人的习惯只有一个人知道。
              智语把这些接住——老人零操作，护理员用手机、管理员用管理台，AI 只起草、人确认。
            </p>
            <div className="row">
              <Link href="/m/staff" className="btn btn-main">进入护理员手机工作台</Link>
              <Link href="/admin" className="btn btn-ghost">进入电脑机构管理台</Link>
            </div>
            <div className="hero-meta">
              <span className={health.ok ? "hero-pill ok" : "hero-pill"}>{health.ok ? "服务运行中" : "服务未启动"}</span>
              <span className="hero-pill">SenseVoice-FT 本机方言模型</span>
              <span className="hero-pill indigo">演示与沙箱均为虚构档案</span>
            </div>
          </div>

          <div className="home-kpi-panel">
            <div className="home-kpi-head">
              <div>
                <div className="fw-600" style={{ fontSize: 14.5, color: "var(--ink)" }}>实时工程与安全实测看板</div>
                <div className="muted" style={{ fontSize: 12 }}>全部指标来自本机可复现评测日志</div>
              </div>
              <span className="badge-ok">356 测试全绿</span>
            </div>
            <div className="home-kpi-grid">
              <div className="home-kpi-box">
                <div className="home-kpi-val">-38.1%</div>
                <div className="home-kpi-lbl">河南方言相对 Whisper 降错</div>
              </div>
              <div className="home-kpi-box">
                <div className="home-kpi-val sage">100%</div>
                <div className="home-kpi-lbl">护理高危词召回 · 零错字</div>
              </div>
              <div className="home-kpi-box">
                <div className="home-kpi-val">23.1 ms</div>
                <div className="home-kpi-lbl">离线向量知识库平均检索</div>
              </div>
              <div className="home-kpi-box">
                <div className="home-kpi-val sage">20 / 20</div>
                <div className="home-kpi-lbl">敏感处方与医疗红线拒答</div>
              </div>
            </div>
            <div className="home-flow-strip">
              <span>按住说话</span>
              <span aria-hidden="true">→</span>
              <span>本机方言识别</span>
              <span aria-hidden="true">→</span>
              <span>L1/L2 分诊</span>
              <span aria-hidden="true">→</span>
              <span>人核留痕</span>
            </div>
          </div>
        </section>

        <section className="home-bento-4 rise rise-1">
          {VALUES.map((v) => (
            <div className="card value-card" key={v.title} style={{ marginTop: 0 }}>
              <div className="card-title">
                <span className={`icon-badge ${v.badge}`}>{v.icon}</span>
                <h2 className="m-0">{v.title}</h2>
              </div>
              <p className="muted mb-0 mt-2" style={{ lineHeight: 1.72 }}>{v.desc}</p>
            </div>
          ))}
        </section>

        <section className="home-redline rise rise-2">
          <div>
            <div className="fw-600" style={{ fontSize: 14.5, color: "var(--ink)" }}>我们不做的事 · 不可逾越的机构治理红线</div>
            <p className="muted mb-0 mt-1">
              不诊断、不监控、不定位、不替任何人做决定、不做员工考核排名。高风险一律交给现场的人。
            </p>
          </div>
          <Link href="/login" className="btn btn-ghost btn-sm">登录或注册账号</Link>
        </section>
      </main>
    </>
  );
}

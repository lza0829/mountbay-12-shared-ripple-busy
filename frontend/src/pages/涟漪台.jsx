import React, { useEffect, useState } from "react";
import { get } from "../api.js";

export default function 涟漪台() {
  const [audits, setAudits] = useState([]);
  const [gaps, setGaps] = useState([]);
  const [proj, setProj] = useState([]);
  const [mounts, setMounts] = useState([]);
  const [verdict, setVerdict] = useState(null);
  const [q, setQ] = useState("");
  const [proof, setProof] = useState(null);
  const [err, setErr] = useState("");
  const load = async () => {
    const [a, g, p, m, v] = await Promise.all([
      get("/涟漪审计"), get("/涟漪缺口"), get("/投影账"), get("/挂载账"), get("/载界验"),
    ]);
    setAudits(a.slice(-10).reverse());
    setGaps(g);
    setProj(p);
    setMounts(m);
    setVerdict(v);
  };
  useEffect(() => { load().catch((e) => setErr(String(e))); }, []);
  const 在投数 = (mid) => proj.filter((x) => x.源挂载号 === mid && x.状态 === "在投").length;
  async function 核证(e) {
    e.preventDefault();
    if (!q.trim()) return;
    try {
      setProof(await get(`/ripple/busy/${q.trim()}`));
      setErr("");
    } catch (x) {
      setProof(null);
      setErr(String(x));
    }
  }
  return (
    <div>
      <div className="牌">
        <h2>涟漪台 · 传播涟漪拒卸</h2>
        <p>同屏验收：busy 联查、缺口行、传播台对端投影长度、RIPPLE_LIE 差异键。两臂互斥：clear_same_tx 同票清投，ripple_gap 缺口冻结。</p>
        <form className="行" onSubmit={核证}>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="挂载号 mnt-…" />
          <button className="主钮" type="submit">核证 /ripple/busy</button>
          <button type="button" onClick={() => load().catch((x) => setErr(String(x)))}>刷新</button>
        </form>
        {err && <p className="bad">{err}</p>}
        {proof && (
          <table className="表">
            <tbody>
              <tr>
                <th>本端态</th><td>{proof.本端态}</td>
                <th>valid</th><td className={proof.valid ? "ok" : "bad"}>{String(proof.valid)}</td>
              </tr>
              <tr>
                <th>对端忙点</th>
                <td>{proof.对端忙点.length ? proof.对端忙点.map((b) => `${b.peer_ns}/${b.busy_id}`).join("，") : "无"}</td>
                <th>缺口有无</th><td>{proof.缺口有无 ? "有" : "无"}</td>
              </tr>
              <tr>
                <th>已卸灯</th><td>{proof.已卸灯}</td>
                <th>对端已对齐灯</th><td>{proof.对端已对齐灯}</td>
              </tr>
              <tr>
                <th>对端投影长度</th><td>{proof.对端投影长度}</td>
                <th>差异键</th>
                <td className={proof.差异键.length ? "bad" : "ok"}>{proof.差异键.length ? proof.差异键.join("；") : "无"}</td>
              </tr>
              {proof.最近联查 && (
                <tr>
                  <th>最近联查</th>
                  <td colSpan="3" className="静">[{proof.最近联查.臂}/{proof.最近联查.动作}] {proof.最近联查.详情}</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </div>

      <div className="牌">
        <h3>传播台对端投影长度</h3>
        <table className="表">
          <thead><tr><th>挂载号</th><th>传播</th><th>本端态</th><th>对端投影长度</th></tr></thead>
          <tbody>
            {mounts.filter((m) => m.传播 === "shared").map((m) => (
              <tr key={m.挂载号}>
                <td className="path">{m.挂载号}</td>
                <td>{m.传播}</td>
                <td>{m.状态}</td>
                <td>{在投数(m.挂载号)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="牌">
        <h3>缺口行（peer_ns / busy_id / frozen_claim）</h3>
        <table className="表">
          <thead><tr><th>缺口号</th><th>挂载号</th><th>peer_ns</th><th>busy_id</th><th>frozen_claim</th><th>状态</th></tr></thead>
          <tbody>
            {gaps.map((g) => (
              <tr key={g.缺口号}>
                <td className="path">{g.缺口号}</td>
                <td className="path">{g.挂载号}</td>
                <td className="path">{g.peer_ns}</td>
                <td className="path">{g.busy_id || "—"}</td>
                <td>{g.frozen_claim}</td>
                <td className={g.状态 === "开口" ? "bad" : "ok"}>{g.状态}</td>
              </tr>
            ))}
            {!gaps.length && <tr><td colSpan="6" className="静">无缺口行</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="牌">
        <h3>busy 联查与缺口拒审计</h3>
        <table className="表">
          <thead><tr><th>审计号</th><th>挂载号</th><th>臂</th><th>动作</th><th>peer_ns</th><th>busy_id</th><th>错码</th><th>详情</th></tr></thead>
          <tbody>
            {audits.map((a) => (
              <tr key={a.审计号}>
                <td className="path">{a.审计号}</td>
                <td className="path">{a.挂载号}</td>
                <td>{a.臂}</td>
                <td>{a.动作}</td>
                <td className="path">{a.peer_ns || "—"}</td>
                <td className="path">{a.busy_id || "—"}</td>
                <td className={a.错码 ? "bad" : ""}>{a.错码 || "—"}</td>
                <td className="静">{a.详情}</td>
              </tr>
            ))}
            {!audits.length && <tr><td colSpan="8" className="静">无审计行</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="牌">
        <h3>RIPPLE_LIE 差异键</h3>
        {verdict && verdict.差异键.length ? (
          <ul>{verdict.差异键.map((k) => <li key={k} className="bad">{k}</li>)}</ul>
        ) : (
          <p className="ok">无差异键，载界验{verdict ? (verdict.valid ? "通过" : "未过") : "…"}</p>
        )}
      </div>
    </div>
  );
}

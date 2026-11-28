import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

function 读错(e) {
  try {
    const j = JSON.parse(String(e.message || e));
    return j.文案 || j.detail || JSON.stringify(j);
  } catch (_) {
    return String(e.message || e);
  }
}

export default function 忙点闸() {
  const [busy, setBusy] = useState([]);
  const [mounts, setMounts] = useState([]);
  const [proj, setProj] = useState([]);
  const [msg, setMsg] = useState("");
  const load = async () => {
    const [bs, ms, ps] = await Promise.all([get("/忙点闸"), get("/挂载账"), get("/投影账")]);
    setBusy(bs);
    setMounts(ms.filter((m) => m.状态 === "已挂"));
    setProj(ps.filter((p) => p.状态 === "在投"));
  };
  useEffect(() => { load().catch((e) => setMsg(String(e))); }, []);

  const 本端忙 = busy.filter((b) => !b.投影号);
  const 对端忙 = busy.filter((b) => b.投影号);
  const 投影号映射 = Object.fromEntries(proj.map((p) => [p.投影号, p]));

  async function 占(挂载号) {
    try {
      await post("/演示/占忙点", { 挂载号, 占用说明: "页面占用" });
      setMsg("已占忙点");
      await load();
    } catch (e) {
      setMsg(读错(e));
    }
  }
  async function 占投影(投影号) {
    try {
      await post("/演示/占投影忙点", { 投影号, 占用说明: "页面对端占用" });
      setMsg("已占对端忙点");
      await load();
    } catch (e) {
      setMsg(读错(e));
    }
  }
  async function 试卸(挂载号) {
    try {
      await post(`/mnt/${挂载号}/umount`);
      setMsg("卸载成功");
      await load();
    } catch (e) {
      setMsg("卸载被拒（预期若忙点占用）：" + 读错(e));
      await load();
    }
  }
  async function 释(忙点号) {
    await post(`/busy/${忙点号}/release`);
    await load();
  }

  return (
    <div className="牌">
      <h2>忙点闸</h2>
      <p>占用中禁止卸载；释放后允许卸载。对端忙点挂在投影上，联查只认本挂在投投影，邻号不串用。</p>
      {msg && <p className="静">{msg}</p>}
      <p className="静">对号：本页对端忙点占用 {对端忙.filter((b) => b.状态 === "占用").length} ≡ 传播台对端忙点数（同源 /忙点闸）。</p>
      <h3>已挂</h3>
      <table className="表">
        <thead><tr><th>挂载号</th><th>目标</th><th>操作</th></tr></thead>
        <tbody>
          {mounts.map((m) => (
            <tr key={m.挂载号}>
              <td className="path">{m.挂载号}</td>
              <td className="path">{m.目标路径}</td>
              <td className="行">
                <button onClick={() => 占(m.挂载号)}>占忙点</button>
                <button onClick={() => 试卸(m.挂载号)}>尝试卸载</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>本端忙点</h3>
      <table className="表">
        <thead><tr><th>忙点号</th><th>挂载号</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>
          {本端忙.map((b) => (
            <tr key={b.忙点号}>
              <td className="path">{b.忙点号}</td>
              <td className="path">{b.挂载号}</td>
              <td>{b.状态}</td>
              <td>{b.状态 === "占用" && <button onClick={() => 释(b.忙点号)}>释放</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>对端忙点（投影上）</h3>
      <table className="表">
        <thead><tr><th>忙点号</th><th>投影号</th><th>源挂载</th><th>对端名空间</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>
          {对端忙.map((b) => {
            const p = 投影号映射[b.投影号] || {};
            return (
              <tr key={b.忙点号}>
                <td className="path">{b.忙点号}</td>
                <td className="path">{b.投影号}</td>
                <td className="path">{p.源挂载号 || "（已摘）"}</td>
                <td className="path">{p.对端名空间键 || "—"}</td>
                <td>{b.状态}</td>
                <td>{b.状态 === "占用" && <button onClick={() => 释(b.忙点号)}>释放</button>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <h3>在投投影</h3>
      <table className="表">
        <thead><tr><th>投影号</th><th>源挂载</th><th>对端名空间</th><th>操作</th></tr></thead>
        <tbody>
          {proj.map((p) => (
            <tr key={p.投影号}>
              <td className="path">{p.投影号}</td>
              <td className="path">{p.源挂载号}</td>
              <td className="path">{p.对端名空间键}</td>
              <td><button onClick={() => 占投影(p.投影号)}>占对端忙点</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 传播台() {
  const [rows, setRows] = useState([]);
  const [proj, setProj] = useState([]);
  const [busy, setBusy] = useState([]);
  const [err, setErr] = useState("");
  // 对端投影长度与对端忙点直读投影账/忙点闸，禁止只改本端徽标假装对端已清
  const load = async () => {
    const [ms, ps, bs] = await Promise.all([get("/挂载账"), get("/投影账"), get("/忙点闸")]);
    setRows(ms.filter((r) => r.状态 !== "已卸"));
    setProj(ps);
    setBusy(bs);
  };
  useEffect(() => { load().catch((e) => setErr(String(e))); }, []);
  const 在投 = (mid) => proj.filter((p) => p.源挂载号 === mid && p.状态 === "在投");
  const 对端忙数 = (mid) => {
    const ids = new Set(在投(mid).map((p) => p.投影号));
    return busy.filter((b) => b.投影号 && ids.has(b.投影号) && b.状态 === "占用").length;
  };
  async function 设(挂载号, 传播) {
    try {
      await post(`/mnt/${挂载号}/prop`, { 传播 });
      setErr("");
      await load();
    } catch (e) {
      setErr(String(e));
    }
  }
  return (
    <div className="牌">
      <h2>传播台</h2>
      <p>对已挂条目切换 private / shared / slave；对端投影长度与对端忙点与忙点页同源对号。</p>
      {err && <p className="bad">{err}</p>}
      <table className="表">
        <thead><tr><th>挂载号</th><th>目标</th><th>状态</th><th>当前传播</th><th>对端投影长度</th><th>对端忙点</th><th>操作</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.挂载号}>
              <td className="path">{r.挂载号}</td>
              <td className="path">{r.目标路径}</td>
              <td>{r.状态}</td>
              <td>{r.传播}</td>
              <td>{r.传播 === "shared" ? 在投(r.挂载号).length : "—"}</td>
              <td className={对端忙数(r.挂载号) ? "bad" : ""}>{r.传播 === "shared" ? 对端忙数(r.挂载号) : "—"}</td>
              <td className="行">
                {["private", "shared", "slave"].map((p) => (
                  <button key={p} onClick={() => 设(r.挂载号, p)}>{p}</button>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

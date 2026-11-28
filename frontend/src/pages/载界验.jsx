import React, { useEffect, useState } from "react";
import { get } from "../api.js";

export default function 载界验() {
  const [v, setV] = useState(null);
  const [err, setErr] = useState("");
  const load = () => get("/载界验").then(setV).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, []);
  return (
    <div className="牌">
      <h2>载界验</h2>
      <p>核对名空间、挂载与忙点账是否自洽；涟漪分叉（已卸宣称 ∧ 对端在投 ∧ 无对齐证据）以 RIPPLE_LIE 差异键检出。</p>
      <div className="行"><button onClick={load}>重新核对</button></div>
      {err && <p className="bad">{err}</p>}
      {v && (
        <>
          <p className={v.valid ? "ok" : "bad"}>{v.valid ? "通过" : "未过"} · {v.说明}</p>
          <div className="格网">
            <div className="格"><span className="静">名空间</span><b>{v.名空间数}</b></div>
            <div className="格"><span className="静">已挂</span><b>{v.已挂数}</b></div>
            <div className="格"><span className="静">忙点</span><b>{v.忙点数}</b></div>
            <div className="格"><span className="静">在投投影</span><b>{v.在投投影数}</b></div>
            <div className="格"><span className="静">开口缺口</span><b>{v.开口缺口数}</b></div>
          </div>
          <h3>差异键</h3>
          {v.差异键 && v.差异键.length ? (
            <ul>
              {v.差异键.map((k) => (
                <li key={k} className={k.startsWith("RIPPLE_LIE") ? "bad" : ""}>{k}</li>
              ))}
            </ul>
          ) : (
            <p className="ok">无差异键</p>
          )}
        </>
      )}
    </div>
  );
}

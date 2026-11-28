# fixtures/12-shared-ripple-busy · 传播涟漪拒卸

病灶：对端忙点未清，本端卸灯先绿，对端投影还能命中本挂 —— 涟漪假成功（`RIPPLE_LIE`）。

## 两臂（互斥，拼装半截即破）

- `clear_same_tx/` 对端忙点联查同行清投影臂：卸本端时同事务联查对端忙点并同票摘
  对端投影；忙点仍在则整拒，本端水位不动，拒包写入 `peer_ns` 与 `busy_id`。
- `ripple_gap/` 对端对齐缺口行冻结臂：先写卸意图，同票插缺口行
  （`peer_ns` / `busy_id` / `frozen_claim`），冻住已卸灯与对端已对齐灯；
  缺口核销前禁止宣称卸成功。

## 跑法

```bash
# 起后端（仓库根或 backend/ 下均可，注意 数据目录 指向临时库）
cd backend && env 数据目录=/tmp/ripple-data uvicorn app.main:app --port 12200

# 全部夹具（每个夹具前自动调 /演示/重置 隔离）
python3 fixtures/12-shared-ripple-busy/assert_peer_proj.py

# 指定单个夹具 / 指定后端
python3 fixtures/12-shared-ripple-busy/assert_peer_proj.py \
  --base http://127.0.0.1:12200 \
  fixtures/12-shared-ripple-busy/clear_same_tx/01_对端占忙拒卸.json

# 抢锁：清忙与卸本端交错，失败闭 + 整笔水位
python3 fixtures/12-shared-ripple-busy/race_busy_umount.py --rounds 60
```

## 夹具对照

| 夹具 | 验什么 |
| --- | --- |
| `clear_same_tx/01_对端占忙拒卸.json` | 对端占忙再卸本端→409 `RIPPLE_LIE`，水位不动；拒文案稳定含对端键与忙点号且与核证同源；禁 `lazy-fin-` 令号 |
| `clear_same_tx/02_无忙对照同票清理.json` | 无忙正例：两端同票清理，投影长度对拍同减（1→0） |
| `clear_same_tx/03_清忙卸交错失败闭.json` | 清忙与卸交错：只许 200/409，已挂∧在投=1 XOR 已卸∧在投=0 |
| `clear_same_tx/04_邻号忙点不串用.json` | 邻名空间忙点号不串用：他挂忙点不进本挂联查 |
| `ripple_gap/01_开缺口冻结灯.json` | 卸意图+缺口行（字段一字不差），双灯冻结；忙在核销 409；核销前对端已对齐保持冻结 |
| `ripple_gap/02_抹缺口再读投影.json` | 抹缺口再读对端投影→核证与载界验同检 `RIPPLE_LIE` 差异键 |
| `ripple_gap/03_无忙缺口臂收敛.json` | 无忙时缺口臂亦收敛：开缺口→核销→已卸，投影长度对拍 0 |

核证接口：`GET /ripple/busy/{挂载号}` 回 `本端态`、`对端忙点`、`缺口有无`、`valid`
（另附 `对端投影长度`、双灯、`差异键`、`最近联查`）。

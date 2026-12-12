# FillGuard 设计说明

## 分层

| 包 | 职责 | 关键不变量 |
|---|---|---|
| `intake` | 毛重采集与分组 | 只接受正整数标量单位，不做任何计量校正 |
| `tare` | 皮重与零点漂移 | `Tare`/`ZeroDrift` 类型隔离，禁止互换 |
| `net` | 净重评估 | `gross = tare + drift + corrected_net` |
| `snapshot` | 批次快照 | 规范 JSON + SHA-256 内容指纹 |
| `release` | 凭证与放行策略 | 凭证不可变；reopen 只追加替代关系 |
| `ledger` | SQLite 哈希链账本 | 条目逐条链接，篡改即断链 |
| `coverage` | 四项验收 | 守恒/不混/绑定/重启，全部可执行 |
| `workbench` | 事务编排门面 | 链事件与派生表同事务提交 |
| `httpapi` | 标准库 HTTP | 领域异常到 HTTP 状态码的稳定映射 |
| `diagnostics`/`matrix` | demo/bench/fuzz | 确定性输入，可复现摘要 |

## 净重切分

- 未校正（naive）：`naive_net = gross - tare`
- 校正后（corrected）：`corrected_net = naive_net - zero_drift`
- 守恒恒等式：`gross = tare + zero_drift + corrected_net`

事故数据：漂移 −5 意味着空秤偏低 5，每罐少计 5；naive 900/902/899，
corrected 905/907/904，批次偏差 `naive_bias = corrected - naive = 15`。

## 放行策略

### settled-lock（默认）

1. 凭证声明 naive 口径，corrected 口径作为证据随附；
2. 若 `published_view=naive` 且偏差非零，生成 `open` 补偿（金额=偏差）；
3. 下批放行后调用 `settle_compensation`，补偿只结算**外批次**结转项，
   本批自身新开的补偿不会自我结清；
4. `published_view=corrected` 的放行不产生补偿（已声明真实值）。

### reopen-zero（应急，显式 opt-in）

- 无 `allow_reopen=true` 一律 `VoucherError`；
- 旧凭证保留原 ID 与载荷，仅状态变为 `superseded`；
- 新凭证状态 `replacement`，载荷 `supersedes` 指向旧凭证 ID；
- 旧批次的未结清补偿标记 `cancelled-by-reopen`，避免双重记账。

## 持久化与哈希链

- SQLite（WAL、外键开启、`BEGIN IMMEDIATE` 串行化写）；
- `entries` 表为仅追加审计日志，每条哈希提交：
  `SHA256(canonical_json({seq, entry_id, prev_hash, event, payload}))`；
- 哈希不含墙钟时间，链验证不依赖时间戳；
- 其余表（kv/batches/snapshots/vouchers/compensations）是派生状态，
  与链事件在同一事务内更新，事务回滚则链与状态同时不变；
- `Ledger.__init__` 立即 `verify_chain`，被篡改的数据库拒绝打开。

## 指纹规范

`canonical_json` = `json.dumps(..., sort_keys=True, separators=(",",":"), ensure_ascii=False)`，
跨进程/跨机器对同一逻辑载荷产生相同 SHA-256。

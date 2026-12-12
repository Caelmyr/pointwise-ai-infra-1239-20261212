# FillGuard API

## CLI

    python3 -m fillguard --db <path> <command>

| 命令 | 说明 |
|---|---|
| `demo` | 事故复盘（settled-lock + 下批补偿 + 四项验收） |
| `bench` | 1203 行确定性矩阵的延迟/内存基准 |
| `fuzz` | 200 次种子化随机批次不变量验证 + 20 轮持久化 |
| `op <action> [json]` | 单次工作流操作 |
| `serve [--host --port]` | HTTP 服务（默认 127.0.0.1:8080） |

## op 动作

| action | 输入 | 输出要点 |
|---|---|---|
| `configure` | `{tare, zero_drift, target}` | 批次存在后配置冻结 |
| `upload` | `{batch_id, gross[], target?}` | 快照、净重双视图、批次总量 |
| `release` | `{batch_id, published_view?, policy?, allow_reopen?}` | 凭证（默认 settled-lock） |
| `snapshot` | `{snapshot_id}` | 重验指纹后返回快照 |
| `settle_compensation` | `{batch_id}` | 把外批次未结补偿绑到本批凭证 |
| `status` | — | 配置/批次/凭证/补偿/链状态 |
| `audit` | — | 全部哈希链条目 |
| `verify` | — | 链校验结果 |

## HTTP

    GET  /healthz                 -> 200 {"status":"ok"}
    GET  /status                  -> 完整状态
    GET  /audit                   -> 审计链
    GET  /snapshot/<id>           -> 快照（先验指纹）
    POST /op                      -> {"action":..., "data":{...}}
    POST /op/<action>             -> 直接以 body 为 data

| 领域异常 | HTTP |
|---|---|
| `ValidationError` | 400 |
| `StateConflictError`, `VoucherError`, `IntegrityError` | 409 |

# FillGuard

食品灌装线批次净含量治理：毛重采集、皮重/零点分离校正、净重切分守恒、
批次凭证放行与哈希链账本。仅使用 Python 3.11 标准库。

## 策略决策：settled-lock（保旧放行、下批补偿）

批次已按未校正净重（900/902/899）对外发布，凭证即承诺，因此默认策略是
**settled-lock**：

- 旧凭证保持不可变，状态 `settled-locked`，声明值仍为 naive 口径；
- 校正值（905/907/904）与零点漂移 −5 随快照和凭证留痕；
- 偏差 15（3 × 5）形成 `open` 补偿，结转下一批，通过下调下批灌装目标结清；
- **reopen-zero 保留但为应急路径**，必须显式 `allow_reopen=true`：
  旧凭证不删除，只追加 `superseded` 状态，新 `replacement` 凭证以
  `supersedes` 字段引用旧凭证，哈希链全程可验。

## 四项验收不变量

1. **切分守恒**：`gross = tare + zero_drift + corrected_net`，逐样本与批次总量都成立。
2. **皮重/零点不混**：`Tare` 与 `ZeroDrift` 是不同类型，交叉传参直接 `TypeError`；
   皮重只做减法，零点只做反向符号修正。
3. **批次凭证绑定**：凭证与快照均为规范 JSON 的 SHA-256 内容寻址，
   凭证强制绑定其快照，篡改载荷即哈希失配。
4. **重启状态**：所有状态变更在单个 SQLite 事务内同时写哈希链与派生表；
   重开数据库先重算整条链，篡改库拒绝启动，状态逐表一致复现。

## 本地运行（标准库，无第三方依赖）

    PYTHONPATH=src python3 -m unittest discover -s tests -v
    PYTHONPATH=src python3 -m fillguard demo      # 事故复盘 + 四项验收
    PYTHONPATH=src python3 -m fillguard bench     # 1203 行确定性矩阵
    PYTHONPATH=src python3 -m fillguard fuzz      # 种子化随机不变量验证
    PYTHONPATH=src python3 -m fillguard --db line.db serve --port 8080

## HTTP API

    GET  /healthz
    GET  /status
    GET  /audit
    GET  /snapshot/<snapshot_id>
    POST /op                     {"action": "upload", "data": {...}}
    POST /op/<action>            {...}

错误映射：`ValidationError → 400`，`StateConflictError/IntegrityError → 409`。

## 命令行操作示例

    PYTHONPATH=src python3 -m fillguard --db line.db op configure \
      '{"tare":100,"zero_drift":-5,"target":905}'
    PYTHONPATH=src python3 -m fillguard --db line.db op upload \
      '{"batch_id":"B-001","gross":[1000,1002,999]}'
    PYTHONPATH=src python3 -m fillguard --db line.db op release \
      '{"batch_id":"B-001","published_view":"naive"}'
    # 应急重开（默认拒绝）：
    PYTHONPATH=src python3 -m fillguard --db line.db op release \
      '{"batch_id":"B-001","policy":"reopen-zero","allow_reopen":true}'

## 可选 Docker Compose

    docker compose up --build

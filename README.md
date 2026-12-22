# NBA 赛场观察

基于 Python 3.11、SQLite 和 Numba 的回合级篮球模拟系统。用美东赛前可获得的数据预测比赛，在赛后锁定记录上评估和校准。无需个人电脑在线。

[比赛看板](https://asd906660928.github.io/nba-sim/) · [方法说明](METHOD.md) · [滚动回测](reports/backtest.md) · [交付核验](reports/validation.md) · [开发记录](CHANGELOG.md) · [运行状态](https://github.com/asd906660928/nba-sim/actions/workflows/daily.yml) · [公开数据库](https://github.com/asd906660928/nba-sim/releases/tag/nba-state)

## [定时报告 · 零点模拟与赛后复盘](reports/push/README.md)

按美东比赛日归档。北京时间 00:00 的模拟对应当天上午的比赛，15:00 的复盘对应同一轮。看板入口可查零点版、赛前跟踪和赛后复盘。定时消息由个人云端任务发出，仓库工作流负责计算与发布。页面更新时间取决于 GitHub Actions 实际运行时间。

零点版采用截止时已经采集的盘口。正式预测尚未生成时，工作流在数据库副本中运行提前模拟。正式预测、赛后校准和账本保留原有口径。临场刷新仅标记真实采集的赛前更新，归档收盘线仅用于赛后对照。

### 临场推送的数据备份

个人云端任务直接核对赛程和盘口，按比赛开球时间分为整点、半点两组，目标为开赛前 30 分钟。每个时段按比赛逐场列示，通知送达可能有延迟。GitHub Actions 仍运行原模型、备份赛前数据和发布看板。

在 `reports/push/` 下，按美东比赛日保存 `YYYY-MM-DD-lines.json`（零点版）和 `YYYY-MM-DD-live-lines.json`（赛前跟踪版）。每场使用 ESPN 比赛 ID。按主队让分查询 `spread` 可得主队赢盘百分数，按总分线查询 `total` 可得大分百分数。键保留一位小数，走盘各计一半。表格包含快照附近每半分的盘口及初盘，用同一批融合模拟比分计算，不能反映该时点以后的阵容变化。缺少匹配的盘口或记录时留空，不用其他场次或赛后数据填补。

## 从现有数据开始

在仓库根目录使用 Python 3.11。Windows PowerShell 示例使用虚拟环境内的解释器，不需要修改执行策略。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
New-Item -ItemType Directory -Force data
Invoke-WebRequest https://github.com/asd906660928/nba-sim/releases/download/nba-state/nba.db.gz -OutFile data/nba.db.gz
.\.venv\Scripts\python.exe -m nba_sim.state restore
.\.venv\Scripts\python.exe -m nba_sim status
```

以下命令假定已激活虚拟环境。已有数据库时，恢复工具会拒绝覆盖。也可以用空目录执行赛季同步，首次抓取可能需要数十分钟。使用 `--db` 可指定其他 SQLite 路径，该选项放在子命令之前。

```bash
python -m nba_sim sync --season
python -m nba_sim sync --start 2026-12-19 --end 2026-12-20
python -m nba_sim pregame --date 2026-12-20
python -m nba_sim pregame --date 2026-12-20 --run-type refresh
python -m nba_sim simulate --game WAS@BKN
python -m nba_sim postgame --date 2026-12-19
python -m nba_sim backtest --start 2026-10-20 --end 2026-12-19
python -m nba_sim report --date 2026-12-20
python -m nba_sim daily
python -m nba_sim.benchmark
```

示例日期按美东时间替换。赛前命令仅接受当天，过期开赛时间不能补写预测。单场模拟接受 ESPN 比赛 ID 或当日客队@主队，已开赛时仅显示锁定结果。手动运行先同步，再执行赛前或赛后命令。自动入口会执行全套同步与时间判断。报告可直接打开 `site/index.html`，所有样式和交互资源均为本地文件。

## 部署到 GitHub

1. 新建公开仓库，在主分支推送项目，确保所用 GitHub 身份拥有工作流写入权限。
2. 在 Settings → Pages 设置来源为 GitHub Actions，允许工作流按 YAML 请求内容写入、Pages 发布与 OIDC 权限。仅使用运行器自动提供的临时令牌。无需外部密钥。
3. 在 Actions → NBA daily 手动启动一次。空仓库首次运行会创建本季记录与回测。可提前用 `python -m nba_sim.state pack` 生成 `data/nba.db.gz`，将其作为 `nba-state` 发行版的同名资产上传。数据快照通过完整性、外键和表名白名单检查。
4. 后续工作流每半小时触发，覆盖 UTC 12 时至次日 07 时。调度以实际进入程序时的美东时刻为准。主预测从 10:30 起等待裁判名单，13:00 起允许采用均值。临场刷新按单场开赛前 30 至 60 分钟执行。上一比赛日完赛后自动入库、结算、评估及校准。任务日志保存在 `tasks` 表，GitHub 计划任务可能延迟。
5. 工作流在同一并发组串行运行，发布独立数据库资产并保留三天 Actions 备份，提交中文日报到 `reports/`，发生推送冲突先 rebase 再重试一次。页面仅发布 `site/`。手动启动时勾选 backtest 可重建整个赛季的样本外回测。
6. 工作流自动写入 [最近三天核验](reports/operations.md)。连续运行验收需核对至少三个真实比赛日的 Actions 记录，检查每场的 main、refresh 及赛后任务。可分别查看预测表、任务表及每日校准行，不能用单次手动运行替代三天验收。

### 数据与降级

- 默认使用 NBA 赛程与逐回合增强，ESPN 按天同步。网络请求限速、指数退避，遇到 403 直接跳过被拒绝接口。NBA 数据不可用时保留 ESPN 完赛统计、坐标、换人和 DraftKings 盘口。裁判页日期不符时忽略，记录未发布时使用中性系数。可选跟踪数据由环境变量 `NBA_TRACKING=1` 启用。
- 回测区间的前 14 个赛季日只用于训练。回填的赛果、技术统计和逐回合按已核实的完场时间重建。迟到的盘口与裁判安排不能作为当场赛前输入。没有有效历史快照时不构造伤病或盘口。历史比赛不产生线上锁定预测。
- 原始数据随公开发行版分发，所有用户个人记录只保留在独立的本地数据库中。不要将 `private/`、`data/`、环境配置或凭据加入版本控制。
- 引擎首次执行有编译开销。基准程序对美东当天首场待赛比赛预热后，以固定种子分别执行 4,000、5,000 与 20,000 次，输出平均分差、标准差和热循环用时。

## 本地账本

仅提供人工登记与赛后结算。让分按所选球队视角输入，总分选择 over 或 under，独赢可省略 line。金额只接受 5 或 10 美元。完全相同的记录重复提交时返回同一 ID。

```text
python -m nba_sim bet add --date YYYY-MM-DD --game AWAY@HOME --market spread|total|ml --pick TEAM|over|under --line LINE --odds ODDS --stake 5|10
python -m nba_sim bet list
python -m nba_sim bet remove --id ID
python -m nba_sim report --date YYYY-MM-DD --private
```

记录存在 `private/bets.db`。本地同步完赛后执行 postgame、bet list 或 report 都会结算。仅 `private/site/ledger.html` 显示个人明细。公开看板仅显示已结算的模型模拟记录，不显示个人账本。公开云端无法直接处理未上传的本地数据。

## 结论边界

以最新回测报告所列有效样本数、95% Wilson 区间及误差为准。打平线为 −110 赔率下的 52.38%。样本不足 300 场时，样本太小，不能说明有优势。命中率不能替代误差检验，也不能证明未来收益。

盘口数据只用于模型评估与对照，不构成投注建议。

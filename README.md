# ISSCC DPLL1 异步行为模型

项目以 Python 运行第一级 DPLL 的确定性非线性瞬态仿真。模型使用 200 MHz 参考、DIV5 和 1 GHz 标称输出，保留 BBPD 捕获与脱锁检测、TVC、逐位 SAR、共用 PI 滤波器以及 DCO 连续相位。[ISSCC 论文](docs/PDF_.pdf) · [讲稿](docs/PPT_.pdf)

关于各层模型适合回答的问题及其验证顺序，见研究方法文档《[DPLL 完整研究分析的模型层次与验证流程](docs/研究方法/DPLL完整研究分析的模型层次与验证流程.md)》。

## 运行一个工况

在项目根目录执行 `python -m dpll`，每次启动直接加载当前目录的源码。仿真和文件导出只使用 Python 3.11 或更新版本的标准库。

```powershell
python -m dpll
python -m dpll --samples 20001 --events none
```

可从 [默认配置](dpll/defaults.toml) 复制一份完整 TOML，用 `--config 路径` 指定自己的工况。时间和频率统一使用秒和赫兹。默认 4,000 个参考沿包括 `t=0`，因此覆盖约 20 µs。若要覆盖恰好 100 µs，200 MHz 下用 20,001 个样本。

每次运行在 `results/` 下创建独立的“日期时间-唯一后缀”目录，终端打印其完整路径。`--output` 可指定这些运行的父目录。四个数据文件全部写完后，运行目录才正式出现。

| 文件 | 内容 |
| --- | --- |
| `summary.json` | 本次生效配置、目标频率、锁定统计、运行目录名、事件记录级别和本次文件清单 |
| `trace.csv` | 每个参考沿当刻的 DCO 累计相位、频率、DLF 积分码、滤波器码字、DCO 控制码和粗细调模式 |
| `mode_transitions.csv` | 切换时刻、触发比较的参考沿编号和切换后的模式 |
| `events.jsonl` | 默认记录 BBPD、TVC、SAR 和 DLF 事务。用 `--events all` 加入时钟边沿，用 `--events none` 只保留采样与汇总 |

仿真过程中，记录器在内存中采集数据；仿真结束后计算锁定指标，再导出文件。`--events` 只控制事件日志的内容，关闭日志仍可得到完整的锁定统计。

```text
simulate(config) → 按时间推进电路事件 → RunRecorder.record(...)
  ├─ REF_EDGE  → 采集 DCO、DLF 和模式快照 → trace.csv
  ├─ FB_EDGE   → 记录反馈沿时刻，供判锁使用
  ├─ BBPD_DONE → 模式变化时记录切换 → mode_transitions.csv
  └─ 已处理事件 → 按 --events 选择保留 → events.jsonl

仿真结束 → SimulationResult.from_recorder(config, recorder)
  ├─ analyze_lock(REF 快照, FB 时刻, 锁定配置) → LockMetrics
  └─ 配置、采集记录和锁定指标 → SimulationResult → save_results(...)
```

### 交互查看事件和字段

首次使用时安装 Plotly。在项目根目录运行查看器，浏览器会打开本机网页，默认加载 `results/` 下最新完成的一次仿真。页面顶部的“仿真结果”可切换运行。

```powershell
python -m pip install plotly
python -m dpll.viewer
```

保持查看器终端运行。在另一个终端执行 `python -m dpll --events all`，完成后点击“刷新列表”，再选择新结果。刷新列表保留当前分析位置，切换运行会重置时间窗口、筛选和游标。查看器只读本地文件，绘图库也由本机提供。在查看器终端按 `Ctrl+C` 停止服务。

上图显示事件时间线。下图通过“选择字段”叠加数值或布尔字段。采样点之间用直线连接，布尔值按 0/1 绘制，缺失值跳过。每个字段按整次运行的取值范围独立定标。点击数据点或图例中的“看刻度”，对应曲线置顶并显示其纵轴刻度，其他曲线淡化。事件详情右上角可切换“原始字段”和带单位的“含义对应”。

两幅图共用时间轴。在工具栏选择“移动”或“框选放大”，用左键拖动。框选时松手前按 `Esc` 取消。上图按时间框选，下图可同时框选时间和值域。两图均支持 `Shift` 加滚轮缩放时间。下图用 `Ctrl` 加滚轮缩放纵轴，放大后直接滚轮可上下平移。“纵轴重置”恢复各字段的初始范围，也是最小放大倍率。

顶部范围条显示全程事件密度和当前窗口。滚动或拖动选框平移，拖动边界调整起止时刻。切换时间窗口、按 REF 编号或时间定位、点击“全程”均保持纵向比例。

概览把密集事件按时间分箱，字段图保留各箱首尾样本和极值。放大后可以选中单条记录。底部的“窗口内事件”默认折叠，展开后按日志顺序列出当前窗口内勾选的事件。将两条事件分别设为 A 和 B，可以读取时间差 `Δt (B−A)`。

如果仿真时使用了 `--output`，将相同的父目录传给查看器。

```powershell
python -m dpll.viewer "D:/DPLL-results"
```

`--events transactions` 可查看所有已保存的模块事务及其字段。`--events all` 还可查看 REF、DCO、DIV 和 FB 的上升沿。`--events none` 缺少逐事件数据。

也可以在 Python 中运行。API 默认保留完整事件流。

```python
from dpll import EventLog, load_config, simulate

config = load_config()
result = simulate(config, event_log=EventLog.TRANSACTIONS)
print(result.metrics)
```

## 从哪里开始读代码

| 文件 | 职责 |
| --- | --- |
| [`__main__.py`](dpll/__main__.py) | 读取命令行、调用模型、保存结果 |
| [`config.py`](dpll/config.py) | 将 TOML 读成各模块的配置，并在运行前检查参数 |
| [`simulation.py`](dpll/simulation.py) | 按事件时序连接模块，把处理完的事件交给记录器 |
| [`reference.py`](dpll/reference.py) | 生成理想参考沿，作为仿真输入源 |
| [`events.py`](dpll/events.py) | 定义各类事件及其数据字段 |
| [`scheduler.py`](dpll/scheduler.py) | 按时间戳及入队顺序派发事件 |
| [`recorder.py`](dpll/recorder.py) | 定义并采集 REF 快照和模式切换记录，保存 FB 时刻和所选事件 |
| [`results.py`](dpll/results.py) | 根据采集记录计算锁定指标，组装一次仿真的结果 |
| [`reporting.py`](dpll/reporting.py) | 导出 CSV、JSON 和 JSONL |
| [`viewer.py`](dpll/viewer.py) | 启动本地网页服务，列出已完成的运行并读取选中运行的数据 |
| [`viewer_assets/`](dpll/viewer_assets/) | 查看器界面、联动图表和事件明细 |

电路模块集中在 `dpll/blocks/`，按信号路径可以从下面的文件开始看。

| 文件 | 职责 |
| --- | --- |
| [`dco.py`](dpll/blocks/dco.py) | 分段相位积分、控制字应用与下一振荡沿预测 |
| [`divider.py`](dpll/blocks/divider.py) | 生成分频沿并施加传播延迟 |
| [`retimer.py`](dpll/blocks/retimer.py) | 在 DCO 沿采样分频状态并生成反馈沿 |
| [`bbpd.py`](dpll/blocks/bbpd.py) | 锁存首沿、判定死区并管理复位时序 |
| [`tvc.py`](dpll/blocks/tvc.py) | 在固定时间窗内测量时差，转换并保持电压 |
| [`sar_adc.py`](dpll/blocks/sar_adc.py) | 接收 TVC 样本、逐位决策、生成 ADC 码 |
| [`mode_control.py`](dpll/blocks/mode_control.py) | 决定粗调、细调和脱锁后的模式切换 |
| [`dlf.py`](dpll/blocks/dlf.py) | 执行定宽整数 PI，提交积分码和滤波器码字，经输出移位生成控制码 |

**鉴相与调节**　REF 和 FB 是两个独立的边沿输入。实线表示测量与调节信号，虚线表示模式控制信号。

```mermaid
flowchart LR
    EDGES["REF 沿、FB 沿"] --> BBPD["BBPD"]
    EDGES --> TVC["TVC"]
    BBPD -->|"粗调 · 方向位"| DLF["共用 PI 滤波器"]
    BBPD -.->|"死区指示"| MODE["粗细调状态机"]
    MODE -.->|"细调时接收新沿"| TVC
    TVC -->|"采样电压"| SAR["SAR ADC"]
    SAR -->|"有符号码"| DLF
    DLF -->|"滤波器码字"| SHIFT["输出移位"]
    SHIFT -->|"控制码"| DCO["DCO"]
```

**反馈沿生成**　DCO 同时驱动分频器和重定时器。重定时器收到分频沿后，在下一个有效 DCO 沿采样，经过输出延迟产生上图的 FB 沿。

分频器独立倒计数。`divider.initial_count` 是首个分频脉冲前跳过的 DCO 上升沿数，范围为 0 到 `ratio − 1`。默认 0 表示第一个 DCO 沿即触发分频脉冲，随后每 `ratio` 个沿触发一次。

```mermaid
flowchart RL
    DCO["DCO 上升沿"] --> DIV["分频器"]
    DIV -->|"分频沿到达"| RET["重定时器"]
    DCO -->|"采样时钟"| RET
    RET -->|"输出延迟"| FB["FB 沿"]
```

BBPD 在两种模式下都比较边沿。粗调时，每笔 BBPD 判决都将方向位送入 DLF，包括落入死区的判决。细调时，每笔 TVC 测量经 ADC 转换后将有符号码送入 DLF。死区指示用于决定下一笔的模式。粗转细当拍仍送 BBPD 方向位，细转粗当拍仍送 ADC 码。`ADC_DONE` 发布 ADC 码并触发复位，`DLF_DONE` 当刻更新 DCO 控制码。相同时间戳按入队先后执行。BBPD 尚未重新使能或 TVC 正在为 ADC 保持样本时，对应模块会对送入的边沿发出 `RuntimeWarning` 并忽略该沿。

TVC 在首个 REF 或 FB 沿到达时排定一个 `TVC_RESULT`，在固定时间窗结束时计算并记录结果。第二个沿只更新测量数据。默认窗宽为 80 ps，窗结束时输出 `FB − REF` 时差。若另一沿未到，输出按先到的边沿给出 +80 ps 或 −80 ps，`TVC_RESULT.out_of_range` 标记超量程，缺失沿的时间戳保存为 `null`。输出电压由窗内有效时差乘以 TVC 增益得到，超量程结果照常送入 SAR。配置中的 `[divider]` 和 `[retimer]` 独立设置各自延迟。

在 `[sar]` 中用 `bits` 设置 ADC 分辨率（默认 7 位），用 `bit_delays_s` 从 MSB 到 LSB 为每一位填写一个判决延迟。`SAR_BIT_DONE.bit_position` 是被判决的寄存器位号，7 位 SAR 依次记录 6 到 0。`ADC_DONE` 同时启动 DLF 计算、TVC 复位和 SAR 复位。`[tvc]` 和 `[sar]` 各自设置 `reset_duration_s`，默认均为 50 ps。复位期间 TVC 对输入沿发出 `RuntimeWarning` 并忽略，SAR 收到新的转换请求则抛出 `RuntimeError`。各模块从自己的复位结束时刻起即可接受新输入。

查看某一拍的 TVC 测量时，在 `events.jsonl` 中按 `TVC_RESULT.reference_index` 查找，`time_s` 是该笔测量的完成时刻。TVC 窗宽同时决定完成延迟和可测时差的幅值上限。`trace.csv` 记录每个 REF 沿的快照。

`mode.in_zone_count_to_enter_tracking` 是进入细调所需的连续死区内 BBPD 判决次数，默认为 4。细调期间一次死区外判决即可返回粗调。切换从下一对边沿生效，记录在 `mode_transitions.csv`。

锁定单独按鉴相器输入端的实际 REF 和 FB 上升沿判断。从末尾逐对比较，每次两路各取一个沿，要求每对的绝对时差都不超过 `lock.time_tolerance_s`。默认容差为 8 ps，连续 129 对沿覆盖 `lock.window_ticks = 128` 个参考周期。仿真停在最后一个 REF 沿，若其 FB 尚在允许的迟到时间内，只评估到上一对已完成的边沿。

`summary.json` 的 `final_stable_start_s` 是末段连续达标区间起点对应的 REF 时刻。`final_lock_confirmed_s` 取从该起点经过 `lock.window_ticks` 个参考周期后的 REF 上升沿时刻。从区间起点到仿真结束，`locked_mean_frequency_hz` 取 DCO 累计相位增量除以时长，`locked_frequency_pp_hz` 取逐 REF 采样的 DCO 频率峰峰值。`locked_edge_error_pp_s` 是这段内所有已配对边沿的有符号时差 `t_FB − t_REF` 的峰峰值。末段不足规定周期数时，两个时刻和三项统计均为 `null`。

## 从前端码到 DCO 频率

每次更新取一个有符号前端码 `e`。粗调时 BBPD 的 0/1 映射为 −1/+1，细调时取 SAR 的有符号输出，默认 7 位，范围 −64…+63。两种模式共用积分寄存器，各用自己的正整数 Kp、Ki。Kp 的单位是 DLF 码/前端码，Ki 是每次更新的 DLF 积分增量/前端码。

```text
integral_code = wrap(上次 integral_code + Ki × e)
filter_word   = wrap(integral_code + Kp × e)
control_code  = 按 output_shift 移位(filter_word)
DCO 频率 [Hz] = free_running_hz + gain_hz_per_code × control_code
```

`wrap` 表示加法溢出时按 DLF 位宽回绕。任一加法溢出，本笔 `DLF_DONE.overflow` 为真，提交时发出 `RuntimeWarning`。设 DLF 为 W 位、SAR 为 B 位，粗调增益上限为 2^(W−1)−1，细调增益上限为 2^(W−B)。默认 W=16、B=7，粗调 Kp、Ki 各可取 1…32767，细调各可取 1…512。

`dlf.output_shift` 为正时左移，为负时算术右移，零时直通。右移直接丢弃低位，如 −3 右移一位得到 −2。左移保留扩展位。`dco.bits` 指定有符号控制码的标称输入范围，超出时 DCO 发出 `RuntimeWarning`，仍用实际控制码计算频率。振荡器要求所得频率为有限正数。输出移位是组合接线，DCO 在 `DLF_DONE` 同一时刻应用控制码。

[默认配置](dpll/defaults.toml) 使用 16 位 DLF，右移 2 位恰好覆盖 14 位 DCO 输入 −8192…+8191。粗调 Kp/Ki 为 768/32，细调为 16/1。10 kHz/控制码对应每 4 个滤波器码字 LSB 改变 10 kHz。例如积分初值为零、首次 BBPD 输出 +1 时，积分码为 32，滤波器码字为 800，控制码为 200，DCO 从 1 GHz 调至 1.002 GHz。

`events.jsonl` 的每笔 `DLF_DONE` 同时记录 `integral_code`、`filter_word`、`control_code`。`trace.csv` 的同名列记录每个参考上升沿时已经提交的值。

## 验证

```powershell
python -m unittest discover -s tests -v
```

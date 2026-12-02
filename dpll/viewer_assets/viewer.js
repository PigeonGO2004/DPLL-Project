/* All event IDs are zero-based offsets in the original chronological JSONL file. */
import { bindNavigation } from "./navigation.js";
import { selectSignals } from "./signals.js";
const el = id => document.getElementById(id);
const selector = el("runs");
const refresh = el("refresh");
const emptyView = document.querySelector("main").cloneNode(true);

const fieldNames = {
  type:"事件类型", time_s:"事件时刻", reference_index:"参考沿编号",
  reference_time_s:"参考沿时刻", feedback_time_s:"反馈沿时刻",
  time_error_s:"测得时差（FB − REF）", voltage_v:"TVC 输出电压", out_of_range:"超出测量窗",
  edge_index:"振荡沿编号", revision:"边沿预测版本", out_bit:"BBPD 方向位",
  in_dead_zone:"落入死区", bit_position:"SAR 判决位号", signed_code:"ADC 有符号码",
  unsigned_code:"ADC 偏移二进制码", source:"滤波器输入来源", integral_code:"积分寄存器值",
  filter_word:"滤波器码字", control_code:"DCO 控制码", overflow:"滤波器加法溢出"
};
const eventNames = {
  REF_EDGE:"参考上升沿", FB_EDGE:"反馈上升沿", DCO_EDGE:"振荡器上升沿", DIV_EDGE:"分频上升沿",
  BBPD_DONE:"BBPD 判决完成", TVC_RESULT:"TVC 测量完成", SAR_BIT_DONE:"SAR 单比特判决完成",
  ADC_DONE:"ADC 转换完成", DLF_DONE:"滤波器更新完成"
};

function readableValue(key, value) {
  if (value == null) return key.endsWith("_time_s") ? "窗内未到达" : "无";
  if (key === "type" || key === "source") return eventNames[value] || value;
  if (key === "out_bit") return value ? "1（REF 先到或同时）" : "0（FB 先到）";
  if (typeof value === "boolean") return value ? "是" : "否";
  if (key === "time_error_s") return Number((value * 1e12).toPrecision(10)) + " ps";
  if (key.endsWith("_s")) return Number((value * 1e9).toPrecision(14)) + " ns";
  if (key === "voltage_v") return Number((value * 1e3).toPrecision(10)) + " mV";
  return String(value);
}

async function request(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error("读取仿真结果失败（HTTP " + response.status + "）");
  return response;
}

// Each selection gets its own plot, event handlers and cursor state.
async function openRun() {
  const previous = document.querySelector("main");
  if (!previous.hidden) Plotly.purge(el("plot"));
  const view = emptyView.cloneNode(true);
  previous.replaceWith(view);
  if (!selector.value) {
    el("run").textContent = "没有可查看的运行。运行 python -m dpll --events all 后刷新列表。";
    return;
  }
  el("run").textContent = "正在读取…";
  const query = "?run=" + encodeURIComponent(selector.value);
  const meta = await (await request("/metadata" + query)).json();
  if (meta.logging === "none") {
    el("run").textContent = "本次没有记录事件。查看完整时间线请使用 --events all。";
    return;
  }
  const log = (await (await request("/events" + query)).text()).trim();
  const events = log ? log.split("\n").map(line => JSON.parse(line)) : [];
  if (events.length !== meta.count) throw new Error("事件数量与本次运行的摘要不符");
  view.hidden = false;
  await showRun(meta, events);
}

async function updateSelection(reloadList) {
  selector.disabled = refresh.disabled = true;
  try {
    if (reloadList) {
      const current = selector.value;
      const names = await (await request("/runs")).json();
      selector.replaceChildren(...names.map(name => new Option(name, name)));
      if (names.includes(current)) {
        selector.value = current;
        if (!document.querySelector("main").hidden) return;
      }
    }
    await openRun();
  } catch (error) {
    el("run").textContent = error.message;
    document.querySelector("main").hidden = true;
  } finally {
    selector.disabled = !selector.options.length;
    refresh.disabled = false;
  }
}

async function showRun(meta, events) {
  const plot = el("plot");
  const times = events.map(e => e.time_s * 1e9);
  const period = meta.period * 1e9;
  const end = meta.refs.at(-1) * 1e9;
  const allIds = events.map((_, i) => i);
  const colors = {
    REF_EDGE:"#354e73", DCO_EDGE:"#637896", DIV_EDGE:"#78709e", FB_EDGE:"#46909c",
    BBPD_DONE:"#996328", TVC_RESULT:"#147c70", SAR_BIT_DONE:"#308cb1",
    ADC_DONE:"#3064a4", DLF_DONE:"#a65335"
  };
  const byType = new Map(Object.keys(colors).map(type => [type, []]));
  for (const id of allIds) {
    const type = events[id].type;
    if (!byType.has(type)) byType.set(type, []);
    byType.get(type).push(id);
  }
  const lanes = [...byType.keys()].filter(type => byType.get(type).length);
  const visible = new Set(lanes);
  let windowNs = [0, end], selected = null;
  let vertical = [0, 1];
  const signals = selectSignals(events, lanes, draw);
  const syncRange = bindNavigation(plot, times, end, setWindow, adjustY, pickPoint);
  let cursorA = null, cursorB = null, tableIds = [], page = 0;
  const pageSize = 24;
  const number = x => Number(x.toPrecision(14)).toString();
  const ns = x => number(x) + " ns";
  const deltaTime = seconds => Number((seconds * 1e12).toPrecision(10)) + " ps";
  const escapeHtml = s => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

  // Binary search uses the original order to retain all events at tied timestamps.
  function bound(ids, t, after = false) {
    let lo = 0, hi = ids.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (times[ids[mid]] < t || (after && times[ids[mid]] === t)) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
  function within(ids) {
    return ids.slice(bound(ids, windowNs[0]), bound(ids, windowNs[1], true));
  }
  function hover(id) {
    const e = events[id];
    const lines = ["<b>" + escapeHtml(e.type) + "</b> · #" + (id + 1), ns(times[id])];
    for (const [key, value] of Object.entries(e)) {
      if (key !== "type" && key !== "time_s") lines.push(escapeHtml(key) + " = " + escapeHtml(value));
    }
    return lines.join("<br>");
  }
  function markerTrace(ids, y, axis, color, symbol = "circle") {
    return {
      type:"scatter", mode:"markers", yaxis:axis, x:ids.map(i => times[i]), y:ids.map(y),
      customdata:ids, text:ids.map(hover), hovertemplate:"%{text}<extra></extra>",
      marker:{color, size:7, symbol}, showlegend:false
    };
  }

  // Consecutive time bins. Zooming rebuilds these from the full-resolution log.
  function timeBins(ids, count) {
    const width = (windowNs[1] - windowNs[0]) / count;
    const groups = [];
    let previous = -1;
    for (const id of ids) {
      const bin = Math.min(count - 1, Math.floor((times[id] - windowNs[0]) / width));
      if (bin !== previous) groups.push([]);
      groups.at(-1).push(id);
      previous = bin;
    }
    return groups;
  }
  function envelope(ids, value, count) {
    if (ids.length <= 4 * count) return ids;
    const retained = [];
    for (const group of timeBins(ids, count)) {
      let min = group[0], max = group[0];
      for (const id of group) {
        if (value(id) < value(min)) min = id;
        if (value(id) > value(max)) max = id;
      }
      retained.push(...[...new Set([group[0], min, max, group.at(-1)])].sort((a,b) => a-b));
    }
    return retained;
  }
  function eventTraces(bins) {
    const traces = [];
    lanes.forEach((type, lane) => {
      if (!visible.has(type)) return;
      const ids = within(byType.get(type));
      const color = colors[type] || "#4e616e";
      if (ids.length <= 2 * bins) {
        traces.push(markerTrace(ids, () => lane, "y", color));
        return;
      }
      const groups = timeBins(ids, bins);
      traces.push({
        type:"scatter", mode:"markers", yaxis:"y",
        x:groups.map(g => (times[g[0]] + times[g.at(-1)]) / 2), y:groups.map(() => lane),
        customdata:groups.map(g => [g[0], g.at(-1)]),
        text:groups.map(g => escapeHtml(type) + " · " + g.length + " 个事件<br>" +
          ns(times[g[0]]) + " 至 " + ns(times[g.at(-1)]) + "<br>点击展开"),
        marker:{symbol:"square",color, size:8,opacity:groups.map(g => .32 + .68*g.length/Math.max(1,ids.length/bins,g.length))},
        hovertemplate:"%{text}<extra></extra>",showlegend:false
      });
    });
    return traces;
  }
  // Project each field onto the focused scale via its own full-run extent.
  function axisValue(fraction) {
    const focus = signals.focused;
    return focus ? focus.low + fraction * focus.span : fraction;
  }

  function fieldTraces(bins) {
    const ordered = [...signals.selected].filter(s => s !== signals.focused);
    if (signals.focused) ordered.push(signals.focused);
    return ordered.map(signal => {
      const {type, key, color, ids} = signal;
      const raw = id => Number(events[id][key]);
      const points = envelope(within(ids), raw, bins);
      // Keep lines continuous at the two clipping boundaries.
      const before = bound(ids, windowNs[0]) - 1;
      const after = bound(ids, windowNs[1], true);
      if (before >= 0) points.unshift(ids[before]);
      if (after < ids.length) points.push(ids[after]);
      const value = signal === signals.focused ? raw :
        id => axisValue((raw(id) - signal.low) / signal.span);
      const curve = markerTrace(points, value, "y2", color);
      curve.name = type + "." + key;
      curve.mode = "lines+markers";
      curve.line = {width:1.2, color, simplify:false};
      curve.marker.size = 6;
      curve.opacity = signal === signals.focused ? 1 : 0.28;
      curve.hovertemplate = "<b>" + escapeHtml(key) + "</b><br>%{text}<extra></extra>";
      return curve;
    });
  }

  function setVertical(low, high) {
    const height = Math.max(1e-9, Math.min(1, high-low));
    low = Math.max(0, Math.min(1-height, low));
    vertical = [low, low+height];
    draw();
  }

  // Fractions are relative to the visible field panel, bottom to top.
  function adjustY(low, high) {
    const [start, stop] = vertical;
    if (!signals.focused || (start === 0 && stop === 1 && high-low >= 1-1e-12)) return false;
    setVertical(start + low*(stop-start), start + high*(stop-start));
    return true;
  }

  function layout(curves) {
    const marks = [];
    for (const [id, label, color] of [[cursorA,"A","#15766a"], [cursorB,"B","#9f4c24"], [selected,"选中","#636c73"]]) {
      if (id == null || times[id] < windowNs[0] || times[id] > windowNs[1]) continue;
      const existing = marks.find(mark => times[mark[0]] === times[id]);
      if (!existing) marks.push([id, label, color]);
      else if (label === "B") existing[1] = "A / B";
    }
    const annotations = marks.map(([id,text,color]) => ({
      x:times[id],y:1,xref:"x",yref:"paper",text,showarrow:false,yanchor:"bottom",font:{color}
    }));
    if (!curves.some(curve => curve.x.length)) {
      annotations.push({x:.5,y:.30,xref:"paper",yref:"paper",showarrow:false,
        text:signals.selected.size ? "当前窗口没有所选字段的样本" : "选择字段后在此绘图"});
    }
    const laneHeight = Math.max(.31, Math.min(.42, lanes.length * 11.5 / (plot.clientHeight-64)));
    return {
      margin:{l:102,r:22,t:22,b:42},showlegend:false,dragmode:"pan",hovermode:"closest",
      font:{family:'Inter, Microsoft YaHei, sans-serif',size:11,color:"#28484a"},
      xaxis:{range:[...windowNs],anchor:"y2",title:{text:"仿真时间 / ns",standoff:6},gridcolor:"#e7efec",showspikes:true,spikemode:"across",spikesnap:"cursor",exponentformat:"none"},
      yaxis:{fixedrange:true,zeroline:false,gridcolor:"#e8efec",domain:[1-laneHeight,1],range:[Math.max(lanes.length-1,0)+.55,-.55],tickmode:"array",tickvals:lanes.map((_,i)=>i),ticktext:lanes},
      yaxis2:{domain:[0,.93-laneHeight], anchor:"x", range:vertical.map(axisValue),
        fixedrange:vertical[1]-vertical[0] >= 1, showticklabels:!!signals.focused,
        zeroline:false, gridcolor:"#e8efec", exponentformat:"e", showexponent:"all",
        tickfont:{color:signals.focused?.color}},
      shapes:marks.map(([id,,color]) => ({type:"line",xref:"x",yref:"paper",x0:times[id],x1:times[id],y0:0,y1:1,line:{color,width:1,dash:"dot"}})),
      annotations
    };
  }

  function renderTable() {
    el("total").textContent = tableIds.length.toLocaleString() + " 条";
    if (!el("records").open) return;
    const n = Math.max(1,Math.ceil(tableIds.length / pageSize));
    page = Math.min(Math.max(0,page),n-1);
    el("prev").disabled = page === 0;
    el("next").disabled = page === n - 1;
    el("page").textContent = (page+1)+" / "+n+" · "+tableIds.length+" 条";
    el("rows").replaceChildren();
    for (const id of tableIds.slice(page*pageSize,(page+1)*pageSize)) {
      const e = events[id], row = el("rows").insertRow();
      row.dataset.id = id; row.tabIndex = 0;
      if (id === selected) row.className = "selected";
      const summary = Object.entries(e).filter(([k]) => !["time_s","type","reference_index"].includes(k))
        .map(([k,v]) => k+"="+v).join("  ");
      for (const text of [id+1,number(times[id]),e.type,e.reference_index ?? "—",summary]) row.insertCell().textContent = text;
    }
  }
  let translated = false;
  el("toggle-details").onclick = () => {
    translated = !translated;
    el("detail-mode").textContent = translated ? "含义对应" : "原始字段";
    details();
  };
  function details() {
    const fields = el("fields");
    fields.replaceChildren();
    if (selected != null) {
      const e = events[selected];
      el("event-name").textContent = "#"+(selected+1)+" · "+e.type;
      const entries = Object.entries(e);
      for (const [key,value] of entries) {
        const label = document.createElement("dt"), data = document.createElement("dd");
        label.textContent = translated ? fieldNames[key] || key : key;
        data.textContent = translated ? readableValue(key,value) : String(value);
        fields.append(label,data);
      }
    }
    for (const key of ["focus","set-a","set-b"]) el(key).disabled = selected == null;
    for (const [label,id] of [["a",cursorA],["b",cursorB]]) {
      el("cursor-"+label).textContent = label.toUpperCase()+"　"+(id == null ? "—" : "#"+(id+1)+" · "+ns(times[id]));
    }
    el("clear").disabled = cursorA == null && cursorB == null;
    el("delta").textContent = "Δt (B−A)　"+(cursorA == null || cursorB == null ? "—" : deltaTime(events[cursorB].time_s-events[cursorA].time_s));
  }
  const plotConfig = {scrollZoom:false,responsive:true,displayModeBar:false,doubleClick:false,displaylogo:false};
  let dirty = false, drawing = false, revealSelection = false;
  async function draw() {
    dirty = true;
    if (drawing) return;
    drawing = true;
    try {
      while (dirty) {
        await new Promise(requestAnimationFrame);
        if (!plot.isConnected) return;
        dirty = false;
        const bins = Math.max(32, Math.floor((plot.clientWidth-120)/8));
        tableIds = within(allIds).filter(id => visible.has(events[id].type));
        if (revealSelection) {
          const index = tableIds.indexOf(selected);
          if (index >= 0) page = Math.floor(index/pageSize);
          revealSelection = false;
        }
        renderTable(); details();
        el("range").textContent = ns(windowNs[0])+" — "+ns(windowNs[1]);
        const curves = fieldTraces(bins);
        const traces = [...eventTraces(bins), ...curves];
        // Keep the shared time axis anchored when either subplot is empty.
        for (const axis of ["y","y2"]) {
          if (!traces.some(t => t.yaxis === axis && t.x.length)) {
            traces.push({x:[null],y:[null],yaxis:axis,hoverinfo:"skip"});
          }
        }
        await Plotly.react(plot,traces,layout(curves),plotConfig);
      }
    } finally { drawing = false; }
  }
  function setWindow(left,right) {
    if (!Number.isFinite(left) || !Number.isFinite(right) || right <= left) return;
    const width = Math.min(end,right-left);
    left = Math.max(0, Math.min(end-width,left));
    if (left + width <= left) return;
    windowNs = [left, left+width];
    syncRange(...windowNs);
    page = 0; draw();
  }
  function focusTime(t) { setWindow(t-.35*period,t+1.15*period); }
  function selectEvent(id) {
    if (id == null) return;
    selected = id; revealSelection = true; draw();
  }

  el("run").textContent = meta.refs.length.toLocaleString()+" 个 REF　·　"+events.length.toLocaleString()+" 个事件　·　"+
    (meta.logging === "all" ? "完整日志" : "事务日志（时钟边沿未记录）");
  for (const type of lanes) {
    const label = document.createElement("label"), input = document.createElement("input");
    input.type = "checkbox"; input.checked = true;
    input.onchange = () => { if (input.checked) visible.add(type); else visible.delete(type); page=0; draw(); };
    label.append(input, type); el("filters").append(label);
  }
  el("end").textContent = ns(end);
  syncRange(...windowNs);
  await draw();
  plot.on("plotly_relayout", change => {
    if (change.autosize) draw();
    const yrange = change["yaxis2.range"] || [change["yaxis2.range[0]"], change["yaxis2.range[1]"]];
    const focus = signals.focused;
    if (focus && yrange.every(Number.isFinite)) {
      setVertical(...yrange.map(y => (y-focus.low)/focus.span));
    }
    const range = change["xaxis.range"] || [change["xaxis.range[0]"],change["xaxis.range[1]"]];
    if (range[0] != null && range[1] != null) setWindow(...range);
    else if (change["xaxis.autorange"]) setWindow(0,end);
  });
  function pickPoint(point) {
    const id = point.customdata;
    if (point.data.yaxis === "y2") signals.focusField(point.data.name);
    if (Array.isArray(id)) {
      const [first,last] = id;
      if (times[first] === times[last]) { focusTime(times[first]); selectEvent(first); }
      else {
        const pad = .1*(times[last]-times[first]);
        setWindow(times[first]-pad,times[last]+pad);
      }
    } else selectEvent(id);
  }
  plot.on("plotly_click", data => pickPoint(data.points[0]));
  el("jump").onsubmit = event => {
    event.preventDefault();
    const value = Number(el("position").value), ref = el("unit").value === "ref";
    const valid = ref ? Number.isInteger(value) && value >= 0 && value < meta.refs.length : value >= 0 && value <= end;
    el("notice").textContent = valid ? "" : (ref ? "REF 编号范围 0–"+(meta.refs.length-1) : "时间超出本次仿真范围");
    if (valid) focusTime(ref ? meta.refs[value]*1e9 : value);
  };
  el("focus").onclick = () => { revealSelection = true; focusTime(times[selected]); };
  el("home").onclick = () => setWindow(0,end);
  el("autoscale").onclick = () => setVertical(0,1);
  el("records").ontoggle = renderTable;
  el("set-a").onclick = () => { cursorA=selected; draw(); };
  el("set-b").onclick = () => { cursorB=selected; draw(); };
  el("clear").onclick = () => { cursorA=cursorB=null; draw(); };
  el("prev").onclick = () => { page--; renderTable(); };
  el("next").onclick = () => { page++; renderTable(); };
  function pickRow(event) {
    const row = event.target.closest("tr[data-id]");
    if (row) selectEvent(Number(row.dataset.id));
  }
  el("rows").onclick = pickRow;
  el("rows").onkeydown = event => { if (event.key === "Enter") pickRow(event); };
}
selector.onchange = () => updateSelection(false);
refresh.onclick = () => updateSelection(true);
updateSelection(true);

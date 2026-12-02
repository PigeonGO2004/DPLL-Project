// Discover plottable fields from this run, including fields absent in its first event.
export function selectSignals(events, lanes, onChange) {
  const picker = document.getElementById("event-type");
  const choices = document.getElementById("choices");
  const legend = document.getElementById("signals");
  const palette = ["#087b71", "#be5228", "#365cbe", "#924aa3", "#b37808", "#267da8", "#c33960"];
  const fields = new Map(lanes.map(type => [type, new Set()]));
  const selected = new Set();

  for (const event of events) {
    for (const [key, value] of Object.entries(event)) {
      if (Number.isFinite(value) || typeof value === "boolean") fields.get(event.type).add(key);
    }
  }
  for (const type of lanes) picker.add(new Option(type, type));

  function add(type, key) {
    const used = new Set([...selected].map(signal => signal.color));
    const color = palette.find(c => !used.has(c)) || `hsl(${(selected.size * 137.5) % 360},60%,38%)`;
    let low = Infinity, high = -Infinity;
    const ids = [];
    events.forEach((event, id) => {
      if (event.type !== type || event[key] == null) return;
      ids.push(id);
      low = Math.min(low, Number(event[key]));
      high = Math.max(high, Number(event[key]));
    });
    const pad = (high-low || Math.abs(high) || 1) * .08;
    const signal = {type, key, color, ids, low:low-pad, span:high-low+2*pad};
    selected.add(signal);
    focused = signal;
  }

  function renderChoices() {
    choices.replaceChildren();
    const type = picker.value;
    for (const key of fields.get(type) || []) {
      const label = document.createElement("label");
      const checkbox = document.createElement("input");
      const current = [...selected].find(s => s.type === type && s.key === key);
      checkbox.type = "checkbox";
      checkbox.checked = Boolean(current);
      checkbox.onchange = () => {
        if (checkbox.checked) add(type, key);
        else selected.delete(current);
        update();
      };
      label.append(checkbox, key);
      choices.append(label);
    }
  }

  let focused;
  function renderLegend() {
    if (!selected.has(focused)) focused = selected.values().next().value;
    legend.replaceChildren();
    if (!selected.size) legend.textContent = "勾选数值或布尔字段绘图";
    for (const signal of selected) {
      const row = document.createElement("div");
      row.className = "signal";
      const swatch = document.createElement("i");
      swatch.style.background = signal.color;
      const name = document.createElement("span");
      const field = document.createElement("strong");
      field.textContent = signal.key;
      name.append(signal.type, field);
      const axis = document.createElement("button");
      axis.textContent = signal === focused ? "当前刻度" : "看刻度";
      axis.setAttribute("aria-pressed", String(signal === focused));
      axis.onclick = () => { focused = signal; update(); };
      const remove = document.createElement("button");
      remove.textContent = "×";
      remove.title = "移除此字段";
      remove.onclick = () => { selected.delete(signal); update(); };
      row.append(swatch, name, axis, remove);
      legend.append(row);
    }
  }

  function update() {
    renderChoices();
    renderLegend();
    onChange();
  }
  for (const [type, key] of [["TVC_RESULT", "time_error_s"], ["DLF_DONE", "control_code"]]) {
    if (fields.get(type)?.has(key)) {
      picker.value = type;
      add(type, key);
      break;
    }
  }
  picker.onchange = renderChoices;
  renderChoices();
  renderLegend();
  function focusField(name) {
    const signal = [...selected].find(s => s.type + "." + s.key === name);
    if (signal && signal !== focused) {
      focused = signal;
      renderLegend();
    }
  }
  return {selected, focusField, get focused() { return focused; }};
}

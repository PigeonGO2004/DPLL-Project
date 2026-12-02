// The overview uses the entire simulation duration, even at sub-cycle zoom.
export function bindNavigation(plot, times, end, setWindow, adjustY, pickPoint) {
  const track = document.getElementById("track");
  const extent = document.getElementById("extent");
  const canvas = document.getElementById("density");
  const counts = new Uint32Array(512);
  for (const t of times) {
    counts[Math.min(counts.length - 1, Math.floor(t / end * counts.length))]++;
  }
  canvas.width = counts.length;
  canvas.height = 30;
  const context = canvas.getContext("2d");
  context.fillStyle = "#adc9c6";
  const highest = Math.max(1, ...counts);
  counts.forEach((count, i) => {
    const height = 24 * count / highest;
    context.fillRect(i, canvas.height - height, 1, height);
  });

  let left = 0, right = end;
  const minWidth = end * 1e-12;
  function syncRange(start, stop) {
    left = start;
    right = stop;
    extent.style.left = (100 * left / end) + "%";
    extent.style.width = (100 * (right-left) / end) + "%";
    // Leave room to grab a narrow selection between its two handles.
    extent.style.setProperty("--grip-gap", (right-left) / end * track.clientWidth < 10 ? "5px" : "0px");
  }

  let drag;
  track.onpointerdown = event => {
    if (event.button !== 0 || drag) return;
    const box = track.getBoundingClientRect();
    const origin = (event.clientX - box.left) * end / box.width;
    drag = {origin, left, right, target:event.target.id};
    track.onkeydown = key => {
      if (key.key === "Escape" && drag) {
        setWindow(drag.left, drag.right);
        track.releasePointerCapture(event.pointerId);
        drag = null;
      }
    };
    track.focus({preventScroll:true});
    track.setPointerCapture(event.pointerId);
  };
  track.onpointermove = event => {
    if (!drag || !track.hasPointerCapture(event.pointerId)) return;
    const box = track.getBoundingClientRect();
    const t = (event.clientX - box.left) * end / box.width;
    const shift = t - drag.origin;
    switch (drag.target) {
      case "left":
        setWindow(Math.max(0, Math.min(drag.right-minWidth, drag.left+shift)), drag.right);
        break;
      case "right":
        setWindow(drag.left, Math.min(end, Math.max(drag.left+minWidth, drag.right+shift)));
        break;
      case "extent":
        setWindow(drag.left+shift, drag.right+shift);
        break;
      default:
        setWindow(Math.max(0,Math.min(t,drag.origin)), Math.min(end,Math.max(t,drag.origin)));
    }
  };
  track.onlostpointercapture = () => { drag = null; };

  function wheelSteps(event) {
    const delta = event.deltaY || event.deltaX;
    const unit = event.deltaMode === 1 ? 3 : event.deltaMode === 2 ? 1 : 100;
    return Math.max(-4, Math.min(4, delta / unit));
  }
  track.addEventListener("wheel", event => {
    event.preventDefault();
    const shift = (right-left) * 0.15 * wheelSteps(event);
    setWindow(left+shift, right+shift);
  }, {passive:false});

  plot.addEventListener("wheel", event => {
    if (activePointer != null) {
      event.preventDefault();
      return;
    }
    const {xaxis, yaxis2} = plot._fullLayout;
    const box = plot.getBoundingClientRect();
    const factor = 1.25 ** wheelSteps(event);
    const y = 1 - (event.clientY-box.top-yaxis2._offset) / yaxis2._length;
    const field = y >= 0 && y <= 1;
    if (event.ctrlKey) {
      event.preventDefault();
      if (field) adjustY(y*(1-factor), y+(1-y)*factor);
    } else if (event.shiftKey) {
      event.preventDefault();
      const x = (event.clientX-box.left-xaxis._offset) / xaxis._length;
      const fraction = Math.max(0, Math.min(1, x));
      const width = Math.min(end, Math.max(minWidth, (right-left)*factor));
      const start = left + fraction*(right-left-width);
      setWindow(start, start+width);
    } else if (field) {
      const shift = -.13 * wheelSteps(event);
      if (adjustY(shift, shift+1)) event.preventDefault();
    }
  }, {passive:false, capture:true});

  // Commit the selection only on release, so Escape cancels without changing axes.
  let activePointer = null;
  const pan = document.getElementById("pan");
  const zoom = document.getElementById("zoom");
  function setBoxMode(active) {
    plot.classList.toggle("box-mode", active);
    pan.setAttribute("aria-pressed", String(!active));
    zoom.setAttribute("aria-pressed", String(active));
  }
  pan.onclick = () => setBoxMode(false);
  zoom.onclick = () => setBoxMode(true);
  plot.addEventListener("mousedown", event => {
    if (event.button !== 0) event.stopPropagation();
  }, true);
  plot.addEventListener("pointerdown", event => {
    if (event.button !== 0 || activePointer != null || !plot.classList.contains("box-mode")) return;
    const box = plot.getBoundingClientRect();
    const {xaxis, yaxis, yaxis2} = plot._fullLayout;
    const x = box.left + xaxis._offset;
    const axis = event.clientY >= box.top+yaxis2._offset ? yaxis2 : yaxis;
    const y = box.top + axis._offset;
    const w = xaxis._length, h = axis._length;
    const x0 = event.clientX-x, y0 = event.clientY-y;
    if (x0 < 0 || x0 > w || y0 < 0 || y0 > h) return;
    event.preventDefault();
    const hovered = plot._hoverdata?.[0];
    const rect = document.createElement("div");
    rect.className = "zoom-box";
    plot.append(rect);
    activePointer = event.pointerId;
    plot.setPointerCapture(activePointer);
    const listeners = new AbortController();
    const options = {signal:listeners.signal};
    function cancel() {
      listeners.abort();
      rect.remove();
      if (plot.hasPointerCapture(activePointer)) plot.releasePointerCapture(activePointer);
      activePointer = null;
    }
    function selection(e) {
      const x1 = Math.max(0, Math.min(w, e.clientX-x));
      const y1 = Math.max(0, Math.min(h, e.clientY-y));
      const horizontal = Math.abs(x1-x0) >= 5;
      const vertical = axis === yaxis2 && Math.abs(y1-y0) >= 5;
      rect.hidden = !horizontal && !vertical;
      const l = horizontal ? Math.min(x0,x1) : 0;
      const r = horizontal ? Math.max(x0,x1) : w;
      const t = vertical ? Math.min(y0,y1) : 0;
      const b = vertical ? Math.max(y0,y1) : h;
      Object.assign(rect.style, {left:x+l+"px", top:y+t+"px", width:r-l+"px", height:b-t+"px"});
      if (e.type === "pointerup") {
        cancel();
        if (!horizontal && !vertical && hovered) pickPoint(hovered);
        if (vertical) adjustY(1-b/h, 1-t/h);
        if (horizontal) setWindow(left + l/w*(right-left), left + r/w*(right-left));
      }
    }
    selection(event);
    plot.addEventListener("pointermove", selection, options);
    plot.addEventListener("pointerup", selection, options);
    plot.addEventListener("lostpointercapture", cancel, options);
    window.addEventListener("blur", cancel, options);
    window.addEventListener("keydown", e => { if (e.key === "Escape") cancel(); }, options);
  }, true);
  return syncRange;
}

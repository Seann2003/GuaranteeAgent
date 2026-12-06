const $ = id => document.getElementById(id);
const stage = $("stage");
const canvas = stage.querySelector("canvas");
const context = canvas.getContext("2d");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

const label = type => type.toLowerCase().replaceAll("_", " ");
const units = value => {
  const amount = BigInt(value);
  const whole = amount / 1000000n;
  const fraction = (amount % 1000000n).toString().padStart(6, "0").replace(/0+$/, "");
  return whole.toLocaleString("en-US") + "." + fraction.padEnd(2, "0");
};

function startReplay(data) {
  const { events, agents, edges, market } = data;
  const nodes = new Map();
  const rows = [];
  let cursor = 0;
  let timer;
  let frame = 0;
  let changedAt = performance.now();

  function node(name, x, y, type = "") {
    const element = document.createElement("span");
    element.className = "node " + type;
    element.style.left = x * 100 + "%";
    element.style.top = y * 100 + "%";
    element.textContent = name;
    stage.append(element);
    nodes.set(name, { x, y, element });
  }

  agents.forEach((name, i) => node(name, 0.2 + (i % 3) * 0.3, i < 3 ? 0.23 : 0.77));
  node("Lender vault", 0.5, 0.5, "vault");
  $("market").textContent = "Uniswap v3 · WETH/USDC · Ethereum block " + market.blockNumber
    + " · " + (market.scenarioShockBps / 100) + "% modeled haircut";
  const block = document.createElement("a");
  block.href = "https://etherscan.io/block/" + market.blockNumber;
  block.textContent = "View block";
  $("market").append(" · ", block);
  $("position").max = String(events.length);
  $("position").disabled = false;
  events.forEach(event => {
    const row = $("events").insertRow();
    for (const value of [event.seq, label(event.type), endpoints(event) || "—", units(event.amountBaseUnits)]) {
      row.insertCell().textContent = value;
    }
    rows.push(row);
  });

  function endpoints(event) {
    return [event.from ?? (event.type === "LOAN_FUNDED" ? "Lender vault" : null), event.to]
      .filter(Boolean).join(" → ");
  }

  function draw(now = performance.now()) {
    if (!context) return;
    const { width, height } = stage.getBoundingClientRect();
    const dpr = Math.min(devicePixelRatio, 2);
    const w = Math.round(width * dpr), h = Math.round(height * dpr);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    context.clearRect(0, 0, w, h);
    const current = events[cursor - 1];

    function edge(source, target, color, dashed, active = false) {
      const a = nodes.get(source), b = nodes.get(target);
      if (!a || !b) return;
      const ax = a.x * w, ay = a.y * h, dx = (b.x - a.x) * w, dy = (b.y - a.y) * h;
      const length = Math.hypot(dx, dy);
      if (length === 0) return;
      const inset = Math.min(0.36, 40 * dpr / length);
      const at = 1 - inset;
      const tipX = ax + dx * at, tipY = ay + dy * at;
      const angle = Math.atan2(dy, dx);
      context.strokeStyle = color;
      context.lineWidth = (active ? 3 : 1.2) * dpr;
      context.setLineDash(dashed ? [5 * dpr, 5 * dpr] : []);
      context.beginPath();
      context.moveTo(ax, ay);
      context.lineTo(tipX, tipY);
      context.stroke();
      context.setLineDash([]);
      context.fillStyle = color;
      context.beginPath();
      context.moveTo(tipX, tipY);
      for (const side of [-1, 1]) {
        context.lineTo(tipX - 8 * dpr * Math.cos(angle + side * .48), tipY - 8 * dpr * Math.sin(angle + side * .48));
      }
      context.fill();
      if (active) {
        const progress = timer && !reducedMotion.matches ? Math.min((now - changedAt) / 700, 1) : .5;
        context.beginPath();
        context.arc(ax + dx * progress, ay + dy * progress, 5 * dpr, 0, Math.PI * 2);
        context.fill();
      }
    }

    for (const item of edges) {
      const dependency = item.type === "dependency";
      edge(item.from, item.to, dependency ? "#8c9cac" : "#5c9fe5", dependency);
    }
    if (current?.to && ["LOAN_FUNDED", "GUARANTEE_CLAIMED", "DEPENDENCY_COST"].includes(current.type)) {
      edge(current.from ?? "Lender vault", current.to,
        current.type === "GUARANTEE_CLAIMED" ? "#ffc078" : "#b7a0fb", false, true);
    }
  }

  function animate(now) {
    if (!timer || reducedMotion.matches) return;
    draw(now);
    frame = requestAnimationFrame(animate);
  }

  function render() {
    const event = events[cursor - 1];
    const defaults = new Set(events.slice(0, cursor).filter(item => item.type === "AGENT_DEFAULTED").map(item => item.from));
    for (const [name, { element }] of nodes) {
      const state = defaults.has(name) ? "default" : [event?.from, event?.to].includes(name) ? "active" : "ready";
      element.dataset.state = state;
      element.textContent = name + (state === "default" ? " · Default" : "");
    }
    $("position").value = String(cursor);
    $("play").disabled = Boolean(timer);
    $("pause").disabled = !timer;
    $("step").disabled = cursor >= events.length;
    $("reset").disabled = cursor === 0 && !timer;
    $("current").textContent = event
      ? "Event " + event.seq + " of " + events.length + " · " + label(event.type)
        + (endpoints(event) ? " · " + endpoints(event) : "") + " · Round " + event.round
      : "Ready · " + events.length + " recorded events";
    rows.forEach((row, index) => {
      if (index === cursor - 1) row.setAttribute("aria-current", "true");
      else row.removeAttribute("aria-current");
    });
    const viewport = $("events").closest(".event-table");
    const activeRow = rows[cursor - 1];
    if (activeRow) {
      const row = activeRow.getBoundingClientRect(), bounds = viewport.getBoundingClientRect();
      if (row.bottom > bounds.bottom) viewport.scrollTop += row.bottom - bounds.bottom;
      else if (row.top < bounds.top) viewport.scrollTop += row.top - bounds.top;
    } else viewport.scrollTop = 0;
    draw();
  }

  function setCursor(value) {
    cursor = value;
    changedAt = performance.now();
    render();
  }

  function pause() {
    clearInterval(timer);
    timer = undefined;
    cancelAnimationFrame(frame);
    render();
  }

  $("play").addEventListener("click", () => {
    if (cursor === events.length) setCursor(0);
    timer = setInterval(() => {
      setCursor(cursor + 1);
      if (cursor === events.length) pause();
    }, 950);
    render();
    frame = requestAnimationFrame(animate);
  });
  $("pause").addEventListener("click", pause);
  $("step").addEventListener("click", () => { pause(); setCursor(cursor + 1); });
  $("reset").addEventListener("click", () => { pause(); setCursor(0); });
  $("position").addEventListener("input", event => {
    const position = Number(event.target.value);
    pause();
    setCursor(position);
  });
  new ResizeObserver(() => draw()).observe(stage);
  render();
}

try {
  const response = await fetch("./assets/cascade.json");
  if (!response.ok) throw new Error("Recorded replay unavailable");
  startReplay(await response.json());
} catch {
  $("market").textContent = "The recorded scenario couldn’t load. Reload the page to try again.";
  $("current").textContent = "Replay unavailable.";
}

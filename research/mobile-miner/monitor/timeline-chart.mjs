const dayMilliseconds = 86400000;
const shortDate = new Intl.DateTimeFormat("id-ID", {day: "numeric", month: "short", timeZone: "UTC"});
const fullDate = new Intl.DateTimeFormat("id-ID", {dateStyle: "medium", timeZone: "UTC"});
const fullDateTime = new Intl.DateTimeFormat("id-ID", {dateStyle: "medium", timeStyle: "short", timeZone: "UTC"});
const shortTime = new Intl.DateTimeFormat("id-ID", {hour: "2-digit", minute: "2-digit", timeZone: "UTC"});
const axisNumber = new Intl.NumberFormat("id-ID", {notation: "compact", maximumFractionDigits: 2});
const fractionalMSV = new Intl.NumberFormat("id-ID", {maximumFractionDigits: 8});
const count = new Intl.NumberFormat("id-ID");
const atomsPerMSV = 100000000n;
const gridIntervals = 4;

function axisStep(max, minimum) {
  const target = Math.max(max / gridIntervals, minimum);
  const magnitude = 10 ** Math.floor(Math.log10(target));
  return magnitude * ([1, 2, 5, 10].find(factor => factor * magnitude >= target) ?? 10);
}

export function formatMSV(atoms) {
  const fraction = (atoms % atomsPerMSV).toString().padStart(8, "0").replace(/0+$/, "");
  return count.format(atoms / atomsPerMSV) + (fraction ? "," + fraction : "") + " MSV";
}

export function createTimelineChart(figure, source) {
  const canvas = figure.querySelector("canvas");
  const inspection = figure.querySelector("output");
  const context = canvas.getContext("2d");
  const style = getComputedStyle(figure);
  const blockColor = style.getPropertyValue("--blocks").trim();
  const rewardColor = style.getPropertyValue("--reward").trim();
  let points = [], yearEnd = null, selected = null, plot, period = false;

  function draw() {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!context || !width || !height || !points.length) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const pixelWidth = Math.round(width * ratio), pixelHeight = Math.round(height * ratio);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
    context.font = "11px system-ui, sans-serif";
    context.textBaseline = "middle";

    const first = points[0].day, last = points.at(-1).day;
    const span = last - first;
    const latest = points.at(-1)[source];
    const blockStep = axisStep(latest.blocks, 1);
    const rewardStep = axisStep(Number(latest.reward) / Number(atomsPerMSV), latest.reward ? 0.00000001 : 0.25);
    const ticks = Array.from({length: gridIntervals + 1}, (_, index) => index);
    const leftLabels = ticks.map(index => axisNumber.format(index * blockStep));
    const rightLabels = ticks.map(index => (rewardStep < 0.01 ? fractionalMSV : axisNumber).format(index * rewardStep));
    const labelWidth = labels => Math.max(...labels.map(label => context.measureText(label).width));
    const top = 14, bottom = height - 28;
    const left = 13 + labelWidth(leftLabels), right = width - 13 - labelWidth(rightLabels);
    plot = {left, right, first, span};
    const xFor = day => span ? left + (day - first) / span * (right - left) : (left + right) / 2;
    const yFor = ratio => bottom - ratio * (bottom - top);

    context.strokeStyle = "#375045";
    for (const index of ticks) {
      const y = yFor(index / gridIntervals);
      context.beginPath();
      context.moveTo(left, y);
      context.lineTo(right, y);
      context.stroke();
      context.fillStyle = blockColor;
      context.textAlign = "left";
      context.fillText(leftLabels[index], 6, y);
      context.fillStyle = rewardColor;
      context.textAlign = "right";
      context.fillText(rightLabels[index], width - 6, y);
    }

    const firstYear = new Date(first * dayMilliseconds).getUTCFullYear();
    const lastYear = new Date(last * dayMilliseconds).getUTCFullYear();
    const tickDate = period && span <= 1 ? shortTime : !span || firstYear !== lastYear ? fullDate : shortDate;
    const middle = period ? (first + last) / 2 : Math.round((first + last) / 2);
    const days = new Set([first, ...((period ? span > 0 : span > 1) && right - left > 165 ? [middle] : []), last]);
    context.fillStyle = "#b7c7bd";
    context.textAlign = "center";
    for (const day of days) {
      const label = tickDate.format(day * dayMilliseconds);
      const half = context.measureText(label).width / 2 + 5;
      const x = Math.min(width - half, Math.max(half, xFor(day)));
      context.fillText(label, x, bottom + 15);
    }

    if (selected !== null) {
      const x = xFor(points[selected].day);
      context.strokeStyle = "#7a9586";
      context.beginPath();
      context.moveTo(x, top);
      context.lineTo(x, bottom);
      context.stroke();
    }

    function drawLine(color, dash, value) {
      context.strokeStyle = color;
      context.lineWidth = 2;
      context.setLineDash(dash);
      context.beginPath();
      points.forEach((point, index) => {
        const x = xFor(point.day), y = yFor(value(point[source]));
        if (index) context.lineTo(x, y);
        else context.moveTo(x, y);
      });
      context.stroke();
      context.setLineDash([]);
      const point = points[selected ?? points.length - 1];
      context.fillStyle = color;
      context.beginPath();
      context.arc(xFor(point.day), yFor(value(point[source])), 3, 0, Math.PI * 2);
      context.fill();
    }
    drawLine(blockColor, [], point => point.blocks / (gridIntervals * blockStep));
    drawLine(rewardColor, [5, 3], point => Number(point.reward) / (Number(atomsPerMSV) * gridIntervals * rewardStep));
  }

  function select(index) {
    selected = index === null ? null : Math.max(0, Math.min(index, points.length - 1));
    inspection.hidden = selected === null;
    if (selected !== null) {
      const point = points[selected], {blocks, reward} = point[source];
      const lines = [(period ? fullDateTime : fullDate).format(point.day * dayMilliseconds) + (period ? ' WIB' : ''), count.format(blocks) + " blok · " + formatMSV(reward)];
      if (selected === points.length - 1 && yearEnd) {
        lines.push("Sisa tahun emisi " + yearEnd.year + " · target " + count.format(yearEnd.blocks) +
          " blok · kuota " + formatMSV(yearEnd.reward));
      }
      inspection.textContent = lines.join("\n");
    }
    draw();
  }

  canvas.addEventListener("click", event => {
    if (!plot || !points.length) return;
    const {left, right, first, span} = plot;
    const day = first + (event.offsetX - left) / (right - left) * span;
    const next = points.findIndex(point => point.day >= day);
    const nearest = next <= 0 ? (next === 0 ? 0 : points.length - 1) :
      (day - points[next - 1].day < points[next].day - day ? next - 1 : next);
    select(nearest === selected ? null : nearest);
  });
  canvas.addEventListener("keydown", event => {
    const current = selected ?? points.length - 1;
    const indices = {ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: points.length - 1, Escape: null};
    if (points.length && Object.hasOwn(indices, event.key)) {
      event.preventDefault();
      select(indices[event.key]);
    }
  });
  new ResizeObserver(draw).observe(canvas);

  return (dailyPoints, remaining = null, isPeriod = false) => {
    period = isPeriod;
    const previouslySelected = points[selected]?.day;
    points = dailyPoints;
    yearEnd = remaining;
    const index = points.findIndex(point => point.day === previouslySelected);
    select(index < 0 ? null : index);
  };
}

const timeWithSeconds = new Intl.DateTimeFormat("id-ID", {timeStyle: "medium"});
const time = new Intl.DateTimeFormat("id-ID", {timeStyle: "short"});
const day = new Intl.DateTimeFormat("id-ID", {day: "numeric", month: "short"});
const month = new Intl.DateTimeFormat("id-ID", {month: "short", year: "numeric"});
const axisNumber = new Intl.NumberFormat("id-ID", {notation: "compact", maximumFractionDigits: 2});
const fractionalMSV = new Intl.NumberFormat("id-ID", {maximumFractionDigits: 9});

export function createTimelineChart(figure, source, describe, color) {
  const canvas = figure.querySelector("canvas");
  const readout = figure.querySelector(".chart-point");
  const context = canvas.getContext("2d");
  const buttons = [...figure.querySelectorAll("[data-metric]")];
  let metric = "blocks";
  let points = [];
  let selected = 0;
  let plot;

  function draw() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!context || !width || !height || !points.length) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    context.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
    context.font = "11px system-ui, sans-serif";
    const first = Number(points[0].timestamp);
    const last = Number(points.at(-1).timestamp);
    const span = last - first;
    const startDate = new Date(first * 1000);
    const endDate = new Date(last * 1000);
    const tickTime = startDate.toDateString() === endDate.toDateString()
      ? (span < 120 ? timeWithSeconds : time)
      : (span >= 31536000 ? month : day);
    const unit = metric === "reward" ? 100000000 : 1;
    const max = Number(points.at(-1)[source][metric]) || unit;
    const ticks = [max, max / 2, 0];
    const format = metric === "reward" && max < unit ? fractionalMSV : axisNumber;
    const labels = ticks.map(value => format.format(value / unit));
    const top = 12, bottom = height - 26;
    const left = 14 + Math.max(...labels.map(label => context.measureText(label).width));
    const right = width - 9;
    plot = {left, right, first, span};
    const xFor = timestamp => left + (Number(timestamp) - first) / (span || 1) * (right - left);
    const yFor = value => bottom - Number(value) / max * (bottom - top);

    context.fillStyle = "#b7c7bd";
    context.strokeStyle = "#375045";
    context.textBaseline = "middle";
    context.textAlign = "left";
    ticks.forEach((value, index) => {
      const y = yFor(value);
      context.fillText(labels[index], 6, y);
      context.beginPath();
      context.moveTo(left, y);
      context.lineTo(right, y);
      context.stroke();
    });
    context.fillText(tickTime.format(startDate), left, bottom + 14);
    if (span) {
      if (right - left > 220) {
        context.textAlign = "center";
        context.fillText(tickTime.format((first + span / 2) * 1000), (left + right) / 2, bottom + 14);
      }
      context.textAlign = "right";
      context.fillText(tickTime.format(endDate), right, bottom + 14);
    }

    context.strokeStyle = color;
    context.lineWidth = 2;
    context.beginPath();
    let previousY = yFor(points[0][source][metric]);
    context.moveTo(left, previousY);
    for (let index = 1; index < points.length; index++) {
      const point = points[index];
      const x = xFor(point.timestamp);
      const y = yFor(point[source][metric]);
      context.lineTo(x, previousY);
      context.lineTo(x, y);
      previousY = y;
    }
    context.stroke();

    const point = points[selected];
    const x = xFor(point.timestamp), y = yFor(point[source][metric]);
    context.strokeStyle = "#7a9586";
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(x, top);
    context.lineTo(x, bottom);
    context.stroke();
    context.fillStyle = color;
    context.beginPath();
    context.arc(x, y, 3.5, 0, Math.PI * 2);
    context.fill();
  }

  function select(index) {
    selected = Math.max(0, Math.min(index, points.length - 1));
    const point = points[selected];
    readout.textContent = point ? describe(point.timestamp, metric, point[source][metric]) : "";
    draw();
  }

  buttons.forEach(button => button.addEventListener("click", () => {
    metric = button.dataset.metric;
    for (const item of buttons) item.setAttribute("aria-pressed", String(item === button));
    select(selected);
  }));
  canvas.addEventListener("click", event => {
    if (!plot || !points.length) return;
    const {left, right, first, span} = plot;
    const timestamp = first + (event.offsetX - left) / (right - left) * span;
    const next = points.findIndex(point => Number(point.timestamp) >= timestamp);
    if (next <= 0) select(next === 0 ? 0 : points.length - 1);
    else select(timestamp - Number(points[next - 1].timestamp) < Number(points[next].timestamp) - timestamp
      ? next - 1 : next);
  });
  canvas.addEventListener("keydown", event => {
    const indices = {ArrowLeft: selected - 1, ArrowRight: selected + 1, Home: 0, End: points.length - 1};
    const index = indices[event.key];
    if (points.length && Number.isInteger(index)) {
      event.preventDefault();
      select(index);
    }
  });
  new ResizeObserver(draw).observe(canvas);

  return pointsInTime => {
    const previous = points[selected]?.timestamp;
    const wasLatest = selected === points.length - 1;
    points = pointsInTime;
    const previousIndex = points.findIndex(point => point.timestamp === previous);
    select(!wasLatest && previousIndex >= 0 ? previousIndex : points.length - 1);
  };
}

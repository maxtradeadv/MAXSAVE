export function createRewardChart(canvas, readout, describe, color) {
  const context = canvas.getContext("2d");
  const padding = 12;
  let points = [];
  let selected = 0;

  function draw() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!context || width <= 2 * padding || height <= 2 * padding || !points.length) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    context.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
    const plotHeight = height - 2 * padding;
    const plotWidth = width - 2 * padding;
    const baseline = height - padding;
    const step = plotWidth / points.length;
    const barWidth = Math.min(36, step * 0.65);
    const max = Math.max(1, ...points.map(point => Number(point.reward ?? 0n)));

    context.strokeStyle = "#375045";
    context.beginPath();
    for (const fraction of [0, 0.5, 1]) {
      const y = baseline - fraction * plotHeight;
      context.moveTo(padding, y);
      context.lineTo(width - padding, y);
    }
    context.stroke();

    context.fillStyle = color;
    context.strokeStyle = color;
    points.forEach((point, index) => {
      const center = padding + step * (index + 0.5);
      const left = center - barWidth / 2;
      context.globalAlpha = index === selected ? 1 : 0.52;
      if (point.reward === null) {
        context.setLineDash([2, 2]);
        context.strokeRect(left, baseline - 9, barWidth, 9);
        context.setLineDash([]);
      } else {
        const barHeight = Math.max(2, plotHeight * Number(point.reward) / max);
        context.fillRect(left, baseline - barHeight, barWidth, barHeight);
      }
    });
    context.globalAlpha = 1;
  }

  function select(index) {
    selected = Math.max(0, Math.min(index, points.length - 1));
    readout.textContent = points.length ? describe(points[selected]) : "";
    draw();
  }

  canvas.addEventListener("click", event => {
    const plotWidth = canvas.clientWidth - 2 * padding;
    if (plotWidth > 0 && points.length) {
      const ratio = (event.offsetX - padding) / plotWidth;
      select(Math.floor(ratio * points.length));
    }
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

  return {
    set(newestFirst) {
      const previousHeight = points[selected]?.height;
      const wasLatest = selected === points.length - 1;
      points = [...newestFirst].reverse();
      const previousIndex = points.findIndex(point => point.height === previousHeight);
      select(!wasLatest && previousIndex >= 0 ? previousIndex : points.length - 1);
    },
  };
}

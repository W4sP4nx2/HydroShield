(() => {
  const svgNamespace = 'http://www.w3.org/2000/svg';
  const byId = (id) => document.getElementById(id);

  function mark(tag, attributes, label) {
    const node = document.createElementNS(svgNamespace, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (label !== undefined) node.textContent = label;
    return node;
  }

  function draw(chart, points, predict, mse) {
    const first = points[0].day;
    const last = points.at(-1).day;
    const x = (day) => 48 + (day - first) * 476 / (last - first);
    const y = (reviews) => 174 - reviews * 36;
    chart.setAttribute('aria-label', `Daily review counts and fitted line. Current mean squared error ${mse.toFixed(3)}.`);
    const elements = [];
    for (let count = -1; count <= 4; count += 1) {
      elements.push(mark('line', {x1: 42, x2: 530, y1: y(count), y2: y(count), class: 'fit-grid'}));
      elements.push(mark('text', {x: 29, y: y(count) + 4, class: 'fit-label', 'text-anchor': 'end'}, count));
    }
    elements.push(mark('text', {x: 8, y: 13, class: 'fit-label'}, 'Reviews'));
    for (const point of points) {
      elements.push(mark('line', {
        x1: x(point.day), x2: x(point.day), y1: y(point.reviews), y2: y(predict(point.day)), class: 'fit-residual',
      }));
    }
    elements.push(mark('line', {x1: x(first), x2: x(last), y1: y(predict(first)), y2: y(predict(last)), class: 'fit-line'}));
    for (const point of points) {
      const dot = mark('circle', {cx: x(point.day), cy: y(point.reviews), r: 4, class: 'fit-point'});
      dot.append(mark('title', {}, `${point.date_utc}: ${point.reviews} retained reviews`));
      elements.push(dot, mark('text', {x: x(point.day), y: 230, class: 'fit-label', 'text-anchor': 'middle'}, point.day));
    }
    elements.push(mark('text', {x: 286, y: 245, class: 'fit-label', 'text-anchor': 'middle'}, 'Cohort day'));
    chart.replaceChildren(...elements);
  }

  function render(fit) {
    byId('pilot-fit-panel').hidden = !fit;
    if (!fit) return;
    const slider = byId('pilot-fit-slope');
    const current = byId('pilot-fit-current');
    const chart = byId('pilot-fit-chart');
    const reduction = fit.flat_mse ? ((1 - fit.best_mse / fit.flat_mse) * 100).toFixed(1) : '0.0';
    byId('pilot-fit-summary').textContent = `Flat line ${fit.flat_mse.toFixed(3)} → best line ${fit.best_mse.toFixed(3)} reviews² (${reduction}% lower in this sample).`;

    function update() {
      const percent = Number(slider.value);
      const slope = fit.best_slope * percent / 100;
      const intercept = fit.mean_reviews - slope * fit.mean_day;
      const predict = (day) => intercept + slope * day;
      const mse = fit.points.reduce((sum, point) => sum + (point.reviews - predict(point.day)) ** 2, 0) / fit.points.length;
      slider.setAttribute('aria-valuetext', `${percent}% of the best-fit slope`);
      current.textContent = `Current MSE ${mse.toFixed(3)} reviews² · ŷ = ${intercept.toFixed(3)} + ${slope.toFixed(3)} × day`;
      draw(chart, fit.points, predict, mse);
    }

    slider.value = '0';
    slider.oninput = update;
    byId('pilot-fit-best').onclick = () => {
      slider.value = '100';
      update();
    };
    update();
  }

  window.HydroShieldWorkloadFit = {render};
})();

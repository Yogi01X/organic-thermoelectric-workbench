(() => {
  const NS = 'http://www.w3.org/2000/svg';
  const pf = document.getElementById('select-pf');
  const sigma = document.getElementById('select-sigma');
  const pointSelect = document.getElementById('point-select');
  const selection = document.getElementById('selection');
  const number = new Intl.NumberFormat('en', { maximumSignificantDigits: 3 });

  function element(parent, name, attributes, label = '') {
    const node = document.createElementNS(NS, name);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
    node.textContent = label;
    parent.appendChild(node);
    return node;
  }

  function renderPlot(svg, points, xKey, yKey, axisLabel, onSelect) {
    const left = 62;
    const right = 384;
    const top = 14;
    const bottom = 192;
    const tickStep = 100;
    const maximum = Math.ceil(Math.max(...points.map((point) => point[yKey])) / tickStep) * tickStep;
    const x = (value) => left + (right - left) * Math.log(value / 5) / Math.log(200 / 5);
    const y = (value) => bottom - (bottom - top) * value / maximum;

    for (const tick of [5, 10, 20, 50, 100, 200]) {
      const position = x(tick);
      element(svg, 'line', { class: 'grid', x1: position, x2: position, y1: top, y2: bottom });
      element(svg, 'text', { class: 'tick', x: position, y: bottom + 17, 'text-anchor': 'middle' }, tick);
    }
    for (let tick = 0; tick <= maximum; tick += tickStep) {
      const position = y(tick);
      element(svg, 'line', { class: 'grid', x1: left, x2: right, y1: position, y2: position });
      element(svg, 'text', { class: 'tick', x: left - 8, y: position + 4, 'text-anchor': 'end' }, tick);
    }
    element(svg, 'rect', { class: 'axis frame', x: left, y: top, width: right - left, height: bottom - top });
    element(svg, 'text', { class: 'axis-label', x: (left + right) / 2, y: 231, 'text-anchor': 'middle' }, 'Conductivity σ (S cm⁻¹, log scale)');
    element(svg, 'text', { class: 'axis-label', transform: 'translate(16 104) rotate(-90)', 'text-anchor': 'middle' }, axisLabel);
    for (const point of points) {
      const dot = element(svg, 'circle', { class: 'point', cx: x(point[xKey]), cy: y(point[yKey]), r: 4.5, 'data-point': point.point });
      element(dot, 'title', {}, `Point ${point.point} · ${number.format(point[xKey])} S cm⁻¹ · ${number.format(point[yKey])}`);
      dot.addEventListener('click', () => onSelect(point));
    }
  }

  function renderAudit({ points }) {
    const pfPeak = points.reduce((highest, point) => point.power_factor_digitized_uW_m_K2 > highest.power_factor_digitized_uW_m_K2 ? point : highest);
    const sigmaPeak = points.reduce((highest, point) => point.conductivity_seebeck_panel_S_cm > highest.conductivity_seebeck_panel_S_cm ? point : highest);
    const choose = (point) => {
      const atPFPeak = point === pfPeak;
      const atSigmaPeak = point === sigmaPeak;
      pf.setAttribute('aria-pressed', String(atPFPeak));
      sigma.setAttribute('aria-pressed', String(atSigmaPeak));
      pointSelect.value = String(point.point);
      document.querySelectorAll('.point').forEach((dot) => {
        const active = Number(dot.dataset.point) === point.point;
        dot.classList.toggle('selected', active);
        dot.setAttribute('r', active ? '7' : '4.5');
      });

      const heading = document.createElement('p');
      const label = atPFPeak ? 'Peak power factor' : atSigmaPeak ? 'Peak conductivity' : 'Matched figure point';
      heading.textContent = `${label} · point ${point.point}`;
      const values = document.createElement('dl');
      for (const [property, value, unit] of [
        ['Conductivity (panel a)', point.conductivity_seebeck_panel_S_cm, 'S cm⁻¹'],
        ['Seebeck', point.seebeck_uV_K, 'µV K⁻¹'],
        ['Power factor (panel b)', point.power_factor_digitized_uW_m_K2, 'µW m⁻¹ K⁻²'],
      ]) {
        const item = document.createElement('div');
        const term = document.createElement('dt');
        const description = document.createElement('dd');
        term.textContent = property;
        description.textContent = `${number.format(value)} ${unit}`;
        item.append(term, description);
        values.appendChild(item);
      }
      selection.replaceChildren(heading, values);
    };

    renderPlot(document.getElementById('seebeck-plot'), points, 'conductivity_seebeck_panel_S_cm', 'seebeck_uV_K', 'Seebeck S (µV K⁻¹)', choose);
    renderPlot(document.getElementById('power-factor-plot'), points, 'conductivity_pf_panel_S_cm', 'power_factor_digitized_uW_m_K2', 'Power factor (µW m⁻¹ K⁻²)', choose);
    pointSelect.replaceChildren(...points.map((point) => new Option(point.point, point.point)));
    pointSelect.addEventListener('change', () => choose(points.find((point) => point.point === Number(pointSelect.value))));
    pf.addEventListener('click', () => choose(pfPeak));
    sigma.addEventListener('click', () => choose(sigmaPeak));
    [pf, sigma, pointSelect].forEach((input) => { input.disabled = false; });
    choose(pfPeak);
  }

  async function initialize() {
    try {
      const inlineData = document.getElementById('benchmark-data');
      if (!inlineData) throw new Error('Data are unavailable');
      renderAudit(JSON.parse(inlineData.textContent || '{}'));
    } catch (_) {
      selection.textContent = 'The interactive figure audit could not be read. Reload this page; standalone data files are not provided.';
    }
  }

  initialize();
})();

(() => {
  'use strict';

  const state = {
    manifest: null,
    observations: [],
    materials: [],
    structures: [],
    pairs: [],
    materialById: new Map(),
    filteredObservations: [],
    filteredPairs: [],
    observationPage: 1,
    pageSize: 25,
    selectedPairId: ''
  };

  const $ = (id) => document.getElementById(id);
  const escapeHTML = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[character]);
  const text = (value) => value === null || value === undefined || value === '' ? 'Not recorded' : String(value);
  const humanize = (value) => String(value || '').replace(/_/g, ' ');
  const listText = (value) => Array.isArray(value) && value.length ? value.join(', ') : 'Not recorded';
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  const formatNumber = (value) => {
    const number = Number(value);
    if (!Number.isFinite(number)) return 'Not recorded';
    if (number === 0) return '0';
    if (Math.abs(number) >= 1000 || Math.abs(number) < 0.01) return number.toExponential(2).replace('e+', 'e');
    return String(Number(number.toPrecision(5)));
  };
  const badge = (value) => {
    const label = text(value);
    const className = String(value || 'unrecorded').toLowerCase().replace(/[^a-z0-9_-]/g, '_');
    return `<span class="badge ${className}">${escapeHTML(label)}</span>`;
  };
  const doiURL = (doi) => {
    const value = String(doi || '').trim();
    if (!/^10\.\d{4,9}\/\S+$/i.test(value)) return '';
    return 'https://doi.org/' + value.split('/').map((part) => encodeURIComponent(part)).join('/');
  };
  const doiLinks = (dois) => {
    const links = (Array.isArray(dois) ? dois : []).map((doi) => {
      const href = doiURL(doi);
      return href ? `<a href="${escapeHTML(href)}" target="_blank" rel="noopener noreferrer">${escapeHTML(doi)}</a>` : '';
    }).filter(Boolean);
    return links.length ? `<div class="source-links">${links.join('')}</div>` : '<span class="muted">No DOI recorded</span>';
  };
  const definitionList = (fields) => `<dl>${fields.map(([label, value]) => `<dt>${escapeHTML(label)}</dt><dd>${escapeHTML(text(value))}</dd>`).join('')}</dl>`;
  const jsonDetails = (label, value) => {
    if (value === null || value === undefined || (Array.isArray(value) && !value.length)) return '';
    return `<details class="smiles-details"><summary>${escapeHTML(label)}</summary><pre>${escapeHTML(JSON.stringify(value, null, 2))}</pre></details>`;
  };

  function sourceMatches(anchor, selected) {
    return !selected || (anchor.doi || []).includes(selected);
  }

  function sourceSummary(anchor) {
    const parts = [];
    if ((anchor.doi || []).length) parts.push(doiLinks(anchor.doi));
    const pageLabel = anchor.printed_page != null ? `Printed page ${anchor.printed_page}`
      : anchor.pdf_page != null ? `PDF page coordinate ${anchor.pdf_page}`
      : anchor.page != null ? `Page ${anchor.page}` : '';
    const locator = [pageLabel, anchor.figure_id, anchor.table_id].filter(Boolean).join(' · ');
    if (locator) parts.push(`<small>${escapeHTML(locator)}</small>`);
    if (!parts.length) parts.push('<span class="muted">Paper locator unavailable</span>');
    return `<div class="source-links">${parts.join('')}</div>`;
  }

  function sourceDetails(anchor) {
    return `<div class="detail-section wide"><h4>Safe source coordinates</h4>
      ${definitionList([
        ['Dataset', anchor.dataset], ['Record ID', anchor.record_id], ['Source ID', anchor.source_id],
        ['PDF page coordinate', anchor.pdf_page ?? anchor.page], ['Printed page', anchor.printed_page],
        ['Figure', anchor.figure_id], ['Panel', anchor.panel], ['Table', anchor.table_id],
        ['Coordinate status', humanize(anchor.coordinate_status) || null]
      ])}
      <h4>DOI</h4>${doiLinks(anchor.doi)}
      <p class="section-note">Coordinates are shown as recorded. Source page previews and raw source text are not part of this export.</p>
    </div>`;
  }

  function conditionList(condition) {
    const entries = Object.entries(condition || {});
    if (!entries.length) return '<p class="empty-state">No measurement condition fields recorded.</p>';
    return `<div class="condition-list">${entries.map(([key, value]) => `<span class="condition-item"><strong>${escapeHTML(humanize(key))}</strong>${escapeHTML(text(value))}</span>`).join('')}</div>`;
  }

  function pairConditionList(fields) {
    if (!Array.isArray(fields) || !fields.length) return '<p class="empty-state">No measurement condition fields recorded.</p>';
    return `<div class="condition-list">${fields.map((field) => `<span class="condition-item"><strong>${escapeHTML(field.label || humanize(field.key))}</strong>${escapeHTML(text(field.value))}</span>`).join('')}</div>`;
  }

  function addOptions(select, entries) {
    const current = select.value;
    const first = select.querySelector('option');
    select.replaceChildren();
    if (first) select.appendChild(first);
    entries.forEach(([value, label]) => {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      select.appendChild(option);
    });
    select.value = current;
  }

  function sourceOptions(anchors) {
    const sources = new Map();
    anchors.forEach((anchor) => {
      (anchor.doi || []).forEach((doi) => {
        if (doiURL(doi)) sources.set(doi, `DOI · ${doi}`);
      });
    });
    return [...sources.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }

  function materialSearchText(entityId, materialName, sampleName = '') {
    const material = state.materialById.get(entityId);
    return [
      entityId, materialName, sampleName, material?.canonical_name, material?.abbreviation,
      material?.material_family?.canonical_name, ...(material?.aliases || [])
    ].filter(Boolean).join(' ').toLowerCase();
  }

  function populateObservationFilters() {
    const properties = [...new Map(state.observations.map((item) => [item.property_id, item.property || item.property_label_in_source || humanize(item.property_id)])).entries()]
      .sort((a, b) => a[1].localeCompare(b[1]));
    addOptions($('property-filter'), properties.map(([value, label]) => [value, `${label} (${value})`]));
    addOptions($('source-filter'), sourceOptions(state.observations.map((item) => item.source_anchor)));
    const qualities = [...new Set(state.observations.map((item) => item.quality_status).filter(Boolean))].sort();
    addOptions($('quality-filter'), qualities.map((value) => [value, humanize(value)]));
    const reviews = [...new Set(state.observations.map((item) => item.review_status).filter(Boolean))].sort();
    addOptions($('review-filter'), reviews.map((value) => [value, humanize(value)]));
  }

  function observationMatches(item) {
    const query = $('observation-search').value.trim().toLowerCase();
    if (query) {
      const material = item.material || {};
      const haystack = materialSearchText(material.entity_id, material.canonical_name, item.sample?.polymer || item.condition?.polymer || '');
      if (!haystack.includes(query)) return false;
    }
    if ($('property-filter').value && item.property_id !== $('property-filter').value) return false;
    if (!sourceMatches(item.source_anchor, $('source-filter').value)) return false;
    if ($('quality-filter').value && item.quality_status !== $('quality-filter').value) return false;
    if ($('review-filter').value && item.review_status !== $('review-filter').value) return false;
    if ($('numeric-filter').value && item.value_state !== $('numeric-filter').value) return false;
    return true;
  }

  function temperatureSummary(item) {
    const raw = text(item.temperature_raw);
    const kelvins = Array.isArray(item.temperature_kelvins) && item.temperature_kelvins.length
      ? `<br><small>K: ${escapeHTML(item.temperature_kelvins.join(', '))}</small>` : '';
    return `${escapeHTML(raw)}${kelvins}<br><small>${escapeHTML(humanize(item.temperature_state))}</small>`;
  }

  function renderObservations() {
    state.filteredObservations = state.observations.filter(observationMatches);
    const total = state.filteredObservations.length;
    const pages = Math.max(1, Math.ceil(total / state.pageSize));
    state.observationPage = Math.min(Math.max(1, state.observationPage), pages);
    const startIndex = (state.observationPage - 1) * state.pageSize;
    const visible = state.filteredObservations.slice(startIndex, startIndex + state.pageSize);
    const endIndex = startIndex + visible.length;
    $('observation-filter-count').textContent = `${total} of ${state.observations.length} observations match`;
    $('page-status').textContent = total
      ? `Showing ${startIndex + 1}–${endIndex} of ${total} filtered observations · ${state.observations.length} in the interactive snapshot`
      : `No observations match · ${state.observations.length} records remain in the interactive snapshot`;
    $('observation-caption').textContent = `Paginated interactive display: ${visible.length} rows on this page and ${total} filtered observations.`;
    $('page-number').textContent = `Page ${state.observationPage} of ${pages}`;
    $('previous-page').disabled = state.observationPage <= 1;
    $('next-page').disabled = state.observationPage >= pages;
    $('observation-body').innerHTML = visible.map((item) => {
      const materialName = item.material?.canonical_name || item.sample?.polymer || item.condition?.polymer || 'Unresolved material label';
      const materialId = item.material?.entity_id || item.record_id;
      const numeric = item.value_state === 'numeric'
        ? `<span class="numeric">${escapeHTML(formatNumber(item.parsed_value))}</span>`
        : '<span class="nonnumeric">Nonnumeric</span>';
      return `<tr>
        <td><strong>${escapeHTML(materialName)}</strong><span class="id-text">${escapeHTML(materialId)}</span><small>Sample: ${escapeHTML(text(item.sample?.polymer))}</small></td>
        <td>${escapeHTML(item.property_label_in_source || item.property || item.property_id)}<span class="id-text">${escapeHTML(item.property_id)}</span><small>Geometry: ${escapeHTML(text(item.geometry))}</small></td>
        <td class="raw-value">${escapeHTML(text(item.value_raw))}</td>
        <td>${numeric}</td>
        <td>${escapeHTML(text(item.unit))}</td>
        <td>${temperatureSummary(item)}</td>
        <td>${badge(item.value_type)}<small>${escapeHTML(text(item.value_basis || item.determination_method))}</small></td>
        <td>${badge(item.quality_status)}${badge(item.review_status)}${item.quality_flags?.length ? `<small>${escapeHTML(item.quality_flags.join(', '))}</small>` : ''}</td>
        <td>${sourceSummary(item.source_anchor)}</td>
        <td><button type="button" class="inspect-button" data-observation-id="${escapeHTML(item.observation_id)}">Inspect</button></td>
      </tr>`;
    }).join('') || '<tr><td colspan="10" class="empty-state">No observations match the current filters.</td></tr>';
  }

  function renderObservationDetails(observationId) {
    const item = state.observations.find((observation) => observation.observation_id === observationId);
    if (!item) return;
    const material = item.material || {};
    $('observation-details').innerHTML = `<h3 id="observation-details-title" tabindex="-1">Observation details · ${escapeHTML(item.observation_id)}</h3>
      <div class="detail-grid">
        <section class="detail-section"><h4>Material and sample identity</h4>${definitionList([
          ['Material name', material.canonical_name], ['Entity ID', material.entity_id],
          ['Sample polymer label', item.sample?.polymer], ['Sample form', item.sample?.form],
          ['Sample orientation', item.sample?.orientation], ['Sample structure entity', item.sample?.structure_entity_id],
          ['Sample condition ID', item.sample_condition_id], ['Dataset', item.dataset],
          ['Dataset type', item.dataset_type], ['Record ID', item.record_id]
        ])}</section>
        <section class="detail-section"><h4>Value and parsing</h4>${definitionList([
          ['Property', item.property_label_in_source || item.property], ['Property ID', item.property_id],
          ['Raw value', item.value_raw], ['Source value', item.value],
          ['Parsed numeric value', item.value_state === 'numeric' ? item.parsed_value : 'Nonnumeric'],
          ['Value state', item.value_state], ['Unit', item.unit], ['Uncertainty', item.uncertainty],
          ['Lower value', item.value_low], ['Upper value', item.value_high], ['Parse kind', item.value_parse_kind],
          ['Cleaned value', item.value_cleaned], ['Parse flags', listText(item.value_parse_flags)],
          ['Geometry', item.geometry]
        ])}</section>
        <section class="detail-section"><h4>Explicit temperature state</h4>${definitionList([
          ['Temperature raw', item.temperature_raw], ['Temperature(s) in kelvin', listText(item.temperature_kelvins)],
          ['Temperature state', humanize(item.temperature_state)], ['Method', item.method_raw],
          ['Determination method', item.determination_method]
        ])}</section>
        <section class="detail-section"><h4>Origin and review</h4>${definitionList([
          ['Value origin', item.value_type], ['Legacy origin', item.legacy_value_type], ['Value basis', item.value_basis],
          ['Quality state', item.quality_status], ['Quality flags', listText(item.quality_flags)],
          ['Review state', item.review_status], ['Pairing status', item.pairing_status]
        ])}${jsonDetails('Pairing evidence', item.pairing_evidence)}${jsonDetails('Physical checks', item.physical_checks)}${jsonDetails('Physical check references', item.physical_check_refs)}</section>
        <section class="detail-section wide"><h4>Measurement conditions</h4>${conditionList(item.condition)}<p class="section-note">Only recorded condition fields are shown. Null or placeholder strings are preserved; no missing condition is inferred.</p></section>
        ${sourceDetails(item.source_anchor)}
      </div>`;
    $('observation-details-title').focus();
  }

  function populatePlotFilters() {
    const anchors = state.pairs.flatMap((pair) => [pair.conductivity.source_anchor, pair.seebeck.source_anchor]);
    addOptions($('plot-source-filter'), sourceOptions(anchors));
    const qualities = [...new Set(state.pairs.flatMap((pair) => [pair.conductivity.quality_status, pair.seebeck.quality_status]).filter(Boolean))].sort();
    addOptions($('plot-quality-filter'), qualities.map((value) => [value, humanize(value)]));
  }

  function pairMatches(pair) {
    const evidence = $('plot-pair-evidence').value;
    if (evidence === 'excluded' && !pair.evidence.excluded) return false;
    if (evidence !== 'excluded' && pair.evidence.excluded) return false;
    if (evidence === 'matched' && !pair.evidence.matched) return false;
    const query = $('plot-material-filter').value.trim().toLowerCase();
    if (query && !materialSearchText(pair.entity_id, pair.material_name).includes(query)) return false;
    const source = $('plot-source-filter').value;
    if (source && !sourceMatches(pair.conductivity.source_anchor, source) && !sourceMatches(pair.seebeck.source_anchor, source)) return false;
    const quality = $('plot-quality-filter').value;
    if (quality && pair.conductivity.quality_status !== quality && pair.seebeck.quality_status !== quality) return false;
    return true;
  }

  function svgElement(name, attributes = {}, content = '') {
    const element = document.createElementNS('http://www.w3.org/2000/svg', name);
    Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, String(value)));
    if (content) element.textContent = content;
    return element;
  }

  function makeScale(values, logarithmThreshold = 1000, allowSymlog = false) {
    const positive = values.filter((value) => value > 0);
    const useLog = values.length > 0 && values.every((value) => value > 0) && Math.max(...values) / Math.min(...values) >= logarithmThreshold;
    const useSymlog = !useLog && allowSymlog && positive.length > 0 && Math.max(...positive) / Math.min(...positive) >= logarithmThreshold;
    const linthresh = useSymlog ? Math.max(Math.min(...positive) / 10, Number.EPSILON) : 1;
    const transform = (value) => useLog ? Math.log10(value)
      : useSymlog ? Math.sign(value) * Math.log10(1 + Math.abs(value) / linthresh) : value;
    const inverse = (value) => useLog ? 10 ** value
      : useSymlog ? Math.sign(value) * linthresh * (10 ** Math.abs(value) - 1) : value;
    const transformed = values.map(transform);
    let low = Math.min(...transformed);
    let high = Math.max(...transformed);
    if (low === high) { low -= 1; high += 1; }
    return { useLog, useSymlog, transform, inverse, low, high };
  }

  function niceTickValues(scale) {
    if (scale.useLog) {
      const first = Math.ceil(scale.low);
      const last = Math.floor(scale.high);
      const values = [];
      for (let exponent = first; exponent <= last; exponent += 1) values.push(10 ** exponent);
      if (values.length >= 2) return values;
    }
    if (!scale.useSymlog) {
      const interval = (scale.high - scale.low) / 4;
      const magnitude = 10 ** Math.floor(Math.log10(interval));
      const normalized = interval / magnitude;
      const factor = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 2.5 ? 2.5 : normalized <= 7.5 ? 5 : 10;
      const step = factor * magnitude;
      const values = [];
      for (let value = Math.ceil(scale.low / step) * step; value <= scale.high + step * 1e-9; value += step) values.push(value);
      if (values.length >= 2) return values.map((value) => Math.abs(value) < step * 1e-9 ? 0 : value);
    }
    return [0, 0.25, 0.5, 0.75, 1].map((fraction) => scale.inverse(scale.low + (scale.high - scale.low) * fraction));
  }

  function formatTick(value, logarithmic = false) {
    if (logarithmic && value > 0) {
      const superscripts = { '-': '⁻', '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹' };
      const exponent = String(Math.round(Math.log10(value))).split('').map((character) => superscripts[character]).join('');
      return `10${exponent}`;
    }
    return String(Number(Number(value).toPrecision(5)));
  }

  function paperOfPair(pair) {
    const dois = pair.conductivity.source_anchor.doi.filter((doi) => pair.seebeck.source_anchor.doi.includes(doi));
    return dois.length === 1 ? dois[0] : '';
  }

  function updatePointSelection() {
    const pair = state.filteredPairs.find((item) => item.pair_id === state.selectedPairId);
    const paper = pair ? paperOfPair(pair) : '';
    $('pair-plot').querySelectorAll('.plot-point').forEach((point) => {
      const selected = point.dataset.pairId === state.selectedPairId;
      point.classList.toggle('selected', selected);
      point.classList.toggle('other-paper', Boolean(paper) && point.dataset.paper !== paper);
      point.setAttribute('aria-pressed', String(selected));
    });
  }

  function pairEndpoint(title, symbol, endpoint) {
    const geometry = endpoint.device_geometry || {};
    return `<article class="endpoint-card"><h4>${escapeHTML(title)} · ${escapeHTML(symbol)}</h4>
      <div class="detail-grid">
        <section class="detail-section"><h4>Value</h4>${definitionList([
          ['Raw value', endpoint.value_raw], ['Source value', endpoint.value], ['Parsed numeric value', endpoint.parsed_value],
          ['Observation ID', endpoint.observation_id], ['Dataset', endpoint.dataset],
          ['Unit', endpoint.unit], ['Uncertainty', endpoint.uncertainty], ['Value origin', endpoint.value_type],
          ['Value basis', endpoint.value_basis], ['Determination method', endpoint.determination_method]
        ])}</section>
        <section class="detail-section"><h4>Conditions and review</h4>${definitionList([
          ['Temperature raw', endpoint.temperature_raw], ['Temperature(s) in kelvin', listText(endpoint.temperature_kelvins)],
          ['Temperature state', humanize(endpoint.temperature_state)], ['Method', endpoint.method],
          ['Geometry', geometry.label || geometry.type], ['Geometry status', geometry.status],
          ['Quality state', endpoint.quality_status], ['Quality flags', listText(endpoint.quality_flags)],
          ['Review state', endpoint.review_status], ['Condition status', endpoint.condition_status],
          ['Curated sample condition', endpoint.sample_condition_id], ['Pairing curation', humanize(endpoint.pairing_status)],
          ['Curated evidence locator', endpoint.pairing_locator]
        ])}</section>
        <section class="detail-section wide"><h4>Measurement conditions</h4>${pairConditionList(endpoint.condition_fields)}</section>
        ${sourceDetails(endpoint.source_anchor)}
      </div>
    </article>`;
  }

  function renderPairDetails() {
    const pair = state.pairs.find((item) => item.pair_id === state.selectedPairId);
    if (!pair) {
      $('pair-details').innerHTML = '<p class="empty-state">Select a pair to inspect both observations, their conditions and safe source coordinates.</p>';
      return;
    }
    $('pair-details').innerHTML = `<h4>${escapeHTML(pair.material_name)}</h4>
      <p><strong class="pair-state">${escapeHTML(pair.evidence.label)}</strong></p>
      ${pair.evidence.excluded && paperOfPair(pair) === '10.1002/adfm.202212825' ? '<p><a href="./benchmark/">See the Figure 1d audit</a></p>' : ''}
      <p class="id-text">${escapeHTML(pair.entity_id)} · ${escapeHTML(pair.record_id)}</p>
      <div class="pair-grid">${pairEndpoint('Electrical conductivity', 'σ', pair.conductivity)}${pairEndpoint('Seebeck coefficient', 'S', pair.seebeck)}</div>`;
  }

  function selectPair(pairId) {
    state.selectedPairId = pairId || '';
    $('pair-select').value = state.selectedPairId;
    updatePointSelection();
    renderPairDetails();
  }

  function renderPairPlot() {
    state.filteredPairs = state.pairs.filter(pairMatches);
    const pairs = state.filteredPairs;
    $('pair-count').textContent = `${pairs.length} of ${state.pairs.length} candidates match these filters`;
    const previous = $('pair-select').value;
    const first = $('pair-select').querySelector('option');
    $('pair-select').replaceChildren();
    if (first) $('pair-select').appendChild(first);
    pairs.forEach((pair) => {
      const option = document.createElement('option');
      option.value = pair.pair_id;
      option.textContent = `${pair.material_name} · σ ${formatNumber(pair.conductivity.parsed_value)} · S ${formatNumber(pair.seebeck.parsed_value)} · ${pair.evidence.label}`;
      $('pair-select').appendChild(option);
    });
    if (state.selectedPairId && !pairs.some((pair) => pair.pair_id === state.selectedPairId)) state.selectedPairId = '';
    $('pair-select').value = state.selectedPairId || (pairs.some((pair) => pair.pair_id === previous) ? previous : '');
    if (!state.selectedPairId && $('pair-select').value) state.selectedPairId = $('pair-select').value;
    renderPairDetails();

    const svg = $('pair-plot');
    svg.replaceChildren();
    svg.appendChild(svgElement('title', { id: 'pair-plot-svg-title' }, 'Electrical conductivity versus Seebeck coefficient'));
    if (!pairs.length || $('plot-pair-evidence').value === 'excluded') {
      const emptyText = $('plot-pair-evidence').value === 'matched'
        ? 'No source-supported condition matches with these filters.'
        : 'No candidates match the current filters.';
      const message = pairs.length ? 'Use the pair selector to inspect excluded candidates.' : emptyText;
      svg.appendChild(svgElement('text', { x: 460, y: 215, 'text-anchor': 'middle', class: 'plot-empty' }, message));
      if (pairs.length && !state.selectedPairId) selectPair(pairs[0].pair_id);
      return;
    }

    const xValues = pairs.map((pair) => pair.conductivity.parsed_value);
    const yValues = pairs.map((pair) => pair.seebeck.parsed_value);
    const xScale = makeScale(xValues, 100, true);
    const yScale = makeScale(yValues, 1000, false);
    const xPadding = (xScale.high - xScale.low) * 0.08;
    const yPadding = (yScale.high - yScale.low) * 0.12;
    xScale.low = xScale.useSymlog && Math.min(...xValues) >= 0 ? 0 : xScale.low - xPadding;
    xScale.high += xPadding;
    yScale.low -= yPadding;
    yScale.high += yPadding;
    const frame = { left: 88, right: 885, top: 28, bottom: 342 };
    const xPosition = (value) => frame.left + (frame.right - frame.left) * (xScale.transform(value) - xScale.low) / (xScale.high - xScale.low);
    const yPosition = (value) => frame.bottom - (frame.bottom - frame.top) * (yScale.transform(value) - yScale.low) / (yScale.high - yScale.low);

    niceTickValues(xScale).forEach((xValue) => {
      const x = xPosition(xValue);
      svg.appendChild(svgElement('line', { x1: x, y1: frame.top, x2: x, y2: frame.bottom, class: 'plot-grid' }));
      svg.appendChild(svgElement('text', { x, y: frame.bottom + 25, 'text-anchor': 'middle', class: 'plot-tick' }, formatTick(xValue, xScale.useLog)));
      svg.appendChild(svgElement('line', { x1: x, y1: frame.bottom, x2: x, y2: frame.bottom + 6, class: 'plot-tick-mark' }));
    });
    niceTickValues(yScale).forEach((yValue) => {
      const y = yPosition(yValue);
      svg.appendChild(svgElement('line', { x1: frame.left, y1: y, x2: frame.right, y2: y, class: 'plot-grid' }));
      svg.appendChild(svgElement('text', { x: frame.left - 12, y: y + 4, 'text-anchor': 'end', class: 'plot-tick' }, formatTick(yValue)));
      svg.appendChild(svgElement('line', { x1: frame.left - 6, y1: y, x2: frame.left, y2: y, class: 'plot-tick-mark' }));
    });
    svg.appendChild(svgElement('rect', { x: frame.left, y: frame.top, width: frame.right - frame.left, height: frame.bottom - frame.top, class: 'plot-frame' }));
    const scaleLabel = xScale.useLog ? 'log' : xScale.useSymlog ? 'symmetric log' : 'linear';
    svg.appendChild(svgElement('text', { x: (frame.left + frame.right) / 2, y: 400, 'text-anchor': 'middle', class: 'plot-axis-label' }, `Electrical conductivity σ (S cm⁻¹; ${scaleLabel} scale)`));
    svg.appendChild(svgElement('text', { transform: 'translate(22 185) rotate(-90)', 'text-anchor': 'middle', class: 'plot-axis-label' }, 'Seebeck coefficient S (µV K⁻¹)'));

    pairs.forEach((pair) => {
      const x = xPosition(pair.conductivity.parsed_value);
      const y = yPosition(pair.seebeck.parsed_value);
      const label = `${pair.material_name}; conductivity ${pair.conductivity.parsed_value} ${text(pair.conductivity.unit)}; Seebeck ${pair.seebeck.parsed_value} ${text(pair.seebeck.unit)}; record ${pair.record_id}`;
      const point = svgElement('circle', {
        cx: x, cy: y, r: pair.pair_id === state.selectedPairId ? 8 : 6,
        class: `plot-point${pair.pair_id === state.selectedPairId ? ' selected' : ''}`,
        tabindex: 0, role: 'button', 'aria-label': label, 'data-pair-id': pair.pair_id,
        'data-paper': paperOfPair(pair)
      });
      point.appendChild(svgElement('title', {}, label));
      point.addEventListener('click', () => selectPair(pair.pair_id));
      point.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          selectPair(pair.pair_id);
        }
      });
      svg.appendChild(point);
    });
    updatePointSelection();
  }

  function renderMaterials() {
    const query = $('material-search').value.trim().toLowerCase();
    const filtered = state.materials.filter((material) => !query || materialSearchText(material.entity_id, material.canonical_name).includes(query));
    const allViews = document.body.classList.contains('all-views');
    const visible = allViews ? filtered.slice(0, 5) : filtered;
    $('material-count').textContent = allViews
      ? `${filtered.length} of ${state.materials.length} materials · ${visible.length} current matches shown on the homepage; search includes all interactive records`
      : `${filtered.length} of ${state.materials.length} materials`;
    $('material-body').innerHTML = visible.map((material) => {
      const structure = material.structure_record_id
        ? `<button type="button" class="inspect-button" data-structure-id="${escapeHTML(material.structure_record_id)}">View structure</button><br>${badge(material.structure_review_status)}`
        : '<span class="muted">No curated structure record linked</span>';
      return `<tr>
        <td><strong>${escapeHTML(material.canonical_name)}</strong><span class="id-text">${escapeHTML(material.entity_id)}</span><small>${escapeHTML(text(material.abbreviation))}</small></td>
        <td class="alias-list">${escapeHTML(listText(material.aliases))}<br><small>Family: ${escapeHTML(text(material.material_family?.canonical_name))}</small></td>
        <td class="numeric">${material.observation_count}</td>
        <td>${material.property_ids.length}<br><small>${escapeHTML(material.property_ids.map(humanize).join(', '))}</small></td>
        <td class="numeric">${material.plot_pair_count}</td>
        <td>${doiLinks(material.dois)}</td><td>${structure}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="7" class="empty-state">No materials match the search.</td></tr>';
  }

  function formulaStatus(formula) {
    if (!formula || formula.checked === null || formula.checked === undefined) return '<span class="muted">Not checked</span>';
    if (!formula.checked) return '<span class="muted">Check not completed</span>';
    if (formula.match === true) return '<span class="badge verified">Checked · formula match</span>';
    if (formula.match === false) return '<span class="badge failed">Checked · formula mismatch</span>';
    return '<span class="badge pending">Checked · match not recorded</span>';
  }

  function renderStructures() {
    const query = $('structure-search').value.trim().toLowerCase();
    const filtered = state.structures.filter((structure) => {
      const haystack = [structure.canonical_name, structure.entity_id, structure.smiles, structure.canonical_smiles, ...(structure.aliases || [])].filter(Boolean).join(' ').toLowerCase();
      if (query && !haystack.includes(query)) return false;
      if ($('structure-kind-filter').value && structure.kind !== $('structure-kind-filter').value) return false;
      if ($('structure-source-filter').value && structure.source_type !== $('structure-source-filter').value) return false;
      if ($('structure-review-filter').value && structure.review_status !== $('structure-review-filter').value) return false;
      return true;
    });
    $('structure-count').textContent = document.body.classList.contains('all-views')
      ? `${filtered.length} of ${state.structures.length} structure records · ${Math.min(5, filtered.length)} current matches shown on the homepage; search includes all interactive records`
      : `${filtered.length} of ${state.structures.length} structure records · ${state.structures.filter((item) => item.depiction).length} offline depictions in the interactive snapshot`;
    const visible = document.body.classList.contains('all-views') ? filtered.slice(0, 5) : filtered;
    $('structure-body').innerHTML = visible.map((structure) => {
      const depiction = structure.depiction
        ? `<img class="depiction-thumb" src="${escapeHTML(structure.depiction)}" alt="Offline structure depiction for ${escapeHTML(structure.canonical_name)}" loading="lazy">`
        : '<span class="no-depiction">No offline depiction</span>';
      const smiles = structure.smiles || structure.canonical_smiles
        ? `<details class="smiles-details"><summary>Show original and canonical SMILES</summary><dl><dt>Original</dt><dd><code>${escapeHTML(text(structure.smiles))}</code></dd><dt>Canonical</dt><dd><code>${escapeHTML(text(structure.canonical_smiles))}</code></dd></dl></details>`
        : '<span class="muted">Not encoded</span>';
      const formula = structure.formula_verification;
      const scope = structure.source_scope;
      const scopeNote = scope?.note ? `<p class="scope-note">${escapeHTML(scope.note)}</p>` : '';
      const role = structure.structure_role || structure.side_chain_representation
        ? `<small>${escapeHTML(text(structure.structure_role))}<br>${escapeHTML(text(structure.side_chain_representation))}</small>` : '';
      return `<tr>
        <td>${depiction}</td>
        <td><strong>${escapeHTML(structure.canonical_name)}</strong><span class="id-text">${escapeHTML(structure.entity_id)}</span><span class="alias-list">${escapeHTML(listText(structure.aliases))}</span>${structure.note ? `<p class="scope-note">${escapeHTML(structure.note)}</p>` : ''}${role}</td>
        <td>${badge(structure.kind)}</td>
        <td>${badge(structure.source_type)}</td>
        <td>${badge(structure.review_status)}</td>
        <td>${smiles}</td>
        <td>${formulaStatus(formula)}${formula ? `<small>Expected: ${escapeHTML(text(formula.expected_formula))}</small>${jsonDetails('Formula check fields', formula)}` : ''}</td>
        <td>${scope?.mode ? `<small>${escapeHTML(humanize(scope.mode))}</small>` : '<small>No additional source scope recorded</small>'}${scopeNote}${doiLinks(structure.source_dois)}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="8" class="empty-state">No structures match the current filters.</td></tr>';
  }

  function showView() {
    const requested = window.location.hash.slice(1);
    const view = ['explore', 'materials', 'structures'].includes(requested) ? requested : 'explore';
    if (requested !== view) window.history.replaceState(null, '', '#explore');
    if (document.body.classList.contains('all-views')) {
      document.querySelectorAll('[data-view]').forEach((section) => { section.hidden = false; });
      document.querySelectorAll('[data-nav]').forEach((link) => link.removeAttribute('aria-current'));
      document.title = 'All functions · Organic Thermoelectric Database';
      return;
    }
    document.querySelectorAll('[data-view]').forEach((section) => { section.hidden = section.dataset.view !== view; });
    document.querySelectorAll('[data-nav]').forEach((link) => {
      if (link.dataset.nav === view) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    document.title = `${view[0].toUpperCase()}${view.slice(1)} · Organic Thermoelectric Database`;
  }

  function connectEvents() {
    ['observation-search', 'property-filter', 'source-filter', 'quality-filter', 'review-filter', 'numeric-filter'].forEach((id) => {
      $(id).addEventListener(id === 'observation-search' ? 'input' : 'change', () => {
        state.observationPage = 1;
        renderObservations();
      });
    });
    $('reset-observation-filters').addEventListener('click', () => {
      ['observation-search', 'property-filter', 'source-filter', 'quality-filter', 'review-filter', 'numeric-filter'].forEach((id) => { $(id).value = ''; });
      state.observationPage = 1;
      renderObservations();
    });
    $('page-size').addEventListener('change', () => {
      state.pageSize = Number($('page-size').value);
      state.observationPage = 1;
      renderObservations();
    });
    $('previous-page').addEventListener('click', () => { state.observationPage -= 1; renderObservations(); });
    $('next-page').addEventListener('click', () => { state.observationPage += 1; renderObservations(); });
    $('observation-body').addEventListener('click', (event) => {
      const button = event.target.closest('button[data-observation-id]');
      if (button) renderObservationDetails(button.dataset.observationId);
    });
    ['plot-material-filter', 'plot-source-filter', 'plot-quality-filter', 'plot-pair-evidence'].forEach((id) => {
      $(id).addEventListener(id === 'plot-material-filter' ? 'input' : 'change', renderPairPlot);
    });
    $('pair-select').addEventListener('change', () => selectPair($('pair-select').value));
    $('material-search').addEventListener('input', renderMaterials);
    $('material-body').addEventListener('click', (event) => {
      const button = event.target.closest('button[data-structure-id]');
      if (!button) return;
      $('structure-search').value = button.dataset.structureId;
      window.location.hash = '#structures';
      renderStructures();
      if (document.body.classList.contains('all-views')) {
        $('view-structures').scrollIntoView({ block: 'start', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      }
    });
    ['structure-search', 'structure-kind-filter', 'structure-source-filter', 'structure-review-filter'].forEach((id) => {
      $(id).addEventListener(id === 'structure-search' ? 'input' : 'change', renderStructures);
    });
    window.addEventListener('hashchange', showView);
  }

  async function initialize() {
    const parameters = new URLSearchParams(window.location.search);
    if (parameters.get('embed') === '1') {
      document.body.classList.add('embedded');
      if (parameters.get('all') === '1') {
        document.body.classList.add('all-views');
        state.pageSize = 5;
        $('page-size').value = '5';
      }
    }
    showView();
    try {
      const inlineData = $('public-data');
      if (!inlineData) throw new Error('The inline interactive snapshot is missing');
      const payload = JSON.parse(inlineData.textContent || '{}');
      const manifest = payload.manifest;
      if (!manifest || !Array.isArray(payload.observations) || !Array.isArray(payload.materials) || !Array.isArray(payload.structures) || !Array.isArray(payload.plot_pairs)) {
        throw new Error('The inline interactive snapshot is incomplete');
      }
      state.manifest = manifest;
      state.observations = payload.observations;
      state.materials = payload.materials;
      state.structures = payload.structures;
      state.pairs = payload.plot_pairs;
      state.materialById = new Map(state.materials.map((material) => [material.entity_id, material]));

      $('summary-observations').textContent = state.observations.length.toLocaleString();
      $('summary-materials').textContent = state.materials.length.toLocaleString();
      $('summary-structures').textContent = state.structures.length.toLocaleString();
      $('summary-pairs').textContent = state.pairs.length.toLocaleString();
      const coverage = manifest.source_coverage;
      $('source-coverage').textContent = `Source coverage · ${coverage.with_doi} observations with a DOI · ${coverage.with_page_figure_or_table} with a page, figure or table locator · ${coverage.with_sample_condition_id} with a curated sample-condition ID`;
      const verified = state.observations.filter((item) => item.quality_status === 'verified').length;
      $('quality-coverage').textContent = `${verified} observations have a verified quality state; ${state.observations.length - verified} retain a non-verified state and require evidence-aware interpretation.`;
      const assigned = state.materials.reduce((sum, material) => sum + material.observation_count, 0);
      $('material-coverage').textContent = `${state.observations.length} observations are exported; ${assigned} have a resolved material identity and ${state.observations.length - assigned} retain an unresolved or placeholder sample label in Explore.`;
      $('load-status').textContent = `Interactive snapshot loaded: ${state.observations.length} observations, ${state.materials.length} materials, ${state.structures.length} structures and ${state.pairs.length} transport pairs.`;
      $('load-status').classList.add('ready');

      populateObservationFilters();
      populatePlotFilters();
      addOptions($('structure-source-filter'), [...new Set(state.structures.map((item) => item.source_type).filter(Boolean))].sort().map((value) => [value, humanize(value)]));
      connectEvents();
      renderObservations();
      renderPairPlot();
      renderMaterials();
      renderStructures();
    } catch (error) {
      $('load-status').textContent = `The interactive snapshot could not be read: ${error.message}. Reload this page; standalone data files are not provided.`;
      $('load-status').classList.add('error-box');
    }
  }

  initialize();
})();

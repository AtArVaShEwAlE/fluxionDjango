// Chart Creation JavaScript

let currentDataset = null;
let currentChart = null;
let builderReady = false;
let lastResult = null;   // last server result: option changes re-render without a refetch
let lastRowKey = '';     // row range of that result: a new range needs a new fetch

function rowKey() {
    const o = (window.FluxionOptionsPanel && FluxionOptionsPanel.get()) || {};
    return (o.row_from || '') + '-' + (o.row_to || '') + '-' + (o.forecast || '') + '|' + JSON.stringify(window.FluxionFilters ? FluxionFilters.get() : []);
}
let editingChartId = null; // set when we're editing an existing chart instead of creating a new one
let editGroupId = null;    // set when a group member edits a chart shared with edit rights
let editBase = '';         // version token from the server, sent back on save (stale-save warning)
let forceSave = false;     // true after the editor chose to overwrite a newer version

const noDataState = document.getElementById('noDataState');
const chartBuilder = document.getElementById('chartBuilder');
const xAxisSelect = document.getElementById('xAxisSelect');
const yAxisSelect = document.getElementById('yAxisSelect');
const valueSelect = document.getElementById('valueSelect');
const labelSelect = document.getElementById('labelSelect');
const chartTitle = document.getElementById('chartTitle');
const colorScheme = document.getElementById('colorScheme');
const updateChartBtn = document.getElementById('updateChartBtn');
const saveChartBtn = document.getElementById('saveChartBtn');
const downloadBtn = document.getElementById('downloadBtn');
const gifBtn = document.getElementById('gifBtn');
const videoBtn = document.getElementById('videoBtn');
const chartCanvas = document.getElementById('chartCanvas');
const noChartState = document.getElementById('noChartState');
const yAxisGroup = document.getElementById('yAxisGroup');
const extraYRows = document.getElementById('extraYRows');
const addYBtn = document.getElementById('addYBtn');
const valueGroup = document.getElementById('valueGroup');
const labelGroup = document.getElementById('labelGroup');
const editBanner = document.getElementById('editBanner');
const editBannerTitle = document.getElementById('editBannerTitle');

const chartTypeButtons = document.querySelectorAll('.chart-type-btn');
let selectedChartType = 'bar';

// Types that use Labels + Values (like pie) instead of X / Y
function usesLabelValue(type) {
    return FluxionTypes.usesLabelValue(type);
}

function defaultTitle() {
    const name = FluxionTypes.title(selectedChartType);
    return FluxionTypes.isWidget(selectedChartType) ? name : `${name} Chart`;
}

// Colour palettes live in chart_render.js (FluxionChart.colorSchemes)

document.addEventListener('DOMContentLoaded', function() {
    initializePage();
    initializeNoDataActions();
});

function initializePage() {
    const params = new URLSearchParams(window.location.search);
    const editId = params.get('edit');
    editGroupId = parseInt(params.get('group'), 10) || null;

    if (editId) {
        loadChartForEditing(parseInt(editId, 10));
    } else {
        const datasetJson = sessionStorage.getItem('currentDataset');
        if (datasetJson) verifyStoredDataset(datasetJson);
        if (datasetJson) {
            currentDataset = JSON.parse(datasetJson);
            showChartBuilder();
            initializeChartBuilder();
            applySuggestedChartType();
        } else {
            showNoDataState();
        }
    }
}

// Guess a sensible chart type from column_stats, only for brand-new charts
// (edit mode keeps whatever type the chart was already saved with).
function suggestChartType(dataset) {
    const stats = dataset.column_stats || {};
    const cols = dataset.column_names || [];
    const numericCols = cols.filter(c => stats[c] && stats[c].type === 'numeric');
    const textCols = cols.filter(c => stats[c] && stats[c].type !== 'numeric');

    const dateLike = textCols.some(c => /date|time|year|month|day/i.test(c));
    if (dateLike && numericCols.length > 0) return 'line';

    const smallCategoryCol = textCols.find(c => stats[c] && stats[c].unique && stats[c].unique <= 6);
    if (smallCategoryCol && numericCols.length > 0) return 'pie';

    if (numericCols.length >= 2) return 'scatter';

    return 'bar';
}

function applySuggestedChartType() {
    const suggestion = suggestChartType(currentDataset);
    selectedChartType = suggestion;
    chartTypeButtons.forEach(btn => {
        btn.classList.toggle('active', btn.dataset.type === suggestion);
    });
    updateFormFields();
    validateSelections();

    const note = document.getElementById('chartTypeSuggestion');
    if (note) {
        const labels = { bar: 'Bar chart', line: 'Line chart', pie: 'Pie chart', scatter: 'Scatter plot' };
        note.textContent = `Suggested: ${labels[suggestion]} based on your columns — change it anytime`;
        note.style.display = 'block';
    }
}

// Server answer arrives later. Change the type only if the person has not started.
function useSmartSuggestion(idea) {
    if (editingChartId || xAxisSelect.value || labelSelect.value) return;
    const btn = document.querySelector(`.chart-type-btn[data-type="${idea.type}"]`);
    if (!btn) return;
    selectedChartType = idea.type;
    chartTypeButtons.forEach(b => b.classList.toggle('active', b === btn));
    updateFormFields();
    validateSelections();
    const note = document.getElementById('chartTypeSuggestion');
    if (note) {
        note.textContent = `Suggested: ${idea.label}. ${idea.why}. You can change it.`;
        note.style.display = 'block';
    }
}

// The stored dataset can be stale: deleted, or cleaned, since it was saved.
// Builder opens at once from storage. Server copy replaces it only if gone or columns differ.
async function verifyStoredDataset(json) {
    let stored;
    try { stored = JSON.parse(json); } catch (e) { return; }
    if (!stored || !stored.id) return;
    try {
        const response = await fetch(`/get-dataset/${stored.id}`);
        if (response.status >= 400 && response.status < 500) {
            sessionStorage.removeItem('currentDataset');
            currentDataset = null;
            showNoDataState();
            return;
        }
        const result = await response.json();
        if (!response.ok || !result.success) return;
        if (JSON.stringify(result.data.column_names) !== JSON.stringify(stored.column_names)) {
            openDataset(result.data);
        }
    } catch (e) {
        // offline or non-JSON reply: keep the stored copy
    }
}

// Load an existing chart's dataset + config so it can be edited in place

async function loadChartForEditing(chartId) {
    try {
        const response = await fetch(editGroupId ? `/group-chart-edit-data/${editGroupId}/${chartId}` : `/get-chart/${chartId}`);
        const data = await response.json();

        if (!data.success) {
            alert('Could not load that chart: ' + (data.error || 'Unknown error'));
            showNoDataState();
            return;
        }

        const chart = data.chart;
        editingChartId = chart.id;
        editBase = chart.version || '';
        currentDataset = chart.dataset;

        showChartBuilder();
        initializeChartBuilder();
        FluxionCalc.load((chart.config || {}).calc_fields);   // before the dropdowns are filled

        // Prefill title
        chartTitle.value = chart.title;

        // Prefill chart type selection
        selectedChartType = chart.chart_type;
        chartTypeButtons.forEach(btn => {
            btn.classList.toggle('active', btn.dataset.type === chart.chart_type);
        });
        updateFormFields();

        // Prefill axis / value / label selects
        const config = chart.config || {};
        if (usesLabelValue(chart.chart_type)) {
            valueSelect.value = config.value_column || '';
            labelSelect.value = config.label_column || '';
        } else {
            xAxisSelect.value = config.x_axis || '';
            const savedYs = (Array.isArray(config.y_axes) && config.y_axes.length) ? config.y_axes : [config.y_axis || (selectedChartType === 'density' ? config.x_axis : '') || ''];
            setYColumns(savedYs);
        }
        colorScheme.value = config.color_scheme || 'default';
        loadWidgetConfig(config);
                FluxionOptionsPanel.load(config.chart_options || {});
        FluxionFilters.load(config.filters || []);

        // Show the edit banner
        if (editBanner && editBannerTitle) {
            editBannerTitle.textContent = chart.title;
            editBanner.style.display = 'flex';
        }

        // Switch Save button into "update" mode
        saveChartBtn.textContent = 'Save changes';
        saveChartBtn.style.display = 'block';
        downloadBtn.style.display = 'block';

        // Render the chart immediately with the loaded settings
        validateSelections();
        const chartData = await prepareChartData();
        createChart(chartData);
        showChartSuccess();

    } catch (error) {
        console.error('Error loading chart for editing:', error);
        alert('Error loading chart: ' + error.message);
        showNoDataState();
    }
}

function showNoDataState() {
    noDataState.style.display = 'block';
    chartBuilder.style.display = 'none';
}

function showChartBuilder() {
    noDataState.style.display = 'none';
    chartBuilder.style.display = 'block';
    document.getElementById('datasetName').textContent = currentDataset.filename;
    if (window.FluxionGuide) FluxionGuide.renderSuggestions(currentDataset);
    document.getElementById('datasetRows').textContent = `${currentDataset.rows.toLocaleString()} rows`;
    document.getElementById('datasetCols').textContent = `${currentDataset.columns} columns`;
}

// ---------- No dataset yet: pick a recent one or upload a new one ----------
const MAX_UPLOAD_BYTES = 16 * 1024 * 1024;

function initializeNoDataActions() {
    const addBtn = document.getElementById('addDatasetBtn');
    const fileInput = document.getElementById('chartFileInput');
    addBtn.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', () => uploadDataset(fileInput));
    document.querySelectorAll('.js-recent-use').forEach(btn => {
        btn.addEventListener('click', () => useRecentDataset(btn));
    });
}

function setNoDataStatus(message, isError) {
    const el = document.getElementById('addDatasetStatus');
    el.textContent = message;
    el.classList.toggle('error', !!isError);
}

// Same steps as the Dashboard "Use" button, but without a page reload
function openDataset(dataset) {
    editingChartId = null;   // a failed edit load must not turn this into an update
    currentDataset = dataset;
    FluxionCalc.load([]);   // new dataset = no fields
    sessionStorage.setItem('currentDataset', JSON.stringify(dataset));
    FluxionOptionsPanel.load({});   // new dataset = fresh customisation
    showChartBuilder();
    initializeChartBuilder();
    applySuggestedChartType();
}

async function useRecentDataset(btn) {
    btn.disabled = true;
    setNoDataStatus('', false);
    try {
        const response = await fetch(`/get-dataset/${btn.dataset.id}`);
        const result = await response.json().catch(() => ({}));
        if (!response.ok || !result.success) {
            throw new Error(result.error || `Server error (${response.status})`);
        }
        openDataset(result.data);
    } catch (error) {
        console.error('Error loading dataset:', error);
        setNoDataStatus('Could not load dataset: ' + error.message, true);
        btn.disabled = false;
    }
}

async function uploadDataset(fileInput) {
    const file = fileInput.files[0];
    if (!file) return;

    const ext = file.name.split('.').pop().toLowerCase();
    if (!['csv', 'xlsx', 'xls'].includes(ext)) {
        setNoDataStatus('Invalid file type. Please upload CSV or Excel files only.', true);
        fileInput.value = '';
        return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
        setNoDataStatus('File size exceeds 16MB limit.', true);
        fileInput.value = '';
        return;
    }

    const addBtn = document.getElementById('addDatasetBtn');
    addBtn.disabled = true;
    setNoDataStatus('Processing your data...', false);

    const formData = new FormData();
    formData.append('file', file);

    try {
        const response = await fetch('/upload', { method: 'POST', body: formData });
        const result = await response.json().catch(() => ({}));
        if (!response.ok || !result.success) {
            throw new Error(result.error || `Server error (${response.status})`);
        }
        setNoDataStatus('', false);
        openDataset(result.data);
    } catch (error) {
        console.error('Upload error:', error);
        setNoDataStatus('Upload failed: ' + error.message, true);
    } finally {
        addBtn.disabled = false;
        fileInput.value = '';
    }
}

function initializeChartBuilder() {
    FluxionCalc.init(currentDataset.column_names, function () { validateSelections(); });
    populateColumnSelects();
    FluxionFilters.init(currentDataset.column_names, function (col) {
        return (editGroupId ? `/group-chart-column-options/${editGroupId}/${editingChartId}` : `/dataset-column-options/${currentDataset.id}`) + '?column=' + encodeURIComponent(col);
    }, function () { validateSelections(); });
    if (builderReady) return;   // listeners already attached (failed edit load), do not double them
    builderReady = true;
    initializeChartTypes();

    updateChartBtn.addEventListener('click', handleUpdateChart);
    // Save button behavior depends on mode: creating new vs. updating existing
    saveChartBtn.addEventListener('click', function() {
        if (editingChartId) {
            handleUpdateExistingChart();
        } else {
            handleSaveChart();
        }
    });
    downloadBtn.addEventListener('click', handleDownloadChart);
    gifBtn.addEventListener('click', () => handleAnimExport('gif', gifBtn));
    videoBtn.addEventListener('click', () => handleAnimExport('video', videoBtn));

    xAxisSelect.addEventListener('change', validateSelections);
    yAxisSelect.addEventListener('change', validateSelections);
    addYBtn.addEventListener('click', () => {
        addYRow('');
        validateSelections();
    });
    valueSelect.addEventListener('change', validateSelections);
    labelSelect.addEventListener('change', validateSelections);

    FluxionOptionsPanel.init({
        getType: () => selectedChartType,
        getScheme: () => colorScheme.value,
        getSeriesNames: getSeriesNames,
        onChange: rerenderPreview
    });
    colorScheme.addEventListener('change', () => {
        FluxionOptionsPanel.refresh();
        rerenderPreview();
    });
}

function populateColumnSelects() {
    const columns = FluxionCalc.columns(currentDataset.column_names);
    clearSelectOptions([xAxisSelect, yAxisSelect, valueSelect, labelSelect]);
    addDefaultOption([xAxisSelect, yAxisSelect, valueSelect, labelSelect]);
    columns.forEach(column => {
        addOptionToSelects([xAxisSelect, yAxisSelect, valueSelect, labelSelect], column, column);
    });
}

function clearSelectOptions(selects) {
    selects.forEach(select => { select.innerHTML = ''; });
}

function addDefaultOption(selects) {
    const defaultOptions = [
        'Select X-Axis column...',
        'Select Y-Axis column...',
        'Select value column...',
        'Select label column...'
    ];
    selects.forEach((select, index) => {
        const option = document.createElement('option');
        option.value = '';
        option.textContent = defaultOptions[index];
        select.appendChild(option);
    });
}

function addOptionToSelects(selects, value, text) {
    selects.forEach(select => {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = text;
        select.appendChild(option);
    });
}

// ---------- Multiple Y columns ----------
const MAX_Y = 10;   // same as MAX_SERIES in datasets/services.py

// ---------- Fixed Y columns (bubble: Y + Size, bullet: Actual + Target, gantt: Start + End ...) ----------
let slotRowsActive = false;

function slotRow(text, value) {
    const row = document.createElement('div');
    row.className = 'y-row';
    const select = document.createElement('select');
    select.className = 'form-select';
    const blank = document.createElement('option');
    blank.value = '';
    blank.textContent = 'Select ' + text + ' column...';
    select.appendChild(blank);
    FluxionCalc.columns(currentDataset.column_names).forEach(column => {
        const option = document.createElement('option');
        option.value = column;
        option.textContent = column;
        select.appendChild(option);
    });
    select.value = value || '';
    select.addEventListener('change', validateSelections);
    row.appendChild(select);
    return row;
}

// Labels + dropdowns for the current type. Called whenever the type changes.
function syncYSlots() {
    const slots = FluxionTypes.slots(selectedChartType);
    const label = document.querySelector('label[for="yAxisSelect"]');
    if (label) label.textContent = FluxionTypes.yLabel(selectedChartType);
    yAxisSelect.options[0].textContent = slots.length ? 'Select ' + slots[0] + ' column...' : 'Select Y-Axis column...';
    if (slots.length > 1) {
        const old = Array.from(extraYRows.querySelectorAll('select')).map(s => s.value);
        extraYRows.innerHTML = '';
        slots.slice(1).forEach((text, i) => extraYRows.appendChild(slotRow(text, old[i])));
        slotRowsActive = true;
    } else if (slotRowsActive) {
        clearExtraYRows();
        slotRowsActive = false;
    }
    refreshAddYButton();
}

// ---------- Widgets (KPI, cards, progress, gauge, sparkline, text) ----------
let widgetBound = false;

function widgetParts() {
    return FluxionTypes.widgetParts(selectedChartType);
}

// Show the settings a widget needs, hide X / Y / Customise where they make no sense
function syncWidgetFields() {
    const parts = widgetParts();
    const box = document.getElementById('widgetFields');
    if (!box) return;
    if (!widgetBound) {
        ['wAgg', 'wBucket', 'wGaugeMin', 'wGaugeMax'].forEach(id => {
            document.getElementById(id).addEventListener('input', validateSelections);
        });
        widgetBound = true;
    }
    box.style.display = parts.length ? 'block' : 'none';
    const show = (id, on) => { document.getElementById(id).style.display = on ? 'block' : 'none'; };
    show('wAggGroup', parts.includes('agg'));
    show('wBucketGroup', parts.includes('bucket'));
    show('wGaugeGroup', parts.includes('gauge'));
    xAxisSelect.closest('.field-group').style.display = (FluxionTypes.noX(selectedChartType) || FluxionTypes.usesLabelValue(selectedChartType)) ? 'none' : 'block';
    if (FluxionTypes.noY(selectedChartType)) yAxisGroup.style.display = 'none';
    const panel = document.getElementById('customisePanel');
    if (panel) panel.style.display = FluxionTypes.noCustomise(selectedChartType) ? 'none' : '';
}

function numberOrNull(id) {
    const v = document.getElementById(id).value;
    return v === '' || !Number.isFinite(Number(v)) ? null : Number(v);
}

// Extra settings saved with the chart (server keeps only what it knows: charts/queries.py widget_config)
function widgetConfig() {
    const parts = widgetParts();
    const cfg = {};
    if (parts.includes('agg')) cfg.agg = document.getElementById('wAgg').value;
    if (parts.includes('bucket')) cfg.bucket = document.getElementById('wBucket').value;
    if (parts.includes('gauge')) {
        if (numberOrNull('wGaugeMin') !== null) cfg.gauge_min = numberOrNull('wGaugeMin');
        if (numberOrNull('wGaugeMax') !== null) cfg.gauge_max = numberOrNull('wGaugeMax');
    }
    return cfg;
}

function widgetValid() {
    const t = selectedChartType;
    const parts = widgetParts();
    const cfg = widgetConfig();
    if (!FluxionTypes.noX(t) && !FluxionTypes.xOptional(t) && xAxisSelect.value === '') return false;
    if (!FluxionTypes.noY(t) && getYColumns().length === 0) return false;
    if (FluxionTypes.slots(t).length && getYColumns().filter(c => c).length < FluxionTypes.slots(t).length) return false;
    if (parts.includes('gauge') && !(Number.isFinite(cfg.gauge_max) && cfg.gauge_max > (cfg.gauge_min || 0))) return false;
    return true;
}

// Edit mode: put the saved settings back into the form
function loadWidgetConfig(cfg) {
    const set = (id, value) => { document.getElementById(id).value = value === undefined || value === null ? '' : value; };
    set('wAgg', cfg.agg || 'sum');
    set('wBucket', cfg.bucket || 'month');
    set('wGaugeMin', cfg.gauge_min === undefined ? 0 : cfg.gauge_min);
    set('wGaugeMax', cfg.gauge_max);
}

// Fill the Y dropdowns from a saved list (edit mode)
function setYColumns(cols) {
    yAxisSelect.value = cols[0] || '';
    if (FluxionTypes.slots(selectedChartType).length > 1) {
        extraYRows.querySelectorAll('select').forEach((s, i) => { s.value = cols[i + 1] || ''; });
    } else {
        clearExtraYRows();
        cols.slice(1).forEach(column => addYRow(column));
    }
}

function supportsMultiY(type) {
        return FluxionTypes.supportsMultiY(type);
}

function updateMultiYVisibility() {
    const show = supportsMultiY(selectedChartType);
    extraYRows.style.display = (show || FluxionTypes.slots(selectedChartType).length > 1) ? 'block' : 'none';
    addYBtn.style.display = show ? 'inline-block' : 'none';
}

function refreshAddYButton() {
    addYBtn.disabled = (1 + extraYRows.children.length) >= MAX_Y;
}

function addYRow(value) {
    if (1 + extraYRows.children.length >= MAX_Y) return;

    const row = document.createElement('div');
    row.className = 'y-row';

    const select = document.createElement('select');
    select.className = 'form-select';
    const blank = document.createElement('option');
    blank.value = '';
    blank.textContent = 'Select Y-Axis column...';
    select.appendChild(blank);
    FluxionCalc.columns(currentDataset.column_names).forEach(column => {
        const option = document.createElement('option');
        option.value = column;
        option.textContent = column;
        select.appendChild(option);
    });
    select.value = value || '';
    select.addEventListener('change', validateSelections);

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'y-row-remove';
    remove.setAttribute('aria-label', 'Remove column');
    remove.textContent = '\u00d7';
    remove.addEventListener('click', () => {
        row.remove();
        refreshAddYButton();
        validateSelections();
    });

    row.appendChild(select);
    row.appendChild(remove);
    extraYRows.appendChild(row);
    refreshAddYButton();
}

function clearExtraYRows() {
    extraYRows.innerHTML = '';
    refreshAddYButton();
}

// Chosen Y columns, no blanks, no duplicates. Only row 1 for types without multi-Y.
function getYColumns() {
    if (FluxionTypes.fields(selectedChartType) === 'x') return [];   // one column only, no Y
    if (FluxionTypes.slots(selectedChartType).length) {   // fixed columns: keep the order, blanks stay blank
        return [yAxisSelect.value].concat(Array.from(extraYRows.querySelectorAll('select')).map(s => s.value));
    }
    const cols = [yAxisSelect.value];
    if (supportsMultiY(selectedChartType)) {
        extraYRows.querySelectorAll('select').forEach(s => cols.push(s.value));
    }
    return cols.filter((c, i) => c !== '' && cols.indexOf(c) === i);
}

function initializeChartTypes() {
    chartTypeButtons.forEach(btn => {
        btn.addEventListener('click', function() {
            chartTypeButtons.forEach(b => b.classList.remove('active'));
            this.classList.add('active');
            selectedChartType = this.dataset.type;
            updateFormFields();
            validateSelections();
        });
    });
}

function updateFormFields() {
    if (usesLabelValue(selectedChartType)) {
        yAxisGroup.style.display = 'none';
        valueGroup.style.display = 'block';
        labelGroup.style.display = 'block';
    } else {
        yAxisGroup.style.display = FluxionTypes.fields(selectedChartType) === 'x' ? 'none' : 'block';
        valueGroup.style.display = 'none';
        labelGroup.style.display = 'none';
    }
    document.querySelector('label[for="xAxisSelect"]').textContent = FluxionTypes.xLabel(selectedChartType);
    syncYSlots();
    updateMultiYVisibility();
    syncWidgetFields();
    if (window.FluxionGuide) FluxionGuide.showGuide(selectedChartType);
}

function validateSelections() {
    let isValid = false;
    if (FluxionTypes.isWidget(selectedChartType)) {
        isValid = widgetValid();
    } else if (usesLabelValue(selectedChartType)) {
        isValid = valueSelect.value !== '' && labelSelect.value !== '';
    } else if (FluxionTypes.fields(selectedChartType) === 'x') {
        isValid = xAxisSelect.value !== '';
    } else {
        const ys = getYColumns();
        isValid = (FluxionTypes.noX(selectedChartType) || xAxisSelect.value !== '') && ys.length > 0 && ys.every(c => c !== '') && new Set(ys).size === ys.length;
    }
    FluxionOptionsPanel.refresh();
    updateChartBtn.disabled = !isValid;
    if (!isValid) {
        updateChartBtn.textContent = 'Pick columns first';
        updateChartBtn.style.opacity = '0.6';
    } else {
        updateChartBtn.textContent = 'Update preview';
        updateChartBtn.style.opacity = '1';
    }
    return isValid;
}

async function handleUpdateChart() {
    if (!validateSelections()) {
        alert('Please select the required data columns');
        return;
    }
    showChartLoading();
    try {
        const chartData = await prepareChartData();
        createChart(chartData);
        showChartSuccess();
    } catch (error) {
        console.error('Error building chart:', error);
        showChartError(error.message);
    }
}

function showChartError(message) {
    chartCanvas.style.display = 'none';
    noChartState.style.display = 'block';
    noChartState.innerHTML = '<h4>Could not build chart</h4><p></p>';
    noChartState.querySelector('p').textContent = message;
}

function showChartLoading() {
    chartCanvas.style.display = 'none';
    noChartState.style.display = 'block';
    noChartState.innerHTML = `
        <div class="loading-chart">
            <div class="loading-spinner"></div>
            <p>Creating your chart...</p>
        </div>
    `;
}

function showChartSuccess() {
    noChartState.style.display = 'none';
    chartCanvas.style.display = 'block';
    chartCanvas.classList.add('visible');
    saveChartBtn.style.display = 'block';
    downloadBtn.style.display = 'block';
}

// Same rules as charts/queries.py, so builder and saved chart match.
function buildQuerySpec() {
    const spec = buildQuerySpecCore();
    const o = (window.FluxionOptionsPanel && FluxionOptionsPanel.get()) || {};
    if (spec.chart_type) {   // the server builds the query: send the Customise options too (row range)
        spec.config.chart_options = o;
        spec.config.filters = FluxionFilters.get();
    } else {
        if (o.row_from) spec.row_from = o.row_from;
        if (o.row_to) spec.row_to = o.row_to;
        if (o.forecast && (selectedChartType === 'line' || selectedChartType === 'area')) spec.forecast = o.forecast;
        const filters = FluxionFilters.get();
        if (filters.length) spec.filters = filters;
    }
    const calc = FluxionCalc.get();
    if (calc.length) {
        if (spec.chart_type) spec.config.calc_fields = calc;
        else spec.calc = calc;
    }
    return spec;
}

function buildQuerySpecCore() {
    if (FluxionTypes.serverSpec(selectedChartType)) {   // server builds the query (charts/queries.py): one source of truth
        return { chart_type: selectedChartType, config: Object.assign({ x_axis: xAxisSelect.value, y_axes: getYColumns() }, widgetConfig()) };
    }
    if (usesLabelValue(selectedChartType)) {
        return { x: labelSelect.value, series: [{ column: valueSelect.value, agg: 'sum' }], sort: 'none' };
    }
    if (selectedChartType === 'histogram') {
        return { x: xAxisSelect.value, histogram: true };
    }
    if (selectedChartType === 'scatter') {
        return { x: xAxisSelect.value, series: [{ column: getYColumns()[0] }], raw: true };
    }
    return { x: xAxisSelect.value, series: getYColumns().map(column => ({ column: column, agg: 'sum' })), sort: 'none' };
}

async function fetchChartData() {
    lastRowKey = rowKey();
    const response = await fetch(editGroupId ? `/group-chart-query/${editGroupId}/${editingChartId}` : `/dataset-data/${currentDataset.id}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildQuerySpec())
    });
    let result = {};
    try {
        result = await response.json();
    } catch (e) {
        // non-JSON reply (server error page)
    }
    if (!response.ok || !result.success) {
        throw new Error(result.error || `Server error (${response.status})`);
    }
    return result;
}

// Returns the raw server result; FluxionChart (chart_render.js) turns it into a chart.
async function prepareChartData() {
    return await fetchChartData();
}

// One name per colour picker in the Customise panel
function getSeriesNames() {
    if (FluxionTypes.fields(selectedChartType) === 'x') return [xAxisSelect.value || 'Value'];
    const ys = getYColumns();
    if (!ys.length) return ['Series 1'];
    return FluxionTypes.seriesNames(selectedChartType, ys);
}

// Re-draw with the last server result (no refetch), e.g. after a Customise change
function rerenderPreview() {
    if (lastResult && currentChart) {
        if (rowKey() !== lastRowKey) handleUpdateChart();   // row range changed: ask the server again
        else {
            createChart(lastResult);
            showChartSuccess();   // Chart.js puts back the old hidden style when it redraws
        }
    }
}

// only the owner of the file can save its forecast (not a group editor)
function updateForecastButton(result) {
    const button = document.getElementById('saveForecastBtn');
    const on = !editGroupId && currentDataset && result.meta && result.meta.forecast;
    button.style.display = on ? '' : 'none';
    button.disabled = false;
    button.textContent = 'Save forecast as dataset';
}

async function saveForecast() {
    const button = document.getElementById('saveForecastBtn');
    button.disabled = true;
    button.textContent = 'Saving...';
    try {
        const response = await fetch(`/dataset-forecast/${currentDataset.id}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ spec: buildQuerySpec(), name: `${chartTitle.value || defaultTitle()} forecast` })
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok || !result.success) throw new Error(result.error || `Server error (${response.status})`);
        button.textContent = 'Saved to your datasets';
    } catch (error) {
        button.disabled = false;
        button.textContent = 'Save forecast as dataset';
        alert(error.message);
    }
}
document.getElementById('saveForecastBtn').addEventListener('click', saveForecast);

function createChart(result) {
    lastResult = result;
    updateForecastButton(result);
    if (currentChart) {
        currentChart.destroy();
    }
    const title = chartTitle.value || defaultTitle();
    const config = FluxionChart.buildConfig(result, selectedChartType, colorScheme.value, {
        chartTitle: title,
        options: FluxionOptionsPanel.get(),
        maintainAspectRatio: false
    });
    currentChart = new Chart(chartCanvas.getContext('2d'), config);
}

// Save as a brand new chart (normal, non-edit flow)
function handleSaveChart() {
    if (!currentChart) {
        alert('Please create a chart first');
        return;
    }
    if (!currentDataset || !currentDataset.id) {
        alert('No dataset loaded. Please go back to dashboard and upload a file first.');
        return;
    }

    const chartConfig = buildChartConfigPayload();

    saveChartBtn.disabled = true;
    saveChartBtn.textContent = 'Saving...';

    fetch('/save-chart', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(chartConfig)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            sendThumb('/chart-thumb-save/' + data.chart_id);
            alert('Chart saved successfully!\n\nYou can view it in "My Charts" page.');
            const goToCharts = confirm('Would you like to go to My Charts page now?');
            if (goToCharts) {
                window.location.href = '/charts';
            }
        } else {
            alert('Error saving chart: ' + (data.error || 'Unknown error'));
        }
    })
    .catch(error => {
        console.error('Error saving chart:', error);
        alert('Error saving chart: ' + error.message);
    })
    .finally(() => {
        saveChartBtn.disabled = false;
        saveChartBtn.textContent = editingChartId ? 'Save changes' : 'Save chart';
    });
}

// Update the existing chart in place (edit flow) -- PUT, not POST, no dataset_id change needed
function handleUpdateExistingChart(force) {
    forceSave = force === true;
    if (!currentChart) {
        alert('Please build the chart first');
        return;
    }

    const chartConfig = buildChartConfigPayload();

    saveChartBtn.disabled = true;
    saveChartBtn.textContent = 'Saving...';

    fetch(editGroupId ? `/group-chart-update/${editGroupId}/${editingChartId}` : `/update-chart/${editingChartId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(chartConfig)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            sendThumb(editGroupId ? `/group-chart-thumb-save/${editGroupId}/${editingChartId}` : `/chart-thumb-save/${editingChartId}`).then(function () {
                window.location.href = editGroupId ? `/group/${editGroupId}` : '/charts';
            });
        } else {
            if (data.conflict && confirm(data.error + '\n\nSave anyway and overwrite their changes? You can bring theirs back from History.')) { handleUpdateExistingChart(true); return; }
            alert('Error updating chart: ' + (data.error || 'Unknown error'));
            saveChartBtn.disabled = false;
            saveChartBtn.textContent = 'Save changes';
        }
    })
    .catch(error => {
        console.error('Error updating chart:', error);
        alert('Error updating chart: ' + error.message);
        saveChartBtn.disabled = false;
        saveChartBtn.textContent = 'Save changes';
    });
}

function buildChartConfigPayload() {
    const chartConfig = {
        title: chartTitle.value || defaultTitle(),
        chart_type: selectedChartType,
        dataset_id: currentDataset.id,
        color_scheme: colorScheme.value,
        chart_options: FluxionOptionsPanel.get(),
        filters: FluxionFilters.get(),
        calc_fields: FluxionCalc.get(),
    };

    if (usesLabelValue(selectedChartType)) {
        chartConfig.value_column = valueSelect.value;
        chartConfig.label_column = labelSelect.value;
    } else {
        const yColumns = getYColumns();
        chartConfig.x_axis = xAxisSelect.value;
        chartConfig.y_axes = yColumns;
        chartConfig.y_axis = yColumns[0] || '';
    }

    Object.assign(chartConfig, widgetConfig());
    chartConfig.base_version = editBase;
    chartConfig.force = forceSave;
    return chartConfig;
}

// Small preview picture of the chart, saved next to it. My Charts, Boards and the group page show it.
// Never blocks saving: any problem (blank chart, no canvas support, network) just skips the picture.
function sendThumb(url) {
    try {
        if (!chartCanvas || !chartCanvas.width || !chartCanvas.height) return Promise.resolve();
        let image = '';
        // 320 x 200 first. A very busy chart (thousands of dots) makes a big PNG, so retry smaller before giving up.
        const sizes = [320, 240, 160];
        for (let s = 0; s < sizes.length && !image; s++) {
            const width = sizes[s];
            const height = width * 5 / 8;
            const out = document.createElement('canvas');
            out.width = width;
            out.height = height;
            const ctx = out.getContext('2d');
            ctx.fillStyle = '#FFFFFF';
            ctx.fillRect(0, 0, width, height);
            const k = Math.min((width - 8) / chartCanvas.width, (height - 8) / chartCanvas.height);
            const w = chartCanvas.width * k;
            const h = chartCanvas.height * k;
            ctx.drawImage(chartCanvas, (width - w) / 2, (height - h) / 2, w, h);
            if (s === 0) {
                // a chart that has not painted yet is all white: do not replace a good picture with it
                const px = ctx.getImageData(0, 0, width, height).data;
                let ink = 0;
                for (let i = 0; i < px.length; i += 64) {
                    if (px[i] < 245 || px[i + 1] < 245 || px[i + 2] < 245) ink++;
                }
                if (ink < 12) return Promise.resolve();
            }
            const data = out.toDataURL('image/png');
            if (data.length <= 199000) image = data;   // the server refuses more than about 150 KB of PNG
        }
        if (!image) return Promise.resolve();
        const meta = document.querySelector('meta[name="csrf-token"]');
        return fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': meta ? meta.content : '' },
            body: JSON.stringify({ image: image }),
            keepalive: image.length < 60000
        }).catch(function () { /* the picture is optional */ });
    } catch (e) {
        return Promise.resolve();
    }
}

function handleDownloadChart() {
    if (!currentChart) {
        alert('Please create a chart first');
        return;
    }
    const link = document.createElement('a');
    link.download = `${chartTitle.value || 'chart'}.png`;
    link.href = chartCanvas.toDataURL();
    link.click();
}

// Animated export: replays the entrance off-screen and saves a GIF or a video
function handleAnimExport(kind, btn) {
    if (!lastResult || !currentChart) {
        alert('Please create a chart first');
        return;
    }
    if (!window.FluxionAnim) {
        alert('Animated export did not load. Hard refresh the page (Ctrl+Shift+R).');
        return;
    }
    const title = chartTitle.value || defaultTitle();
    const type = selectedChartType;
    const scheme = colorScheme.value;
    const result = lastResult;
    const label = btn.textContent;
    gifBtn.disabled = true;
    videoBtn.disabled = true;
    const restore = function () {
        btn.textContent = label;
        gifBtn.disabled = false;
        videoBtn.disabled = false;
    };
    FluxionAnim.run(kind, {
        width: chartCanvas.clientWidth,
        height: chartCanvas.clientHeight,
        name: title,
        make: function () {
            const o = FluxionOptionsPanel.get();
            if (o.animate === false) delete o.animate;   // always move in the export
            return FluxionChart.buildConfig(result, type, scheme, { chartTitle: title, options: o, maintainAspectRatio: false });
        }
    }, {
        onStatus: function (t) { btn.textContent = t; },
        onDone: restore,
        onError: function (m) { restore(); alert(m); }
    });
}

window.addEventListener('beforeunload', function() {
    if (currentChart) {
        currentChart.destroy();
    }
});
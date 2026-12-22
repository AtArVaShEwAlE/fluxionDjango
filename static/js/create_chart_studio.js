// Create Chart on the studio shell. Glue only: create_chart.js keeps all chart logic.
//  1. Bar buttons (Update preview / Save chart) show only while the builder is open.
//  2. The chart type grid folds to one row after the person picks a type.
(function () {
    const builder = document.getElementById('chartBuilder');
    const actions = document.getElementById('ccActions');
    const section = document.getElementById('typeSection');
    const toggle = document.getElementById('typeToggle');
    const current = document.getElementById('typeCurrent');
    const action = document.getElementById('typeAction');
    const banner = document.getElementById('editBanner');
    if (!builder || !section || !toggle || !current || !action) return;

    // ---- 1. bar buttons ----
    function syncActions() {
        if (actions) actions.hidden = builder.style.display === 'none';
    }
    syncActions();
    new MutationObserver(syncActions).observe(builder, { attributes: true, attributeFilter: ['style'] });

    // ---- 2. chart type row ----
    function activeButton() {
        return section.querySelector('.chart-type-btn.active');
    }

    function activeType() {
        const b = activeButton();
        return b ? b.dataset.type : '';
    }

    function showName() {
        const b = activeButton();
        const label = b && b.querySelector('span');
        const name = label ? label.textContent.trim() : 'None';
        if (current.textContent !== name) current.textContent = name;
    }

    function setCollapsed(on) {
        section.classList.toggle('is-collapsed', on);
        toggle.setAttribute('aria-expanded', on ? 'false' : 'true');
        const text = on ? 'Change' : 'Hide';
        if (action.textContent !== text) action.textContent = text;
    }

    let lastType = activeType();
    let lastIntent = 0;
    showName();

    toggle.addEventListener('click', function () {
        setCollapsed(!section.classList.contains('is-collapsed'));
    });

    // A click on a type button or a suggestion chip = the person chose. Remember it.
    document.addEventListener('click', function (event) {
        if (event.target.closest && event.target.closest('.chart-type-btn, .suggest-chip')) {
            lastIntent = Date.now();
        }
    }, true);

    // create_chart.js sets the "active" class itself. Watch it.
    new MutationObserver(function (records) {
        // ignore our own writes inside the header row (would loop)
        const outside = records.some(function (r) { return !r.target.closest || !r.target.closest('.type-head'); });
        if (!outside) return;
        showName();
        const type = activeType();
        if (type && type !== lastType) {
            lastType = type;
            const chosen = Date.now() - lastIntent < 800;
            lastIntent = 0;   // one pick = one fold
            if (chosen) setCollapsed(true);
        }
    }).observe(section, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });

    // Picking the same type again also folds the row
    section.addEventListener('click', function (event) {
        if (event.target.closest('.chart-type-btn')) setCollapsed(true);
    });

    // Editing a saved chart: the type is known, start folded
    if (banner) {
        new MutationObserver(function () {
            if (banner.style.display !== 'none') setCollapsed(true);
        }).observe(banner, { attributes: true, attributeFilter: ['style'] });
    }
})();

// Change file: forget the remembered dataset and open the picker again
(function () {
    const btn = document.getElementById('changeFileBtn');
    if (!btn) return;
    // A saved chart keeps its dataset, so no button in edit mode
    if (new URLSearchParams(window.location.search).has('edit')) {
        btn.hidden = true;
    }
    btn.addEventListener('click', function () {
        sessionStorage.removeItem('currentDataset');
        window.location.assign(window.location.pathname);
    });
})();
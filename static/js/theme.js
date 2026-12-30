(function () {
    const button = document.getElementById('themeToggle');
    if (!button) return;
    const root = document.documentElement;
    function label() {
        const dark = root.dataset.theme === 'dark';
        button.setAttribute('aria-label', dark ? 'Use light mode' : 'Use dark mode');
        button.title = button.getAttribute('aria-label');
    }
    button.addEventListener('click', function () {
        root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
        try { localStorage.setItem('fxTheme', root.dataset.theme); } catch (e) { /* storage blocked */ }
        label();
    });
    label();
})();

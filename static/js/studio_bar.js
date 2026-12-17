// Studio bar: page menu (logo click). Open / close, outside click, Esc, arrow keys.
// The user menu on the right is handled by navbar.js (same ids as the main navbar).
(function () {
    const root = document.getElementById('sbPages');
    const brand = document.getElementById('sbBrand');
    const menu = document.getElementById('sbMenu');
    if (!root || !brand || !menu) return;

    function items() {
        return Array.from(menu.querySelectorAll('.sb-item'));
    }

    function isOpen() {
        return root.classList.contains('open');
    }

    function open(focusFirst) {
        root.classList.add('open');
        brand.setAttribute('aria-expanded', 'true');
        if (focusFirst) {
            const list = items();
            const current = menu.querySelector('.sb-item.active') || list[0];
            if (current) current.focus();
        }
    }

    function close(returnFocus) {
        root.classList.remove('open');
        brand.setAttribute('aria-expanded', 'false');
        if (returnFocus) brand.focus();
    }

    brand.addEventListener('click', function () {
        if (isOpen()) close(false);
        else open(false);
    });

    // click anywhere outside closes
    document.addEventListener('click', function (event) {
        if (isOpen() && !root.contains(event.target)) close(false);
    });

    root.addEventListener('keydown', function (event) {
        const list = items();
        const index = list.indexOf(document.activeElement);

        if (event.key === 'Escape' && isOpen()) {
            event.preventDefault();
            close(true);
        } else if (event.key === 'ArrowDown') {
            event.preventDefault();
            if (!isOpen()) open(true);
            else if (list.length) list[(index + 1) % list.length].focus();
        } else if (event.key === 'ArrowUp' && isOpen()) {
            event.preventDefault();
            if (list.length) list[(index <= 0 ? list.length : index) - 1].focus();
        } else if (event.key === 'Home' && isOpen() && list.length) {
            event.preventDefault();
            list[0].focus();
        } else if (event.key === 'End' && isOpen() && list.length) {
            event.preventDefault();
            list[list.length - 1].focus();
        }
    });

    // tabbing out of the menu closes it
    root.addEventListener('focusout', function (event) {
        if (isOpen() && event.relatedTarget && !root.contains(event.relatedTarget)) close(false);
    });
})();
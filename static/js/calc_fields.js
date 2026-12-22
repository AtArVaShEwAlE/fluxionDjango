// Calculated fields: the person picks an operation and values. No formula text.
// Server rules: charts/calc.py. create_chart.js uses get(), load() and columns().
(function () {
    var MAX = 5;
    var OPS = {
        add: ['Add (+)', ['cn', 'cn']], sub: ['Subtract (-)', ['cn', 'cn']],
        mul: ['Multiply (x)', ['cn', 'cn']], div: ['Divide (/)', ['cn', 'cn']],
        round: ['Round', ['c', 'n']], abs: ['Absolute value', ['c']],
        if: ['If ... then ... else', ['c', 'cnt', 'cnt', 'cnt']],
        upper: ['UPPER CASE', ['c']], lower: ['lower case', ['c']], length: ['Text length', ['c']],
        left: ['First characters', ['c', 'n']], concat: ['Join text', ['ct', 'ct']],
        year: ['Year of date', ['c']], month: ['Month of date', ['c']],
        day: ['Day of date', ['c']], weekday: ['Weekday of date', ['c']]
    };
    var LABELS = { if: ['If', 'compare with', 'then', 'else'], round: ['Value', 'Decimals'], left: ['Text', 'How many'] };
    var COMPARE = { eq: '=', ne: 'not =', gt: '>', ge: '>=', lt: '<', le: '<=' };

    var fields = [];
    var base = [];
    var onChange = function () {};
    var box = document.getElementById('calcFields');

    function el(tag, cls, text) {
        var e = document.createElement(tag);
        if (cls) e.className = cls;
        if (text) e.textContent = text;
        return e;
    }
    function option(select, value, text) {
        var o = el('option', '', text);
        o.value = value;
        select.appendChild(o);
        return o;
    }
    function button(text, click) {
        var b = el('button', 'btn btn-secondary btn-sm', text);
        b.type = 'button';
        b.addEventListener('click', click);
        return b;
    }
    function names() { return fields.map(function (f) { return f.name; }); }
    function columns(list) { base = list || []; return base.concat(names()); }

    function uses(node, name) {
        return node.col === name || (node.args || []).some(function (a) { return uses(a, name); });
    }

    // Put calculated names into every column dropdown, keep the current choice
    function syncSelects() {
        var selects = Array.from(document.querySelectorAll('#xAxisSelect, #yAxisSelect, #valueSelect, #labelSelect, #extraYRows select'));
        selects.forEach(function (s) {
            var old = s.value;
            Array.from(s.options).forEach(function (o) {
                if (o.value && base.indexOf(o.value) === -1) o.remove();
            });
            names().forEach(function (n) { option(s, n, n); });
            s.value = old;
            if (s.selectedIndex < 0) s.value = '';
        });
    }

    function changed() {
        syncSelects();
        render();
        onChange();
    }

    // One value slot: column, number or text. kinds = letters from "cnt"
    function slot(label, kinds) {
        var wrap = el('div', 'calc-slot');
        wrap.appendChild(el('label', '', label));
        var pick = null;
        var input = el('input', 'form-input');
        input.type = kinds === 'n' ? 'number' : 'text';
        input.maxLength = 200;
        if (kinds !== 'n') {
            pick = el('select', 'form-select');
            option(pick, '', 'Select...');
            base.concat(names()).forEach(function (c) { option(pick, 'c:' + c, c); });
            if (kinds.indexOf('n') > -1) option(pick, 'num', 'Type a number');
            if (kinds.indexOf('t') > -1) option(pick, 'text', 'Type a text');
            input.hidden = true;
            pick.addEventListener('change', function () {
                input.hidden = pick.value !== 'num' && pick.value !== 'text';
                input.type = pick.value === 'num' ? 'number' : 'text';
                input.value = '';
            });
            wrap.appendChild(pick);
        }
        wrap.appendChild(input);
        wrap.read = function () {
            var mode = pick ? pick.value : 'num';
            if (mode.indexOf('c:') === 0) return { col: mode.slice(2) };
            if (mode === 'num') return input.value === '' ? null : { num: Number(input.value) };
            if (mode === 'text') return { text: input.value };
            return null;
        };
        return wrap;
    }

    function form() {
        var f = el('div', 'calc-form');
        var name = el('input', 'form-input');
        name.placeholder = 'Field name, e.g. profit';
        name.maxLength = 40;
        var op = el('select', 'form-select');
        Object.keys(OPS).forEach(function (k) { option(op, k, OPS[k][0]); });
        var cmp = el('select', 'form-select');
        Object.keys(COMPARE).forEach(function (k) { option(cmp, k, COMPARE[k]); });
        var slotBox = el('div');
        var error = el('p', 'calc-error');
        error.setAttribute('role', 'alert');
        var slots = [];

        function draw() {
            slotBox.textContent = '';
            slots = OPS[op.value][1].map(function (kinds, i) {
                var s = slot((LABELS[op.value] || [])[i] || 'Value ' + (i + 1), kinds);
                slotBox.appendChild(s);
                if (op.value === 'if' && i === 0) slotBox.appendChild(cmp);
                return s;
            });
        }
        op.addEventListener('change', draw);
        draw();

        var save = button('Add this field', function () {
            var n = name.value.trim();
            var taken = base.concat(names()).some(function (c) { return c.toLowerCase() === n.toLowerCase(); });
            var args = slots.map(function (s) { return s.read(); });
            if (!n) error.textContent = 'Type a field name.';
            else if (taken) error.textContent = 'This name is already a column.';
            else if (args.indexOf(null) > -1) error.textContent = 'Fill in all values.';
            else {
                var field = { name: n, op: op.value, args: args };
                if (op.value === 'if') field.cmp = cmp.value;
                fields.push(field);
                changed();
            }
        });
        [name, op, slotBox, save, error].forEach(function (e) { f.appendChild(e); });
        return f;
    }

    function render() {
        if (!box) return;
        box.textContent = '';
        box.appendChild(el('label', '', 'Calculated fields (optional)'));
        fields.forEach(function (field, i) {
            var row = el('div', 'y-row');
            row.appendChild(el('span', '', field.name + ' (' + OPS[field.op][0] + ')'));
            var remove = button('Remove', function () {
                if (fields.some(function (other) { return uses(other, field.name); })) {
                    remove.textContent = 'Used by another field';
                    return;
                }
                fields.splice(i, 1);
                changed();
            });
            row.appendChild(remove);
            box.appendChild(row);
        });
        if (fields.length >= MAX) return;
        var add = button('Add field', function () {
            add.hidden = true;
            box.appendChild(form());
        });
        box.appendChild(add);
    }

    window.FluxionCalc = {
        init: function (list, callback) { base = list || []; onChange = callback; render(); },
        load: function (list) {
            fields = (Array.isArray(list) ? list : []).filter(function (f) { return f && OPS[f.op]; });
            syncSelects();
            render();
        },
        get: function () { return fields.slice(); },
        columns: columns
    };
})();
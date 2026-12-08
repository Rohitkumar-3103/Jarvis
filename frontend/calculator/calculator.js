// ==========================================================================
// J.A.R.V.I.S. // Quantum Calculator Engine
// Modes: Basic, Scientific, Tip & Split, Loan / EMI + Persistent History
// ==========================================================================

const HISTORY_KEY = 'jarvis_calc_history';
let currentMode = 'basic';
let expression = '';
let angleMode = 'DEG'; // 'DEG' or 'RAD'
let historyItems = [];

const exprEl = document.getElementById('expr-display');
const resultEl = document.getElementById('result-display');
const sciGrid = document.getElementById('sci-grid');
const angleToggle = document.getElementById('angle-toggle');
const modeBadge = document.getElementById('mode-badge');
const historyListEl = document.getElementById('history-list');

// --- History Persistence ---
function loadHistory() {
    try {
        const raw = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
        if (Array.isArray(raw)) historyItems = raw;
    } catch (_) {
        historyItems = [];
    }
    renderHistory();
}

function saveHistory() {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(historyItems.slice(0, 50)));
}

function addHistory(mode, expr, result) {
    historyItems.unshift({
        id: Date.now() + Math.random().toString(36).slice(2, 6),
        mode: mode.toUpperCase(),
        expr: String(expr),
        result: String(result),
        time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    });
    saveHistory();
    renderHistory();
}

function deleteHistoryItem(id) {
    historyItems = historyItems.filter(item => item.id !== id);
    saveHistory();
    renderHistory();
}

function clearAllHistory() {
    historyItems = [];
    saveHistory();
    renderHistory();
}

function renderHistory() {
    if (!historyListEl) return;
    if (historyItems.length === 0) {
        historyListEl.innerHTML = '<div class="history-empty">No calculations recorded yet.</div>';
        return;
    }
    historyListEl.innerHTML = '';
    historyItems.forEach(item => {
        const row = document.createElement('div');
        row.className = 'history-item';
        row.title = 'Click to load result';
        row.innerHTML = `
            <div class="history-item-body">
                <div class="history-meta">
                    <span class="history-tag">${item.mode}</span>
                    <span>${item.time}</span>
                </div>
                <div class="history-expr">${item.expr}</div>
                <div class="history-res">= ${item.result}</div>
            </div>
            <button type="button" class="history-del-btn" title="Delete entry">
                <i class="fa-solid fa-xmark"></i>
            </button>
        `;
        row.querySelector('.history-del-btn').addEventListener('click', (e) => {
            e.stopPropagation();
            deleteHistoryItem(item.id);
        });
        row.addEventListener('click', () => {
            if (item.mode === 'BASIC' || item.mode === 'SCIENTIFIC') {
                switchMode(item.mode.toLowerCase());
                expression = item.result.replace(/,/g, '');
                updateDisplay(expression);
            }
        });
        historyListEl.appendChild(row);
    });
}

document.getElementById('clear-history-btn')?.addEventListener('click', clearAllHistory);

// --- Mode Switching ---
function switchMode(mode) {
    currentMode = mode;
    document.querySelectorAll('.calc-tab').forEach(tab => {
        tab.classList.toggle('active', tab.dataset.mode === mode);
    });

    const keypadSection = document.getElementById('keypad-section');
    const tipSection = document.getElementById('tip-section');
    const loanSection = document.getElementById('loan-section');
    const currencySection = document.getElementById('currency-section');

    keypadSection.classList.remove('active');
    tipSection.classList.remove('active');
    loanSection.classList.remove('active');
    currencySection?.classList.remove('active');

    if (mode === 'basic' || mode === 'scientific') {
        keypadSection.classList.add('active');
        const isSci = mode === 'scientific';
        keypadSection.classList.toggle('sci-active', isSci);
        sciGrid.classList.toggle('hidden', !isSci);
        angleToggle.classList.toggle('hidden', !isSci);
        modeBadge.textContent = isSci ? 'SCIENTIFIC' : 'BASIC';
    } else if (mode === 'tip') {
        tipSection.classList.add('active');
        calculateTip();
    } else if (mode === 'loan') {
        loanSection.classList.add('active');
        calculateLoan();
    } else if (mode === 'currency') {
        currencySection?.classList.add('active');
        calculateCurrency();
    }
}

document.querySelectorAll('.calc-tab').forEach(tab => {
    tab.addEventListener('click', () => switchMode(tab.dataset.mode));
});

angleToggle?.addEventListener('click', () => {
    angleMode = angleMode === 'DEG' ? 'RAD' : 'DEG';
    angleToggle.textContent = angleMode;
});

// --- Math Evaluator ---
function factorial(n) {
    if (n < 0 || !Number.isInteger(n)) return NaN;
    if (n > 170) return Infinity;
    let res = 1;
    for (let i = 2; i <= n; i++) res *= i;
    return res;
}

function evaluateExpression(raw) {
    if (!raw.trim()) return 0;
    const toRad = angleMode === 'DEG' ? '* (Math.PI / 180)' : '';
    let sanitized = raw
        .replace(/×/g, '*')
        .replace(/÷/g, '/')
        .replace(/−/g, '-')
        .replace(/π/g, 'Math.PI')
        .replace(/\be\b/g, 'Math.E')
        .replace(/\^/g, '**')
        .replace(/sqrt\(/g, 'Math.sqrt(')
        .replace(/abs\(/g, 'Math.abs(')
        .replace(/log\(/g, 'Math.log10(')
        .replace(/ln\(/g, 'Math.log(')
        .replace(/sin\(([^()]+)\)/g, (_, inner) => `Math.sin((${inner})${toRad})`)
        .replace(/cos\(([^()]+)\)/g, (_, inner) => `Math.cos((${inner})${toRad})`)
        .replace(/tan\(([^()]+)\)/g, (_, inner) => `Math.tan((${inner})${toRad})`);

    // Auto-close unmatched parentheses
    const openCount = (sanitized.match(/\(/g) || []).length;
    const closeCount = (sanitized.match(/\)/g) || []).length;
    if (openCount > closeCount) {
        sanitized += ')'.repeat(openCount - closeCount);
    }

    const fn = new Function(`"use strict"; return (${sanitized});`);
    const val = fn();
    if (typeof val !== 'number' || Number.isNaN(val)) throw new Error('Invalid');
    return Math.round(val * 1e10) / 1e10;
}

function updateDisplay(previewVal = null) {
    exprEl.textContent = expression;
    if (previewVal !== null) {
        resultEl.textContent = previewVal;
        return;
    }
    if (!expression) {
        resultEl.textContent = '0';
        return;
    }
    try {
        const res = evaluateExpression(expression);
        if (Number.isFinite(res)) resultEl.textContent = res;
    } catch (_) {
        // Keep current result while typing incomplete expressions
    }
}

function handleKeypadAction(val, fnName, act) {
    if (val !== undefined) {
        expression += val;
        updateDisplay();
        return;
    }
    if (fnName !== undefined) {
        expression += fnName;
        updateDisplay();
        return;
    }
    if (act === 'clear') {
        expression = '';
        updateDisplay('0');
    } else if (act === 'backspace') {
        expression = expression.slice(0, -1);
        updateDisplay(expression ? null : '0');
    } else if (act === 'negate') {
        if (expression.startsWith('-')) expression = expression.slice(1);
        else if (expression) expression = '-' + expression;
        updateDisplay();
    } else if (act === 'sq') {
        if (expression) {
            expression = `(${expression})^2`;
            updateDisplay();
        }
    } else if (act === 'inv') {
        if (expression) {
            expression = `1/(${expression})`;
            updateDisplay();
        }
    } else if (act === 'fact') {
        try {
            const n = evaluateExpression(expression);
            const f = factorial(n);
            if (!Number.isFinite(f)) throw new Error('Invalid');
            addHistory(currentMode, `${n}!`, f);
            expression = String(f);
            updateDisplay(f);
        } catch (_) {
            resultEl.textContent = 'Error';
        }
    } else if (act === 'equals') {
        if (!expression) return;
        try {
            const res = evaluateExpression(expression);
            addHistory(currentMode, expression, res);
            expression = String(res);
            updateDisplay(res);
        } catch (_) {
            resultEl.textContent = 'Error';
        }
    }
}

document.querySelectorAll('.key').forEach(btn => {
    btn.addEventListener('click', () => {
        handleKeypadAction(btn.dataset.val, btn.dataset.fn, btn.dataset.act);
    });
});

function flashKey(val, act) {
    const selector = val !== undefined ? `.key[data-val="${CSS.escape(val)}"]` : `.key[data-act="${CSS.escape(act)}"]`;
    const btn = document.querySelector(selector);
    if (!btn) return;
    btn.classList.add('active-keyboard');
    setTimeout(() => btn.classList.remove('active-keyboard'), 140);
}

document.addEventListener('keydown', (e) => {
    if (currentMode !== 'basic' && currentMode !== 'scientific') return;
    if (/^[0-9+\-*/().%^]$/.test(e.key)) {
        flashKey(e.key, undefined);
        handleKeypadAction(e.key, undefined, undefined);
    } else if (e.key === 'Enter' || e.key === '=') {
        e.preventDefault();
        flashKey(undefined, 'equals');
        handleKeypadAction(undefined, undefined, 'equals');
    } else if (e.key === 'Backspace') {
        flashKey(undefined, 'backspace');
        handleKeypadAction(undefined, undefined, 'backspace');
    } else if (e.key === 'Escape') {
        flashKey(undefined, 'clear');
        handleKeypadAction(undefined, undefined, 'clear');
    }
});

// --- Tip Calculator ---
const tipBillInput = document.getElementById('tip-bill');
const tipCustomInput = document.getElementById('tip-custom');
const tipPeopleInput = document.getElementById('tip-people');
const tipPctLabel = document.getElementById('tip-pct-label');

function calculateTip() {
    const bill = Math.max(0, parseFloat(tipBillInput.value) || 0);
    const pct = Math.max(0, parseFloat(tipCustomInput.value) || 0);
    const people = Math.max(1, parseInt(tipPeopleInput.value, 10) || 1);

    tipPctLabel.textContent = pct;
    const tipAmt = bill * (pct / 100);
    const total = bill + tipAmt;
    const tipPer = tipAmt / people;
    const totalPer = total / people;

    document.getElementById('tip-amount-out').textContent = tipAmt.toFixed(2);
    document.getElementById('tip-total-out').textContent = total.toFixed(2);
    document.getElementById('tip-per-person-out').textContent = tipPer.toFixed(2);
    document.getElementById('tip-total-person-out').textContent = totalPer.toFixed(2);

    return { bill, pct, people, tipAmt, total, totalPer };
}

document.querySelectorAll('.pill[data-tip]').forEach(pill => {
    pill.addEventListener('click', () => {
        document.querySelectorAll('.pill[data-tip]').forEach(p => p.classList.remove('active'));
        pill.classList.add('active');
        tipCustomInput.value = pill.dataset.tip;
        calculateTip();
    });
});

[tipBillInput, tipCustomInput, tipPeopleInput].forEach(el => {
    el?.addEventListener('input', calculateTip);
});

document.getElementById('tip-people-minus')?.addEventListener('click', () => {
    tipPeopleInput.value = Math.max(1, (parseInt(tipPeopleInput.value, 10) || 1) - 1);
    calculateTip();
});
document.getElementById('tip-people-plus')?.addEventListener('click', () => {
    tipPeopleInput.value = (parseInt(tipPeopleInput.value, 10) || 1) + 1;
    calculateTip();
});
document.getElementById('save-tip-btn')?.addEventListener('click', () => {
    const t = calculateTip();
    addHistory('TIP', `Bill ${t.bill} + ${t.pct}% (${t.people}p)`, `${t.totalPer.toFixed(2)} / person`);
});

// --- Loan / EMI Calculator ---
const loanPrincipalInput = document.getElementById('loan-principal');
const loanRateInput = document.getElementById('loan-rate');
const loanTenureInput = document.getElementById('loan-tenure');
const loanUnitSelect = document.getElementById('loan-unit');

function calculateLoan() {
    const P = Math.max(0, parseFloat(loanPrincipalInput.value) || 0);
    const annualRate = Math.max(0, parseFloat(loanRateInput.value) || 0);
    const rawTenure = Math.max(1, parseFloat(loanTenureInput.value) || 1);
    const months = loanUnitSelect.value === 'years' ? Math.round(rawTenure * 12) : Math.round(rawTenure);
    const r = annualRate / 12 / 100;

    let emi = 0;
    if (r === 0) {
        emi = P / months;
    } else {
        const pow = Math.pow(1 + r, months);
        emi = (P * r * pow) / (pow - 1);
    }
    const totalPay = emi * months;
    const totalInt = Math.max(0, totalPay - P);
    const pPct = totalPay > 0 ? (P / totalPay) * 100 : 100;
    const iPct = 100 - pPct;

    document.getElementById('loan-emi-out').textContent = emi.toLocaleString(undefined, { maximumFractionDigits: 2 });
    document.getElementById('loan-interest-out').textContent = totalInt.toLocaleString(undefined, { maximumFractionDigits: 2 });
    document.getElementById('loan-principal-out').textContent = P.toLocaleString(undefined, { maximumFractionDigits: 2 });
    document.getElementById('loan-total-out').textContent = totalPay.toLocaleString(undefined, { maximumFractionDigits: 2 });
    document.getElementById('loan-p-pct').textContent = `Principal: ${pPct.toFixed(1)}%`;
    document.getElementById('loan-i-pct').textContent = `Interest: ${iPct.toFixed(1)}%`;
    document.getElementById('loan-p-bar').style.width = `${pPct}%`;
    document.getElementById('loan-i-bar').style.width = `${iPct}%`;

    return { P, annualRate, months, emi };
}

[loanPrincipalInput, loanRateInput, loanTenureInput, loanUnitSelect].forEach(el => {
    el?.addEventListener('input', calculateLoan);
    el?.addEventListener('change', calculateLoan);
});

document.getElementById('save-loan-btn')?.addEventListener('click', () => {
    const l = calculateLoan();
    addHistory('LOAN', `P=${l.P} @ ${l.annualRate}% (${l.months}m)`, `EMI ${l.emi.toFixed(2)}`);
});

// --- Currency Converter (Live Rates + Offline Fallback) ---
const CURRENCY_CACHE_KEY = 'jarvis_currency_rates';
let exchangeRates = {
    USD: 1,
    INR: 84.5,
    GBP: 0.79,
    EUR: 0.92,
    JPY: 154.0,
    KRW: 1395.0,
    AUD: 1.53,
    CAD: 1.39,
    AED: 3.67,
    SGD: 1.34,
    CHF: 0.88,
    CNY: 7.24,
    SAR: 3.75,
    RUB: 97.5
};

const currencyAmountInput = document.getElementById('currency-amount');
const currencyFromSelect = document.getElementById('currency-from');
const currencyToSelect = document.getElementById('currency-to');
const currencyStatusBadge = document.getElementById('currency-rate-status');

async function loadCurrencyRates() {
    try {
        const cached = JSON.parse(localStorage.getItem(CURRENCY_CACHE_KEY) || 'null');
        if (cached && cached.rates) {
            exchangeRates = { ...exchangeRates, ...cached.rates };
        }
    } catch (_) {}

    try {
        const res = await fetch('https://open.er-api.com/v6/latest/USD');
        if (res.ok) {
            const data = await res.json();
            if (data && data.rates) {
                exchangeRates = { ...exchangeRates, ...data.rates };
                localStorage.setItem(CURRENCY_CACHE_KEY, JSON.stringify({ rates: data.rates, ts: Date.now() }));
                if (currencyStatusBadge) currencyStatusBadge.textContent = 'LIVE RATES';
                calculateCurrency();
                return;
            }
        }
    } catch (_) {}

    if (currencyStatusBadge) currencyStatusBadge.textContent = 'OFFLINE RATES';
    calculateCurrency();
}

function calculateCurrency() {
    if (!currencyAmountInput || !currencyFromSelect || !currencyToSelect) return { amount: 0, from: 'USD', to: 'INR', converted: 0 };
    const amount = Math.max(0, parseFloat(currencyAmountInput.value) || 0);
    const from = currencyFromSelect.value;
    const to = currencyToSelect.value;

    const fromRate = exchangeRates[from] || 1;
    const toRate = exchangeRates[to] || 1;
    const unitRate = toRate / fromRate;
    const converted = amount * unitRate;

    const resultOut = document.getElementById('currency-result-out');
    const unitOut = document.getElementById('currency-unit-out');
    if (resultOut) resultOut.textContent = `${converted.toLocaleString(undefined, { maximumFractionDigits: 4 })} ${to}`;
    if (unitOut) unitOut.textContent = `1 ${from} = ${unitRate.toLocaleString(undefined, { maximumFractionDigits: 4 })} ${to}`;

    return { amount, from, to, converted };
}

[currencyAmountInput, currencyFromSelect, currencyToSelect].forEach(el => {
    el?.addEventListener('input', calculateCurrency);
    el?.addEventListener('change', calculateCurrency);
});

document.getElementById('currency-swap-btn')?.addEventListener('click', () => {
    const tmp = currencyFromSelect.value;
    currencyFromSelect.value = currencyToSelect.value;
    currencyToSelect.value = tmp;
    calculateCurrency();
});

document.getElementById('save-currency-btn')?.addEventListener('click', () => {
    const c = calculateCurrency();
    addHistory('CURRENCY', `${c.amount} ${c.from} → ${c.to}`, `${c.converted.toFixed(2)} ${c.to}`);
});

const calcShell = document.querySelector('.calc-shell');
const historyToggleBtn = document.getElementById('history-toggle-btn');
if (historyToggleBtn && calcShell) {
    historyToggleBtn.addEventListener('click', () => {
        const isOpen = calcShell.classList.toggle('with-history');
        historyToggleBtn.style.color = isOpen ? 'var(--cyan)' : '';
    });
}

const themeToggleBtn = document.getElementById('theme-toggle-btn');
if (themeToggleBtn) {
    const savedCalcTheme = localStorage.getItem('jarvis_calc_theme') || 'dark';
    if (savedCalcTheme === 'light') {
        document.body.classList.add('light-mode');
    }
    themeToggleBtn.addEventListener('click', () => {
        const isLight = document.body.classList.toggle('light-mode');
        localStorage.setItem('jarvis_calc_theme', isLight ? 'light' : 'dark');
    });
}

// Initialize
loadHistory();
calculateTip();
calculateLoan();
loadCurrencyRates();

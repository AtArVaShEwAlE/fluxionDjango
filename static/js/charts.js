// My Charts Page JavaScript

let currentModalChart = null;
let currentChartData = null;
let currentModalResult = null;   // server data of the chart shown in the modal (for GIF / video export)

// View Chart in Modal
async function viewChartModal(chartId) {
    try {
        const response = await fetch(`/get-chart/${chartId}`);
        const data = await response.json();
        
        if (data.success) {
            currentChartData = data.chart;
            openChartModal(data.chart);
        } else {
            alert('Error loading chart: ' + (data.error || 'Unknown error'));
        }
    } catch (error) {
        console.error('Error fetching chart:', error);
        alert('Error loading chart. Please try again.');
    }
}

// Open Modal and Render Chart
function openChartModal(chartData) {
    const modal = document.getElementById('chartModal');
    const modalTitle = document.getElementById('modalChartTitle');
    const modalEditBtn = document.getElementById('modalEditBtn');
    const downloadPNGBtn = document.getElementById('downloadChartPNG');
    const downloadPDFBtn = document.getElementById('downloadChartPDF');
    const shareBtn = document.getElementById('shareChartBtn');
    const embedBtn = document.getElementById('embedChartBtn');
    
    modalTitle.textContent = chartData.title;
    
    modal.classList.add('show');
    document.body.style.overflow = 'hidden';
    
    modalEditBtn.onclick = () => editChart(chartData.id);
    downloadPNGBtn.onclick = () => downloadChartAsPNG(chartData.title);
    downloadPDFBtn.onclick = () => downloadChartAsPDF(chartData.title);
    currentModalResult = null;
    ensureAnimButtons(downloadPDFBtn);
    if (window.FluxionGroupShare) FluxionGroupShare.attach(chartData);
    shareBtn.onclick = () => shareChart(chartData.id, chartData.is_public);
    embedBtn.onclick = () => embedChart(chartData.id, chartData.is_public);
    document.getElementById('unshareChartBtn').onclick = () => unshareChart(chartData.id);
    refreshShareButtons(chartData);
    
    setTimeout(() => {
        renderModalChart(chartData);
    }, 100);
}

// Animated export buttons (GIF / Video), created once next to the PDF button
function ensureAnimButtons(afterBtn) {
    if (document.getElementById('downloadChartGIF')) return;
    const make = function (id, text, kind) {
        const b = document.createElement('button');
        b.type = 'button';
        b.id = id;
        b.className = afterBtn.className;
        b.textContent = text;
        b.addEventListener('click', function () { exportModalAnim(kind); });
        return b;
    };
    afterBtn.after(make('downloadChartGIF', 'GIF', 'gif'), make('downloadChartVideo', 'Video', 'video'));
}

function exportModalAnim(kind) {
    const canvas = document.getElementById('modalChartCanvas');
    if (!currentChartData || !currentModalResult || !currentModalChart) {
        showAlert('Chart is still loading, try again in a moment', 'info');
        return;
    }
    if (!window.FluxionAnim) {
        showAlert('Animated export did not load. Hard refresh the page (Ctrl+Shift+R).', 'error');
        return;
    }
    const cd = currentChartData;
    const result = currentModalResult;
    const gifBtn = document.getElementById('downloadChartGIF');
    const videoBtn = document.getElementById('downloadChartVideo');
    const btn = kind === 'video' ? videoBtn : gifBtn;
    const label = btn.textContent;
    gifBtn.disabled = true;
    videoBtn.disabled = true;
    const restore = function () {
        btn.textContent = label;
        gifBtn.disabled = false;
        videoBtn.disabled = false;
    };
    FluxionAnim.run(kind, {
        width: canvas.clientWidth,
        height: canvas.clientHeight,
        name: cd.title,
        make: function () {
            const o = JSON.parse(JSON.stringify((cd.config && cd.config.chart_options) || {}));
            if (o.animate === false) delete o.animate;   // always move in the export
            return FluxionChart.buildConfig(result, cd.chart_type, cd.config.color_scheme, { maintainAspectRatio: false, options: o, chartTitle: cd.title });
        }
    }, {
        onStatus: function (t) { btn.textContent = t; },
        onDone: restore,
        onError: function (m) { restore(); showAlert(m, 'error'); }
    });
}

// Close Modal
function closeChartModal() {
    const modal = document.getElementById('chartModal');
    modal.classList.remove('show');
    document.body.style.overflow = 'auto';
    
    if (currentModalChart) {
        currentModalChart.destroy();
        currentModalChart = null;
    }
}

// Render Chart in Modal
// Render Chart in Modal (data comes from the server, aggregated)
async function renderModalChart(chartData) {
    const canvas = document.getElementById('modalChartCanvas');
    const ctx = canvas.getContext('2d');

    if (currentModalChart) {
        currentModalChart.destroy();
        currentModalChart = null;
    }

    let result;
    try {
        const response = await fetch(`/chart-data/${chartData.id}`);
        result = await response.json();
        if (!response.ok || !result.success) {
            throw new Error(result.error || `Server error (${response.status})`);
        }
    } catch (error) {
        console.error('Error loading chart data:', error);
        showAlert('Could not load chart data: ' + error.message, 'error');
        return;
    }

    // Modal closed, or another chart opened, while we waited
    const modal = document.getElementById('chartModal');
    if (!modal.classList.contains('show') || currentChartData.id !== chartData.id) return;
    currentModalResult = result;
    currentModalChart = new Chart(
        ctx,
        FluxionChart.buildConfig(
            result,
            chartData.chart_type,
            chartData.config.color_scheme,
            { maintainAspectRatio: false, options: chartData.config.chart_options, chartTitle: chartData.title }
        )
    );
}

// Embed Chart — gets (or generates) the share link, wraps it as an <iframe>, copies to clipboard
async function embedChart(chartId, isCurrentlyPublic) {
    let shareUrl;

    if (isCurrentlyPublic && currentChartData.share_token) {
        shareUrl = window.location.origin + '/shared/' + currentChartData.share_token;
    } else {
        try {
            const response = await fetch(`/share-chart/${chartId}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await response.json();
            if (!data.success) {
                showAlert(data.error || 'Failed to generate embed code', 'error');
                return;
            }
            shareUrl = data.share_url;
            currentChartData.is_public = true;
            currentChartData.share_token = data.share_token;
        } catch (error) {
            console.error('Error generating embed code:', error);
            showAlert('Error generating embed code', 'error');
            return;
        }
    }

    const embedCode = `<iframe src="${shareUrl}" width="100%" height="600" frameborder="0" style="border:1px solid #E3E9E6;border-radius:12px;"></iframe>`;
    copyToClipboard(embedCode);
    refreshShareButtons(currentChartData);
    showAlert('Embed code copied to clipboard!', 'success');
}

// Edit Chart — real flow now: send the user into Create Chart with this
// chart's dataset + settings preloaded, via a URL param the page reads on load.
function editChart(chartId) {
    window.location.href = `/create-chart?edit=${chartId}`;
}

// Delete Chart
function deleteChart(chartId, chartTitle) {
    const confirmed = confirm(`Are you sure you want to delete "${chartTitle}"?\n\nThis action cannot be undone.`);
    
    if (confirmed) {
        const chartCard = event.target.closest('.chart-card');
        if (chartCard) {
            chartCard.style.opacity = '0.5';
            chartCard.style.pointerEvents = 'none';
        }
        
        fetch(`/delete-chart/${chartId}`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' }
        })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                if (chartCard) {
                    chartCard.style.transition = 'all 0.3s ease';
                    chartCard.style.transform = 'scale(0)';
                    setTimeout(() => {
                        chartCard.remove();
                        const remainingCharts = document.querySelectorAll('.chart-card');
                        if (remainingCharts.length === 0) {
                            window.location.reload();
                        }
                    }, 300);
                }
                showAlert('Chart deleted successfully!', 'success');
            } else {
                showAlert(data.error || 'Failed to delete chart', 'error');
                if (chartCard) {
                    chartCard.style.opacity = '1';
                    chartCard.style.pointerEvents = 'auto';
                }
            }
        })
        .catch(error => {
            console.error('Error deleting chart:', error);
            showAlert('Error deleting chart. Please try again.', 'error');
            if (chartCard) {
                chartCard.style.opacity = '1';
                chartCard.style.pointerEvents = 'auto';
            }
        });
    }
}

// Show Alert Message
function showAlert(message, type = 'info') {
    let flashContainer = document.querySelector('.flash-messages');
    if (!flashContainer) {
        flashContainer = document.createElement('div');
        flashContainer.className = 'flash-messages';
        document.body.appendChild(flashContainer);
    }
    
    const alertEl = document.createElement('div');
    alertEl.className = `alert alert-${type}`;
    const text = document.createElement('span');
    text.textContent = message;
    alertEl.appendChild(text);
    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'alert-close';
    closeBtn.innerHTML = '&times;';
    closeBtn.onclick = () => alertEl.remove();
    alertEl.appendChild(closeBtn);
    
    flashContainer.appendChild(alertEl);
    
    setTimeout(() => {
        alertEl.style.opacity = '0';
        setTimeout(() => {
            alertEl.remove();
        }, 300);
    }, 5000);
}

// Download Chart as PNG
function downloadChartAsPNG(title) {
    if (!currentModalChart) {
        alert('No chart to download');
        return;
    }
    
    const canvas = document.getElementById('modalChartCanvas');
    const url = canvas.toDataURL('image/png');
    const link = document.createElement('a');
    link.download = `${title || 'chart'}.png`;
    link.href = url;
    link.click();
    
    showAlert('Chart downloaded as PNG!', 'success');
}

// Download Chart as PDF
function downloadChartAsPDF(title) {
    if (!currentModalChart) {
        alert('No chart to download');
        return;
    }
    
    if (typeof window.jspdf === 'undefined') {
        const script = document.createElement('script');
        script.src = 'https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js';
        script.onload = () => {
            generatePDF(title);
        };
        document.head.appendChild(script);
    } else {
        generatePDF(title);
    }
}

// Generate PDF from canvas
function generatePDF(title) {
    const canvas = document.getElementById('modalChartCanvas');
    const imgData = canvas.toDataURL('image/png');
    
    const { jsPDF } = window.jspdf;
    const pdf = new jsPDF({
        orientation: 'landscape',
        unit: 'px',
        format: [canvas.width, canvas.height]
    });
    
    pdf.addImage(imgData, 'PNG', 0, 0, canvas.width, canvas.height);
    pdf.save(`${title || 'chart'}.pdf`);
    
    showAlert('Chart downloaded as PDF!', 'success');
}

// Share Chart
async function shareChart(chartId, isCurrentlyPublic) {
    const shareBtn = document.getElementById('shareChartBtn');
    
    if (isCurrentlyPublic && currentChartData.share_token) {
        const shareUrl = window.location.origin + '/shared/' + currentChartData.share_token;
        copyToClipboard(shareUrl);
        showAlert('Share link copied to clipboard!', 'success');
        return;
    }
    
    shareBtn.disabled = true;
    shareBtn.textContent = 'Generating...';
    
    try {
        const response = await fetch(`/share-chart/${chartId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        
        const data = await response.json();
        
        if (data.success) {
            const shareUrl = data.share_url;
            
            copyToClipboard(shareUrl);
            
            shareBtn.textContent = 'Copy Link';
            shareBtn.classList.add('btn-success');
            
            currentChartData.is_public = true;
            currentChartData.share_token = data.share_token;
            
            refreshShareButtons(currentChartData);
            showAlert('Chart is now public! Link copied to clipboard.', 'success');
        } else {
            showAlert(data.error || 'Failed to generate share link', 'error');
        }
    } catch (error) {
        console.error('Error sharing chart:', error);
        showAlert('Error generating share link', 'error');
    } finally {
        shareBtn.disabled = false;
    }
}
// One place decides what the Share / Unshare buttons look like
function refreshShareButtons(chartData) {
    const shareBtn = document.getElementById('shareChartBtn');
    const unshareBtn = document.getElementById('unshareChartBtn');
    const isPublic = !!(chartData.is_public && chartData.share_token);
    shareBtn.textContent = isPublic ? 'Copy Link' : 'Share';
    shareBtn.classList.toggle('btn-success', isPublic);
    unshareBtn.style.display = isPublic ? '' : 'none';
}

// Unshare Chart: the public link and any embeds stop working
async function unshareChart(chartId) {
    if (!confirm('Stop sharing this chart?\n\nAnyone with the link, and any page that embeds it, will lose access.')) return;

    const unshareBtn = document.getElementById('unshareChartBtn');
    unshareBtn.disabled = true;
    try {
        const response = await fetch(`/unshare-chart/${chartId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.error || `Server error (${response.status})`);
        }
        if (currentChartData && currentChartData.id === chartId) {
            currentChartData.is_public = false;
            refreshShareButtons(currentChartData);
        }
        showAlert('Chart is now private.', 'success');
    } catch (error) {
        console.error('Error unsharing chart:', error);
        showAlert('Could not unshare: ' + error.message, 'error');
    } finally {
        unshareBtn.disabled = false;
    }
}

// Copy to clipboard helper
function copyToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text);
    } else {
        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
    }
}

// Initialize page
document.addEventListener('DOMContentLoaded', function() {
    initListControls();
    initCardThumbs();

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape') {
            const modal = document.getElementById('chartModal');
            if (modal.classList.contains('show')) {
                closeChartModal();
            }
        }
    });
});

// Thumbnails: a drawn picture of the chart type on every card (no data, no requests)
function initCardThumbs() {
    if (!window.FluxionThumbs) return;
    document.querySelectorAll('.chart-card').forEach(function (card) {
        FluxionThumbs.fillCard(card.querySelector('.chart-thumb'), card.dataset.type);
        if (card.dataset.thumb) FluxionThumbs.addReal(card.querySelector('.chart-thumb'), '/chart-thumb/' + card.dataset.id);
    });
}

// Search + sort for the chart grid (pure client-side, cards already in the DOM)
function initListControls() {
    const searchInput = document.getElementById('chartSearchInput');
    const sortSelect = document.getElementById('chartSortSelect');
    const grid = document.getElementById('chartsGrid');
    if (!searchInput || !sortSelect || !grid) return;

    function applyFilters() {
        const query = searchInput.value.trim().toLowerCase();
        const cards = Array.from(grid.querySelectorAll('.chart-card'));

        cards.forEach(card => {
            const matches = card.dataset.title.includes(query);
            card.style.display = matches ? '' : 'none';
        });

        const sortValue = sortSelect.value;
        const sorted = cards.sort((a, b) => {
            if (sortValue === 'title-asc') return a.dataset.title.localeCompare(b.dataset.title);
            if (sortValue === 'title-desc') return b.dataset.title.localeCompare(a.dataset.title);
            if (sortValue === 'date-asc') return new Date(a.dataset.date) - new Date(b.dataset.date);
            return new Date(b.dataset.date) - new Date(a.dataset.date); // date-desc default
        });
        sorted.forEach(card => grid.appendChild(card));
    }

    searchInput.addEventListener('input', applyFilters);
    sortSelect.addEventListener('change', applyFilters);
}
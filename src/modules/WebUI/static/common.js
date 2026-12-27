// Shared UI helpers used by every page.
// Load order on each page: common.js, api.js, then the page's own script.

const $ = (id) => document.getElementById(id);
const on = (id, eventName, handler) => $(id)?.addEventListener(eventName, handler);

/* ==========================================================================
   HTML escaping
   ========================================================================== */
const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

function escapeHTML(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => HTML_ESCAPES[ch]);
}

/* ==========================================================================
   Error popup
   The markup is created on demand, so pages don't need to include it.
   ========================================================================== */
const ERROR_POPUP_AUTO_HIDE_MS = 5000;
const FAST_ERROR_POPUP_AUTO_HIDE_MS = 1000;
let errorPopupTimer = null;

function ensureErrorPopup() {
    let popup = $('errorPopup');
    if (popup) return popup;

    popup = document.createElement('div');
    popup.id = 'errorPopup';
    popup.className = 'error-popup-container';
    popup.setAttribute('role', 'alert');
    popup.innerHTML = `
        <div class="error-popup-content">
            <div class="error-popup-header">
                <div class="error-icon-title">
                    <svg class="error-icon" viewBox="0 0 24 24" width="20" height="20">
                        <path fill="currentColor" d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/>
                    </svg>
                    <h3 id="errorPopupTitle">Error</h3>
                </div>
                <button type="button" id="btnCloseError" class="error-close-btn" aria-label="Close warning">&times;</button>
            </div>
            <div class="error-popup-body">
                <p id="errorMessage"></p>
            </div>
        </div>`;
    document.body.appendChild(popup);
    popup.querySelector('#btnCloseError').addEventListener('click', hideError);
    return popup;
}

function showError(message, title = 'Error', temporary = false, timeout = ERROR_POPUP_AUTO_HIDE_MS) {
    const popup = ensureErrorPopup();
    popup.querySelector('#errorPopupTitle').textContent = title;
    popup.querySelector('#errorMessage').textContent = message;
    popup.classList.add('show');

    clearTimeout(errorPopupTimer);
    if (temporary) {
        errorPopupTimer = setTimeout(hideError, timeout);
    }
}

function hideError() {
    clearTimeout(errorPopupTimer);
    $('errorPopup')?.classList.remove('show');
}

document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') hideError();
});

/* ==========================================================================
   Button loading state
   Adds/removes .is-loading (spinner in CSS). Works on any element and is
   counted, so overlapping requests on one button don't clear it too early.
   While loading, clicks (including Enter/Space) are swallowed.
   ========================================================================== */
function setButtonLoading(target, loading) {
    const element = typeof target === 'string' ? $(target) : target;
    if (!element) return;

    const count = Math.max(0, (Number(element.dataset.loadingCount) || 0) + (loading ? 1 : -1));
    element.dataset.loadingCount = count;
    element.classList.toggle('is-loading', count > 0);
    if (count > 0) {
        element.setAttribute('aria-busy', 'true');
    } else {
        element.removeAttribute('aria-busy');
    }
}

document.addEventListener('click', (event) => {
    if (event.target.closest('.is-loading')) {
        event.preventDefault();
        event.stopImmediatePropagation();
    }
}, true);

/* ==========================================================================
   List rendering (TeamSpeak / OBS pages)
   ========================================================================== */
const renderedHtml = new WeakMap();

// Only touches the DOM when the markup actually changed, so polling doesn't
// interrupt clicks or reset scroll positions. Returns true if it re-rendered.
function setHtmlIfChanged(container, html) {
    if (renderedHtml.get(container) === html) return false;
    container.innerHTML = html;
    renderedHtml.set(container, html);
    return true;
}

function showEmptyState(container, message) {
    setHtmlIfChanged(container, `<li class="empty-state">${escapeHTML(message)}</li>`);
}

// state: 'connecting' | 'connected' | 'disconnected' | 'failed'
function setLiveIndicator(state) {
    const indicator = $('live-indicator');
    if (!indicator) return;
    indicator.classList.remove('connecting', 'connected', 'disconnected', 'failed');
    indicator.classList.add(state);
    indicator.textContent = state;
}

/* ==========================================================================
   Polling
   Waits for each run to finish before scheduling the next, so a slow server
   never gets overlapping requests. Returns a function that stops polling.
   ========================================================================== */
function startPolling(task, intervalMs) {
    let timer = null;
    let stopped = false;

    const tick = async () => {
        try {
            await task();
        } catch (error) {
            console.error('Polling task failed:', error);
        }
        if (!stopped) timer = setTimeout(tick, intervalMs);
    };

    tick();
    return () => {
        stopped = true;
        clearTimeout(timer);
    };
}

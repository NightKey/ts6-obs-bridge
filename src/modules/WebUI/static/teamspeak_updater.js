// TeamSpeak channel monitor page.

const ENDPOINTS = {
    users: '/teamspeak_user_map',
    reinit: '/teamspeak_re_init',
    newScene: '/new_scene'
};
const POLL_INTERVAL_MS = 2000;

// Server status -> CSS class
const STATUS_CLASSES = {
    Quiet: 'status-quiet',
    Speaking: 'status-speaking',
    Muted: 'status-muted',
    Left: 'status-left'
};

// Users whose "Create Scene" request is in flight. The list is re-rendered
// while polling, so loading state is tracked here and re-applied after each render.
const pendingScenes = new Set();

async function fetchUserMap() {
    const list = $('userList');
    try {
        const result = await apiFetch(ENDPOINTS.users, {}, 'throw');
        setLiveIndicator(result.client_connected ? 'connected' : 'disconnected');
        renderUsers(list, result.users, result.channel_connected);
    } catch (response) {
        console.error('Failed to fetch TeamSpeak data:', response.status ?? response);
        setLiveIndicator('failed');
        showEmptyState(list, response.status === 503
            ? response.statusText
            : 'Failed to load TeamSpeak connections. Retrying...');
    }
}

function renderUsers(list, users, channelConnected) {
    if (!channelConnected) {
        showEmptyState(list, 'Not connected to a channel');
    } else if (!users || users.length === 0) {
        showEmptyState(list, 'Channel is empty');
    } else {
        setHtmlIfChanged(list, users.map(renderUser).join(''));
    }
    syncPendingScenes();
}

function userStatusEvaluation(validity, status, name) {
    switch (validity) {
        case true:
            return `<span class="status-badge">${status}</span>`;
        case false:
            return `<span class="status-badge clickable" data-action="create-scene" data-name="${name}">Create Scene</span>`
        case null:
        case undefined:
            return `<span class="status-badge">OBS Not connected yet</span>`;
    }
}

function renderUser(user) {
    const statusClass = STATUS_CLASSES[user.status] ?? 'status-quiet';
    const initials = user.name ? user.name.substring(0, 2).toUpperCase() : '??';

    const badge = userStatusEvaluation(user.valid, escapeHTML(user.status), escapeHTML(user.name));

    return `
        <li class="user-item ${statusClass}" data-id="${escapeHTML(user.id)}">
            <div class="user-info">
                <div class="avatar">${escapeHTML(initials)}</div>
                <div class="user-details">
                    <span class="user-name">${escapeHTML(user.name)}</span>
                    <span class="user-id">ID: ${escapeHTML(user.id)}</span>
                </div>
            </div>
            ${badge}
        </li>`;
}

function syncPendingScenes() {
    $('userList').querySelectorAll('[data-action="create-scene"]').forEach((badge) => {
        badge.classList.toggle('is-loading', pendingScenes.has(badge.dataset.name));
    });
}

async function requestNewScene(userName) {
    pendingScenes.add(userName);
    syncPendingScenes();
    try {
        await apiPost(ENDPOINTS.newScene, { value: userName });
    } finally {
        pendingScenes.delete(userName);
        syncPendingScenes();
    }
}

async function reinitializeTeamSpeak() {
    const result = await apiPost(ENDPOINTS.reinit, undefined, { button: 'refreshTSBtn' });
    if (result !== null) await fetchUserMap();
}

document.addEventListener('DOMContentLoaded', () => {
    // One delegated listener survives re-renders of the list
    $('userList').addEventListener('click', (event) => {
        const badge = event.target.closest('[data-action="create-scene"]');
        if (badge && !pendingScenes.has(badge.dataset.name)) {
            requestNewScene(badge.dataset.name);
        }
    });
    on('refreshTSBtn', 'click', reinitializeTeamSpeak);

    startPolling(fetchUserMap, POLL_INTERVAL_MS);
});

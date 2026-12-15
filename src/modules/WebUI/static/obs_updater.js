// OBS scene monitor page.

const ENDPOINTS = {
    scenes: '/obs_scenes',
    reinit: '/reinit_obs',
    currentGroup: '/current_group',
    groups: '/groups',
    setGroup: '/group',
    createGroup: '/create_group'
};
const MAX_GROUP_NAME_LENGTH = 30;
const POLL_INTERVAL_MS = 500;

const GROUP_ICON = `
    <svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
        <path fill="currentColor" d="M5.75 2a.75.75 0 0 0-.75.75v11.5c0 1.24 1 2.25 2.25 2.25H9.5v3a2.5 2.5 0 1 0 5 0v-3h2.25c1.24 0 2.25-1 2.25-2.25V2.75a.75.75 0 0 0-.75-.75zm.75 9V3.5h6v1.75a.75.75 0 1 0 1.5 0V3.5h1v2.75a.75.75 0 1 0 1.5 0V3.5h1V11zm0 3.25V12.5h11v1.75c0 .41-.34.75-.75.75h-3a.75.75 0 0 0-.75.75v3.75a1 1 0 0 1-2 0v-3.75a.75.75 0 0 0-.75-.75h-3a.75.75 0 0 1-.75-.75"/>
    </svg>`;

let currentSelectedGroup = 'default';
let needsGroupRefresh = false;

// Scenes whose "add to group" request is in flight (re-applied after every render)
const pendingScenes = new Set();

/* ---------- Data loading ---------- */

async function fetchObsData() {
    try {
        const data = await apiFetch(ENDPOINTS.scenes, {}, 'throw');

        updateMessageQueue(data.message_queue);
        setLiveIndicator(data.connected ? 'connected' : 'disconnected');
        if (needsGroupRefresh) {
            await fetchGroups();
            needsGroupRefresh = false;
        }
        renderScenes(data.scenes);
    } catch (response) {
        console.error('Failed to fetch OBS data:', response.status ?? response);
        needsGroupRefresh = true;
        setLiveIndicator('failed');
        showEmptyState($('sceneList'), response.status === 503
            ? response.statusText
            : 'Failed to load OBS scenes. Retrying...');
    }
}

async function fetchGroups() {
    const selector = $('group-select');
    if (!selector) return;

    try {
        const selected = await apiFetch(ENDPOINTS.currentGroup, {}, 'throw');
        const groupNames = await apiFetch(ENDPOINTS.groups, {}, 'throw');

        currentSelectedGroup = selected.group;
        selector.replaceChildren(...groupNames.map(
            (name) => new Option(name, name, false, name === currentSelectedGroup)
        ));
    } catch (error) {
        console.error('Failed to fetch OBS groups:', error.status ?? error);
    }
}

function updateMessageQueue(count) {
    const queueElement = $('queueCounter');
    if (!queueElement) return;

    const queueLength = parseInt(count, 10) || 0;
    queueElement.textContent = queueLength;
    // Red above 5 queued messages, green otherwise
    queueElement.classList.toggle('queue-warning', queueLength > 5);
    queueElement.classList.toggle('queue-normal', queueLength <= 5);
}

/* ---------- Rendering ---------- */

function renderScenes(scenes) {
    const list = $('sceneList');

    if (!scenes || scenes.length === 0) {
        showEmptyState(list, 'No scenes found in OBS profile');
        return;
    }

    setHtmlIfChanged(list, scenes.map(renderScene).join(''));
    syncPendingScenes();
}

function sourceTag(label, enabled) {
    return `<span class="source-tag${enabled ? '' : ' source-tag--off'}">${escapeHTML(label)}</span>`;
}

function renderSource(source) {
    const subItems = source.subItems ?? [];
    const blinking = subItems.find((item) => item.name === 'blinking');

    const subItemTags = subItems
        .filter((item) => item.name !== 'blinking')
        .map((item) => sourceTag(`${source.name}-${item.name}`, item.enabled))
        .join('');

    // A source that blinks counts as "on" while its blinking item is enabled
    const enabled = source.enabled || Boolean(blinking?.enabled);
    return `${sourceTag(source.name + (blinking ? '︶' : ''), enabled)} ${subItemTags}`;
}

function renderScene(scene) {
    const sources = scene.all ?? [];
    const isMuted = sources.some((source) => source.enabled && source.name === 'muted');
    const statusClass = isMuted ? 'status-muted' : (scene.present ? 'status-present' : 'status-left');
    const needsGroup = currentSelectedGroup !== scene.group;

    const sourcesHTML = sources.length > 0
        ? sources.map(renderSource).join('')
        : '<span class="source-tag source-tag--empty">No sources</span>';

    const groupAction = needsGroup
        ? `<span class="crossed-out clickable" data-action="assign-group" data-scene="${escapeHTML(scene.name)}"
                 title="Add this scene to the current group">${GROUP_ICON}</span>`
        : `<span>${GROUP_ICON}</span>`;

    return `
        <li class="user-item ${statusClass}">
            <div class="user-info scene-info">
                <div class="avatar">
                    <span class="user-name">${escapeHTML(scene.name)}</span>
                </div>
                <div class="user-details">
                    <div class="scene-sources">${sourcesHTML}</div>
                </div>
            </div>
            ${scene.blinking ? '<span class="status-badge">👁️</span>' : ''}
            <span class="status-badge">${scene.present ? 'Present' : 'Inactive'}</span>
            ${groupAction}
        </li>`;
}

function syncPendingScenes() {
    $('sceneList').querySelectorAll('[data-action="assign-group"]').forEach((icon) => {
        icon.classList.toggle('is-loading', pendingScenes.has(icon.dataset.scene));
    });
}

/* ---------- Actions ---------- */

async function reinitializeObs() {
    const result = await apiPost(ENDPOINTS.reinit, undefined, { button: 'refreshObsBtn' }, 'silent');
    if (result === null) return;

    await fetchObsData();
    await fetchGroups();
}

async function setGroup() {
    const value = $('group-select').value;
    await apiPost(ENDPOINTS.setGroup, { value }, { button: 'group-select' });
    setTimeout(fetchGroups, 500);
}

async function assignSceneToGroup(sceneName) {
    const group = $('group-select')?.value;
    if (!group) return;

    pendingScenes.add(sceneName);
    syncPendingScenes();
    try {
        await apiPost(
            ENDPOINTS.createGroup,
            { target_user: sceneName, group },
            { errorTitle: `Group creation failed for ${sceneName}` }
        );
    } finally {
        pendingScenes.delete(sceneName);
        syncPendingScenes();
    }
}

/* ---------- "New group" popup ---------- */

function sanitizeGroupName(value) {
    return value
        .normalize('NFKC')
        .replace(/[\u0000-\u001F\u007F]/g, '')
        .replace(/[<>&"'`]/g, '')
        .replace(/\s+/g, ' ')
        .trim()
        .slice(0, MAX_GROUP_NAME_LENGTH);
}

function openGroupPopup() {
    const popup = $('groupPopup');
    const input = $('groupNameInput');
    if (!popup || !input) return;

    input.value = '';
    popup.classList.remove('hidden');
    popup.setAttribute('aria-hidden', 'false');
    input.focus();
}

function closeGroupPopup() {
    const popup = $('groupPopup');
    const input = $('groupNameInput');
    if (!popup || !input) return;

    popup.classList.add('hidden');
    popup.setAttribute('aria-hidden', 'true');
    input.value = '';
    $('newGroup')?.focus();
}

function addGroup() {
    const input = $('groupNameInput');
    const selector = $('group-select');
    if (!input || !selector) return;

    const groupName = sanitizeGroupName(input.value);
    if (!groupName) {
        input.focus();
        return;
    }

    // Reuse the option if the group already exists, otherwise add it
    const exists = Array.from(selector.options).some((option) => option.value === groupName);
    if (!exists) {
        selector.appendChild(new Option(groupName, groupName));
    }
    selector.value = groupName;
    currentSelectedGroup = groupName;

    closeGroupPopup();
}

function handleGroupPopupKeydown(event) {
    if (event.key === 'Enter') {
        event.preventDefault();
        addGroup();
    } else if (event.key === 'Escape') {
        event.preventDefault();
        closeGroupPopup();
    }
}

/* ---------- Startup ---------- */

document.addEventListener('DOMContentLoaded', () => {
    // One delegated listener survives re-renders of the list
    $('sceneList').addEventListener('click', (event) => {
        const icon = event.target.closest('[data-action="assign-group"]');
        if (icon && !pendingScenes.has(icon.dataset.scene)) {
            assignSceneToGroup(icon.dataset.scene);
        }
    });

    on('refreshObsBtn', 'click', reinitializeObs);
    on('group-select', 'change', setGroup);
    on('newGroup', 'click', openGroupPopup);
    on('groupPopupCancel', 'click', closeGroupPopup);
    on('groupPopupOk', 'click', addGroup);
    on('groupPopup', 'keydown', handleGroupPopupKeydown);

    fetchGroups();
    startPolling(fetchObsData, POLL_INTERVAL_MS);
});

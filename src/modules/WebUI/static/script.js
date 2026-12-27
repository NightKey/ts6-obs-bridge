// Main dashboard: settings form, connection controls and status markers.

const STATE_POLL_MS = 3000;
const SETTLE_POLLS = 3;          // after an action, keep showing "Connecting..." for this many polls
const TEAMSPEAK_URL = '/teamspeak';
const OBS_URL = '/obs';

const SERVICES = {
    teamspeak: { marker: 'ts_status', connectButton: 'btnConnectTS', stateKey: 'teamspeak_connected', connected: false, pending: false, version: 0 },
    obs: { marker: 'obs_status', connectButton: 'btnConnectOBS', stateKey: 'OBS_connected', connected: false, pending: false, version: 0 }
};

const STATUS_LABELS = {
    connected: 'Connected',
    connecting: 'Connecting...',
    disconnecting: 'Disconnecting...',
    disconnected: 'Disconnected'
};

// Text fields that are filled from /settings (and their fallback values)
const SETTINGS_FIELDS = [
    'teamspeak_ip', 'teamspeak_port', 'teamspeak_api',
    'obs_ip', 'obs_port', 'obs_password',
    'blink_time', 'low_blink_interval', 'high_blink_interval'
];
const FIELD_DEFAULTS = { blink_time: 150, low_blink_interval: 1000, high_blink_interval: 3000 };

let settlePolls = 0;
let stateErrorShown = false;

/* ==========================================================================
   Collapsible sections
   ========================================================================== */
function setSectionExpanded(toggle, expanded) {
    toggle.classList.toggle('expanded', expanded);
    $(toggle.dataset.toggles)?.classList.toggle('hidden', !expanded);
}

function initSectionToggles() {
    document.querySelectorAll('[data-toggles]').forEach((toggle) => {
        const flip = () => setSectionExpanded(toggle, !toggle.classList.contains('expanded'));
        toggle.addEventListener('click', flip);
        toggle.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                flip();
            }
        });
    });
}

/* ==========================================================================
   Loading settings
   ========================================================================== */
async function loadSettings({ initial = false } = {}) {
    const data = await apiFetch('settings');
    if (!data) return;

    let missingCount = 0;
    SETTINGS_FIELDS.forEach((fieldId) => {
        const input = $(fieldId);
        const value = data[fieldId];
        if (value === null) missingCount++;

        if (input && value !== undefined && value !== null) {
            input.value = value;
        } else if (input && fieldId in FIELD_DEFAULTS) {
            input.value = FIELD_DEFAULTS[fieldId];
        }
    });

    // First visit with nothing configured: open both sections so the user can fill them in
    if (initial && missingCount > 2) {
        setSectionExpanded($('ts_hide'), true);
        setSectionExpanded($('obs_hide'), true);
        showError('No settings were present when starting the application!\nPlease save the settings!', 'Missing settings', true);
    }

    updateSliderVisuals();

    if (data.autoconnect !== undefined) {
        $('autoconnect').checked = Boolean(data.autoconnect);
        toggleConnectButtons(Boolean(data.autoconnect));
    }
    if (data.blink_enabled !== undefined) {
        $('blinking_enabled').checked = Boolean(data.blink_enabled);
        setBlinkingSlidersVisible(Boolean(data.blink_enabled));
    }
    if (data.user_mute_behavior !== undefined) {
        $('user_mute_behavior').checked = data.user_mute_behavior;
        setMuteBehaviorText(data.user_mute_behavior);
    }
    if (data.speak_start_animation_enabled !== undefined) {
        $('start_speaking_animation').checked = data.speak_start_animation_enabled;
    }
    if (data.speak_end_animation_enabled !== undefined) {
        $('stop_speaking_animation').checked = data.speak_end_animation_enabled;
    }
}

/* ==========================================================================
   Saving settings
   ========================================================================== */
async function saveSettings() {
    const textOrPlaceholder = (id) => $(id).value || $(id).placeholder;
    const intValue = (id) => parseInt($(id).value, 10);

    const payload = {
        teamspeak_ip: textOrPlaceholder('teamspeak_ip'),
        teamspeak_port: parseInt(textOrPlaceholder('teamspeak_port'), 10),
        teamspeak_api: $('teamspeak_api').value,
        user_mute_behavior: $('user_mute_behavior').checked,
        obs_ip: textOrPlaceholder('obs_ip'),
        obs_port: parseInt(textOrPlaceholder('obs_port'), 10),
        obs_password: $('obs_password').value,
        autoconnect: $('autoconnect').checked,
        blink_time: intValue('blink_time'),
        low_blink_interval: intValue('low_blink_interval'),
        high_blink_interval: intValue('high_blink_interval'),
        blink_enabled: $('blinking_enabled').checked,
        start_speaking_animation: $('start_speaking_animation').checked,
        stop_speaking_animation: $('stop_speaking_animation').checked
    };

    // On failure apiFetch has already shown the error popup
    const response = await apiPost('update_settings', payload, { button: 'btnSave' });
    if (response === null) return;

    alert('Settings saved successfully!');
    await loadSettings();
}

/* ==========================================================================
   Sliders
   ========================================================================== */
function updateSliderVisuals() {
    const blinkTime = $('blink_time');
    const lowInterval = $('low_blink_interval');
    const highInterval = $('high_blink_interval');
    const track = $('rangeTrack');

    if (blinkTime) {
        $('blink_time_val').textContent = `${blinkTime.value}ms`;
    }

    if (lowInterval && highInterval && track) {
        const min = parseInt(lowInterval.min, 10);
        const max = parseInt(lowInterval.max, 10);
        const low = parseInt(lowInterval.value, 10);
        const high = parseInt(highInterval.value, 10);

        // Highlight the selected part of the track
        const percentLeft = ((low - min) / (max - min)) * 100;
        const percentRight = ((high - min) / (max - min)) * 100;
        const idle = 'rgba(90, 101, 133, 0.4)';
        track.style.background = `linear-gradient(to right, ${idle} ${percentLeft}%, var(--color-sec-dark) ${percentLeft}%, var(--color-sec-dark) ${percentRight}%, ${idle} ${percentRight}%)`;
        $('blink_interval_val').textContent = `${(low / 1000).toFixed(1)}s - ${(high / 1000).toFixed(1)}s`;
    }
}

function initSliders() {
    const lowInput = $('low_blink_interval');
    const highInput = $('high_blink_interval');
    const MIN_GAP = 100;

    if (lowInput && highInput) {
        // Bring the slider being dragged to the front so the thumbs can't get stuck behind each other
        const bringToFront = (front, back) => {
            front.style.zIndex = '4';
            back.style.zIndex = '2';
        };
        ['mousedown', 'touchstart'].forEach((eventName) => {
            lowInput.addEventListener(eventName, () => { lowInput.style.zIndex = '4'; });
            highInput.addEventListener(eventName, () => { highInput.style.zIndex = '4'; });
        });

        lowInput.addEventListener('input', () => {
            bringToFront(lowInput, highInput);
            if (parseInt(lowInput.value, 10) > parseInt(highInput.value, 10) - MIN_GAP) {
                lowInput.value = parseInt(highInput.value, 10) - MIN_GAP;
            }
            updateSliderVisuals();
        });

        highInput.addEventListener('input', () => {
            bringToFront(highInput, lowInput);
            if (parseInt(highInput.value, 10) < parseInt(lowInput.value, 10) + MIN_GAP) {
                highInput.value = parseInt(lowInput.value, 10) + MIN_GAP;
            }
            updateSliderVisuals();
        });
    }

    $('blink_time')?.addEventListener('input', updateSliderVisuals);
}

/* ==========================================================================
   Connection status
   ========================================================================== */
// status: 'connected' | 'connecting' | 'disconnecting' | 'disconnected'
function setServiceStatus(service, status) {
    const marker = $(service.marker);
    if (!marker) return;

    marker.classList.remove('status-disconnected', 'status-connected', 'status-connecting');
    marker.classList.add(`status-${status === 'disconnecting' ? 'connecting' : status}`);

    const text = marker.querySelector('.status-text');
    if (text) text.textContent = STATUS_LABELS[status];

    $(service.connectButton).disabled = status !== 'disconnected';
}

// Polled every STATE_POLL_MS
async function checkConnectionState() {
    // Remember the versions, so an answer older than a connect result can be ignored
    const versions = new Map(Object.values(SERVICES).map((service) => [service, service.version]));
    const state = await apiFetch('state', {}, 'silent');

    if (!state) {
        // Only tell the user once per outage instead of every poll
        if (!stateErrorShown) {
            stateErrorShown = true;
            showError('Could not reach the server. Retrying...', 'Connection problem', true);
        }
        return;
    }
    stateErrorShown = false;

    for (const service of Object.values(SERVICES)) {
        const isConnected = state[service.stateKey];
        if (isConnected === undefined) continue;
        // A connect call is still running, or finished after this poll was sent
        if (service.pending || service.version !== versions.get(service)) continue;

        // While settling after an action, only react to real changes
        if (settlePolls === 0 || service.connected !== isConnected) {
            service.connected = isConnected;
            setServiceStatus(service, isConnected ? 'connected' : 'disconnected');

            // The TeamSpeak API token only exists once the client has authorized us
            if (service === SERVICES.teamspeak && isConnected && $('teamspeak_api').value === '') {
                await loadSettings();
            }
        }
    }

    if (settlePolls > 0) settlePolls--;
}

async function refreshStateAfterAction() {
    settlePolls = SETTLE_POLLS;
    await checkConnectionState();
}

/* ==========================================================================
   Connection actions
   ========================================================================== */
function warnTeamSpeakAuth() {
    if ($('teamspeak_api').value === '') {
        showError('Please authorize the application in TeamSpeak 6', 'Warning', true);
    }
}

// The connect calls answer true (connected) or false (failed).
// apiPost answers null if the request itself failed, and has then already shown a popup.
async function requestConnection(services, endpoint, buttonId, failureMessage) {
    services.forEach((service) => {
        service.pending = true;
        setServiceStatus(service, 'connecting');
    });

    let result = null;
    try {
        let temp = await apiPost(endpoint, undefined, { button: buttonId });
        result = temp.connected;
    } catch (error) {
        console.error(error);
        showError(failureMessage, 'Connection failed', true);
    } finally {
        services.forEach((service) => {
            service.pending = false;
            service.version++;
        });
    }

    if (result === false) showError(failureMessage, 'Connection failed', true, FAST_ERROR_POPUP_AUTO_HIDE_MS);
    return result;
}

async function connectService(service, endpoint, name) {
    if (service.connected || service.pending) return;

    const result = await requestConnection([service], endpoint, service.connectButton, `Could not connect to ${name}.`);
    service.connected = result === true;
    setServiceStatus(service, service.connected ? 'connected' : 'disconnected');

    // Fetch the TeamSpeak API token that was created during authorization
    if (service === SERVICES.teamspeak && service.connected && $('teamspeak_api').value === '') {
        await loadSettings();
    }
}

function connectToTeamspeak() {
    if (!SERVICES.teamspeak.connected) warnTeamSpeakAuth();
    return connectService(SERVICES.teamspeak, 'connect_teamspeak', 'TeamSpeak');
}

function connectToOBS() {
    return connectService(SERVICES.obs, 'connect_obs', 'OBS');
}

async function connectAllConnections() {
    const services = Object.values(SERVICES);
    if (services.some((service) => service.pending)) return;

    await requestConnection(services, 'connect_all', 'btnConnectAll', '');

    // One service may have connected while the other failed, so ask the server
    services.forEach((service) => setServiceStatus(service, service.connected ? 'connected' : 'disconnected'));
    settlePolls = 0;
    await checkConnectionState();
}

async function stopAllConnections() {
    Object.values(SERVICES).forEach((service) => {
        if (service.connected) setServiceStatus(service, 'disconnecting');
    });
    await apiPost('stop_all', undefined, { button: 'btnStop' });
    await refreshStateAfterAction();
}

// Show one "Connect All" button when auto-connect is on, otherwise one button per service
function toggleConnectButtons(isAutoConnect) {
    $('btnConnectAll')?.classList.toggle('hidden', !isAutoConnect);
    $('btnConnectTS')?.classList.toggle('hidden', isAutoConnect);
    $('btnConnectOBS')?.classList.toggle('hidden', isAutoConnect);
}

/* ==========================================================================
   Toggles (switches that save immediately)
   ========================================================================== */
// Sends the switch's new value. If the server rejects it, the switch is put back.
async function postToggle(endpoint, toggle) {
    const result = await apiPost(endpoint, { value: toggle.checked });
    if (result !== null) return true;

    toggle.checked = !toggle.checked;
    return false;
}

async function toggleAutoConnect() {
    const toggle = $('autoconnect');
    const saved = await postToggle('toggle_autoconnect', toggle);

    toggleConnectButtons(toggle.checked);
    if (saved && toggle.checked) {
        Object.values(SERVICES).forEach((service) => setServiceStatus(service, 'connecting'));
        settlePolls = SETTLE_POLLS;
        warnTeamSpeakAuth();
    }
}

async function toggleBlinking() {
    const toggle = $('blinking_enabled');
    await postToggle('set_blinking', toggle);
    setBlinkingSlidersVisible(toggle.checked);
}

function setBlinkingSlidersVisible(visible) {
    $('blinking-form-grid')?.classList.toggle('hidden', !visible);
}

function setMuteBehaviorText(leaves) {
    const text = $('user_mute_behavior_text');
    if (text) text.textContent = leaves ? 'Left' : 'Muted';
}

async function onMuteBehaviorChange() {
    const toggle = $('user_mute_behavior');
    setMuteBehaviorText(toggle.checked);
    await postToggle('set_user_mute_behavior', toggle);
    setMuteBehaviorText(toggle.checked);
}

function toggleMuteBehavior() {
    const toggle = $('user_mute_behavior');
    toggle.checked = !toggle.checked;
    return onMuteBehaviorChange();
}

/* ==========================================================================
   Startup
   ========================================================================== */
document.addEventListener('DOMContentLoaded', () => {
    initSectionToggles();
    initSliders();

    on('configForm', 'submit', (event) => event.preventDefault());
    on('btnSave', 'click', saveSettings);
    on('btnConnectAll', 'click', connectAllConnections);
    on('btnConnectTS', 'click', connectToTeamspeak);
    on('btnConnectOBS', 'click', connectToOBS);
    on('btnStop', 'click', stopAllConnections);
    on('ts_status', 'click', () => window.open(TEAMSPEAK_URL));
    on('obs_status', 'click', () => window.open(OBS_URL));

    on('autoconnect', 'change', toggleAutoConnect);
    on('blinking_enabled', 'change', toggleBlinking);
    on('user_mute_behavior', 'change', onMuteBehaviorChange);
    on('user_mute_behavior_text', 'click', toggleMuteBehavior);
    ['start_speaking_animation', 'stop_speaking_animation'].forEach((id) => {
        // These switches post to an endpoint named after their id
        on(id, 'change', () => postToggle(id, $(id)));
    });

    loadSettings({ initial: true });
    startPolling(checkConnectionState, STATE_POLL_MS);
});
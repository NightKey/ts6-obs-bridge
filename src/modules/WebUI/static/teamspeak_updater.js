const endpoint = '/teamspeak_user_map';
const reInit = '/teamspeak_re_init';
const newScene = '/new_scene';
const pollInterval = 2000; // Polls every 2 seconds

async function fetchUserMap() {
    try {
        const result = await apiFetch(endpoint, {}, 'throw');
        setSyncIndicator(result.client_connected);
        renderUsers(result.users, result.channel_connected);
    } catch (response) {
        console.error("Failed to fetch TeamSpeak data:", response.status);
        setSyncIndicator(false);
        const syncIndicator = document.getElementById('live-indicator');
        syncIndicator.classList.remove("connected", "disconnected")
        syncIndicator.classList.add("failed")
        let message = "Failed to load TeamSpeak connections. Retrying..."
        if (response.status === 503) {
            message = response.statusText
        }
        document.getElementById('userList').innerHTML = `
            <div class="empty-state">
                ${message}
            </div>`;
    }
}

function setSyncIndicator(connected) {
    const syncIndicator = document.getElementById('live-indicator');
    syncIndicator.classList.remove("connected", "disconnected", "failed");
    syncIndicator.classList.add(connected ? "connected" : "disconnected");
    syncIndicator.innerText = connected ? "connected" : "disconnected";
}

function renderUsers(users, channel_connected) {
    const listContainer = document.getElementById('userList');

    if (!channel_connected) {
        listContainer.innerHTML = '<div class="empty-state">Not connected to a channel</div>';
        return;
    }

    if (!users || users.length === 0) {
        listContainer.innerHTML = '<div class="empty-state">Channel is empty</div>';
        return;
    }

    // Map server statuses to clean CSS classes
    const statusClassMap = {
        'Quiet': 'status-quiet',
        'Speaking': 'status-speaking',
        'Muted': 'status-muted',
        'Left': 'status-left'
    };

    // Build structural list components safely using map/join strings
    // Build structural list components safely using map/join strings
    listContainer.innerHTML = users.map((user, index) => {
        const statusClass = statusClassMap[user.status] || 'status-quiet';
        const initials = user.name ? user.name.substring(0, 2).toUpperCase() : '??';

        return `
            <li class="user-item ${statusClass}" data-id="${escapeHTML(user.id)}">
                <div class="user-info">
                    <div class="avatar">${escapeHTML(initials)}</div>
                    <div class="user-details">
                        <span class="user-name">${escapeHTML(user.name)}</span>
                        <span class="user-id">ID: ${escapeHTML(user.id)}</span>
                    </div>
                </div>
                <span class="${user.valid ? 'status-badge' : 'status-badge clickable'}" data-name="${user.name}">${user.valid ? escapeHTML(user.status) : 'Create Scene'}</span>
            </li>
        `;
    }).join('');

    // innerHTML drops any listeners, so attach them after rendering
    listContainer.querySelectorAll('.clickable').forEach(button => {
        button.addEventListener('click', () => {
            request_new_scene(button.dataset.name).then();
        });
    });
}

async function request_new_scene(user_name) {
    apiFetch(newScene, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({ "value": user_name })
    });
}

// Simple helper to prevent XSS injection issues from arbitrary usernames
function escapeHTML(str) {
    return String(str).replace(/&/g, '&amp;')
                      .replace(/</g, '&lt;')
                      .replace(/>/g, '&gt;')
                      .replace(/"/g, '&quot;');
}

// Initialize execution loop once script handles parse initialization
fetchUserMap();
setInterval(fetchUserMap, pollInterval);
document.addEventListener('DOMContentLoaded', () => {
   document.getElementById('refreshTSBtn')?.addEventListener('click', () => {
       fetch(reInit).then(result => {

       });
   });
});
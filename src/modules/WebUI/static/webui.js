// WebUI configuration page.

async function loadSettings() {
    const data = await apiFetch('get_settings');
    if (!data) return;

    if (data.host !== undefined) $('host').value = data.host;
    if (data.port !== undefined) $('port').value = data.port;
}

async function changeWebui() {
    const host = $('host').value.trim();
    const port = $('port').value.trim();

    if (!host || !port) {
        showError('Please fill out both the Host and Port fields.', 'Empty fields');
        return;
    }

    const response = await apiPost('change_webui', { host, port }, { button: 'submit-btn' });
    if (response === null) return;

    const submitBtn = $('submit-btn');
    submitBtn.disabled = true;
    submitBtn.textContent = 'Redirecting in 2s...';
    setTimeout(() => {
        window.location.href = `http://${host}:${port}`;
    }, 2000);
}

document.addEventListener('DOMContentLoaded', () => {
    loadSettings();

    on('submit-btn', 'click', changeWebui);
    document.querySelectorAll('#webui-form input').forEach((input) => {
        input.addEventListener('keydown', (event) => {
            if (event.key === 'Enter') {
                event.preventDefault();
                changeWebui();
            }
        });
    });
});

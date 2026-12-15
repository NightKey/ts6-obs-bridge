// Shared request helpers used by script.js, webui.js, obs_updater.js and teamspeak_updater.js.
// Requires common.js (showError, setButtonLoading).
//
// apiFetch(url, options, errorMode)
//   options    - normal fetch options, plus:
//                  button:     element or id; shows the loading state for the duration of the call
//                  errorTitle: title for the error popup (default: "API Error on [url]")
//   errorMode  - what happens on a failed request:
//                  'popup'  (default) show an error popup and return null
//                  'throw'            throw the Response so the caller can inspect status / statusText
//                  'silent'           return null without showing or throwing anything
//   Returns the parsed JSON body on success ({} if the body was empty).
//
// apiPost(url, data, options, errorMode)
//   Same as apiFetch, but sends a POST with `data` as a JSON body (omit `data` for an empty POST).

const API_ERROR_MODES = Object.freeze({
    POPUP: 'popup',
    THROW: 'throw',
    SILENT: 'silent'
});

// fetch() only rejects when the server can't be reached at all. Wrap that in a
// Response so every failure goes through the same error handling.
async function sendRequest(url, options) {
    try {
        return await fetch(url, options);
    } catch (error) {
        return new Response(null, { status: 599, statusText: 'Network error' });
    }
}

// Turns a failed Response into a readable message.
// Flask-style 500 pages are HTML, so the text is pulled out of the document.
async function getErrorMessage(response) {
    let message = response.statusText || `HTTP ${response.status}`;
    if (response.status === 500) {
        const text = await response.text();
        const doc = new DOMParser().parseFromString(text, 'text/html');
        message = doc.body.lastChild?.data ?? text;
    }
    return message;
}

async function parseBody(response) {
    const text = await response.text();
    if (!text) return {};
    try {
        return JSON.parse(text);
    } catch {
        return text;
    }
}

async function apiFetch(url, options = {}, errorMode = API_ERROR_MODES.POPUP) {
    const { button, errorTitle, ...fetchOptions } = options;

    setButtonLoading(button, true);
    try {
        const response = await sendRequest(url, fetchOptions);
        if (response.ok) {
            return await parseBody(response);
        }

        switch (errorMode) {
            case API_ERROR_MODES.THROW:
                throw response;
            case API_ERROR_MODES.SILENT:
                return null;
            default:
                showError(await getErrorMessage(response), errorTitle ?? `API Error on [${url}]`);
                return null;
        }
    } finally {
        setButtonLoading(button, false);
    }
}

function apiPost(url, data, options = {}, errorMode) {
    const init = { method: 'POST', ...options };
    if (data !== undefined) {
        init.headers = { 'Content-Type': 'application/json', ...options.headers };
        init.body = JSON.stringify(data);
    }
    return apiFetch(url, init, errorMode);
}

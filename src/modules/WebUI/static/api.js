// Shared fetch helper used by script.js, webui.js, obs_updater.js and teamspeak_updater.js.
//
// Error handling modes (third argument):
//   'popup'  (default) - show an error popup via showError() (if the page defines it) and return null
//   'throw'            - throw the Response object, so the caller can inspect status / statusText
//   'silent'           - return null without showing or throwing anything
//
// Returns the parsed JSON body on success.

const API_ERROR_MODES = Object.freeze({
    POPUP: 'popup',
    THROW: 'throw',
    SILENT: 'silent'
});

// Turns a failed Response into a readable message.
// Flask-style 500 pages are HTML, so the text is pulled out of the document.
async function getErrorMessage(response) {
    let errorMessage = response.statusText;
    if (response.status === 500) {
        const text = await response.text();
        const doc = new DOMParser().parseFromString(text, 'text/html');
        errorMessage = doc.body.lastChild?.data ?? text;
    }
    return errorMessage;
}

async function apiFetch(url, options = {}, errorMode = API_ERROR_MODES.POPUP) {
    const response = await fetch(url, options);
    if (response.ok) {
        return await response.json();
    }

    switch (errorMode) {
        case API_ERROR_MODES.THROW:
            throw response;
        case API_ERROR_MODES.SILENT:
            return null;
        default: {
            const message = await getErrorMessage(response);
            // Not every page defines showError (e.g. the TeamSpeak page)
            if (typeof showError === 'function') {
                showError(message, `API Error on [${url}]`);
            } else {
                console.error(`API Error on [${url}]:`, message);
            }
            return null;
        }
    }
}
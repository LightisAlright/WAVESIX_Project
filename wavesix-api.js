/* API transport for the demo when served by the WAVESIX backend. */
if (window.location.protocol !== 'file:' && window.location.pathname === '/demo') {
    window.WavesixApi = async function request(path, {method = 'GET', body, signal} = {}) {
        const response = await fetch(path, {
            method,
            signal,
            cache: 'no-store',
            ...(body === undefined ? {} : {
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(body),
            }),
        });
        if (response.status === 204) return null;
        if (!response.ok) {
            const data = await response.json().catch(() => null);
            throw new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${response.status})`);
        }
        return response.json();
    };
}

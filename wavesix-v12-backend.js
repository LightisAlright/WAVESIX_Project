// The standalone file keeps its browser-local demo. /demo uses the backend.
const api = window.WavesixApi;
let serverProfiles, serverLogs = [], serverHome, serverExperiment, serverWatch;
let profileRequest, insightRequest, writePending = false;
const serverReports = new Map();
const staleReports = new Set();
const insightMessages = new Map();

function reportSource() {
    const report = serverReports.get(uid);
    if (!report) return '';
    const source = report.source === 'live' ? 'Live analysis' : 'Bundled snapshot';
    const generated = new Date(report.report_generated_at);
    const timestamp = Number.isNaN(generated.getTime()) ? '' : ' · ' + generated.toLocaleString('en-GB');
    return source + timestamp + (staleReports.has(uid) ? ' · Saved logs have changed. Refresh insight to update.' : '');
}

function reportChart(chart) {
    if (!chart) return '';
    return `<section class="section"><h3>${esc(chart.title)}</h3>
        <p class="muted">${esc(chart.description)}</p>
        ${chart.points.map(point => `<div class="section">
            <div class="row"><span>${esc(point.label)}</span><b>${esc(point.value)}${esc(chart.y_axis.unit)}</b></div>
            <div class="bar" aria-hidden="true"><div style="width:${Number(point.value)}%"></div></div>
            ${point.sample_size == null ? '' : `<small>${esc(point.sample_size)} paired observations</small>`}
        </div>`).join('')}
        ${chart.limitations.map(text => `<p class="muted">${esc(text)}</p>`).join('')}
    </section>`;
}

function serverInsightCards() {
    const report = serverReports.get(uid);
    const message = insightMessages.get(uid);
    return `<section aria-label="Engine insights">
        <div class="row"><p class="fresh" id="reportSource">${esc(reportSource())}</p>
        <button class="link" id="refreshBackend" ${insightRequest ? 'disabled' : ''}>Refresh insight</button></div>
        <p class="status" id="insightStatus" role="status">${esc(message || '')}</p>
        ${report && !report.insights.length ? `<article class="card"><h2>Not enough evidence yet</h2>
            ${report.limitations.map(text => `<p>${esc(text)}</p>`).join('')}</article>` : ''}
        ${report?.insights.map(insight => `<article class="card section">
            <h2>${esc(insight.title)}</h2><p>${esc(insight.summary)}</p>
            <p class="notice">${esc(insight.evidence_text)}</p>
            <details><summary>Evidence and confidence</summary>
                <p><b>${esc(insight.confidence.level)} confidence</b> · ${esc(insight.confidence.explanation)}</p>
                <p>${esc(insight.evidence.paired_observations)} paired observations</p>
                <ul>${insight.limitations.map(text => `<li>${esc(text)}</li>`).join('')}</ul>
            </details>
            ${reportChart(insight.chart)}
        </article>`).join('') || ''}
    </section>`;
}

function userPath(userId = uid) {
    return '/users/' + encodeURIComponent(userId);
}

function connectionStatus(message) {
    const status = $('#backendStatus');
    status.textContent = message;
    status.hidden = !message;
}

function serverEntries() {
    return Object.fromEntries(serverLogs.map(row => {
        const categories = {};
        for (const [name, fields] of Object.entries(logFields)) {
            const values = Object.fromEntries(Object.entries(fields)
                .filter(([, index]) => row[index] != null)
                .map(([field, index]) => [field, row[index]]));
            if (Object.keys(values).length) categories[name] = values;
        }
        if (row[2] === today && serverWatch) {
            const label = 'Simulated Apple Watch via Apple Health';
            if (serverWatch.steps_source === 'simulated_apple_watch' && categories.Movement) {
                categories.Movement['Step source'] = label;
            }
            if (serverWatch.sleep_source === 'simulated_apple_watch' && categories.Sleep) {
                categories.Sleep['Sleep source'] = label;
                categories.Sleep['Sleep minutes'] = serverWatch.sleep_minutes;
            }
        }
        return [row[2], categories];
    }));
}

function activeExperiment() {
    return api ? serverExperiment : read(key('experiment'), null);
}

function cancelInsightRequest() {
    if (!insightRequest) return;
    insightRequest.controller.abort();
    insightMessages.delete(insightRequest.userId);
    insightRequest = null;
}

async function loadProfile() {
    profileRequest?.abort();
    cancelInsightRequest();
    const controller = new AbortController();
    profileRequest = controller;
    const options = {signal: controller.signal};
    serverLogs = [];
    serverHome = serverExperiment = serverWatch = null;
    connectionStatus('Loading profile…');
    render();
    try {
        const profiles = serverProfiles ?? await api('/users', options);
        if (controller.signal.aborted) return;
        serverProfiles = profiles;
        if (!serverProfiles.length) throw new Error('Start the backend with python -m app.demo to load the bundled profiles.');
        if (!serverProfiles.some(profile => profile.id === uid)) uid = serverProfiles[0].id;
        const path = userPath();
        const [logs, summary, experiment] = await Promise.all([
            api(path + '/logs', options), api(path + '/home', options),
            api(path + '/experiments/active', options),
        ]);
        if (controller.signal.aborted) return;
        const watch = logs.some(row => row[2] === today)
            ? await api(path + '/wearables/apple-watch/' + today, options) : null;
        if (controller.signal.aborted) return;
        serverLogs = logs;
        serverHome = summary;
        serverExperiment = experiment;
        serverWatch = watch;
        connectionStatus('');
        render();
        void refreshInsight();
    } catch (error) {
        if (!controller.signal.aborted) connectionStatus(error.message + ' Reload to retry.');
    }
}

async function refreshInsight(force = false) {
    if (!api || !serverHome || insightRequest || (force && writePending)) return;
    if (!force && serverReports.has(uid)) return;
    const controller = new AbortController();
    const userId = uid;
    const request = {controller, userId};
    insightRequest = request;
    const path = userPath(userId) + '/insight-report';
    insightMessages.set(userId, force ? 'Refreshing insight…' : 'Loading bundled insights…');
    if (page === 'home' || page === 'discover') render();
    try {
        const report = await api(path + (force ? '/refresh' : ''), {
            method: force ? 'POST' : 'GET', signal: controller.signal,
        });
        if (controller.signal.aborted || uid !== userId) return;
        if (report.user_id !== userId) throw new Error('Insight profile mismatch');
        serverReports.set(userId, report);
        if (force) staleReports.delete(userId);
        insightMessages.delete(userId);
    } catch (error) {
        if (!controller.signal.aborted && uid === userId) {
            insightMessages.set(userId, 'Insights unavailable. Try refreshing again.');
        }
    } finally {
        if (insightRequest === request) {
            insightRequest = null;
            if (page === 'home' || page === 'discover') render();
        }
    }
}

async function saveServerChange(pathSuffix, method, body, onSaved, refresh = false) {
    if (!serverHome || writePending) {
        connectionStatus(writePending ? 'A save is already in progress.' : 'Wait for the profile to load, then retry.');
        return false;
    }
    writePending = true;
    if (refresh) cancelInsightRequest();
    const userId = uid;
    const profile = profileRequest;
    connectionStatus('Saving…');
    try {
        const result = await api(userPath(userId) + pathSuffix, {method, body});
        if (profile !== profileRequest) {
            if (uid === userId) void loadProfile();
            return false;
        }
        onSaved(result);
        connectionStatus('Saved.');
        render();
        return true;
    } catch (error) {
        if (profile === profileRequest) connectionStatus('Could not save. ' + error.message);
        return false;
    } finally {
        writePending = false;
        if (refresh && uid === userId && !serverReports.has(userId)) void refreshInsight();
    }
}

function acceptLog(row) {
    serverLogs = serverLogs.filter(existing => existing[2] !== row[2]);
    serverLogs.push(row);
    serverLogs.sort((a, b) => a[2].localeCompare(b[2]));
    serverHome.logged_days = serverLogs.length;
    serverHome.last_log_date = serverLogs.at(-1)[2];
    staleReports.add(uid);
}

const measurementHeaders = [
    null, null, null, null, 'Sleep: duration', 'Sleep: quality',
    'Nutrition: caffeine drinks', 'Nutrition: alcohol units', 'Nutrition: water glasses',
    'Nutrition: gluten or dairy eaten', 'Nutrition: meat eaten',
    'Movement: steps', 'Movement: minutes walked', 'Movement: exercise type',
    'Movement: exercise minutes', 'Movement: exercised with', 'Relaxation: minutes',
    'Relaxation: activity', 'Relationships: people seen face to face',
    'Relationships: how nourishing (1-5)', 'Self: mood (1-5)', 'Self: energy (1-5)',
    'Self: stress (1-5)', 'Self: pain (0-10)', 'Self: bloating (0-10)', 'Self: note',
    'Weather: temperature (°C)', 'Weather: conditions', 'Weather: minutes spent outside',
    'Nutrition: meal', 'Nutrition: estimated kcal', 'Nutrition: food items',
    'Nutrition: photo uncertainty', 'Nutrition: portion g', 'Nutrition: meal source',
    'Nutrition: calorie source', 'Nutrition: note', 'Weather: source', 'Weather: note',
    'Movement: intensity', 'Self: pain location', 'Self: pain type',
    'Self: bloating timing', 'Self: bloating discomfort',
];

function saveServerLog(day, category, values) {
    const measurements = {};
    const existing = serverLogs.find(row => row[2] === day);
    for (const [field, index] of Object.entries(logFields[category])) {
        if (!Object.hasOwn(values, field) && !values._edited) continue;
        let value = asValue(values[field], index);
        if (field === 'Exercise type') value = ({Running:'Run', Swimming:'Swim', Walking:'Walk'})[value] ?? value;
        if (field === 'Exercised with') value = ({
            'In a group or class':'Group or class', 'Partner or friend':'With a partner or friend',
        })[value] ?? value;
        if (value !== (existing?.[index] ?? null)) measurements[measurementHeaders[index]] = value;
    }
    if (!Object.keys(measurements).length) {
        connectionStatus('No changes to save.');
        return false;
    }
    return saveServerChange('/logs/' + day, 'PATCH', {measurements}, row => {
        if (day === today && serverWatch) {
            if (Object.hasOwn(measurements, 'Movement: steps')) serverWatch.steps_source = null;
            if (Object.hasOwn(measurements, 'Sleep: duration')) serverWatch.sleep_source = null;
        }
        timeDate = day;
        acceptLog(row);
    }, true);
}

function startExperiment(title, action, measure) {
    if (api) {
        return saveServerChange('/experiments', 'POST', {title, action, measure, start_date: today}, result => {
            serverExperiment = result;
            expDay = 0;
        });
    }
    save(key('experiment'), {title, action, measure, startDate: today, days: {}});
    expDay = 0;
    render();
}

function stopExperiment() {
    if (!confirm(api ? 'Stop this experiment?' : 'Stop this experiment and clear its check-ins?')) return;
    if (api) {
        return saveServerChange('/experiments/' + serverExperiment.id, 'PATCH', {status: 'stopped'}, () => {
            serverExperiment = null;
            expDay = 0;
        });
    }
    save(key('experiment'), null);
    expDay = 0;
    render();
}

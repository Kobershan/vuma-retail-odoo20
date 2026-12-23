/* Vuma Import Middleware — mapper UI.
 *
 * One state object drives everything: upload -> suggest mapping (from a
 * saved profile when the source ERP is recognised, otherwise from the
 * built-in rules) -> tweak the two-column mapping -> live 5-row preview ->
 * commit. Vanilla JS, no build step. */

'use strict';

(function () {

    var API = {
        upload: '/vuma/import/upload',
        schema: '/vuma/import/schema',
        automap: '/vuma/import/automap',
        preview: '/vuma/import/preview',
        commit: '/vuma/import/commit',
        profiles: '/vuma/import/profiles',
        profileSave: '/vuma/import/profiles/save',
        profileDelete: '/vuma/import/profiles/delete',
    };

    var MAX_BYTES = 20 * 1024 * 1024;

    var state = {
        fileId: null,
        fileName: '',
        companyId: null,
        companyName: '',
        schemaType: 'product',
        headers: [],
        headerRow: 1,
        rowCount: 0,
        samples: {},
        mapping: {},
        confidences: {},
        profile: null,
        targets: [],
        groups: [],
        profiles: [],
        preview: { columns: [], rows: [] },
    };

    var el = {};

    /* ---------------------------------------------------------------- */
    /* Small helpers                                                     */
    /* ---------------------------------------------------------------- */

    function $(id) { return document.getElementById(id); }

    function post(url, body) {
        return fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body || {}),
        }).then(handleJson);
    }

    function get(url) {
        return fetch(url, { method: 'GET' }).then(handleJson);
    }

    function handleJson(response) {
        return response.json().catch(function () { return null; })
            .then(function (payload) {
                if (!response.ok || (payload && payload.error)) {
                    throw new Error(
                        (payload && payload.error) ||
                        'Request failed (' + response.status + ')');
                }
                return payload;
            });
    }

    var toastTimer = null;
    function toast(message, isError) {
        if (!el.toast) { return; }
        el.toast.textContent = message;
        el.toast.classList.toggle('is-error', !!isError);
        el.toast.hidden = false;
        clearTimeout(toastTimer);
        toastTimer = setTimeout(function () { el.toast.hidden = true; }, 4200);
    }

    function setBusy(button, busy, busyLabel) {
        if (!button) { return; }
        if (busy) {
            button.dataset.label = button.textContent;
            if (busyLabel) { button.textContent = busyLabel; }
            button.classList.add('is-busy');
            button.disabled = true;
        } else {
            button.textContent = button.dataset.label || button.textContent;
            button.classList.remove('is-busy');
            button.disabled = false;
        }
    }

    function escapeHtml(text) {
        return String(text == null ? '' : text)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    /* ---------------------------------------------------------------- */
    /* Rendering — file bar, tabs, profiles, chips, table, preview       */
    /* ---------------------------------------------------------------- */

    function renderFileBar() {
        var parts = [];
        parts.push('<span class="vi-file-name">' + escapeHtml(state.fileName) + '</span>');
        parts.push('<span class="vi-pill">' + state.rowCount.toLocaleString() + ' data rows</span>');
        parts.push('<span class="vi-pill">header row ' + state.headerRow + '</span>');
        parts.push('<span class="vi-pill">' + state.headers.length + ' columns</span>');
        if (state.profile) {
            parts.push('<span class="vi-pill vi-pill-profile">Profile: ' +
                escapeHtml(state.profile.name) + '</span>');
        }
        parts.push('<button type="button" class="vi-restart" id="viRestart">Upload a different file</button>');
        el.fileBar.innerHTML = parts.join('');
        $('viRestart').addEventListener('click', restart);
    }

    function renderTabs() {
        Array.prototype.forEach.call(document.querySelectorAll('.vi-tab'), function (tab) {
            var active = tab.dataset.schema === state.schemaType;
            tab.classList.toggle('is-active', active);
            tab.setAttribute('aria-selected', active ? 'true' : 'false');
        });
    }

    function renderProfiles() {
        var select = el.profileSelect;
        select.innerHTML = '';
        var none = document.createElement('option');
        none.value = '';
        none.textContent = state.profiles.length
            ? '— choose a mapping —' : '— none saved yet —';
        select.appendChild(none);
        state.profiles.forEach(function (profile) {
            var option = document.createElement('option');
            option.value = String(profile.id);
            option.textContent = profile.name +
                (profile.sourceSystem ? ' · ' + profile.sourceSystem : '');
            select.appendChild(option);
        });
        if (state.profile) {
            select.value = String(state.profile.id);
        }
        var has = state.profiles.length > 0;
        el.applyProfile.disabled = !has;
        el.deleteProfile.disabled = !has;
    }

    function mappedTargets() {
        var mapped = {};
        Object.keys(state.mapping).forEach(function (source) {
            var target = state.mapping[source];
            if (target) { mapped[target] = source; }
        });
        return mapped;
    }

    function renderRequired() {
        var mapped = mappedTargets();
        var chips = [];
        state.targets.forEach(function (target) {
            if (!target.required) { return; }
            var ok = !!mapped[target.key];
            chips.push('<span class="vi-chip ' + (ok ? 'vi-chip-ok' : 'vi-chip-missing') + '">' +
                (ok ? '✓' : '✕') + ' ' + escapeHtml(target.label) +
                (ok ? '' : ' — required') + '</span>');
        });
        if (state.schemaType === 'product') {
            var hasKey = !!(mapped.barcode || mapped.sku);
            chips.push('<span class="vi-chip ' + (hasKey ? 'vi-chip-key' : 'vi-chip-missing') + '">' +
                (hasKey ? '✓' : '✕') + ' Match existing by: Barcode or SKU</span>');
        }
        el.required.innerHTML = chips.join('');
        el.commit.disabled = !requiredSatisfied();
    }

    function requiredSatisfied() {
        var mapped = mappedTargets();
        for (var i = 0; i < state.targets.length; i++) {
            if (state.targets[i].required && !mapped[state.targets[i].key]) {
                return false;
            }
        }
        if (state.schemaType === 'product' && !(mapped.barcode || mapped.sku)) {
            return false;
        }
        return Object.keys(state.mapping).length > 0;
    }

    var BADGES = {
        profile: ['vi-badge-profile', 'Saved mapping'],
        rule: ['vi-badge-rule', 'Rule'],
        exact: ['vi-badge-exact', 'Exact'],
        fuzzy: ['vi-badge-fuzzy', 'Fuzzy'],
        manual: ['vi-badge-manual', 'Chosen'],
        ignored: ['vi-badge-ignored', 'Ignored by profile'],
        none: ['vi-badge-none', 'Not mapped'],
    };

    function badgeHtml(conf) {
        var via = (conf && conf.via) || 'none';
        var badge = BADGES[via] || BADGES.none;
        var text = badge[1];
        if (via === 'fuzzy' && conf.score) {
            text += ' ' + Math.round(conf.score * 100) + '%';
        }
        return '<span class="vi-badge ' + badge[0] + '">' + escapeHtml(text) + '</span>';
    }

    function buildSelect(source, current) {
        var select = document.createElement('select');
        select.className = 'vi-sel';
        select.dataset.source = source;
        select.setAttribute('aria-label', 'Map "' + source + '" to');

        var ignore = document.createElement('option');
        ignore.value = '';
        ignore.textContent = '— Ignore —';
        select.appendChild(ignore);

        var taken = mappedTargets();
        state.groups.forEach(function (group) {
            var inGroup = state.targets.filter(function (t) { return t.group === group; });
            if (!inGroup.length) { return; }
            var optgroup = document.createElement('optgroup');
            optgroup.label = group;
            inGroup.forEach(function (target) {
                var option = document.createElement('option');
                option.value = target.key;
                option.textContent = target.label + (target.keyField ? ' ★' : '');
                if (target.help) { option.title = target.help; }
                if (taken[target.key] && taken[target.key] !== source && !target.multiple) {
                    option.disabled = true;
                }
                optgroup.appendChild(option);
            });
            select.appendChild(optgroup);
        });
        select.value = current || '';
        select.addEventListener('change', function () {
            onMapChange(source, select.value);
        });
        return select;
    }

    function renderMappingTable() {
        var body = el.mapBody;
        body.innerHTML = '';
        state.headers.forEach(function (header) {
            var target = state.mapping[header] || '';
            var conf = state.confidences[header] || { via: 'none' };
            var tr = document.createElement('tr');
            if (!target) { tr.classList.add('vi-row-unmapped'); }

            var tdSource = document.createElement('td');
            var cell = document.createElement('div');
            cell.className = 'vi-src-cell';
            var name = document.createElement('span');
            name.className = 'vi-src-name';
            name.innerHTML = badgeHtml(conf) + ' ' + escapeHtml(header);
            cell.appendChild(name);
            var sample = state.samples[header];
            if (sample) {
                var sampleEl = document.createElement('span');
                sampleEl.className = 'vi-sample';
                sampleEl.textContent = 'e.g. ' + sample;
                cell.appendChild(sampleEl);
            }
            tdSource.appendChild(cell);

            var tdMap = document.createElement('td');
            var mapCell = document.createElement('div');
            mapCell.className = 'vi-map-cell';
            mapCell.appendChild(buildSelect(header, target));
            tdMap.appendChild(mapCell);

            tr.appendChild(tdSource);
            tr.appendChild(tdMap);
            body.appendChild(tr);
        });
        renderIgnoredNote();
    }

    function renderIgnoredNote() {
        var unmapped = state.headers.filter(function (header) {
            return !state.mapping[header];
        });
        if (!unmapped.length) {
            el.ignoredNote.innerHTML = '<strong>All columns mapped.</strong> ' +
                'Nothing from your file will be dropped.';
        } else {
            el.ignoredNote.innerHTML = '<strong>Will be ignored (' +
                unmapped.length + '):</strong> ' +
                escapeHtml(unmapped.join(', ')) +
                ' — map them above if they carry data we should keep.';
        }
    }

    function refreshTaken() {
        var taken = mappedTargets();
        Array.prototype.forEach.call(
            document.querySelectorAll('#viMapBody .vi-sel'), function (select) {
                var source = select.dataset.source;
                Array.prototype.forEach.call(select.options, function (option) {
                    if (!option.value) { return; }
                    option.disabled =
                        !!taken[option.value] && taken[option.value] !== source;
                });
            });
    }

    function renderPreview() {
        var table = el.preview;
        var columns = state.preview.columns || [];
        var rows = state.preview.rows || [];
        if (!columns.length) {
            table.innerHTML = '';
            el.previewEmpty.hidden = false;
            return;
        }
        el.previewEmpty.hidden = true;
        var html = ['<thead><tr>'];
        columns.forEach(function (column) {
            html.push('<th title="from: ' + escapeHtml(column.source) + '">' +
                escapeHtml(column.label) +
                '<small>' + escapeHtml(column.source) + '</small></th>');
        });
        html.push('</tr></thead><tbody>');
        rows.forEach(function (row) {
            html.push('<tr>');
            row.forEach(function (value) {
                if (value === null || value === undefined || value === '') {
                    html.push('<td class="vi-empty">—</td>');
                } else if (value === true) {
                    html.push('<td>Yes</td>');
                } else if (value === false) {
                    html.push('<td>No</td>');
                } else {
                    html.push('<td title="' + escapeHtml(value) + '">' +
                        escapeHtml(value) + '</td>');
                }
            });
            html.push('</tr>');
        });
        html.push('</tbody>');
        table.innerHTML = html.join('');
    }

    function renderAll() {
        renderFileBar();
        renderTabs();
        renderProfiles();
        renderRequired();
        renderMappingTable();
        renderPreview();
    }

    /* ---------------------------------------------------------------- */
    /* Mapping interaction                                               */
    /* ---------------------------------------------------------------- */

    function onMapChange(source, target) {
        state.mapping[source] = target || '';
        if (target) {
            var definition = null;
            state.targets.forEach(function (t) {
                if (t.key === target) { definition = t; }
            });
            if (!definition || !definition.multiple) {
                // one source per target: clear whoever held it before
                Object.keys(state.mapping).forEach(function (other) {
                    if (other !== source && state.mapping[other] === target) {
                        state.mapping[other] = '';
                        state.confidences[other] = { via: 'none', target: null };
                    }
                });
            }
            state.confidences[source] = { via: 'manual', target: target };
        } else {
            state.confidences[source] = { via: 'none', target: null };
        }
        refreshTaken();
        renderRequired();
        renderIgnoredNote();
        // badges of the cleared rows need an update too
        Array.prototype.forEach.call(
            document.querySelectorAll('#viMapBody tbody tr'), function (tr, index) {
                var header = state.headers[index];
                if (!header) { return; }
                var conf = state.confidences[header] || { via: 'none' };
                var nameEl = tr.querySelector('.vi-src-name');
                if (nameEl) {
                    nameEl.innerHTML = badgeHtml(conf) + ' ' + escapeHtml(header);
                }
                tr.classList.toggle('vi-row-unmapped', !state.mapping[header]);
            });
        schedulePreview();
    }

    var previewTimer = null;
    function schedulePreview() {
        clearTimeout(previewTimer);
        previewTimer = setTimeout(refreshPreview, 300);
    }

    function refreshPreview() {
        if (!state.fileId) { return; }
        return post(API.preview, {
            fileId: state.fileId,
            columnMappings: state.mapping,
        }).then(function (preview) {
            state.preview = preview;
            renderPreview();
        }).catch(function (error) {
            toast(error.message, true);
        });
    }

    /* ---------------------------------------------------------------- */
    /* Server calls                                                      */
    /* ---------------------------------------------------------------- */

    function refreshSchema() {
        return get(API.schema + '?schema_type=' + state.schemaType)
            .then(function (schema) {
                state.targets = schema.targets;
                state.groups = schema.groups;
            });
    }

    function runAutomap(profileId) {
        return post(API.automap, {
            fileId: state.fileId,
            schemaType: state.schemaType,
            profileId: profileId || null,
        }).then(function (payload) {
            state.headers = payload.headers;
            state.mapping = payload.mapping;
            state.confidences = payload.confidences;
            state.profile = payload.profile;
            state.preview = payload.preview;
            renderAll();
        });
    }

    function loadProfiles() {
        return get(API.profiles + '?schema_type=' + state.schemaType)
            .then(function (data) {
                state.profiles = data.profiles || [];
                renderProfiles();
            });
    }

    function applyUpload(payload) {
        state.fileId = payload.fileId;
        state.fileName = payload.fileName;
        state.schemaType = payload.schemaType;
        state.headers = payload.headers;
        state.headerRow = payload.headerRow;
        state.rowCount = payload.rowCount;
        state.samples = payload.samples || {};
        state.mapping = payload.mapping;
        state.confidences = payload.confidences;
        state.profile = payload.profile;
        state.preview = payload.preview;

        el.dropSection.hidden = true;
        el.mapperSection.hidden = false;
        el.resultSection.hidden = true;
        el.uploadError.hidden = true;

        return refreshSchema().then(function () {
            renderAll();
            return loadProfiles();
        });
    }

    function handleFile(file) {
        if (!file) { return; }
        var name = (file.name || '').toLowerCase();
        if (!/\.(xls|xlsx|csv)$/.test(name)) {
            showUploadError('"' + file.name + '" is not a spreadsheet — ' +
                'only .xls, .xlsx and .csv files are accepted.');
            return;
        }
        if (file.size > MAX_BYTES) {
            showUploadError('The file is larger than 20 MB — please split it first.');
            return;
        }
        var companyId = el.companySelect ? el.companySelect.value : '';
        if (!companyId) {
            showUploadError('Choose the company this upload belongs to first.');
            return;
        }
        state.companyId = companyId;
        state.companyName = el.companySelect.options[el.companySelect.selectedIndex].text;
        el.uploadError.hidden = true;
        el.uploading.hidden = false;
        el.dropzone.classList.add('is-busy');

        var form = new FormData();
        form.append('file', file);
        form.append('company_id', companyId);
        fetch(API.upload, { method: 'POST', body: form })
            .then(handleJson)
            .then(applyUpload)
            .catch(function (error) {
                showUploadError(error.message);
            })
            .then(function () {
                el.uploading.hidden = true;
                el.dropzone.classList.remove('is-busy');
            });
    }

    function showUploadError(message) {
        el.uploadError.textContent = message;
        el.uploadError.hidden = false;
    }

    function switchSchema(schema) {
        if (schema === state.schemaType) { return; }
        state.schemaType = schema;
        renderTabs();
        refreshSchema()
            .then(function () { return runAutomap(); })
            .then(function () { return loadProfiles(); })
            .catch(function (error) { toast(error.message, true); });
    }

    function saveProfile() {
        var name = el.profileName.value.trim();
        if (!name) {
            el.saveHint.textContent = 'Enter a name first.';
            el.profileName.focus();
            return;
        }
        setBusy(el.profileSaveConfirm, true, 'Saving…');
        post(API.profileSave, {
            fileId: state.fileId,
            name: name,
            sourceSystem: el.sourceSystem.value.trim(),
            schemaType: state.schemaType,
            columnMappings: state.mapping,
        }).then(function (data) {
            state.profile = data.profile;
            el.saveRow.hidden = true;
            toast('Mapping "' + data.profile.name + '" saved.');
            renderFileBar();
            return loadProfiles();
        }).catch(function (error) {
            toast(error.message, true);
        }).then(function () {
            setBusy(el.profileSaveConfirm, false);
        });
    }

    function deleteProfile() {
        var id = el.profileSelect.value;
        if (!id) { return; }
        var selected = state.profiles.filter(function (p) {
            return String(p.id) === id;
        })[0];
        if (!selected) { return; }
        if (!window.confirm('Delete the mapping "' + selected.name + '"?')) {
            return;
        }
        post(API.profileDelete, { id: Number(id) })
            .then(function () {
                if (state.profile && String(state.profile.id) === id) {
                    state.profile = null;
                    renderFileBar();
                }
                toast('Mapping deleted.');
                return loadProfiles();
            })
            .catch(function (error) { toast(error.message, true); });
    }

    function doCommit() {
        if (!requiredSatisfied()) {
            toast('Finish the required mappings first.', true);
            return;
        }
        var companyId = el.companySelect ? el.companySelect.value : state.companyId;
        if (!companyId) {
            toast('Choose the company this upload belongs to first.', true);
            return;
        }
        setBusy(el.commit, true, 'Importing…');
        post(API.commit, {
            fileId: state.fileId,
            companyId: Number(companyId),
            columnMappings: state.mapping,
        }).then(function (stats) {
            renderResult(stats);
            toast('Import finished: ' + stats.created + ' created, ' +
                stats.updated + ' updated.');
            el.resultSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }).catch(function (error) {
            toast(error.message, true);
        }).then(function () {
            setBusy(el.commit, false);
        });
    }

    /* ---------------------------------------------------------------- */
    /* Result panel                                                      */
    /* ---------------------------------------------------------------- */

    function renderResult(stats) {
        var html = [];
        html.push('<div class="vi-result-head">' +
            '<h2>Import result — ' + escapeHtml(state.fileName) + '</h2>' +
            '<button type="button" class="btn btn-quiet" id="viHideResult">Hide</button></div>');
        html.push('<div class="vi-stats">');
        html.push(stat('created', stats.created, 'created'));
        html.push(stat('updated', stats.updated, 'updated'));
        html.push(stat('skipped', stats.skipped, 'skipped'));
        html.push(stat('errors', stats.errorCount, 'errors'));
        html.push('</div>');
        html.push('<p class="vi-muted">' + stats.total.toLocaleString() +
            ' data rows processed.' +
            (stats.company ? ' Imported into <strong>' +
                escapeHtml(stats.company) + '</strong>.' : '') + '</p>');

        if (stats.errorCount) {
            html.push('<div class="vi-report"><h4>Errors (showing ' +
                stats.errors.length + ' of ' + stats.errorCount + ')</h4><table>' +
                '<thead><tr><th>Row</th><th>Problem</th></tr></thead><tbody>');
            stats.errors.forEach(function (item) {
                html.push('<tr><td class="vi-row-no">' + item.row + '</td><td>' +
                    escapeHtml(item.message) + '</td></tr>');
            });
            html.push('</tbody></table></div>');
        }
        if (stats.warningCount) {
            html.push('<div class="vi-report"><h4>Warnings (showing ' +
                stats.warnings.length + ' of ' + stats.warningCount + ')</h4><ul>');
            stats.warnings.slice(0, 20).forEach(function (message) {
                html.push('<li>' + escapeHtml(message) + '</li>');
            });
            html.push('</ul></div>');
        }
        if (!stats.errorCount && !stats.warningCount) {
            html.push('<p class="vi-muted">No problems — every row went in cleanly.</p>');
        }
        el.resultSection.innerHTML = html.join('');
        el.resultSection.hidden = false;
        $('viHideResult').addEventListener('click', function () {
            el.resultSection.hidden = true;
        });
    }

    function stat(kind, value, label) {
        return '<div class="vi-stat vi-stat-' + kind + '"><b>' +
            Number(value || 0).toLocaleString() + '</b><span>' + label + '</span></div>';
    }

    /* ---------------------------------------------------------------- */
    /* Reset                                                             */
    /* ---------------------------------------------------------------- */

    function restart() {
        state.fileId = null;
        state.mapping = {};
        state.confidences = {};
        state.profile = null;
        state.preview = { columns: [], rows: [] };
        el.mapperSection.hidden = true;
        el.resultSection.hidden = true;
        el.dropSection.hidden = false;
        el.saveRow.hidden = true;
        el.fileInput.value = '';
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    /* ---------------------------------------------------------------- */
    /* Wiring                                                            */
    /* ---------------------------------------------------------------- */

    function init() {
        el.root = $('vumaImport');
        if (!el.root) { return; }
        el.dropSection = $('viDropSection');
        el.mapperSection = $('viMapperSection');
        el.resultSection = $('viResultSection');
        el.dropzone = $('viDropzone');
        el.fileInput = $('viFileInput');
        el.uploadError = $('viUploadError');
        el.uploading = $('viUploading');
        el.companySelect = $('viCompanySelect');
        if (el.companySelect) {
            state.companyId = el.companySelect.value;
            state.companyName = el.companySelect.options[el.companySelect.selectedIndex].text;
            el.companySelect.addEventListener('change', function () {
                state.companyId = el.companySelect.value;
                state.companyName = el.companySelect.options[el.companySelect.selectedIndex].text;
            });
        }
        el.fileBar = $('viFileBar');
        el.required = $('viRequired');
        el.mapBody = $('viMapBody');
        el.ignoredNote = $('viIgnoredNote');
        el.preview = $('viPreview');
        el.previewEmpty = $('viPreviewEmpty');
        el.profileSelect = $('viProfileSelect');
        el.applyProfile = $('viApplyProfile');
        el.deleteProfile = $('viDeleteProfile');
        el.automap = $('viAutomap');
        el.saveProfileBtn = $('viSaveProfile');
        el.saveRow = $('viSaveRow');
        el.profileName = $('viProfileName');
        el.sourceSystem = $('viSourceSystem');
        el.profileSaveConfirm = $('viProfileSaveConfirm');
        el.profileSaveCancel = $('viProfileSaveCancel');
        el.saveHint = $('viSaveHint');
        el.commit = $('viCommit');
        el.toast = $('viToast');

        // dropzone ------------------------------------------------------
        el.dropzone.addEventListener('click', function () { el.fileInput.click(); });
        el.dropzone.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                el.fileInput.click();
            }
        });
        ['dragenter', 'dragover'].forEach(function (name) {
            el.dropzone.addEventListener(name, function (event) {
                event.preventDefault();
                event.stopPropagation();
                el.dropzone.classList.add('is-drag');
            });
        });
        ['dragleave', 'dragend'].forEach(function (name) {
            el.dropzone.addEventListener(name, function (event) {
                event.preventDefault();
                event.stopPropagation();
                el.dropzone.classList.remove('is-drag');
            });
        });
        el.dropzone.addEventListener('drop', function (event) {
            event.preventDefault();
            event.stopPropagation();
            el.dropzone.classList.remove('is-drag');
            var files = event.dataTransfer && event.dataTransfer.files;
            if (files && files.length) { handleFile(files[0]); }
        });
        // never let the browser navigate away when a file misses the zone
        ['dragover', 'drop'].forEach(function (name) {
            window.addEventListener(name, function (event) {
                event.preventDefault();
            });
        });
        el.fileInput.addEventListener('change', function () {
            handleFile(el.fileInput.files[0]);
            el.fileInput.value = '';
        });

        // toolbar -------------------------------------------------------
        Array.prototype.forEach.call(document.querySelectorAll('.vi-tab'), function (tab) {
            tab.addEventListener('click', function () {
                switchSchema(tab.dataset.schema);
            });
        });
        el.automap.addEventListener('click', function () {
            setBusy(el.automap, true, 'Matching…');
            runAutomap().catch(function (error) { toast(error.message, true); })
                .then(function () { setBusy(el.automap, false); });
        });
        el.applyProfile.addEventListener('click', function () {
            var id = Number(el.profileSelect.value);
            if (!id) { toast('Choose a saved mapping first.', true); return; }
            setBusy(el.applyProfile, true, 'Applying…');
            runAutomap(id).catch(function (error) { toast(error.message, true); })
                .then(function () { setBusy(el.applyProfile, false); });
        });
        el.deleteProfile.addEventListener('click', deleteProfile);
        el.saveProfileBtn.addEventListener('click', function () {
            el.saveRow.hidden = !el.saveRow.hidden;
            el.saveHint.textContent = '';
            if (!el.saveRow.hidden) {
                el.profileName.value = state.profile ? state.profile.name : '';
                el.sourceSystem.value =
                    state.profile && state.profile.sourceSystem
                        ? state.profile.sourceSystem : '';
                el.profileName.focus();
            }
        });
        el.profileSaveCancel.addEventListener('click', function () {
            el.saveRow.hidden = true;
        });
        el.profileSaveConfirm.addEventListener('click', saveProfile);
        el.profileName.addEventListener('keydown', function (event) {
            if (event.key === 'Enter') { saveProfile(); }
        });
        el.commit.addEventListener('click', doCommit);

        // first paint: hide everything but the dropzone
        el.mapperSection.hidden = true;
        el.resultSection.hidden = true;
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

})();

/** Preserve saved colors on load and reset them on explicit theme selection. */
// Match the most specific registered menu category, independent of the node's displayed title.
const titleCategories = new Map([
    ['audio', 'audio'], ['scene', 'scene'], ['timeline', 'timeline'], ['pipe', 'pipe'],
    ['captions', 'text'], ['character', 'image'], ['guidance', 'image'], ['runs & loops', 'router'],
    ['video', 'video'], ['minimax', 'video'], ['wan', 'video'],
]);

function menuTitleColor(node, palette) {
    const category = node.constructor?.nodeData?.category || node.constructor?.category || node.category;
    if (typeof category === 'string') {
        for (const part of category.toLowerCase().split('/').reverse()) {
            const key = titleCategories.get(part.trim());
            if (key) return palette.category_titles?.[key] ?? palette.title;
        }
    }
    return palette.title;
}

export function createNodeDesign({ app, api, settingId, category, route, prefix, dataset,
    suffix, notice, setUseSliders }) {
    const defaultDesign = 'neutral';
    let designs = {}, active = null, saved = defaultDesign, ready = false, synchronizing = false;
    let revision = 0, pending = Promise.resolve();
    const decoratedTypes = new WeakSet();
    const decoratedNodes = new WeakSet();
    const titleKey = `${dataset}Title`, backgroundKey = `${dataset}Background`;
    const manualKey = `${dataset}ManualColors`;
    let recolorManual = false;
    let activeId = null, linkedTitles = null, linkedSelection = null;
    // A linked selection can be passive (startup) or an explicit reset, even
    // when the selector already holds the correct theme and never changes.
    globalThis.addEventListener?.('eclipse-nova:linked-theme-sync', ({ detail }) => {
        if (detail?.settingId !== settingId) return;
        linkedSelection = detail.start ? detail.theme : null;
        if (!detail.start && detail.reset && detail.theme === activeId) applyGraphDesign(app.graph, true);
    });
    // The link shares titles for the selected theme in this browser. Each pack owns its files.
    globalThis.addEventListener?.('eclipse-nova:linked-title-colors', ({ detail }) => {
        const previousId = linkedTitles?.id;
        linkedTitles = detail;
        if (activeId && (previousId === activeId || linkedTitles?.id === activeId)) applyGraphDesign(app.graph);
    });
    const normalize = value => typeof value === 'string' ? value.toLowerCase().replace(/^#([0-9a-f])([0-9a-f])([0-9a-f])$/, '#$1$1$2$2$3$3') : value;
    const ownedId = node => [node.comfyClass, node.type, node.constructor?.type]
        .find(id => typeof id === 'string' && id.endsWith(suffix));

    const isDefaultColor = (field, value) => value != null && normalize(value) === normalize(
        globalThis.LiteGraph?.[field === 'color' ? 'NODE_DEFAULT_COLOR' : 'NODE_DEFAULT_BGCOLOR']);

    function restoreManualColor(node, field, key) {
        const properties = node.properties;
        const manual = properties?.[manualKey];
        if (!manual || !Object.hasOwn(manual, field)) return;
        if (normalize(node[field]) === normalize(properties[key])) node[field] = manual[field];
        delete manual[field];
        if (!Object.keys(manual).length) delete properties[manualKey];
        properties[key] = null;
    }

    function applyNodeColor(node, field, key, value, created) {
        const properties = node.properties ??= {};
        const manual = properties[manualKey];
        if (manual && Object.hasOwn(manual, field)) {
            if (recolorManual && normalize(node[field]) === normalize(properties[key])) {
                properties[key] = node[field] = value;
                return false;
            }
            // A newer manual edit takes precedence over the stored original.
            restoreManualColor(node, field, key);
        }
        const current = normalize(node[field]);
        const previous = properties[key];
        // Only untouched defaults follow the theme. Saved colors without a marker
        // are user choices, even if they happen to match a theme or category color.
        const automatic = !current || (previous !== undefined
            ? previous !== null && current === normalize(previous)
            : created && isDefaultColor(field, current));
        if (!automatic && recolorManual) {
            (properties[manualKey] ??= {})[field] = node[field];
        }
        if (automatic || recolorManual) properties[key] = node[field] = value;
        else properties[key] = null;
        return automatic;
    }

    function releasePreviousRegularTheme(node) {
        // Older workflows may carry Nova's reversible regular-node colors.
        // Recover the underlying choice before this pack takes ownership.
        const props = node.properties;
        const previous = props?.eclipseNovaDesignRestore;
        if (!previous) return;
        for (const field of ['color', 'bgcolor']) {
            if (Object.hasOwn(previous.applied ?? {}, field)
                && normalize(node[field]) === normalize(previous.applied[field])) {
                const original = previous.original?.[field];
                node[field] = isDefaultColor(field, original) ? undefined : original ?? undefined;
            }
        }
        delete props.eclipseNovaDesignRestore;
        delete props.eclipseNovaDesignTitle;
        delete props.eclipseNovaDesignBackground;
    }

    function installRestoreHook(node) {
        if (decoratedNodes.has(node)) return;
        decoratedNodes.add(node);
        const original = node.onConfigure;
        const initial = { color: node.color, bgcolor: node.bgcolor };
        node.onConfigure = function (info, ...args) {
            const result = original?.call(this, info, ...args);
            if (!info) return result;
            // LiteGraph merges properties, so constructor-applied theme markers
            // otherwise survive even when the saved workflow never contained them.
            for (const key of [titleKey, backgroundKey, manualKey]) {
                if (!Object.hasOwn(info.properties ?? {}, key)) delete this.properties?.[key];
            }
            for (const field of ['color', 'bgcolor']) {
                if (info[field] == null) this[field] = isDefaultColor(field, initial[field]) ? undefined : initial[field];
            }
            applyNodeDesign(this);
            return result;
        };
    }

    function applyNodeDesign(node, created = false, reset = false) {
        if (!active || !ownedId(node)) return false;
        releasePreviousRegularTheme(node);
        installRestoreHook(node);
        const palette = linkedTitles?.id === activeId ? linkedTitles : active.node;
        if (reset) {
            // Explicit selection makes the theme the new baseline for both fields.
            const props = node.properties ??= {};
            delete props[manualKey];
            props[titleKey] = node.color = menuTitleColor(node, palette);
            props[backgroundKey] = node.bgcolor = active.node.background;
            return true;
        }
        applyNodeColor(node, 'color', titleKey, menuTitleColor(node, palette), created);
        applyNodeColor(node, 'bgcolor', backgroundKey, active.node.background, created);
        return true;
    }

    function applyGraphDesign(graph, reset = false) {
        if (!graph) return;
        const graphs = new Set(), nodes = new Set();
        const visit = current => {
            if (!current || graphs.has(current)) return;
            graphs.add(current);
            for (const node of current._nodes ?? []) {
                if (!nodes.has(node)) { nodes.add(node); applyNodeDesign(node, false, reset); }
                if (node.subgraph) visit(node.subgraph);
            }
            for (const child of current.subgraphs?.values() ?? []) visit(child);
        };
        visit(graph.rootGraph ?? graph);
        graph.setDirtyCanvas?.(true, true);
    }

    function installNodeDesignHooks(nodeTypes) {
        // Frontend-only nodes do not receive ComfyUI's server-node creation hook.
        // Decorate owned classes once, instead of watching graphs for additions.
        for (const [id, type] of Object.entries(nodeTypes ?? {})) {
            const prototype = type?.prototype;
            if (!id.endsWith(suffix) || !prototype || decoratedTypes.has(prototype)) continue;
            decoratedTypes.add(prototype);
            const original = prototype.onAdded;
            prototype.onAdded = function (...args) {
                const result = original?.apply(this, args);
                applyNodeDesign(this, true);
                return result;
            };
        }
    }

    function applyDesign(id, graph = app.graph, reset = false) {
        if (!Object.hasOwn(designs, id)) throw Error('Unknown node design.');
        activeId = id;
        active = designs[id];
        const root = document.documentElement;
        for (const [key, value] of Object.entries({ ...active.tokens, 'node-bg': active.node.background })) {
            root.style.setProperty(`${prefix}${key}`, value);
        }
        root.dataset[dataset] = id;
        applyGraphDesign(graph, reset);
    }

    function applySaved() {
        if (Object.hasOwn(designs, saved)) return applyDesign(saved);
        if (Object.hasOwn(designs, defaultDesign)) applyDesign(defaultDesign);
        notice(`Theme “${saved}” is unavailable. Restore its JSON file or select another design. The saved selection has not been changed.`);
    }

    const options = () => {
        const choices = Object.entries(designs).sort(([a], [b]) => a === defaultDesign ? -1 : b === defaultDesign ? 1 : a.localeCompare(b))
            .map(([value, design]) => ({ text: design.label, value }));
        if (!Object.hasOwn(designs, saved)) choices.push({ text: `Unavailable: ${saved}`, value: saved });
        return choices;
    };
    async function showSaved(id = settingId, value = saved) {
        synchronizing = true;
        try { await app.ui.settings.setSettingValueAsync(id, value); }
        catch (error) { console.error(`[${category[0]}] Could not synchronize the design selector:`, error); }
        finally { synchronizing = false; }
    }
    async function readCatalog() {
        const response = await api.fetchApi(`${route}/themes`, { cache: 'no-store' });
        if (!response.ok) throw Error('Could not read theme files.');
        const catalog = await response.json();
        if (!catalog.themes || !Object.keys(catalog.themes).length) throw Error('No valid themes found. Restore the bundled themes folder.');
        designs = catalog.themes;
        if (catalog.errors?.length) notice(catalog.errors.join('\n'));
    }
    function reload() {
        // Serialize with saves so a reload cannot replace a newer user selection.
        pending = pending.then(async () => {
            try {
                await readCatalog();
                const definition = app.ui.settings.settingsLookup[settingId];
                definition.options = options();
                await applySaved();
                await showSaved();
                return true;
            } catch (error) { notice(error.message); return false; }
        });
        return pending;
    }
    async function booleanSetting({ id, key, name, field, defaultValue, sortOrder, tooltip, apply }) {
        let current = defaultValue, latest = 0;
        app.ui.settings.addSetting({
            id, category: [...category, key], name, type: 'boolean', defaultValue, sortOrder, tooltip,
            onChange(value) {
                if (!ready || synchronizing || typeof value !== 'boolean') return;
                const request = ++latest;
                pending = pending.then(async () => {
                    try {
                        const response = await api.fetchApi(`${route}/config/update`, {
                            method: 'POST', headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ [field]: value }),
                        });
                        const result = await response.json();
                        if (!response.ok || !result.success) throw Error(result.error || 'Could not save setting.');
                        current = value;
                        apply(current);
                    } catch (error) {
                        if (request === latest) {
                            await showSaved(id, current);
                            notice(`Could not save “${name}”: ${error.message}`);
                        }
                    }
                });
                return pending;
            },
        });
        await showSaved(id, current);
    }

    async function initialize(config = {}) {
        saved = typeof config.node_design === 'string' ? config.node_design : defaultDesign;
        recolorManual = config.theme_manual_colors === true;
        try { await readCatalog(); await applySaved(); }
        catch (error) { notice(error.message); }
        const settings = app.ui.settings;
        settings.addSetting({
            id: settingId, category: [...category, 'NodeDesign'], name: 'Node design',
            type: 'combo', defaultValue: saved, options: options(), sortOrder: 500,
            tooltip: 'Selecting a theme resets all Advanced node titles and backgrounds in the current workflow, including subgraphs.',
            onChange(value) {
                if (!ready || synchronizing) return;
                if (!Object.hasOwn(designs, value)) return showSaved();
                const reset = linkedSelection !== value;
                const request = ++revision;
                pending = pending.then(async () => {
                    try {
                        const response = await api.fetchApi(`${route}/config/update`, {
                            method: 'POST', headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ node_design: value }),
                        });
                        const result = await response.json();
                        if (!response.ok || !result.success) throw Error(result.error || 'Could not save node design.');
                        saved = value;
                        if (request === revision) applyDesign(saved, app.graph, reset);
                    } catch (error) {
                        if (request === revision) {
                            await applySaved(); await showSaved();
                            notice(`Could not save the design: ${error.message}`);
                        }
                    }
                });
                return pending;
            },
        });
        settings.addSetting({
            id: `${settingId}.Apply`, category: [...category, 'ApplyTheme'],
            name: 'Reset Advanced node colors', defaultValue: '', sortOrder: 499.5,
            tooltip: 'Replace manual colors on every Advanced node in the current workflow with the selected theme.',
            type() {
                const button = document.createElement('button');
                button.className = 'comfy-menu-btn'; button.type = 'button';
                button.textContent = 'Apply current theme';
                button.onclick = () => applyGraphDesign(app.graph, true);
                return button;
            },
        });
        await booleanSetting({
            id: `${settingId}.ManualColors`, key: 'ManualColors', name: 'Recolor manually colored nodes',
            field: 'theme_manual_colors', defaultValue: recolorManual, sortOrder: 498,
            tooltip: 'Temporarily recolor manual colors when opening workflows. Turn off to restore them. Explicit theme selection resets colors permanently.',
            apply(value) { recolorManual = value; applyGraphDesign(app.graph); },
        });
        const sliders = config.use_sliders === true;
        setUseSliders(sliders);
        await booleanSetting({
            id: 'EclipseAdvanced.UseSliders', key: 'UseSliders', name: 'Use sliders',
            field: 'use_sliders', defaultValue: sliders, sortOrder: 497, apply: setUseSliders,
            tooltip: 'Show sliders under bounded numeric fields in Advanced panels. You can still type exact values. Seeds keep their text controls.',
        });
        settings.addSetting({
            id: `${settingId}.Reload`, category: [...category, 'ReloadThemes'],
            name: 'Reload theme files', defaultValue: '', sortOrder: 499,
            tooltip: 'Read edits and new JSON files in this repo’s themes/custom folder, then reapply the selected theme.',
            type() {
                const button = document.createElement('button');
                button.className = 'comfy-menu-btn'; button.textContent = 'Reload themes';
                button.type = 'button';
                button.onclick = async () => {
                    button.disabled = true;
                    try { await reload(); } finally { button.disabled = false; }
                };
                return button;
            },
        });
        // The repo config wins over stale ComfyUI/browser settings on startup.
        await showSaved(); ready = true;
    }
    return { initialize, reload, applyDesign, applyNodeDesign, applyGraphDesign, installNodeDesignHooks };
}

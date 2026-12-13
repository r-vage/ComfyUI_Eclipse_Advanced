/** Submission-time dependency scope shared by Advanced's queue hooks. */
const localSeedInputs = new Map();

export function registerLocalSeedInput(inputsId, nodeId, usesSeed) {
    const previous = localSeedInputs.get(inputsId);
    const panel = { nodeId, usesSeed };
    localSeedInputs.set(inputsId, panel);
    return () => {
        if (localSeedInputs.get(inputsId) !== panel) return;
        if (previous) localSeedInputs.set(inputsId, previous);
        else localSeedInputs.delete(inputsId);
    };
}

// A collector may feed several panels. Drop its seed only when every consumer
// in this submission explicitly uses a local seed.
function localSeedPipes(output, scope) {
    const local = new Set(), required = new Set();
    for (const [id, node] of Object.entries(output)) {
        if (scope && !scope.has(id)) continue;
        for (const [name, link] of Object.entries(node.inputs ?? {})) {
            if (!Array.isArray(link) || link.length !== 2 || typeof link[0] !== 'string') continue;
            const source = link[0], panel = localSeedInputs.get(output[source]?.class_type);
            if (!panel || output[source].inputs?.seed_input == null) continue;
            if (name === 'pipe' && node.class_type === panel.nodeId) {
                try {
                    const config = JSON.parse(node.inputs.configuration);
                    if (config.seed?.source === 'local' && panel.usesSeed(config)) {
                        local.add(source);
                        continue;
                    }
                } catch { /* Let ComfyUI validate the requested configuration. */ }
            }
            required.add(source);
        }
    }
    for (const id of required) local.delete(id);
    return local;
}

function dependencies(output, targets, ignoredSeeds) {
    const selected = new Set(), pending = targets.map(String);
    while (pending.length) {
        const id = pending.pop(), node = output[id];
        if (!node || selected.has(id)) continue;
        selected.add(id);
        for (const [name, value] of Object.entries(node.inputs ?? {})) {
            if (name === 'seed_input' && ignoredSeeds?.has(id)) continue;
            if (Array.isArray(value) && value.length === 2 && typeof value[0] === 'string'
                && Number.isInteger(value[1]) && value[1] >= 0 && Object.hasOwn(output, value[0])) pending.push(value[0]);
        }
    }
    return selected;
}

export function executionScope(prompt, options, ignoredSeeds) {
    const output = prompt?.output ?? {}, targets = options?.partialExecutionTargets;
    let scope = Array.isArray(targets) ? dependencies(output, targets) : null;
    if (scope || ignoredSeeds) {
        const local = localSeedPipes(output, scope);
        if (scope && local.size) scope = dependencies(output, targets, local);
        for (const id of local) if (!scope || scope.has(id)) ignoredSeeds?.add(id);
    }
    return scope;
}

export function queueEntries(prompt, options, accepts, ignoredSeeds) {
    const scope = executionScope(prompt, options, ignoredSeeds);
    return Object.entries(prompt?.output ?? {}).filter(([id, node]) => (!scope || scope.has(id)) && accepts(node));
}

// Match native selected-node execution's root-to-subgraph instance path.
// Resolve only on a click, without changing selection or watching the canvas.
export function executionTarget(rootGraph, node, { requireEnabled = true } = {}) {
    // Retained recorder sessions also need their owner path while muted. Run
    // actions keep the default enabled-node and enabled-ancestor checks.
    if (!node?.graph || (requireEnabled && [2, 4].includes(node.mode))) throw Error('Enable this node before running it.');
    const parents = new Set();
    function find(graph, prefix) {
        if (!graph || parents.has(graph)) return null;
        parents.add(graph);
        try {
            for (const candidate of graph._nodes ?? []) {
                if (requireEnabled && [2, 4].includes(candidate.mode)) continue;
                const path = prefix ? `${prefix}:${candidate.id}` : String(candidate.id);
                if (candidate === node) return path;
                if (candidate.subgraph) {
                    const nested = find(candidate.subgraph, path);
                    if (nested) return nested;
                }
            }
            return null;
        } finally { parents.delete(graph); }
    }
    const id = find(rootGraph, '');
    if (!id) throw Error('This node is not in the active workflow, or its subgraph is disabled.');
    return id;
}

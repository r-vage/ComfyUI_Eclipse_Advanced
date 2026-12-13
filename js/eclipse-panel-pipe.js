/** Keep override indicators in sync with the inputs feeding a settings panel. */
import { app } from './comfy/index.js';
import { NODE_IDS as character } from './eclipse-character-state.js';
import { NODE_IDS as minimax } from './eclipse-minimax-state.js';
import { NODE_ID as shotPlanner } from './eclipse-shot-planner-state.js';

export const pipePanels = new WeakMap();
const collectors = new Set([...character, ...minimax, shotPlanner, 'WAN LipSync Conditioning (Pipe) [Eclipse Advanced]']
    .filter(id => id.includes(' (Pipe)')).map(id => id.replace(' (Pipe)', ' Inputs')));
const inherited = new Map();
const linked = (node, key) => node.inputs?.some(input => input.name === key && input.link != null);

export function panelConnected(node, key, { includeInactive = false } = {}) {
    if (linked(node, key)) return true;
    const slot = node.inputs?.findIndex(input => input.name === 'pipe' && input.link != null);
    if (!(slot >= 0)) return false;
    const source = node.getInputNode(slot);
    if (!source || !inherited.has(source.type)) return false;
    if (!includeInactive && (source.mode === 2 || source.mode === 4)) return false;
    return linked(source, key) || (linked(source, 'step') && inherited.get(source.type).has(key));
}

const pending = new WeakSet();
function refresh(source) {
    if (pending.has(source)) return;
    pending.add(source);
    queueMicrotask(() => {
        pending.delete(source);
        if (!source.graph) return;
        for (const target of source.getOutputNodes(0) ?? []) {
            const panel = pipePanels.get(target);
            if (panel && !panel.disposed && !panel.invalid) panel.onPipeInputsChanged();
        }
    });
}

app.registerExtension({
    name: 'EclipseAdvanced.PanelPipes',
    beforeRegisterNodeDef(type, data) {
        if (!collectors.has(data.name)) return;
        inherited.set(data.name, new Set(data.input.optional?.step?.[1]?.panelFields));
        const proto = type.prototype;
        for (const event of ['onGraphConfigured', 'onConnectionsChange']) {
            const original = proto[event];
            proto[event] = function (...args) {
                const result = original?.apply(this, args);
                refresh(this);
                return result;
            };
        }
        const parent = Object.getPrototypeOf(proto);
        Object.defineProperty(proto, 'mode', {
            configurable: true,
            get() { return Reflect.get(parent, 'mode', this); },
            set(value) {
                Reflect.set(parent, 'mode', value, this);
                if (this.graph) refresh(this);
            },
        });
    },
});

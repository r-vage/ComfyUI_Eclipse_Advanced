/** Keep local planner values serialized while shared controls are connected. */
import { app } from './comfy/index.js';
import { batchedNotifyVue, fitNodeToWidgets, isVueMode } from './eclipse-widget-utils.js';

const planner = 'Video Timeline Planner (Pipe) [Eclipse Advanced]';
const inputs = 'Video Timeline Inputs [Eclipse Advanced]';
const settings = 'Video Timeline Settings [Eclipse Advanced]';
const local = new Set(['model', 'duration_source', 'seconds', 'guidance', 'image_assignment', 'shot_mode', 'writer_mode']);
const presetFamily = new Map();
const value = (node, name) => node.widgets?.find(widget => widget.name === name)?.value;

function updateControls(node) {
    if (!node?.graph || (node.type !== planner && node.type !== settings)) return;
    const sources = node.type === planner && node.getInputNode(0);
    const controls = sources?.type === inputs && sources.getInputNode(0);
    const shared = controls?.type === settings && controls.mode !== 2 && controls.mode !== 4;
    const active = shared ? controls : node;
    const model = value(active, 'model');
    const h3 = model?.includes('H3');
    const wan = model?.startsWith('WAN');
    const guidedAudio = model === 'H3 video to video' || model === 'LTX Union Control';
    const guided = guidedAudio || model === 'WAN VACE' || model === 'WAN SCAIL Preview';
    const clock = value(active, 'duration_source');
    const visible = {
        seconds: clock === 'Seconds per clip' || clock === 'Total seconds' ||
            (clock === 'Audio track length' && model === 'Native H3 with source audio'),
        guidance: h3 && !guided, guided_audio: guidedAudio, shot_mode: h3, writer_mode: !guided,
        h3_capacity: h3, wan_context: wan, wan_overlap: model === 'WAN InfiniteTalk',
        opening_warmup: h3, warmup: h3 || model === 'WAN InfiniteTalk', skip_tail_frames: !guided,
        max_group_seconds: h3 && value(active, 'shot_mode') === 'Group timed shots',
        automatic_shot_timing: !guided,
        quiet_search_seconds: !guided && value(node, 'automatic_shot_timing') !== 'Even spacing',
    };
    let changed = false;
    for (const widget of node.widgets ?? []) {
        const key = widget.name;
        const hidden = (shared && local.has(key)) || visible[key] === false ||
            (presetFamily.has(key) && presetFamily.get(key) !== model);
        if (!!widget.hidden === hidden) continue;
        widget.hidden = hidden;
        widget.options.hidden = hidden;
        changed = true;
    }
    if (!changed) return;
    if (isVueMode()) batchedNotifyVue(node);
    fitNodeToWidgets(node);
    node.setDirtyCanvas(true, true);
}

function refresh(node) {
    if (!node.graph) return;
    if (node.type !== inputs) updateControls(node);
    if (node.type === planner) return;
    for (const target of node.getOutputNodes(0) ?? []) {
        if (node.type === settings && target.type === inputs) refresh(target);
        else updateControls(target);
    }
}

app.registerExtension({
    name: 'EclipseAdvanced.VideoTimelinePipe',
    beforeRegisterNodeDef(type, data) {
        if (![planner, inputs, settings].includes(data.name)) return;
        const proto = type.prototype;
        for (const [key, spec] of Object.entries(data.input.optional ?? {})) {
            if (spec[1]?.timelineFamily) presetFamily.set(key, spec[1].timelineFamily);
        }
        const created = proto.onNodeCreated;
        proto.onNodeCreated = function (...args) {
            const result = created?.apply(this, args);
            for (const field of this.widgets ?? []) {
                if (!['model', 'duration_source', 'shot_mode', 'automatic_shot_timing'].includes(field.name)) continue;
                const callback = field.callback;
                field.callback = (...values) => {
                    const outcome = callback?.apply(field, values);
                    refresh(this);
                    return outcome;
                };
            }
            return result;
        };
        for (const event of ['onAdded', 'onConnectionsChange', 'onGraphConfigured']) {
            const original = proto[event];
            proto[event] = function (...args) {
                const result = original?.apply(this, args);
                // Both ends of the changed link are available after LiteGraph finishes the edit.
                queueMicrotask(() => refresh(this));
                return result;
            };
        }
        if (data.name !== settings) return;
        // A muted Settings node removes its output from the executable graph.
        const parent = Object.getPrototypeOf(proto);
        Object.defineProperty(proto, 'mode', {
            configurable: true,
            get() { return Reflect.get(parent, 'mode', this); },
            set(value) {
                Reflect.set(parent, 'mode', value, this);
                if (this.graph) queueMicrotask(() => refresh(this));
            },
        });
    },
});

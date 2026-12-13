import { app } from './comfy/index.js';
const MIN_SLOTS = 2;
const MAX_SLOTS = 64;
function scheduleResize(node) {
    if (node._eclipseDynamicResizePending) return;
    node._eclipseDynamicResizePending = true;
    requestAnimationFrame(() => {
        try {
            if (!node.graph) return;
            node.setDirtyCanvas(true, false);
            const computed = node.computeSize();
            const cur = node.size;
            const w = Math.max(cur[0], 200);
            const h = Math.max(computed[1] + 5, 50);
            if (h > cur[1] || Math.abs(cur[1] - h) > 10) {
                node.setSize([w, h]);
            }
            node.setDirtyCanvas(true, true);
        } finally {
            node._eclipseDynamicResizePending = false;
        }
    });
}

function getHighestSlotNum(node, prefix) {
    let max = 0;
    if (!node.inputs) return max;
    const re = new RegExp('^' + prefix + '_(\\d+)$');
    for (const inp of node.inputs) {
        const m = inp.name?.match(re);
        if (m) {
            const num = parseInt(m[1], 10);
            if (num > max) max = num;
        }
    }
    return max;
}

app.registerExtension({
    name: 'EclipseAdvanced.DynamicInputs',
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== 'Loop Image Selector [Eclipse Advanced]') return;
        const origOnCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            origOnCreated?.apply(this, arguments);
            const node = this;
            const prefix = 'image';
            const slotName = (num) => `${prefix}_${num}`;
            const slotRegex = new RegExp('^' + prefix + '_(\\d+)$');
            const countWidget = node.widgets?.find(w => w.name === 'inputcount');
            if (countWidget) {
                countWidget.hidden = true;
                countWidget.options = countWidget.options || {};
                countWidget.options.hidden = true;
                countWidget.computeSize = () => [0, -4];
            }
            let _localCount = MIN_SLOTS;

            function getInputCount() {
                return countWidget ? Math.max(MIN_SLOTS, countWidget.value) : _localCount;
            }

            function setInputCount(val) {
                val = Math.max(MIN_SLOTS, Math.min(MAX_SLOTS, val));
                if (countWidget) countWidget.value = val;
                _localCount = val;
            }

            function syncInputs() {
                node.inputs || (node.inputs = []);
                const desired = getInputCount();
                const existing = new Set();
                const widgetNames = new Set();
                for (const inp of node.inputs) {
                    if (inp.name && slotRegex.test(inp.name)) existing.add(inp.name);
                }
                for (const w of (node.widgets || [])) {
                    if (w.name && slotRegex.test(w.name)) widgetNames.add(w.name);
                }
                for (let i = 1; i <= desired; i++) {
                    const name = slotName(i);
                    if (widgetNames.has(name) && !existing.has(name)) {
                        node.addInput(name, 'IMAGE');
                        existing.add(name);
                    }
                }
                for (let i = 1; i <= desired; i++) {
                    const name = slotName(i);
                    if (!existing.has(name)) {
                        node.addInput(name, 'IMAGE');
                        existing.add(name);
                    }
                }
                const nums = [];
                for (const name of existing) {
                    const m = name.match(slotRegex);
                    if (m) nums.push(parseInt(m[1], 10));
                }
                nums.sort((a, b) => b - a);
                for (const num of nums) {
                    if (existing.size <= desired) break;
                    const name = slotName(num);
                    const idx = node.inputs.findIndex(inp => inp.name === name);
                    if (idx !== -1) node.removeInput(idx);
                    if (node.widgets) {
                        const wIdx = node.widgets.findIndex(w => w.name === name);
                        if (wIdx !== -1) node.widgets.splice(wIdx, 1);
                    }
                    existing.delete(name);
                }
                scheduleResize(node);
            }

            function autoGrow() {
                const highestNum = getHighestSlotNum(node, prefix);
                if (highestNum <= 0 || highestNum >= MAX_SLOTS) return;
                const lastSlot = node.inputs?.find(inp => inp.name === slotName(highestNum));
                if (!lastSlot || lastSlot.link == null) return;
                const newCount = highestNum + 1;
                setInputCount(newCount);
                syncInputs();
            }

            function autoShrink() {
                const highestNum = getHighestSlotNum(node, prefix);
                if (highestNum <= MIN_SLOTS) return;
                let lastConnected = 0;
                for (let i = 1; i <= highestNum; i++) {
                    const inp = node.inputs?.find(inp => inp.name === slotName(i));
                    if (inp?.link != null) lastConnected = i;
                }
                const keep = Math.max(MIN_SLOTS, lastConnected + 1);
                if (keep < highestNum) {
                    setInputCount(keep);
                    syncInputs();
                }
            }

            const origOnConns = node.onConnectionsChange;
            node.onConnectionsChange = function (direction, slotIdx, connected, linkData) {
                const originalResult = origOnConns
                    ? origOnConns.apply(this, arguments)
                    : undefined;
                if (direction !== LiteGraph.INPUT || !this.inputs || app.configuringGraph) {
                    return originalResult;
                }
                const inp = this.inputs[slotIdx];
                if (!inp?.name || !slotRegex.test(inp.name)) return originalResult;
                if (connected && linkData) {
                    autoGrow();
                } else if (!connected) {
                    requestAnimationFrame(() => autoShrink());
                }
                this.setDirtyCanvas?.(true, true);
                return originalResult;
            };
            const origOnAdded = node.onAdded;
            node.onAdded = function () {
                const originalResult = origOnAdded
                    ? origOnAdded.apply(this, arguments)
                    : undefined;
                // Graph links are already loaded, but widgets still hold schema
                // defaults here. Pruning now can delete a saved high-slot link.
                if (app.configuringGraph) return originalResult;
                syncInputs();
                return originalResult;
            };
            const origOnConfigure = node.onConfigure;
            node.onConfigure = function (data) {
                const originalResult = origOnConfigure
                    ? origOnConfigure.apply(this, arguments)
                    : undefined;
                if (!countWidget) {
                    const highest = getHighestSlotNum(node, prefix);
                    if (highest > _localCount) _localCount = highest;
                }
                const configureGeneration = (node._eclipseDynamicConfigureGeneration || 0) + 1;
                node._eclipseDynamicConfigureGeneration = configureGeneration;
                const synchronizeAfterConfigure = () => {
                    if (node._eclipseDynamicConfigureGeneration !== configureGeneration) return;
                    if (app.configuringGraph) {
                        requestAnimationFrame(synchronizeAfterConfigure);
                        return;
                    }
                    try {
                        syncInputs();
                        autoShrink();
                    } catch (_) {}
                };
                requestAnimationFrame(synchronizeAfterConfigure);
                return originalResult;
            };
            if (countWidget) {
                let lastVal = countWidget.value;
                const origCb = countWidget.callback;
                countWidget.callback = function () {
                    origCb?.apply(this, arguments);
                    if (countWidget.value !== lastVal) {
                        lastVal = countWidget.value;
                        syncInputs();
                    }
                };
            }
        };
    },
});

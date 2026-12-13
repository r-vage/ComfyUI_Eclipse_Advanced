import { app, api } from './comfy/index.js';
import { ensurePanelStyle } from './eclipse-panel-controls.js';
import { setUseSliders } from './eclipse-panel-numbers.js';
import { createNodeDesign } from './node-design-theme.js';

const settingId = 'EclipseAdvanced.NodeDesign';
const notice = detail => app.extensionManager.toast.add({ severity: 'warn', summary: 'Eclipse Advanced appearance', detail });
const design = createNodeDesign({
    app, api, settingId, category: ['Eclipse Advanced', 'Appearance'], route: '/eclipse-advanced',
    prefix: '--ea-', dataset: 'eclipseAdvancedDesign', suffix: ' [Eclipse Advanced]', notice, setUseSliders,
});

app.registerExtension({
    name: settingId,
    async init() {
        ensurePanelStyle();
        let config = {};
        try {
            const response = await api.fetchApi('/eclipse-advanced/config/all', { cache: 'no-store' });
            if (!response.ok) throw Error('Could not load the saved appearance settings.');
            config = await response.json();
        } catch (error) { notice(error.message); }
        await design.initialize(config);
    },
    setup() { design.installNodeDesignHooks(globalThis.LiteGraph?.registered_node_types); },
    nodeCreated(node) { design.applyNodeDesign(node, true); },
    loadedGraphNode(node) { design.applyNodeDesign(node); },
    afterConfigureGraph() { design.applyGraphDesign(app.graph); },
});

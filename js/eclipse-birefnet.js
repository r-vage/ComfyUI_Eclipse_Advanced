/** Keep duplicate background pickers out of BiRefNet's optional controls on reload. */
import { app } from './comfy/index.js';

app.registerExtension({
    name: 'EclipseAdvanced.BiRefNet',
    beforeRegisterNodeDef(type, data) {
        if (data.name !== 'BiRefNet Background Removal [Eclipse Advanced]') return;

        const addWidget = type.prototype.addCustomWidget;
        type.prototype.addCustomWidget = function (widget) {
            // Legacy color extensions add another picker on creation and on every configure.
            if (widget.name === 'background_color') {
                const picker = this.widgets?.find(existing => existing.name === widget.name);
                if (picker) return picker;
            }
            return addWidget.call(this, widget);
        };

        const configure = type.prototype.onConfigure;
        type.prototype.onConfigure = function (info) {
            const result = configure?.apply(this, arguments);
            // Older saves can have extra hex values where the appended controls now sit.
            for (const name of ['frames_per_batch', 'max_resolution', 'return_original_resolution']) {
                const widget = this.widgets?.find(item => item.name === name);
                const options = data.input.optional?.[name]?.[1];
                if (!options || typeof widget?.value !== 'string' || !widget.value.startsWith('#')) continue;
                const saved = info.widgets_values_named?.[name];
                const valid = typeof options.default === 'boolean' ? typeof saved === 'boolean'
                    : Number.isInteger(saved) && saved >= options.min && saved <= options.max;
                widget.value = valid ? saved : options.default;
            }
            return result;
        };
    },
});

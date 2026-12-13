/** Resolve links through optional Nova routing nodes for media previews. */
export function getLink(graph, linkId) {
    if (linkId == null) return null;
    if (graph.getLink) return graph.getLink(linkId);
    const links = graph.links ?? graph._links;
    if (links instanceof Map) return links.get(linkId);
    return links?.[linkId] ?? null;
}
export function findRootGraph(graph) {
    if (!graph) return null;
    return graph.rootGraph || graph;
}
export function getGraphDescendants(graph, _visited) {
    if (!graph?._nodes) return [];
    const visited = _visited || new Set();
    if (visited.has(graph)) return [];
    visited.add(graph);
    const descendants = [];
    for (const n of graph._nodes) {
        if (n.subgraph && !visited.has(n.subgraph)) {
            descendants.push(n.subgraph);
            descendants.push(...getGraphDescendants(n.subgraph, visited));
        }
    }
    return descendants;
}
export function isSetterPathToRootActive(setterGraph) {
    if (!setterGraph) return false;
    const root = findRootGraph(setterGraph);
    if (!root) return false;
    if (setterGraph === root) return true;
    const searchPool = [root, ...getGraphDescendants(root)];
    const visited = new Set([setterGraph]);
    let current = setterGraph;
    for (let hops = 0; hops < 32; hops++) {
        if (current === root) return true;
        let wrapperNode = null;
        for (const g of searchPool) {
            if (!g?._nodes || g === current) continue;
            const found = g._nodes.find(n => n.subgraph === current);
            if (found) { wrapperNode = found; break; }
        }
        if (!wrapperNode) return false;
        if (wrapperNode.mode === 2 || wrapperNode.mode === 4) return false;
        const next = wrapperNode.graph;
        if (!next || visited.has(next)) return false;
        visited.add(next);
        current = next;
    }
    return false;
}

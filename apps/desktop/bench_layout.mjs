/* Measure dagre layout time for 500 nodes / 1200 edges */
import dagre from 'dagre';
import { readFileSync } from 'fs';

async function main() {
  const res = await fetch('http://localhost:8000/api/graph/deadbeef-0000-0000-0000-000000000001');
  const data = await res.json();

  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: 'TB', nodesep: 40, ranksep: 80 });

  const nodeWidth = 180;
  const nodeHeight = 60;

  for (const n of data.nodes) {
    g.setNode(n.id, { width: nodeWidth, height: nodeHeight });
  }
  for (const e of data.edges) {
    g.setEdge(e.source, e.target);
  }

  const t0 = performance.now();
  dagre.layout(g);
  const t1 = performance.now();

  console.log('--- Dagre Layout Benchmark ---');
  console.log(`Nodes:      ${data.nodes.length}`);
  console.log(`Edges:      ${data.edges.length}`);
  console.log(`Layout:     ${(t1 - t0).toFixed(1)} ms`);
  console.log(`Node size:  ${nodeWidth}x${nodeHeight}`);
  console.log();
}

main().catch(console.error);

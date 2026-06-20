import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  ReactFlow,
  Background,
  Controls,
  MarkerType,
  Node,
  Edge,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import dagre from 'dagre';
import { Loader2, Activity, Clock, HardDrive, Cpu, Layout } from 'lucide-react';

const BENCH_SUBJECT_ID = 'deadbeef-0000-0000-0000-000000000001';
const FPS_SAMPLE_MS = 5000;

type BenchResult = {
  loadTimeMs: number;
  apiTimeMs: number;
  layoutTimeMs: number;
  renderTimeMs: number;
  totalTimeMs: number;
  avgFps: number;
  minFps: number;
  maxFps: number;
  memoryUsedMb: number;
  memoryTotalMb: number;
  nodeCount: number;
  edgeCount: number;
  layoutMode: string;
};

function gridLayout(nodes: Node[], cols = 25) {
  const spacingX = 200;
  const spacingY = 80;
  return nodes.map((n, i) => ({
    ...n,
    position: {
      x: (i % cols) * spacingX,
      y: Math.floor(i / cols) * spacingY,
    },
  }));
}

function dagreLayout(nodes: Node[], edges: Edge[]) {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: 'TB', nodesep: 30, ranksep: 60 });

  const nodeWidth = 160;
  const nodeHeight = 50;

  nodes.forEach((n) => g.setNode(n.id, { width: nodeWidth, height: nodeHeight }));
  edges.forEach((e) => g.setEdge(e.source, e.target));

  dagre.layout(g);

  return nodes.map((n) => {
    const pos = g.node(n.id);
    return { ...n, position: { x: pos.x - nodeWidth / 2, y: pos.y - nodeHeight / 2 } };
  });
}

function formatMs(ms: number) { return ms.toFixed(1) + ' ms'; }
function formatFps(fps: number) { return fps.toFixed(1) + ' FPS'; }
function formatMb(bytes: number) { return (bytes / (1024 * 1024)).toFixed(1) + ' MB'; }

function PassBadge({ pass }: { pass: boolean }) {
  return (
    <span style={{
      display: 'inline-block', padding: '2px 10px', borderRadius: 4,
      fontWeight: 700, fontSize: 13, color: '#fff',
      backgroundColor: pass ? '#10b981' : '#ef4444', marginLeft: 8,
    }}>
      {pass ? 'PASS' : 'FAIL'}
    </span>
  );
}

export const BenchmarkGraph: React.FC = () => {
  const [nodes, setNodes] = useState<Node[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<BenchResult | null>(null);
  const [phase, setPhase] = useState('idle');
  const [liveFps, setLiveFps] = useState(0);
  const [fpsSamples, setFpsSamples] = useState<number[]>([]);
  const [layoutMode, setLayoutMode] = useState<'fast' | 'dagre'>('fast');

  const fpsRef = useRef({ frames: 0, lastSample: 0, samples: [] as number[] });
  const rafRef = useRef<number>(0);

  const startFpsMonitor = useCallback(() => {
    const state = fpsRef.current;
    state.frames = 0;
    state.lastSample = performance.now();
    state.samples = [];
    const tick = (now: number) => {
      state.frames++;
      const elapsed = now - state.lastSample;
      if (elapsed >= 1000) {
        const fps = Math.round(state.frames / (elapsed / 1000));
        state.samples.push(fps);
        setFpsSamples([...state.samples]);
        setLiveFps(fps);
        state.frames = 0;
        state.lastSample = now;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  }, []);

  const stopFpsMonitor = useCallback(() => {
    cancelAnimationFrame(rafRef.current);
  }, []);

  const runBenchmark = async () => {
    setLoading(true);
    setResult(null);
    setPhase('fetching');
    setFpsSamples([]);

    const t0 = performance.now();

    let data: any;
    try {
      const res = await fetch(`http://localhost:8000/api/graph/${BENCH_SUBJECT_ID}`);
      data = await res.json();
    } catch {
      setPhase('error');
      setLoading(false);
      return;
    }
    const t1 = performance.now();
    setPhase('layout');

    const initialNodes: Node[] = (data.nodes || []).map((n: any) => ({
      id: n.id,
      type: 'default',
      data: { label: n.name.length > 30 ? n.name.slice(0, 27) + '...' : n.name },
      position: { x: 0, y: 0 },
    }));
    const initialEdges: Edge[] = (data.edges || []).map((e: any) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      markerEnd: { type: MarkerType.ArrowClosed },
      style: { stroke: '#64748b', strokeWidth: 1.5 },
    }));

    const tLayoutStart = performance.now();
    let layoutedNodes: Node[];
    if (layoutMode === 'fast') {
      layoutedNodes = gridLayout(initialNodes);
    } else {
      layoutedNodes = dagreLayout(initialNodes, initialEdges);
    }
    const tLayoutEnd = performance.now();
    setPhase('render');

    const tRenderStart = performance.now();
    setNodes(layoutedNodes);
    setEdges(initialEdges);
    setPhase('measuring');

    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const tRenderEnd = performance.now();
        setPhase('sampling');
        startFpsMonitor();

        setTimeout(() => {
          stopFpsMonitor();
          setPhase('done');

          const samples = fpsRef.current.samples;
          const avg = samples.length > 0
            ? samples.reduce((a, b) => a + b, 0) / samples.length : 0;
          const min = samples.length > 0 ? Math.min(...samples) : 0;
          const max = samples.length > 0 ? Math.max(...samples) : 0;

          const mem = (performance as any).memory;
          const memUsedMb = mem ? mem.usedJSHeapSize : 0;
          const memTotalMb = mem ? mem.jsHeapSizeLimit : 0;

          setResult({
            loadTimeMs: tRenderEnd - t0,
            apiTimeMs: t1 - t0,
            layoutTimeMs: tLayoutEnd - tLayoutStart,
            renderTimeMs: tRenderEnd - tRenderStart,
            totalTimeMs: tRenderEnd - t0,
            avgFps: avg,
            minFps: min,
            maxFps: max,
            memoryUsedMb: memUsedMb,
            memoryTotalMb: memTotalMb,
            nodeCount: initialNodes.length,
            edgeCount: initialEdges.length,
            layoutMode,
          });
          setLoading(false);
        }, FPS_SAMPLE_MS);
      });
    });
  };

  useEffect(() => {
    return () => cancelAnimationFrame(rafRef.current);
  }, []);

  const statusColors: Record<string, string> = {
    idle: '#64748b', fetching: '#3b82f6', layout: '#8b5cf6',
    render: '#f59e0b', measuring: '#10b981', sampling: '#06b6d4',
    done: '#10b981', error: '#ef4444',
  };

  const passLoad = result ? result.loadTimeMs < 3000 : false;
  const passFps = result ? result.avgFps > 45 : false;
  const passMem = result ? result.memoryUsedMb < 500 * 1024 * 1024 : false;

  return (
    <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', position: 'relative' }}>
      {/* Toolbar */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 16, padding: '12px 20px',
        borderBottom: '1px solid #e2e8f0', background: '#fff', flexShrink: 0,
      }}>
        <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Activity size={20} /> Performance Benchmark
        </h3>
        <span style={{
          padding: '2px 8px', borderRadius: 4, fontSize: 12,
          backgroundColor: statusColors[phase], color: '#fff',
        }}>
          {phase.toUpperCase()}
        </span>
        <div style={{ display: 'flex', gap: 4, marginLeft: 12 }}>
          <button onClick={() => setLayoutMode('fast')} style={{
            padding: '4px 12px', border: `1px solid ${layoutMode === 'fast' ? '#3b82f6' : '#cbd5e1'}`,
            borderRadius: 4, cursor: 'pointer', fontSize: 12,
            backgroundColor: layoutMode === 'fast' ? '#eff6ff' : '#fff',
            color: layoutMode === 'fast' ? '#3b82f6' : '#64748b',
          }}>
            <Layout size={12} style={{ marginRight: 4 }} /> Grid Layout
          </button>
          <button onClick={() => setLayoutMode('dagre')} style={{
            padding: '4px 12px', border: `1px solid ${layoutMode === 'dagre' ? '#3b82f6' : '#cbd5e1'}`,
            borderRadius: 4, cursor: 'pointer', fontSize: 12,
            backgroundColor: layoutMode === 'dagre' ? '#eff6ff' : '#fff',
            color: layoutMode === 'dagre' ? '#3b82f6' : '#64748b',
          }}>
            <Layout size={12} style={{ marginRight: 4 }} /> Dagre Layout
          </button>
        </div>
        <div style={{ flex: 1 }} />
        <button
          onClick={runBenchmark}
          disabled={loading}
          style={{
            padding: '8px 20px', border: 'none', borderRadius: 6,
            backgroundColor: loading ? '#94a3b8' : '#3b82f6',
            color: '#fff', cursor: loading ? 'not-allowed' : 'pointer',
            fontWeight: 600, fontSize: 14,
          }}
        >
          {loading ? 'Benchmarking...' : 'Run Benchmark'}
        </button>
      </div>

      {/* React Flow canvas */}
      <div style={{ flex: 1, position: 'relative' }}>
        {loading && nodes.length === 0 && (
          <div style={{
            position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
            alignItems: 'center', justifyContent: 'center', background: '#f8fafc',
            zIndex: 10, gap: 12,
          }}>
            <Loader2 className="animate-spin" size={48} />
            <p style={{ color: '#64748b', fontSize: 16 }}>
              {phase === 'fetching' && 'Fetching graph data from API...'}
              {phase === 'layout' && `Computing ${layoutMode} layout for 500 nodes...`}
              {phase === 'render' && 'Rendering React Flow...'}
              {phase === 'measuring' && 'Measuring render time...'}
              {phase === 'sampling' && 'Sampling FPS for 5 seconds...'}
            </p>
            {phase === 'sampling' && (
              <div style={{ fontSize: 36, fontWeight: 700, color: '#3b82f6' }}>
                {liveFps} FPS
              </div>
            )}
          </div>
        )}

        {nodes.length > 0 && (
          <ReactFlow
            nodes={nodes}
            edges={edges}
            fitView
            minZoom={0.1}
            maxZoom={2}
            nodesDraggable={true}
          >
            <Background color="#e2e8f0" gap={20} />
            <Controls />
          </ReactFlow>
        )}

        {phase === 'sampling' && (
          <div style={{
            position: 'absolute', top: 12, right: 12, zIndex: 20,
            background: 'rgba(0,0,0,0.75)', color: '#fff', borderRadius: 8,
            padding: '8px 16px', fontSize: 14, textAlign: 'center',
          }}>
            <div style={{ fontSize: 10, opacity: 0.7 }}>LIVE FPS</div>
            <div style={{ fontSize: 28, fontWeight: 700 }}>{liveFps}</div>
          </div>
        )}
      </div>

      {/* Results panel */}
      {result && (
        <div style={{
          position: 'absolute', bottom: 16, left: 16, right: 16, zIndex: 20,
          background: '#fff', borderRadius: 12, boxShadow: '0 4px 24px rgba(0,0,0,0.12)',
          padding: 20, border: '1px solid #e2e8f0',
          maxHeight: '50%', overflow: 'auto',
        }}>
          <h4 style={{ margin: '0 0 12px', display: 'flex', alignItems: 'center', gap: 8 }}>
            <Cpu size={18} /> Benchmark Report
            <span style={{ fontSize: 11, color: '#64748b', fontWeight: 400, marginLeft: 8 }}>
              ({result.layoutMode === 'fast' ? 'Grid Layout' : 'Dagre Layout'})
            </span>
          </h4>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16 }}>
            {/* Load Time */}
            <div style={{ padding: 12, borderRadius: 8, background: '#f8fafc' }}>
              <div style={{ fontSize: 11, color: '#64748b', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>
                <Clock size={12} style={{ marginRight: 4 }} /> Load Time <PassBadge pass={passLoad} />
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, color: passLoad ? '#10b981' : '#ef4444' }}>
                {formatMs(result.loadTimeMs)}
              </div>
              <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>
                API: {formatMs(result.apiTimeMs)} | Layout: {formatMs(result.layoutTimeMs)} | Render: {formatMs(result.renderTimeMs)}
              </div>
            </div>

            {/* FPS */}
            <div style={{ padding: 12, borderRadius: 8, background: '#f8fafc' }}>
              <div style={{ fontSize: 11, color: '#64748b', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>
                <Activity size={12} style={{ marginRight: 4 }} /> Frame Rate <PassBadge pass={passFps} />
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, color: passFps ? '#10b981' : '#ef4444' }}>
                {formatFps(result.avgFps)}
              </div>
              <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>
                Min: {formatFps(result.minFps)} | Max: {formatFps(result.maxFps)}
              </div>
              {fpsSamples.length > 0 && (
                <div style={{ marginTop: 8, display: 'flex', gap: 2, alignItems: 'flex-end', height: 32 }}>
                  {fpsSamples.map((f, i) => (
                    <div key={i} style={{
                      flex: 1, height: Math.min(32, (f / 60) * 32),
                      backgroundColor: f > 45 ? '#10b981' : f > 30 ? '#f59e0b' : '#ef4444',
                      borderRadius: '2px 2px 0 0', minHeight: 2,
                      transition: 'height 0.3s',
                    }} title={`${f} FPS`} />
                  ))}
                </div>
              )}
            </div>

            {/* Memory */}
            <div style={{ padding: 12, borderRadius: 8, background: '#f8fafc' }}>
              <div style={{ fontSize: 11, color: '#64748b', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>
                <HardDrive size={12} style={{ marginRight: 4 }} /> Memory <PassBadge pass={passMem} />
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, color: passMem ? '#10b981' : '#ef4444' }}>
                {formatMb(result.memoryUsedMb)}
              </div>
              <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>
                Heap Limit: {formatMb(result.memoryTotalMb)}
              </div>
            </div>

            {/* Graph size */}
            <div style={{ padding: 12, borderRadius: 8, background: '#f8fafc' }}>
              <div style={{ fontSize: 11, color: '#64748b', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 }}>
                <Activity size={12} style={{ marginRight: 4 }} /> Graph Size
              </div>
              <div style={{ fontSize: 22, fontWeight: 700, color: '#3b82f6' }}>
                {result.nodeCount} nodes
              </div>
              <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>
                {result.edgeCount} edges
              </div>
            </div>
          </div>

          {/* Overall verdict */}
          <div style={{
            marginTop: 16, padding: 12, borderRadius: 8,
            background: passLoad && passFps && passMem ? '#ecfdf5' : '#fef2f2',
            border: `1px solid ${passLoad && passFps && passMem ? '#a7f3d0' : '#fca5a5'}`,
            display: 'flex', alignItems: 'center', gap: 12,
          }}>
            <div style={{
              width: 40, height: 40, borderRadius: '50%',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              backgroundColor: passLoad && passFps && passMem ? '#10b981' : '#ef4444',
              color: '#fff', fontWeight: 700, fontSize: 18,
            }}>
              {passLoad && passFps && passMem ? 'P' : 'F'}
            </div>
            <div>
              <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 2 }}>
                {passLoad && passFps && passMem ? 'ALL CHECKS PASSED' : 'SOME CHECKS FAILED'}
              </div>
              <div style={{ fontSize: 13, color: '#475569' }}>
                Load &lt; 3s: {passLoad ? 'PASS' : 'FAIL'} ({formatMs(result.loadTimeMs)})
                &nbsp;&middot;&nbsp;
                FPS &gt; 45: {passFps ? 'PASS' : 'FAIL'} ({formatFps(result.avgFps)})
                &nbsp;&middot;&nbsp;
                Memory &lt; 500MB: {passMem ? 'PASS' : 'FAIL'} ({formatMb(result.memoryUsedMb)})
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

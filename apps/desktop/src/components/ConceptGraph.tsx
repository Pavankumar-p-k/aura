import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  ReactFlow,
  useNodesState,
  useEdgesState,
  addEdge,
  Connection,
  Edge,
  Node,
  Background,
  Controls,
  Panel,
  MarkerType,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import dagre from 'dagre';
import { Database, Network, Loader2, RefreshCw, Save } from 'lucide-react';
import ConceptNode from './ConceptNode';

const nodeTypes = {
  concept: ConceptNode,
};

const getLayoutedElements = (nodes: Node[], edges: Edge[], direction = 'TB') => {
  const dagreGraph = new dagre.graphlib.Graph();
  dagreGraph.setDefaultEdgeLabel(() => ({}));
  
  const nodeWidth = 220;
  const nodeHeight = 120;

  dagreGraph.setGraph({ rankdir: direction });

  nodes.forEach((node) => {
    dagreGraph.setNode(node.id, { width: nodeWidth, height: nodeHeight });
  });

  edges.forEach((edge) => {
    dagreGraph.setEdge(edge.source, edge.target);
  });

  dagre.layout(dagreGraph);

  const layoutedNodes = nodes.map((node) => {
    const nodeWithPosition = dagreGraph.node(node.id);
    return {
      ...node,
      position: {
        x: nodeWithPosition.x - nodeWidth / 2,
        y: nodeWithPosition.y - nodeHeight / 2,
      },
    };
  });

  return { nodes: layoutedNodes, edges };
};

interface ConceptGraphProps {
  subjectId: string;
}

export const ConceptGraph: React.FC<ConceptGraphProps> = ({ subjectId }) => {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);

  const student_id = '00000000-0000-0000-0000-000000000000'; // Placeholder

  const fetchGraph = async () => {
    setLoading(true);
    try {
      const res = await fetch(`http://localhost:8000/api/graph/${subjectId}`);
      const data = await res.json();
      
      const initialNodes: Node[] = data.nodes.map((n: any) => ({
        id: n.id,
        type: 'concept',
        data: { 
          name: n.name, 
          description: n.description, 
          difficulty: n.difficulty, 
          mastery: n.mastery 
        },
        position: { x: 0, y: 0 },
      }));

      const initialEdges: Edge[] = data.edges.map((e: any) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        animated: true,
        markerEnd: { type: MarkerType.ArrowClosed },
      }));

      const { nodes: layoutedNodes, edges: layoutedEdges } = getLayoutedElements(
        initialNodes,
        initialEdges
      );

      setNodes(layoutedNodes);
      setEdges(layoutedEdges);
    } catch (err) {
      console.error('Failed to fetch graph:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      await fetch(`http://localhost:8000/api/graph/generate?subject_id=${subjectId}`, { method: 'POST' });
      fetchGraph();
    } catch (err) {
      console.error('Generation failed:', err);
    } finally {
      setGenerating(false);
    }
  };

  const onConnect = useCallback(
    async (params: Connection) => {
      const newEdge = { ...params, animated: true, markerEnd: { type: MarkerType.ArrowClosed } };
      setEdges((eds) => addEdge(newEdge, eds));
      
      // Persist to backend
      try {
        await fetch(`http://localhost:8000/api/graph/edge`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            subject_id: subjectId,
            student_id,
            from_concept_id: params.source,
            to_concept_id: params.target,
            action: 'ADD'
          }),
        });
      } catch (err) {
        console.error('Failed to save edge:', err);
      }
    },
    [setEdges]
  );

  useEffect(() => {
    fetchGraph();
  }, []);

  return (
    <div className="concept-graph-container">
      <div className="graph-toolbar card">
        <div className="toolbar-info">
          <h3>Knowledge Graph</h3>
          <span className="version-badge">LATEST VERSION</span>
        </div>
        <div className="toolbar-actions">
          <button 
            className="btn-primary" 
            onClick={handleGenerate} 
            disabled={generating}
          >
            {generating ? <Loader2 className="animate-spin" size={18} /> : <RefreshCw size={18} />}
            {generating ? 'Regenerating...' : 'Generate Graph'}
          </button>
        </div>
      </div>

      <div className="graph-canvas-wrapper card">
        {loading ? (
          <div className="loading-overlay">
            <Loader2 className="animate-spin" size={48} />
            <p>Initializing Neural Map...</p>
          </div>
        ) : (
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            nodeTypes={nodeTypes}
            fitView
          >
            <Background color="#cbd5e1" gap={20} />
            <Controls />
            <Panel position="bottom-right" className="graph-panel">
               <div className="legend">
                 <div className="legend-item"><span className="dot" style={{backgroundColor: '#ef4444'}}></span> Needs Review</div>
                 <div className="legend-item"><span className="dot" style={{backgroundColor: '#f59e0b'}}></span> In Progress</div>
                 <div className="legend-item"><span className="dot" style={{backgroundColor: '#10b981'}}></span> Mastered</div>
               </div>
            </Panel>
          </ReactFlow>
        )}
      </div>
    </div>
  );
};

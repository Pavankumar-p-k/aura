import React, { memo } from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';

export type ConceptNodeData = {
  name: string;
  description: string;
  difficulty: number;
  mastery: number;
};

const ConceptNode = ({ data }: NodeProps<ConceptNodeData>) => {
  const masteryColor = data.mastery > 70 ? '#10b981' : data.mastery > 40 ? '#f59e0b' : '#ef4444';
  
  return (
    <div className="concept-node">
      <Handle type="target" position={Position.Top} />
      
      <div className="node-container">
        <div className="node-header">
          <span className="difficulty-badge">Lvl {data.difficulty}</span>
          <div className="mastery-ring" style={{ borderColor: masteryColor }}>
             {Math.round(data.mastery)}%
          </div>
        </div>
        
        <div className="node-body">
          <h4 className="node-title">{data.name}</h4>
          <p className="node-desc">{data.description.substring(0, 60)}...</p>
        </div>
      </div>
      
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
};

export default memo(ConceptNode);

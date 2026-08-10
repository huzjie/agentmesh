import { useState, useEffect, useCallback } from 'react';
import { Maximize2, Minimize2, ZoomIn, ZoomOut, RotateCcw } from 'lucide-react';

interface WorkflowNode {
  id: string;
  label: string;
  type: 'agent' | 'tool' | 'gateway' | 'start' | 'end';
  status?: 'idle' | 'running' | 'completed' | 'failed';
}

interface WorkflowEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
}

interface WorkflowGraphProps {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  className?: string;
}

const NODE_COLORS: Record<string, { fill: string; stroke: string; text: string }> = {
  agent: { fill: '#eff6ff', stroke: '#3b82f6', text: '#1e40af' },
  tool: { fill: '#fef3c7', stroke: '#f59e0b', text: '#92400e' },
  gateway: { fill: '#fce7f3', stroke: '#ec4899', text: '#9d174d' },
  start: { fill: '#d1fae5', stroke: '#10b981', text: '#065f46' },
  end: { fill: '#fee2e2', stroke: '#ef4444', text: '#991b1b' },
};

const STATUS_COLORS: Record<string, string> = {
  idle: '#9ca3af',
  running: '#3b82f6',
  completed: '#10b981',
  failed: '#ef4444',
};

function layoutNodes(nodes: WorkflowNode[], nodeWidth = 160, nodeHeight = 60, hGap = 80, vGap = 60): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  const cols = Math.ceil(Math.sqrt(nodes.length));
  nodes.forEach((node, i) => {
    const col = i % cols;
    const row = Math.floor(i / cols);
    positions.set(node.id, {
      x: col * (nodeWidth + hGap) + 40,
      y: row * (nodeHeight + vGap) + 40,
    });
  });
  return positions;
}

export default function WorkflowGraph({ nodes, edges, className = '' }: WorkflowGraphProps) {
  const [expanded, setExpanded] = useState(false);
  const [scale, setScale] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });

  const nodeWidth = 160;
  const nodeHeight = 60;
  const positions = layoutNodes(nodes);

  // Calculate SVG dimensions
  let maxX = 400, maxY = 300;
  positions.forEach(pos => {
    if (pos.x + nodeWidth > maxX) maxX = pos.x + nodeWidth + 40;
    if (pos.y + nodeHeight > maxY) maxY = pos.y + nodeHeight + 40;
  });

  const svgWidth = expanded ? Math.max(maxX, 900) : Math.min(maxX, 700);
  const svgHeight = expanded ? Math.max(maxY, 600) : Math.min(maxY, 400);

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    setIsDragging(true);
    setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  }, [pan]);

  const handleMouseMove = useCallback((e: React.MouseEvent) => {
    if (!isDragging) return;
    setPan({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
  }, [isDragging, dragStart]);

  const handleMouseUp = useCallback(() => {
    setIsDragging(false);
  }, []);

  const zoomIn = () => setScale(s => Math.min(s + 0.2, 2));
  const zoomOut = () => setScale(s => Math.max(s - 0.2, 0.4));
  const resetView = () => { setScale(1); setPan({ x: 0, y: 0 }); };

  return (
    <div className={`bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 ${className}`}>
      {/* Toolbar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-gray-200 dark:border-gray-800">
        <h3 className="text-sm font-semibold text-gray-700 dark:text-gray-300">Workflow Topology</h3>
        <div className="flex items-center gap-1">
          <button onClick={zoomIn} className="p-1.5 rounded hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500" title="Zoom In">
            <ZoomIn className="w-4 h-4" />
          </button>
          <button onClick={zoomOut} className="p-1.5 rounded hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500" title="Zoom Out">
            <ZoomOut className="w-4 h-4" />
          </button>
          <button onClick={resetView} className="p-1.5 rounded hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500" title="Reset View">
            <RotateCcw className="w-4 h-4" />
          </button>
          <button
            onClick={() => setExpanded(!expanded)}
            className="p-1.5 rounded hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500 ml-2"
            title={expanded ? 'Collapse' : 'Expand'}
          >
            {expanded ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {/* Graph */}
      <div
        className="overflow-hidden"
        style={{ height: expanded ? 500 : 300, cursor: isDragging ? 'grabbing' : 'grab' }}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
      >
        <svg
          width="100%"
          height="100%"
          viewBox={`0 0 ${svgWidth} ${svgHeight}`}
          className="select-none"
        >
          <g transform={`translate(${pan.x}, ${pan.y}) scale(${scale})`}>
            {/* Edges */}
            {edges.map(edge => {
              const source = positions.get(edge.source);
              const target = positions.get(edge.target);
              if (!source || !target) return null;

              const x1 = source.x + nodeWidth / 2;
              const y1 = source.y + nodeHeight;
              const x2 = target.x + nodeWidth / 2;
              const y2 = target.y;
              const mx = (x1 + x2) / 2;

              return (
                <g key={edge.id}>
                  <path
                    d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
                    fill="none"
                    stroke="#d1d5db"
                    strokeWidth={1.5}
                    markerEnd="url(#arrowhead)"
                  />
                  {edge.label && (
                    <text
                      x={mx}
                      y={(y1 + y2) / 2 - 5}
                      textAnchor="middle"
                      className="text-[10px] fill-gray-400"
                    >
                      {edge.label}
                    </text>
                  )}
                </g>
              );
            })}

            {/* Arrow marker */}
            <defs>
              <marker id="arrowhead" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
                <polygon points="0 0, 8 3, 0 6" fill="#d1d5db" />
              </marker>
            </defs>

            {/* Nodes */}
            {nodes.map(node => {
              const pos = positions.get(node.id);
              if (!pos) return null;
              const colors = NODE_COLORS[node.type] || NODE_COLORS.agent;
              const statusColor = node.status ? STATUS_COLORS[node.status] : colors.stroke;

              return (
                <g key={node.id}>
                  <rect
                    x={pos.x}
                    y={pos.y}
                    width={nodeWidth}
                    height={nodeHeight}
                    rx={8}
                    fill={colors.fill}
                    stroke={statusColor}
                    strokeWidth={node.status ? 2.5 : 1.5}
                    className="dark:opacity-90"
                  />
                  <text
                    x={pos.x + 8}
                    y={pos.y + 18}
                    className="text-[10px] font-semibold"
                    fill={colors.text}
                  >
                    {node.type.toUpperCase()}
                  </text>
                  <text
                    x={pos.x + nodeWidth / 2}
                    y={pos.y + 38}
                    textAnchor="middle"
                    className="text-[13px] font-medium"
                    fill="#374151"
                  >
                    {node.label}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
      </div>

      {/* Legend */}
      <div className="flex items-center gap-4 px-4 py-2 border-t border-gray-200 dark:border-gray-800">
        {Object.entries(NODE_COLORS).map(([type, colors]) => (
          <div key={type} className="flex items-center gap-1.5">
            <div className="w-3 h-3 rounded-sm" style={{ backgroundColor: colors.stroke }} />
            <span className="text-xs text-gray-500 capitalize">{type}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

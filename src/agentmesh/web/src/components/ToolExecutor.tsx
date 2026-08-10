import { useState } from 'react';
import { Wrench, Play, Loader2, CheckCircle2, AlertCircle } from 'lucide-react';

interface ToolParameter {
  name: string;
  type: 'string' | 'number' | 'boolean' | 'json';
  required?: boolean;
  default?: string;
  description?: string;
}

interface Tool {
  name: string;
  description: string;
  parameters: ToolParameter[];
}

interface ExecutionResult {
  success: boolean;
  output?: string;
  error?: string;
}

interface ToolExecutorProps {
  tools: Tool[];
  onExecute: (toolName: string, params: Record<string, string>) => Promise<ExecutionResult>;
  className?: string;
}

export default function ToolExecutor({ tools, onExecute, className = '' }: ToolExecutorProps) {
  const [selectedTool, setSelectedTool] = useState<string>('');
  const [params, setParams] = useState<Record<string, string>>({});
  const [executing, setExecuting] = useState(false);
  const [result, setResult] = useState<ExecutionResult | null>(null);

  const currentTool = tools.find(t => t.name === selectedTool);

  const handleParamChange = (name: string, value: string) => {
    setParams(prev => ({ ...prev, [name]: value }));
  };

  const handleExecute = async () => {
    if (!selectedTool) return;
    setExecuting(true);
    setResult(null);
    try {
      const res = await onExecute(selectedTool, params);
      setResult(res);
    } catch (err: any) {
      setResult({ success: false, error: err.message || 'Execution failed' });
    } finally {
      setExecuting(false);
    }
  };

  const handleToolChange = (toolName: string) => {
    setSelectedTool(toolName);
    setParams({});
    setResult(null);
    // Pre-populate defaults
    const tool = tools.find(t => t.name === toolName);
    if (tool) {
      const defaults: Record<string, string> = {};
      tool.parameters.forEach(p => {
        if (p.default) defaults[p.name] = p.default;
      });
      setParams(defaults);
    }
  };

  return (
    <div className={`bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 ${className}`}>
      <div className="p-4 border-b border-gray-200 dark:border-gray-800">
        <h3 className="text-sm font-semibold text-gray-700 dark:text-gray-300 flex items-center gap-2">
          <Wrench className="w-4 h-4" />
          Tool Executor
        </h3>
      </div>

      <div className="p-4 space-y-4">
        {/* Tool Selection */}
        <div>
          <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1.5">Select Tool</label>
          <select
            value={selectedTool}
            onChange={e => handleToolChange(e.target.value)}
            className="w-full px-3 py-2 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg text-sm text-gray-900 dark:text-gray-100 focus:border-primary-500 focus:ring-1 focus:ring-primary-500 outline-none"
          >
            <option value="">— Select a tool —</option>
            {tools.map(tool => (
              <option key={tool.name} value={tool.name}>
                {tool.name} — {tool.description}
              </option>
            ))}
          </select>
        </div>

        {/* Parameters */}
        {currentTool && currentTool.parameters.length > 0 && (
          <div className="space-y-3">
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">Parameters</label>
            {currentTool.parameters.map(param => (
              <div key={param.name}>
                <label className="block text-xs text-gray-500 dark:text-gray-400 mb-1">
                  {param.name}
                  {param.required && <span className="text-red-500 ml-0.5">*</span>}
                  {param.description && (
                    <span className="text-gray-400 ml-1">— {param.description}</span>
                  )}
                </label>
                {param.type === 'boolean' ? (
                  <select
                    value={params[param.name] || ''}
                    onChange={e => handleParamChange(param.name, e.target.value)}
                    className="w-full px-3 py-2 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg text-sm text-gray-900 dark:text-gray-100"
                  >
                    <option value="">— Select —</option>
                    <option value="true">True</option>
                    <option value="false">False</option>
                  </select>
                ) : param.type === 'json' ? (
                  <textarea
                    value={params[param.name] || ''}
                    onChange={e => handleParamChange(param.name, e.target.value)}
                    rows={3}
                    placeholder='{"key": "value"}'
                    className="w-full px-3 py-2 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg text-sm text-gray-900 dark:text-gray-100 font-mono"
                  />
                ) : (
                  <input
                    type={param.type === 'number' ? 'number' : 'text'}
                    value={params[param.name] || ''}
                    onChange={e => handleParamChange(param.name, e.target.value)}
                    placeholder={param.default || `Enter ${param.name}...`}
                    className="w-full px-3 py-2 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg text-sm text-gray-900 dark:text-gray-100"
                  />
                )}
              </div>
            ))}
          </div>
        )}

        {/* Execute Button */}
        <button
          onClick={handleExecute}
          disabled={!selectedTool || executing}
          className="flex items-center gap-2 px-4 py-2.5 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed text-sm font-medium"
        >
          {executing ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Executing...
            </>
          ) : (
            <>
              <Play className="w-4 h-4" />
              Execute
            </>
          )}
        </button>

        {/* Result */}
        {result && (
          <div className={`p-4 rounded-lg border ${
            result.success
              ? 'bg-green-50 dark:bg-green-900/20 border-green-200 dark:border-green-800'
              : 'bg-red-50 dark:bg-red-900/20 border-red-200 dark:border-red-800'
          }`}>
            <div className="flex items-center gap-2 mb-2">
              {result.success ? (
                <CheckCircle2 className="w-4 h-4 text-green-500" />
              ) : (
                <AlertCircle className="w-4 h-4 text-red-500" />
              )}
              <span className={`text-sm font-medium ${result.success ? 'text-green-700 dark:text-green-400' : 'text-red-700 dark:text-red-400'}`}>
                {result.success ? 'Success' : 'Error'}
              </span>
            </div>
            <pre className="text-xs font-mono text-gray-700 dark:text-gray-300 whitespace-pre-wrap break-all">
              {result.output || result.error}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}

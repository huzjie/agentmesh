import { GitBranch, ChevronDown } from 'lucide-react';
import { useState } from 'react';

interface TopologyOption {
  value: string;
  label: string;
  description?: string;
}

interface TopologySelectorProps {
  options: TopologyOption[];
  value: string;
  onChange: (value: string) => void;
  label?: string;
  className?: string;
  disabled?: boolean;
}

export default function TopologySelector({
  options,
  value,
  onChange,
  label = 'Topology Type',
  className = '',
  disabled = false,
}: TopologySelectorProps) {
  const [isOpen, setIsOpen] = useState(false);
  const selected = options.find(o => o.value === value);

  return (
    <div className={`relative ${className}`}>
      <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1.5">{label}</label>

      <button
        onClick={() => !disabled && setIsOpen(!isOpen)}
        disabled={disabled}
        className="w-full flex items-center justify-between px-4 py-2.5 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg text-sm text-gray-900 dark:text-gray-100 hover:border-primary-400 dark:hover:border-primary-500 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
      >
        <span className="flex items-center gap-2">
          <GitBranch className="w-4 h-4 text-gray-400" />
          {selected ? (
            <span>
              <span className="font-medium">{selected.label}</span>
              {selected.description && (
                <span className="text-gray-400 dark:text-gray-500 ml-2">— {selected.description}</span>
              )}
            </span>
          ) : (
            <span className="text-gray-400">Select topology...</span>
          )}
        </span>
        <ChevronDown className={`w-4 h-4 text-gray-400 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
      </button>

      {isOpen && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setIsOpen(false)} />
          <div className="absolute z-20 w-full mt-1 bg-white dark:bg-gray-800 rounded-lg shadow-lg border border-gray-200 dark:border-gray-700 py-1 max-h-60 overflow-y-auto">
            {options.map(option => (
              <button
                key={option.value}
                onClick={() => {
                  onChange(option.value);
                  setIsOpen(false);
                }}
                className={`w-full px-4 py-2.5 text-left text-sm transition-colors ${
                  option.value === value
                    ? 'bg-primary-50 dark:bg-primary-900/20 text-primary-700 dark:text-primary-400'
                    : 'text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-700'
                }`}
              >
                <div className="font-medium">{option.label}</div>
                {option.description && (
                  <div className="text-xs text-gray-400 dark:text-gray-500 mt-0.5">{option.description}</div>
                )}
              </button>
            ))}
            {options.length === 0 && (
              <div className="px-4 py-3 text-sm text-gray-400 text-center">No topology options available.</div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

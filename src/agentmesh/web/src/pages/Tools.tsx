import { useQuery } from '@tanstack/react-query';
import { Wrench, Play, FileText, Globe, Code, Terminal, Clock } from 'lucide-react';

const API_BASE = '/api/v1';
async function fetchJSON(url: string) {
  const res = await fetch(`${API_BASE}${url}`);
  return res.json();
}

const toolIcons: Record<string, any> = {
  read_file: FileText,
  write_file: FileText,
  list_files: FileText,
  web_fetch: Globe,
  execute_python: Code,
  execute_shell: Terminal,
  send_message: Wrench,
  get_current_time: Clock,
  parse_json: Code,
};

export default function Tools() {
  const { data, isLoading } = useQuery({ queryKey: ['tools'], queryFn: () => fetchJSON('/tools') });
  const tools = data?.tools || [];

  return (
    <div className="p-6 space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100">Tools</h2>
        <p className="text-gray-500 mt-1">Available agent tools and capabilities</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {tools.map((tool: any) => {
          const Icon = toolIcons[tool.name] || Wrench;
          return (
            <div key={tool.name} className="bg-white dark:bg-gray-900 rounded-xl p-5 border border-gray-200 dark:border-gray-800 hover:shadow-md transition-shadow">
              <div className="flex items-center gap-3 mb-3">
                <div className="p-2 rounded-lg bg-primary-50 dark:bg-primary-900/30">
                  <Icon className="w-5 h-5 text-primary-600" />
                </div>
                <div>
                  <h3 className="font-semibold text-gray-900 dark:text-gray-100">{tool.name}</h3>
                </div>
              </div>
              <p className="text-sm text-gray-600 dark:text-gray-400">{tool.description}</p>
              <button className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-primary-600 hover:text-primary-700">
                <Play className="w-3 h-3" /> Execute
              </button>
            </div>
          );
        })}
      </div>

      {tools.length === 0 && !isLoading && (
        <div className="text-center py-12 text-gray-500">
          <Wrench className="w-12 h-12 mx-auto mb-4 text-gray-300" />
          <p>No tools registered</p>
        </div>
      )}
    </div>
  );
}

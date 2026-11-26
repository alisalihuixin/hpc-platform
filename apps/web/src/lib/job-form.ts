/** Job-submission form validation (pure, unit-tested).
 *
 * The same rules exist server-side; this copy exists to fail fast in the form
 * instead of spending a round trip, and to tell the user which limit was hit.
 */

export interface JobFormInput {
  name: string;
  numNodes: string;
  numGpus: string;
  numCpus: string;
  memGb: string;
  priority: string;
  walltime: string;
  paramsText: string;
}

export interface QuotaLimits {
  maxNodesPerJob: number;
  maxGpusPerJob: number;
  gpuAvailable: number;
}

export interface JobFormResult {
  /** Human-readable messages; empty means the form may be submitted. */
  errors: string[];
  params: Record<string, unknown>;
  nodes: number;
  gpus: number;
  cpus: number;
  memoryGb: number;
  priority: number;
  walltimeMin: number;
}

/** Parse `paramsText` as a JSON object; anything else is reported as an error. */
function parseParams(text: string): { params: Record<string, unknown>; error: string | null } {
  try {
    const parsed: unknown = JSON.parse(text || '{}');
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return { params: parsed as Record<string, unknown>, error: null };
    }
    return { params: {}, error: 'params 必须是 JSON 对象' };
  } catch {
    return { params: {}, error: 'params 不是合法 JSON' };
  }
}

export function validateJobForm(input: JobFormInput, quota: QuotaLimits | null): JobFormResult {
  const nodes = Number(input.numNodes);
  const gpus = Number(input.numGpus);
  const cpus = Number(input.numCpus);
  const memoryGb = Number(input.memGb);
  const priority = Number(input.priority);
  const walltimeMin = Number(input.walltime);
  const errors: string[] = [];

  if (!input.name.trim()) errors.push('作业名称不能为空');
  if (!quota) errors.push('请选择资源组');
  if (!Number.isInteger(nodes) || nodes < 1) errors.push('节点数必须是 ≥ 1 的整数');
  if (!Number.isInteger(gpus) || gpus < 0) errors.push('GPU 数必须是 ≥ 0 的整数');
  if (!Number.isInteger(cpus) || cpus < 0) errors.push('CPU 核数必须是 ≥ 0 的整数');
  if (!Number.isInteger(memoryGb) || memoryGb < 0) {
    errors.push('内存必须是 ≥ 0 的整数（GB）');
  }
  if (!Number.isInteger(priority) || priority < 0 || priority > 1000) {
    errors.push('优先级必须在 0–1000 之间');
  }
  if (!Number.isInteger(walltimeMin) || walltimeMin < 1) {
    errors.push('walltime 必须 ≥ 1 分钟');
  }
  if (quota && nodes > quota.maxNodesPerJob) {
    errors.push(`节点数超过本组单作业上限（${quota.maxNodesPerJob}）`);
  }
  if (quota && gpus > quota.maxGpusPerJob) {
    errors.push(`GPU 数超过本组单作业上限（${quota.maxGpusPerJob}）`);
  }
  if (quota && gpus > quota.gpuAvailable) {
    errors.push(`GPU 数超过本组当前余量（${quota.gpuAvailable}）`);
  }

  const { params, error } = parseParams(input.paramsText);
  if (error) errors.push(error);

  return { errors, params, nodes, gpus, cpus, memoryGb, priority, walltimeMin };
}

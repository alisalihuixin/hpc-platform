import { describe, expect, it } from 'vitest';

import { validateJobForm, type JobFormInput, type QuotaLimits } from './job-form';

const QUOTA: QuotaLimits = { maxNodesPerJob: 4, maxGpusPerJob: 8, gpuAvailable: 10 };

function form(overrides: Partial<JobFormInput> = {}): JobFormInput {
  return {
    name: 'train-job',
    numNodes: '1',
    numGpus: '2',
    numCpus: '8',
    memGb: '32',
    priority: '0',
    walltime: '60',
    paramsText: '{"lr": 0.01}',
    ...overrides,
  };
}

describe('validateJobForm', () => {
  it('accepts a valid submission and parses params', () => {
    const result = validateJobForm(form(), QUOTA);
    expect(result.errors).toEqual([]);
    expect(result.nodes).toBe(1);
    expect(result.gpus).toBe(2);
    expect(result.params).toEqual({ lr: 0.01 });
  });

  it('rejects an empty name', () => {
    expect(validateJobForm(form({ name: '   ' }), QUOTA).errors).toContain(
      '作业名称不能为空',
    );
  });

  it('rejects a fractional node count', () => {
    expect(validateJobForm(form({ numNodes: '1.5' }), QUOTA).errors).toContain(
      '节点数必须是 ≥ 1 的整数',
    );
  });

  it('rejects a group that was not selected', () => {
    expect(validateJobForm(form(), null).errors).toContain('请选择资源组');
  });

  it('names the per-job limit that was exceeded', () => {
    const result = validateJobForm(form({ numGpus: '9' }), QUOTA);
    expect(result.errors).toContain('GPU 数超过本组单作业上限（8）');
  });

  it('rejects more GPUs than the group currently has left', () => {
    const result = validateJobForm(form({ numGpus: '8' }), { ...QUOTA, gpuAvailable: 3 });
    expect(result.errors).toContain('GPU 数超过本组当前余量（3）');
  });

  it('rejects a priority outside 0-1000', () => {
    expect(validateJobForm(form({ priority: '1001' }), QUOTA).errors).toContain(
      '优先级必须在 0–1000 之间',
    );
  });

  it('rejects params that are not a JSON object', () => {
    expect(validateJobForm(form({ paramsText: '[1,2]' }), QUOTA).errors).toContain(
      'params 必须是 JSON 对象',
    );
    expect(validateJobForm(form({ paramsText: '{oops' }), QUOTA).errors).toContain(
      'params 不是合法 JSON',
    );
  });

  it('treats an empty params box as an empty object', () => {
    const result = validateJobForm(form({ paramsText: '' }), QUOTA);
    expect(result.errors).toEqual([]);
    expect(result.params).toEqual({});
  });
});

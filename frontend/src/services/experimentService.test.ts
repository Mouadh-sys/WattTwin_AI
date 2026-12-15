import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiMocks = vi.hoisted(() => ({
  get: vi.fn(),
  text: vi.fn(),
}));

vi.mock('./apiClient', () => ({
  api: apiMocks,
}));

import { experimentService } from './experimentService';

describe('experiment report service', () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it('requests the backend report for an experiment', async () => {
    const report = { title: 'Experiment report: demo' };
    apiMocks.get.mockResolvedValue(report);

    await expect(experimentService.getReport('exp_demo')).resolves.toEqual(report);
    expect(apiMocks.get).toHaveBeenCalledWith('/experiments/exp_demo/report');
  });

  it.each(['json', 'csv'] as const)('downloads %s results from the export endpoint', async (format) => {
    apiMocks.text.mockResolvedValue('export-data');

    await expect(experimentService.exportResults('exp_demo', format)).resolves.toBe('export-data');
    expect(apiMocks.text).toHaveBeenCalledWith(`/experiments/exp_demo/export?format=${format}`);
  });

  it('loads validator bounds and defaults from the backend', async () => {
    const policy = { setpoints: { conveyorSpeedMps: { min: 0.4, max: 1.2, default: 1 } } };
    apiMocks.get.mockResolvedValue(policy);

    await expect(experimentService.getValidatorPolicy()).resolves.toEqual(policy);
    expect(apiMocks.get).toHaveBeenCalledWith('/system/validator-policy');
  });
});

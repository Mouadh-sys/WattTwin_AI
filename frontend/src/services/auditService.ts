import { api } from './apiClient';
import { AuditEvent } from '../types/industrial';

class AuditService {
  public getAuditLogs = () => api.get<AuditEvent[]>('/audit');
  public verifyChain = () =>
    api.get<{ valid: boolean; brokenAtSeq: number | null; events: number }>('/audit/verify');
  public exportReport = (format: 'json' | 'csv') =>
    format === 'csv' ? api.text('/audit/export') : api.get<AuditEvent[]>('/audit').then((x) => JSON.stringify(x, null, 2));
}

export const auditService = new AuditService();

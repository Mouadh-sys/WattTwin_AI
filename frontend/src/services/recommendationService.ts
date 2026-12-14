import { api } from './apiClient';
import { Recommendation } from '../types/industrial';

class RecommendationService {
  public getRecommendations = () => api.get<Recommendation[]>('/recommendations');
  /** Approval is a backend decision (role=approver, creator != approver). */
  public approveRecommendation = (recId: string) =>
    api.post<Recommendation>(`/recommendations/${recId}/approve`);
  public rejectRecommendation = (recId: string, reason: string) =>
    api.post<Recommendation>(`/recommendations/${recId}/reject`, { reason });
}

export const recommendationService = new RecommendationService();

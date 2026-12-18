import type { DecisionRecommendation, FinalHumanDecision } from '../types/domain'

export interface RecommendationWorkspaceData {
  recommendations: DecisionRecommendation[]
  decisions: FinalHumanDecision[]
}
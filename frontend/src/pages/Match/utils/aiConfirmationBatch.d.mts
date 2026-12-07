import type { AiMatchConfirmation } from '../../../services/api'
export function runAiConfirmationBatch(ids: number[], options: {
  request: (id: number) => Promise<AiMatchConfirmation>
  shouldContinue: () => boolean
  onResult: (result: AiMatchConfirmation) => void
}): Promise<{ processed: number; total: number }>

/** Step-list helpers for the diagnosis timeline (pure, unit-tested). */
import type { DiagnosisStepRead } from './api/types';

/**
 * Append a streamed step unless its id is already present, keeping `seq` order.
 *
 * The stream replays every persisted step when a finished run is reopened, so
 * de-duplication by id is what stops the timeline from doubling on refresh.
 */
export function mergeStep(
  steps: DiagnosisStepRead[],
  step: DiagnosisStepRead,
): DiagnosisStepRead[] {
  if (steps.some((item) => item.id === step.id)) return steps;
  return [...steps, step].sort((a, b) => a.seq - b.seq);
}

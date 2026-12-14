import { captureState } from "@/crm/lib/capture-status";

import type { Capture } from "@/shared/lib/capture";

export default function CaptureStatus({ status, work }: { status: string; work?: Capture["work"] }) {
  const state = captureState(status, work);
  return (
    <span className="capture-status" data-tone={state.tone}>
      <span className="capture-status-icon" aria-hidden="true">
        {state.icon}
      </span>
      {state.label}
    </span>
  );
}

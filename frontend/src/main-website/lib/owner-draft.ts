import type { Capture, CaptureData, Owner } from "@/shared/lib/capture";

type Draft = {
  id: string;
  data: CaptureData;
  capture: Capture | null;
  ownerEmail?: string | null;
};

const sameValue = (left: CaptureData[string], right: CaptureData[string]) =>
  JSON.stringify(left) === JSON.stringify(right);

export function videoIsProcessing(video: Capture["video"]) {
  return video?.state === "uploading" || video?.state === "pending";
}

export function reconcileOwnerDraft(previous: Capture, local: CaptureData, remote: Capture) {
  if (remote.id !== previous.id || remote.revision < previous.revision)
    return { capture: previous, data: local, conflict: false };

  const base = previous.data || {};
  const remoteData = remote.data || {};
  const merged = { ...remoteData };
  let conflict = false;
  for (const [field, value] of Object.entries(local)) {
    if (field === "videos" || sameValue(value, base[field])) continue;
    if (!sameValue(remoteData[field], base[field]) && !sameValue(value, remoteData[field]))
      conflict = true;
    merged[field] = value;
  }
  if (conflict) {
    // Show the latest video but keep the old revision so stale edits cannot overwrite the server.
    return {
      capture: { ...previous, video: remote.video, assets: remote.assets },
      data: { ...local, videos: remoteData.videos || [] },
      conflict,
    };
  }
  return { capture: remote, data: merged, conflict };
}

export async function restoreOwnerDraft(
  saved: string | null,
  owner: Owner | null,
  authorize: (id: string) => Promise<Capture>,
): Promise<Draft | null> {
  if (!saved) return null;
  try {
    const draft: Draft = JSON.parse(saved);
    if (
      !draft ||
      typeof draft.id !== "string" ||
      !draft.data ||
      typeof draft.data !== "object" ||
      Array.isArray(draft.data)
    )
      return null;
    if (draft.ownerEmail && draft.ownerEmail !== owner?.email) return null;
    if (draft.capture) {
      if (!owner?.verified || draft.capture.id !== draft.id) return null;
      // Local email metadata never substitutes for backend authorization.
      const authorized = await authorize(draft.id);
      if (authorized.id !== draft.id) return null;
      const previous = draft.capture;
      const videoChanged = videoIsProcessing(previous.video) ||
        (previous.video?.attempt_id ?? null) !== (authorized.video?.attempt_id ?? null) ||
        (previous.video?.state ?? null) !== (authorized.video?.state ?? null);
      // Only video reconciliation rebases cached edits over a newer revision.
      const reconciled = videoChanged && previous.data && authorized.data
        ? reconcileOwnerDraft(previous, draft.data, authorized)
        : { capture: previous, data: draft.data };
      draft.data = reconciled.data;
      draft.capture = {
        ...reconciled.capture,
        ...(reconciled.capture === previous && authorized.revision >= previous.revision
          ? { assets: authorized.assets ?? previous.assets, video: authorized.video }
          : {}),
        location: undefined,
      };
    }
    return draft;
  } catch {
    return null;
  }
}

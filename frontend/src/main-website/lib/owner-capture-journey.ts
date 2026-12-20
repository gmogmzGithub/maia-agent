import type {
  Capture,
  CaptureData,
  Catalog,
  Owner,
} from "../../shared/lib/capture";
import type { UploadAdapter } from "./capture-upload-queue";
import { reconcileOwnerDraft, restoreOwnerDraft, videoIsProcessing } from "./owner-draft";

type Context = {
  owner: Owner | null;
  capture: Capture | null;
  data: CaptureData;
  draftId: string;
};
type Feedback = { busy?: boolean; error?: unknown; notice?: string };
const draftKey = "maia-owner-draft";
const draftConflict = () => new Error(
  "El borrador cambió en otra pestaña. Abre la solicitud desde Mis propiedades antes de guardar.",
);
type JourneyIO = {
  request<T>(path: string, init?: RequestInit): Promise<T>;
  session(): Promise<unknown>;
  changed(capture: Capture): void;
  draftChanged?(capture: Capture, data: CaptureData): void;
  rows(captures: Capture[]): void;
  feedback(value: Feedback): void;
  needsAccount(): void;
  blocked(): boolean;
  storage?(): Pick<Storage, "getItem" | "setItem" | "removeItem">;
};

/** Owns authorization continuations, revisioned persistence and stale-response guards. */
export class OwnerCaptureJourney {
  private context: Context = {
    owner: null,
    capture: null,
    data: {},
    draftId: "",
  };
  private generation = 0;
  private lifetime = 0;
  private accountVersion = 0;
  private openVersion = 0;
  private opened = "";
  private active = true;
  private locked = false;
  private writes = 0;
  private listReads = 0;
  private pending: {
    draftId: string;
    ownerEmail: string | null;
    task: () => Promise<void>;
  } | null = null;
  constructor(private readonly io: JourneyIO) {}
  resume() {
    this.active = true;
  }
  stop() {
    this.active = false;
    this.lifetime++;
    this.generation++;
    this.openVersion++;
    this.pending = null;
  }
  update(context: Context) {
    const previous = this.context;
    if (previous.owner?.email !== context.owner?.email) this.accountVersion++;
    if (
      previous.draftId !== context.draftId ||
      previous.owner?.email !== context.owner?.email
    ) {
      this.generation++;
      this.openVersion++;
      this.opened = "";
      // An anonymous draft may adopt its first account, but never another owner's pending work.
      if (
        this.pending &&
        (this.pending.draftId !== context.draftId ||
          (this.pending.ownerEmail &&
            this.pending.ownerEmail !== context.owner?.email))
      )
        this.pending = null;
      if (this.pending && !this.pending.ownerEmail && context.owner)
        this.pending.ownerEmail = context.owner.email;
    }
    this.context = context;
  }
  private current(generation: number) {
    return this.active && generation === this.generation;
  }
  async bootstrap(saved = this.io.storage?.().getItem(draftKey) ?? null) {
    const lifetime = this.lifetime;
    await this.io.session();
    const [catalog, result] = await Promise.all([
      this.io.request<Catalog>("/capture/catalog"),
      this.io.request<{ account: Owner | null }>("/capture/account"),
    ]);
    const draft = await restoreOwnerDraft(saved, result.account, (id) =>
      this.io.request<Capture>(`/capture/requests/${encodeURIComponent(id)}`),
    );
    return this.active && lifetime === this.lifetime
      ? { catalog, owner: result.account, draft }
      : null;
  }
  cacheDraft() {
    const { owner, capture, data, draftId } = this.context;
    if (!draftId || capture && capture.status !== "draft") return;
    this.io.storage?.().setItem(draftKey, JSON.stringify({
      id: draftId, data, ownerEmail: owner?.email || null,
      capture: capture ? { ...capture, location: undefined } : null,
    }));
  }
  forgetDraft() {
    this.io.storage?.().removeItem(draftKey);
  }
  async verify(token: string) {
    const owner = this.context.owner;
    if (!owner) return null;
    const generation = this.generation;
    const result = await this.io.request<{ account: Owner }>(
      "/capture/account",
      { method: "POST", body: JSON.stringify({ action: "verify", token }) },
    );
    return this.current(generation) && result.account.email === owner.email
      ? result.account
      : null;
  }
  run = async (task: () => Promise<void>) => {
    if (!this.active || this.locked || this.io.blocked()) return;
    const generation = this.generation;
    this.locked = true;
    this.writes++;
    this.io.feedback({ busy: true, error: "", notice: "" });
    try {
      await task();
    } catch (error) {
      if (this.current(generation))
        this.io.feedback({
          error:
            error instanceof Error
              ? error
              : new Error("No pudimos completar la acción."),
        });
    } finally {
      this.locked = false;
      if (this.active) this.io.feedback({ busy: false });
    }
  };
  requireAccount = (task: () => Promise<void>) => {
    const { owner, draftId } = this.context;
    if (!owner) {
      this.pending = { task, draftId, ownerEmail: null };
      this.io.needsAccount();
    } else if (owner.verified) void this.run(task);
  };
  cancelPending() {
    this.pending = null;
  }
  resumePending = async () => {
    const pending = this.pending;
    if (
      !this.context.owner?.verified ||
      !pending ||
      pending.draftId !== this.context.draftId ||
      pending.ownerEmail !== this.context.owner.email
    )
      return;
    this.pending = null;
    await this.run(pending.task);
  };
  loadRows = async () => {
    if (!this.context.owner?.verified) return;
    const read = ++this.listReads, writes = this.writes;
    const account = this.accountVersion;
    const lifetime = this.lifetime;
    const result = await this.io.request<{ captures: Capture[] }>(
      "/capture/requests",
    );
    if (
      this.active && read === this.listReads && writes === this.writes &&
      account === this.accountVersion &&
      lifetime === this.lifetime
    )
      this.io.rows(result.captures);
  };
  persist = async () => {
    const { owner, capture } = this.context;
    if (!owner?.verified)
      throw new Error("Verifica tu email antes de guardar la propiedad.");
    const generation = this.generation;
    if (capture && videoIsProcessing(capture.video)) {
      const current = await this.readDraft(capture);
      this.assertCurrent(generation);
      if (this.context.capture === capture && this.reconcile(current)) throw draftConflict();
    }
    const attempted = this.context.capture;
    const saved = await this.writeDraft().catch(async (error: unknown) => {
      if (!attempted || !videoIsProcessing(attempted.video) ||
          !(error instanceof Error) || !("status" in error) || error.status !== 422)
        throw error;
      this.assertCurrent(generation);
      const current = await this.readDraft(attempted).catch(() => null);
      this.assertCurrent(generation);
      if (!current || current.id !== attempted.id || current.revision <= attempted.revision ||
          current.status !== "draft" || this.context.capture !== attempted) throw error;
      if (this.reconcile(current)) throw draftConflict();
      return this.writeDraft();
    });
    this.assertCurrent(generation);
    this.context = { ...this.context, capture: saved };
    this.io.changed(saved);
    return saved;
  };
  submit = async (accountChanged: (account: Owner) => void, phoneNeeded: () => void) => {
    const { owner } = this.context;
    const generation = this.generation;
    if (!owner?.verified) return;
    const { account } = await this.io.request<{ account: Owner | null }>("/capture/account");
    this.assertCurrent(generation);
    if (!account?.verified || account.email !== owner.email) {
      throw new Error("La cuenta cambió. Vuelve a abrir tu propiedad.");
    }
    accountChanged(account);
    if (!account.phone_verified) {
      phoneNeeded();
      return;
    }
    if (account.phone !== owner.phone) return;

    const saved = await this.persist();
    this.assertCurrent(generation);
    const sent = await this.io.request<Capture>(`/capture/requests/${saved.id}`, {
      method: "POST",
      body: JSON.stringify({ action: "submit", revision: saved.revision }),
    });
    this.assertCurrent(generation);
    this.context = { ...this.context, capture: sent };
    this.io.changed(sent);
    this.forgetDraft();
    this.io.feedback({ notice: "Recibimos tu propiedad. Nuestro equipo revisará la información." });
    await this.loadRows();
  };
  private writeDraft() {
    const { capture: latest, data, draftId } = this.context;
    return this.io.request<Capture>("/capture/requests", {
      method: "POST",
      body: JSON.stringify({
        id: latest?.id || draftId,
        data,
        revision: latest?.revision ?? 0,
      }),
    });
  }
  private assertCurrent(generation: number) {
    if (!this.current(generation))
      throw new Error("La cuenta o la solicitud cambió. Vuelve a abrir tu propiedad.");
  }
  private readDraft(capture: Capture) {
    return this.io.request<Capture>(`/capture/requests/${capture.id}`);
  }
  private reconcile(remote: Capture) {
    const previous = this.context.capture;
    if (!previous || remote.id !== previous.id || remote.revision < previous.revision) return false;
    const { capture, data, conflict } = reconcileOwnerDraft(previous, this.context.data, remote);
    this.context = { ...this.context, capture, data };
    this.io.draftChanged?.(capture, data);
    return conflict;
  }
  assetSession(upload: UploadAdapter["upload"]): UploadAdapter {
    const generation = this.generation;
    const refresh = async (id: string) => {
      this.assertCurrent(generation);
      const row = await this.io.request<Capture>(`/capture/requests/${id}`);
      this.assertCurrent(generation);
      return row;
    };
    return {
      prepare: async () => {
        this.assertCurrent(generation);
        const capture = this.context.capture;
        return capture ? refresh(capture.id) : this.persist();
      },
      upload: async (id, item, uploading) => {
        this.assertCurrent(generation);
        return upload(id, item, uploading);
      },
      refresh,
      changed: (row) => {
        if (this.current(generation)) this.reconcile(row);
      },
    };
  }
  updateVideo = async (change: (capture: Capture) => Promise<Capture>) => {
    const generation = this.generation;
    const saved = await this.persist();
    try {
      const row = await change(saved);
      if (this.current(generation)) this.reconcile(row);
    } catch (error) {
      const current = await this.readDraft(saved).catch(() => null);
      if (current && this.current(generation) && this.context.capture === saved) {
        this.reconcile(current);
      }
      throw error;
    }
  };
  syncStatus = async () => {
    const capture = this.context.capture;
    if (!capture || capture.status === "draft" || this.locked || this.io.blocked()) return null;
    const generation = this.generation, writes = this.writes;
    const row = await this.readDraft(capture);
    if (!this.current(generation) || writes !== this.writes || this.locked || this.context.capture !== capture || row.revision < capture.revision) return null;
    this.context = { ...this.context, capture: row };
    this.io.changed(row);
    return row;
  };
  refreshVideo = async () => {
    const { capture } = this.context;
    if (!capture || this.locked || this.io.blocked()) return;
    const generation = this.generation;
    const row = await this.readDraft(capture);
    if (this.current(generation) && !this.locked && !this.io.blocked() &&
        this.context.capture === capture) {
      if (this.reconcile(row))
        this.io.feedback({ error: draftConflict() });
    }
  };
  cancelOpen() {
    this.openVersion++;
    this.opened = "";
  }
  async openRequested(id: string) {
    const owner = this.context.owner;
    if (!owner?.verified) return null;
    const key = `${owner.email}:${id}`;
    if (key === this.opened) return null;
    this.opened = key;
    const generation = this.generation;
    const open = ++this.openVersion;
    const row = await this.io.request<Capture>(
      `/capture/requests/${encodeURIComponent(id)}`,
    );
    return this.current(generation) && this.openVersion === open ? row : null;
  }
}

import type { Capture } from "@/shared/lib/capture";
import OwnerNoticeStatus from "./OwnerNoticeStatus";

export default function OwnerUpdates({ updates }: { updates?: Capture["owner_updates"] }) {
  if (!updates?.length) return null;
  const latest = updates[0];
  return <section className="owner-updates" aria-label="Actualizaciones de tu propiedad">
    <p className="owner-update-latest"><strong>Última actualización: {latest.title}</strong><br/><time dateTime={latest.created_at}>{new Date(latest.created_at).toLocaleString("es-MX")}</time></p>
    <OwnerNoticeStatus notices={latest.channels} notice={latest.notice}/>
    <details><summary>Ver todas las actualizaciones ({updates.length})</summary><ol>{updates.map(update => <li key={update.id}>
      <strong>{update.title}</strong><time dateTime={update.created_at}>{new Date(update.created_at).toLocaleString("es-MX")}</time>
      {update.message && <p>{update.message}</p>}
      <OwnerNoticeStatus notices={update.channels} notice={update.notice}/>
    </li>)}</ol></details>
  </section>;
}

import type { LiveState } from "@/shared/hooks/useLiveRefresh";
const labels = {connecting:"Conectando actualización automática…",live:"En vivo",paused:"Actualización en pausa",retrying:"Reconectando · conservamos los últimos datos"};
export default function LiveStatus({ state }: { state: LiveState }) {
  return <span className={`live-status live-status-${state}`} role="status"><span aria-hidden="true">●</span> {labels[state]}</span>;
}

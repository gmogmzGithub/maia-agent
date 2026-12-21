import "@/shared/styles/property-video.css";

export default function PropertyVideo({
  url,
  links = [],
}: {
  url?: string | null;
  links?: string[];
}) {
  if (url)
    return (
      <video
        key={url}
        className="property-video-player"
        controls
        playsInline
        preload="none"
        aria-label="Video de la propiedad"
        src={url}
      />
    );
  return links.filter((link) => link.startsWith("https://")).map((link, index) => (
    <p key={`${index}:${link}`}>
      <a className="text-link" href={link} target="_blank" rel="noopener noreferrer">
        {links.length > 1 ? `Ver video ${index + 1}` : "Ver video"} ↗
      </a>
    </p>
  ));
}

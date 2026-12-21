import { sitePath } from "@/shared/lib/site-routes";
import { websiteView } from "@/shared/lib/website-navigation";
import Link from "@/shared/components/SiteLink";
import Header from "@/shared/components/Header";

export default function PropertyNotFound() {
  return (
    <>
      <Header />
      <main className="detail-main">
        <h1>Esta propiedad ya no está disponible.</h1>
        <Link href={`${sitePath.home}${websiteView.inventory}`}>Volver a propiedades</Link>
      </main>
    </>
  );
}

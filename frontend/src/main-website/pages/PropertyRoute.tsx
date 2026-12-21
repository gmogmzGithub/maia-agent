import { notFound } from "next/navigation";
import PropertyDetail from "@/main-website/pages/PropertyDetail";
import { findPublicProperty } from "@/main-website/lib/public-inventory";

type Props = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: Props) {
  const property = await findPublicProperty((await params).id);
  return { title: property?.title ?? "Propiedad no disponible" };
}

export default async function Page({ params }: Props) {
  const { id } = await params;
  const property = await findPublicProperty(id);
  if (!property) notFound();
  return <PropertyDetail key={id} initialProperty={property} />;
}

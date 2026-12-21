import contract from "../../../website-routes.json";

export const sitePath = contract.paths;
export const { ios: iosEntry, legacyIOS: legacyIOSEntry } = contract.entries;
const { propertyRoot } = contract;

export function propertyPath(id: number | string) {
  return `${propertyRoot}/${id}`;
}

export function siteHref(href: string, surface: "browser" | "iphone") {
  if (surface === "browser" || !href.startsWith("/") || href.startsWith("//")) return href;
  const path = href.split(/[?#]/, 1)[0].replace(/\/$/, "") || "/";
  const mounted = (
    Object.values(sitePath).some(route => route === path) ||
    (path.startsWith(`${propertyRoot}/`) && !path.slice(propertyRoot.length + 1).includes("/"))
  );
  if (!mounted) return href;
  return iosEntry + (path === sitePath.home ? href.slice(1) : href);
}

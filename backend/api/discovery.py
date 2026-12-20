from xml.etree.ElementTree import Element, SubElement, tostring

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_safe

from datalayer.public_inventory import public_inventory


@require_safe
def sitemap(request):
    root = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    paths = ["/propiedades/casas-en-zapopan"]
    ids = public_inventory().order_by("pk").values_list("pk", flat=True)
    paths.extend(f"/propiedades/{pk}" for pk in ids)
    for path in paths:
        SubElement(SubElement(root, "url"), "loc").text = f"{settings.PUBLIC_BASE_URL}{path}"
    return HttpResponse(
        tostring(root, encoding="utf-8", xml_declaration=True),
        content_type="application/xml; charset=utf-8",
    )


@require_safe
def robots(request):
    return HttpResponse(
        f"User-agent: *\nAllow: /\nSitemap: {settings.PUBLIC_BASE_URL}/sitemap.xml\n",
        content_type="text/plain; charset=utf-8",
    )

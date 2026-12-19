import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js";
import type { CallToolResult } from "@modelcontextprotocol/sdk/types.js";
import { z } from "zod";
import { findPublicProperty, searchPublicInventory } from "./public-inventory";
import type { Property } from "@/shared/lib/api";

const readOnly = { readOnlyHint: true, openWorldHint: false };
const noStore = { "Cache-Control": "no-store" };

function linkedProperty(property: Property, origin: URL) {
  return { ...property, url: new URL(`/propiedades/${property.id}`, origin).href };
}

async function respond(
  read: () => Promise<Record<string, unknown> | null>,
): Promise<CallToolResult> {
  try {
    const data = await read();
    if (data) {
      return { structuredContent: data, content: [{ type: "text", text: JSON.stringify(data) }] };
    }
    return {
      isError: true,
      structuredContent: { error: "no_disponible" },
      content: [{ type: "text", text: "La ficha no está disponible." }],
    };
  } catch {
    return {
      isError: true,
      structuredContent: { error: "catalogo_no_disponible" },
      content: [{ type: "text", text: "No se pudo consultar el catálogo." }],
    };
  }
}

export async function handleInventoryMcp(request: Request): Promise<Response> {
  const origin = new URL(process.env.PUBLIC_BASE_URL ?? "http://localhost:3000");
  const requestOrigin = request.headers.get("Origin");
  if (requestOrigin !== null && requestOrigin !== origin.origin) {
    return new Response(null, { status: 403, headers: noStore });
  }
  if (request.method !== "POST") {
    return new Response(null, { status: 405, headers: { ...noStore, Allow: "POST" } });
  }

  const server = new McpServer({ name: "maia-inventario", version: "1.0.0" });
  server.registerTool("buscar_propiedades", {
    description: "Busca inmuebles públicos vigentes. Conserva los filtros al refinar o paginar con next_offset. "
      + "min_bedrooms significa al menos ese número. Las recámaras desconocidas se indican en unconfirmed. "
      + "Para exactamente tres, revisa bedrooms en todas las páginas pertinentes.",
    annotations: readOnly,
    inputSchema: z.strictObject({
      municipality: z.string().min(1).max(100).optional(),
      kind: z.string().min(1).max(24).describe("Tipo, por ejemplo house, apartment o land").optional(),
      operation: z.enum(["sale", "rent"]).optional(),
      currency: z.enum(["MXN", "USD"]).optional(),
      min_bedrooms: z.number().int().min(0).max(100).optional(),
      min_price: z.number().nonnegative().optional(),
      max_price: z.number().nonnegative().optional(),
      verified_only: z.boolean().optional(),
      offset: z.number().int().min(0).max(10000).optional(),
    }),
  }, args => respond(async () => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(args)) {
      if (value !== undefined) query.set(key, String(value));
    }
    const result = await searchPublicInventory(query);
    return { ...result, results: result.results.map(property => linkedProperty(property, origin)) };
  }));
  server.registerTool("consultar_ficha", {
    description: "Consulta la ficha pública vigente de un inmueble por su ID.",
    annotations: readOnly,
    inputSchema: { id: z.number().int().positive() },
  }, ({ id }) => respond(async () => {
    const property = await findPublicProperty(String(id));
    return property ? linkedProperty(property, origin) : null;
  }));

  const transport = new WebStandardStreamableHTTPServerTransport({
    sessionIdGenerator: undefined,
    enableJsonResponse: true,
  });
  await server.connect(transport);
  try {
    const response = await transport.handleRequest(request);
    response.headers.set("Cache-Control", noStore["Cache-Control"]);
    return response;
  } finally {
    await server.close();
  }
}

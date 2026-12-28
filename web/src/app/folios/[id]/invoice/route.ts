import type { NextRequest } from "next/server";

import { requireSession } from "@/lib/auth";
import { OdooError, odooFetchBinary } from "@/lib/odoo";

/** The folio's invoice as PDF, streamed from Odoo (which checks the role: Front Desk and above). */
export async function GET(_request: NextRequest, ctx: RouteContext<"/folios/[id]/invoice">) {
  const { id } = await ctx.params;
  if (!/^\d+$/.test(id)) return new Response("Not found", { status: 404 });
  const { tenant, session } = await requireSession();
  try {
    const pdf = await odooFetchBinary(tenant, `/folios/${id}/invoice.pdf`, session.token);
    return new Response(pdf.body, {
      headers: {
        "Content-Type": pdf.contentType,
        "Content-Disposition": pdf.disposition ?? "inline",
        "Cache-Control": "private, no-store",
      },
    });
  } catch (error) {
    if (error instanceof OdooError) {
      const status = [403, 404, 422].includes(error.status) ? error.status : 502;
      return new Response(error.message, { status, headers: { "Content-Type": "text/plain; charset=utf-8" } });
    }
    throw error;
  }
}

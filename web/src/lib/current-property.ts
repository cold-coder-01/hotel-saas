import "server-only";

import { getProperties } from "@/lib/hotel-api";
import type { Property } from "@/lib/schemas";

/** The property chosen by `?property=<id>`, else the first one; null if the hotel has none yet. */
export async function currentProperty(
  param: string | string[] | undefined,
): Promise<{ property: Property | null; properties: Property[] }> {
  const properties = await getProperties();
  const wanted = Number(Array.isArray(param) ? param[0] : param);
  const property = properties.find((p) => p.id === wanted) ?? properties[0] ?? null;
  return { property, properties };
}

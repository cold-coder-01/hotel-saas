// Zod schemas for hotel_api's folio routes (keep in step with odoo/addons/hotel_api/controllers/serializers.py,
// folio_* functions). No server-only imports: client components import the types from here.
import { z } from "zod";

const id = z.number().int().positive();
const money = z.number();
const isoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const PAYMENT_METHODS = ["cash", "telebirr", "cbe_birr", "card", "bank_transfer"] as const;
export const SERVICE_TYPES = ["restaurant", "minibar", "laundry", "other"] as const;
export const VOID_REASON_MAX = 200;
export const REFERENCE_MAX = 200;

export const PAYMENT_METHOD_LABELS: Record<PaymentMethod, string> = {
  cash: "Cash",
  telebirr: "Telebirr",
  cbe_birr: "CBE Birr",
  card: "Card",
  bank_transfer: "Bank transfer",
};

export const paymentMethodSchema = z.enum(PAYMENT_METHODS);

export const folioSummarySchema = z.object({
  id,
  name: z.string(),
  kind: z.enum(["stay", "master"]),
  state: z.enum(["open", "invoiced"]),
  reservation: z.object({ id, name: z.string() }).nullable(),
  bill_to: z.object({ id, name: z.string(), is_company: z.boolean() }),
  city_ledger: z.boolean(),
  currency: z.string(),
  subtotal: money,
  service_charge: money,
  vat: money,
  total: money,
  paid: money,
  balance: money,
  invoice: z.object({ name: z.string() }).nullable(),
  note: z.string().nullable(),
});

export const folioLineSchema = z.object({
  id,
  date: isoDate,
  kind: z.enum(["room", "service", "manual"]),
  description: z.string(),
  product_id: id,
  reservation: z.object({ id, name: z.string() }).nullable(),
  quantity: z.number(),
  price_unit: money,
  subtotal: money,
  service_charge: money,
  vat: money,
  total: money,
  voided: z.boolean(),
  void_reason: z.string().nullable(),
  transferred_from: z.string().nullable(),
  invoiced: z.boolean(),
});

export const folioPaymentSchema = z.object({
  id,
  date: isoDate,
  kind: z.enum(["payment", "refund"]),
  method: paymentMethodSchema.nullable(),
  method_name: z.string(),
  amount: money,
  reference: z.string().nullable(),
  number: z.string().nullable(),
});

export const folioSchema = folioSummarySchema.extend({
  balance_due: money,
  lines: z.array(folioLineSchema),
  payments: z.array(folioPaymentSchema),
});

export const pendingNightSchema = z.object({
  date: isoDate,
  room: z.string().nullable(),
  room_type: z.string(),
  folio_id: id,
  subtotal: money,
  service_charge: money,
  vat: money,
  total: money,
});

export const reservationFoliosSchema = z.object({
  reservation: z.object({ id, name: z.string(), state: z.string() }),
  room_folio_id: id.nullable(),
  folios: z.array(folioSchema),
  room_folio: folioSummarySchema.nullable(),
  pending_nights: z.array(pendingNightSchema),
});

export const folioResponseSchema = z.object({ folio: folioSchema });
export const foliosResponseSchema = z.object({ folios: z.array(folioSummarySchema) });
export const splitResponseSchema = z.object({ folio: folioSchema, new_line_id: id });
export const transferResponseSchema = z.object({ folio: folioSchema, target: folioSummarySchema });
export const routeResponseSchema = z.object({ room_folio_id: id });

export const paymentMethodsResponseSchema = z.object({
  payment_methods: z.array(z.object({ code: paymentMethodSchema, name: z.string(), reference_required: z.boolean() })),
});

export const servicesResponseSchema = z.object({
  services: z.array(
    z.object({
      id,
      name: z.string(),
      type: z.enum(SERVICE_TYPES),
      service_charge: z.boolean(),
      price_included: z.boolean(),
      list_price: z.number().nullable(),
    }),
  ),
});

export const billToPartnersResponseSchema = z.object({
  partners: z.array(z.object({ id, name: z.string(), city_ledger: z.boolean() })),
});

const kpisSchema = z.object({
  date_from: isoDate,
  date_to: isoDate,
  rooms_available: z.number().int(),
  rooms_sold: z.number().int(),
  occupancy: z.number(),
  adr: money,
  revpar: money,
  room_revenue: money,
  total_revenue: money,
});

export const dashboardSchema = z.object({
  property: z.object({ id, name: z.string() }),
  currency: z.string(),
  business_date: isoDate,
  last_night: kpisSchema,
  month_to_date: kpisSchema,
});

// --- inputs (validated again by the Server Actions, then by Odoo) -----------------------------------

const amount = z.number({ error: "Enter an amount." }).positive("Enter an amount above zero.").max(100_000_000);

export const paymentInputSchema = z
  .object({
    method: paymentMethodSchema,
    amount,
    reference: z.string().trim().max(REFERENCE_MAX).optional(),
  })
  .refine((v) => v.method === "cash" || Boolean(v.reference), {
    message: "Enter the transaction reference.",
    path: ["reference"],
  });

export const chargeInputSchema = z.object({
  product_id: id,
  price_unit: amount,
  quantity: z.number().positive("Enter a quantity.").max(1000),
  description: z.string().trim().max(200).optional(),
});

export const splitInputSchema = z
  .object({ quantity: z.number().positive().optional(), amount: z.number().positive().optional() })
  .refine((v) => (v.quantity === undefined) !== (v.amount === undefined), { message: "Split by quantity or by amount." });

export const voidInputSchema = z.object({ reason: z.string().trim().min(3, "Give a reason.").max(VOID_REASON_MAX) });

export type PaymentMethod = z.infer<typeof paymentMethodSchema>;
export type FolioSummary = z.infer<typeof folioSummarySchema>;
export type Folio = z.infer<typeof folioSchema>;
export type FolioLine = z.infer<typeof folioLineSchema>;
export type FolioPayment = z.infer<typeof folioPaymentSchema>;
export type PendingNight = z.infer<typeof pendingNightSchema>;
export type ReservationFolios = z.infer<typeof reservationFoliosSchema>;
export type PaymentMethodOption = z.infer<typeof paymentMethodsResponseSchema>["payment_methods"][number];
export type Service = z.infer<typeof servicesResponseSchema>["services"][number];
export type BillToPartner = z.infer<typeof billToPartnersResponseSchema>["partners"][number];
export type Dashboard = z.infer<typeof dashboardSchema>;
export type Kpis = z.infer<typeof kpisSchema>;
export type PaymentInput = z.infer<typeof paymentInputSchema>;
export type ChargeInput = z.infer<typeof chargeInputSchema>;
export type SplitInput = z.infer<typeof splitInputSchema>;

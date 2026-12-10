export const metadata = { title: "Hotel not found" };

export default function NoTenantPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-6">
      <div className="max-w-md space-y-3 text-center">
        <h1 className="text-2xl font-semibold text-slate-900">Open your hotel&apos;s address</h1>
        <p className="text-slate-500">
          Each hotel has its own address, like <span className="font-medium text-slate-700">yourhotel.app.et</span>.
          Check the link in your welcome email.
        </p>
      </div>
    </main>
  );
}

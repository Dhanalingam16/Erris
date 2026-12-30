import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#0B0D12] px-4 text-center">
      <span className="rounded border border-[#272D38] bg-[#171B24] px-2 py-0.5 font-mono text-xs text-[#A1A1AA]">
        404
      </span>
      <h1 className="mt-3 text-lg font-semibold text-[#F4F4F5]">Page not found</h1>
      <p className="mt-1 text-xs text-[#71717A]">
        The requested route does not exist in this Erris workspace.
      </p>
      <Link
        href="/"
        className="mt-4 rounded-md bg-[#8B5CF6] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#A78BFA]"
      >
        Return to Dashboard
      </Link>
    </div>
  );
}

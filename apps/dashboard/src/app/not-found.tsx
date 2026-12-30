import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#FAFAFA] px-4 text-center">
      <span className="rounded border border-[#EAEAEA] bg-[#FFFFFF] px-2 py-0.5 font-mono text-xs text-[#737373]">
        404
      </span>
      <h1 className="mt-3 text-base font-semibold text-[#171717]">Page not found</h1>
      <p className="mt-1 text-xs text-[#737373]">
        The requested route does not exist in this Erris workspace.
      </p>
      <Link
        href="/"
        className="mt-4 rounded-md bg-[#635BFF] px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-[#5146E5]"
      >
        Return to Dashboard
      </Link>
    </div>
  );
}

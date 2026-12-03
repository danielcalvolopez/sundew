import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-5xl px-6 py-28 text-center">
      <h1 className="text-4xl">Page not found</h1>
      <p className="mt-6">
        <Link href="/" className="text-heading underline underline-offset-4">Back to the benchmark</Link>
      </p>
    </div>
  );
}

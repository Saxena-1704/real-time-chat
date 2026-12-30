import { Link } from "react-router-dom";

export default function NotFoundPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-6">
      <div className="max-w-md rounded-[28px] border border-line bg-white p-10 text-center shadow-card">
        <p className="text-sm font-semibold text-brand">404</p>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight text-ink">Page not found</h1>
        <p className="mt-3 text-sm leading-7 text-muted">
          The page you’re looking for doesn’t exist or may have moved.
        </p>
        <Link
          to="/conversations"
          className="mt-8 inline-flex rounded-2xl bg-brand px-4 py-3 text-sm font-semibold text-white transition hover:bg-brand-dark"
        >
          Go to conversations
        </Link>
      </div>
    </div>
  );
}

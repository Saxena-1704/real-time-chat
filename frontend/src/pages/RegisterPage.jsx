import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { MessageCircle } from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import { ROUTES } from "../utils/constants";

function AuthShell({ eyebrow, title, description, children, footer }) {
  return (
    <div className="min-h-screen bg-canvas px-4 py-8 sm:px-6">
      <div className="mx-auto flex min-h-[calc(100vh-4rem)] w-full max-w-6xl items-center justify-center">
        <div className="grid w-full overflow-hidden rounded-[32px] border border-line bg-white shadow-card lg:grid-cols-[1.05fr_0.95fr]">
          <div className="relative hidden overflow-hidden bg-slate-950 px-10 py-12 text-white lg:flex lg:flex-col lg:justify-between">
            <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_left,_rgba(99,115,255,0.45),_transparent_34%),radial-gradient(circle_at_bottom_right,_rgba(99,115,255,0.2),_transparent_28%)]" />
            <div className="relative">
              <div className="flex items-center gap-3">
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white/12 ring-1 ring-white/15">
                  <MessageCircle size={20} />
                </div>
                <div>
                  <p className="text-base font-semibold tracking-tight">StudyCircle</p>
                  <p className="text-sm text-slate-300">Real-time conversations, thoughtfully designed.</p>
                </div>
              </div>
              <p className="mt-16 max-w-md text-4xl font-semibold leading-tight tracking-tight">
                A calmer place for meaningful conversations.
              </p>
              <p className="mt-5 max-w-md text-base leading-8 text-slate-300">
                Built for study groups and direct chats, with a clean interface that keeps the focus on people and messages.
              </p>
            </div>
            <div className="relative grid gap-3 text-sm text-slate-200">
              <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-4 backdrop-blur">
                <p className="font-medium text-white">Fast to start</p>
                <p className="mt-1 text-slate-300">Find people and open a conversation in just a click.</p>
              </div>
              <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-4 backdrop-blur">
                <p className="font-medium text-white">Made for focus</p>
                <p className="mt-1 text-slate-300">A premium, uncluttered space that feels like a real messaging product.</p>
              </div>
            </div>
          </div>

          <div className="px-6 py-8 sm:px-10 sm:py-12">
            <div className="mx-auto w-full max-w-md">
              <div className="mb-8 flex items-center gap-3 lg:hidden">
                <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-brand text-white">
                  <MessageCircle size={19} />
                </div>
                <p className="text-base font-semibold tracking-tight text-ink">StudyCircle</p>
              </div>
              <p className="text-sm font-semibold text-brand">{eyebrow}</p>
              <h1 className="mt-3 text-3xl font-semibold tracking-tight text-ink">{title}</h1>
              <p className="mt-3 text-sm leading-7 text-muted">{description}</p>
              <div className="mt-8">{children}</div>
              <p className="mt-8 text-sm text-muted">{footer}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function Field({ label, type = "text", name, value, onChange, placeholder, autoComplete, minLength }) {
  return (
    <label className="block">
      <span className="mb-2 block text-sm font-medium text-ink">{label}</span>
      <input
        type={type}
        name={name}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        autoComplete={autoComplete}
        minLength={minLength}
        required
        className="w-full rounded-2xl border border-line bg-white px-4 py-3.5 text-sm text-ink outline-none transition placeholder:text-slate-400 focus:border-indigo-200 focus:ring-4 focus:ring-indigo-50"
      />
    </label>
  );
}

export default function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ username: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  function handleChange(event) {
    const { name, value } = event.target;
    if (error) setError("");
    setForm((prev) => ({ ...prev, [name]: value }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (isSubmitting) return;
    if (form.password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    setError("");
    setIsSubmitting(true);
    try {
      await register({
        username: form.username.trim(),
        email: form.email.trim(),
        password: form.password,
      });
      navigate(ROUTES.conversations, { replace: true });
    } catch (err) {
      setError(err?.message || "Unable to create your account. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <AuthShell
      eyebrow="Get started"
      title="Create your account"
      description="Join StudyCircle and start a conversation with anyone in your space."
      footer={
        <>
          Already have an account?{" "}
          <Link to={ROUTES.login} className="font-semibold text-brand hover:text-brand-dark">
            Sign in
          </Link>
        </>
      }
    >
      <form className="space-y-4" onSubmit={handleSubmit}>
        {error ? <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div> : null}
        <Field
          label="Username"
          name="username"
          value={form.username}
          onChange={handleChange}
          placeholder="Choose a username"
          autoComplete="username"
        />
        <Field
          label="Email"
          type="email"
          name="email"
          value={form.email}
          onChange={handleChange}
          placeholder="you@example.com"
          autoComplete="email"
        />
        <Field
          label="Password"
          type="password"
          name="password"
          value={form.password}
          onChange={handleChange}
          placeholder="Create a password"
          autoComplete="new-password"
          minLength={8}
        />
        <p className="text-xs leading-6 text-slate-400">Use at least 8 characters for your password.</p>
        <button
          type="submit"
          disabled={isSubmitting}
          className="mt-2 inline-flex w-full items-center justify-center rounded-2xl bg-brand px-4 py-3.5 text-sm font-semibold text-white shadow-sm shadow-indigo-200 transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-70"
        >
          {isSubmitting ? "Creating account..." : "Create account"}
        </button>
      </form>
    </AuthShell>
  );
}

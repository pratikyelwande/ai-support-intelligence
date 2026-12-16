import {
  lazy,
  Suspense,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Routes,
  Route,
  NavLink,
  Navigate,
  useNavigate,
} from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Toaster, toast } from "sonner";
import {
  ArrowRight,
  ChartNoAxesCombined,
  BookOpen,
  FlaskConical,
  Eye,
  EyeOff,
  LayoutDashboard,
  LogOut,
  Mail,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  Ticket,
  UsersRound,
} from "lucide-react";
import {
  cache,
  human,
  login,
  logout,
  session,
  subscribe,
  useResource,
  type User,
} from "./api";
import { Button, Failure, Loading, Logo } from "./ui";
import "@fontsource-variable/inter/index.css";
import "@fontsource-variable/manrope/index.css";
import "./style.css";

const Library = lazy(() =>
  import("./knowledge").then((mod) => ({ default: mod.Library })),
);
const Playground = lazy(() =>
  import("./knowledge").then((mod) => ({ default: mod.Playground })),
);
const Queue = lazy(() =>
  import("./tickets").then((mod) => ({ default: mod.Queue })),
);
const Detail = lazy(() =>
  import("./tickets").then((mod) => ({ default: mod.Detail })),
);
const Admin = lazy(() =>
  import("./admin").then((mod) => ({ default: mod.Admin })),
);
const Dashboard = lazy(() =>
  import("./reports").then((mod) => ({ default: mod.Dashboard })),
);
const Models = lazy(() =>
  import("./reports").then((mod) => ({ default: mod.Models })),
);

function Waves() {
  return (
    <svg
      className="waves"
      aria-hidden="true"
      viewBox="0 0 740 490"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="wave">
          <stop stopColor="#77daae" />
          <stop offset=".5" stopColor="#c1ffee" />
          <stop offset="1" stopColor="#57debf" />
        </linearGradient>
        <radialGradient id="glow">
          <stop stopColor="#96f9ce" stopOpacity=".4" />
          <stop offset="1" stopColor="#96f9ce" stopOpacity="0" />
        </radialGradient>
      </defs>
      {Array.from({ length: 55 }, (_, i) => (
        <path
          key={i}
          d={`M-30 ${150 + 4 * i} C180 ${-60 + 9 * i}, 300 ${530 - 3 * i}, 510 ${205 + 2 * i} S730 ${140 + i * 6}, 820 ${140 + i * 7}`}
          stroke="url(#wave)"
          strokeWidth="1.1"
          fill="none"
          opacity={0.72 - i * 0.01}
        />
      ))}
      {Array.from({ length: 34 }, (_, i) => (
        <path
          key={i}
          d={`M-30 ${290 + 5 * i} C210 ${420 - 5 * i},350 ${10 + i * 8}, 560 ${300 + i * 3} Q640 ${430 + 2 * i},790 ${250 + 6 * i}`}
          stroke="#92e1c6"
          strokeWidth="1"
          fill="none"
          opacity={0.42 - i * 0.009}
        />
      ))}
      {[
        [119, 131],
        [385, 301],
        [581, 113],
      ].map(([x, y]) => (
        <g key={x}>
          <circle cx={x} cy={y} r="48" fill="url(#glow)" />
          <circle cx={x} cy={y} r="6" fill="#d7ffce" />
        </g>
      ))}
    </svg>
  );
}
const credentials = z.object({
  name: z.string().trim().min(1, "Enter your name.").max(100).optional(),
  email: z.string().trim().email("Enter a valid email address."),
  password: z.string().min(12, "Use at least 12 characters.").max(128),
});
function Access({
  registering,
  theme,
}: {
  registering: boolean;
  theme: ReactNode;
}) {
  const [show, setShow] = useState(false);
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof credentials>>({
    resolver: zodResolver(credentials),
  });
  const submit = handleSubmit(async ({ name, email, password }) => {
    try {
      await login(email, password, name);
      navigate("/", { replace: true });
    } catch (error) {
      setError("root", { message: (error as Error).message });
    }
  });
  return (
    <main className="access">
      <aside className="poster">
        <Logo />
        <div className="pitch">
          <div className="kicker">
            <span />
            Customer support
          </div>
          <p>
            Every conversation,
            <br />
            <em>connected.</em>
          </p>
          <div>
            Track requests, collaborate on answers and keep every reply in one
            place.
          </div>
        </div>
        <Waves />
      </aside>
      <section className="entry">
        <div className="entry-top">
          <Logo />
          {theme}
        </div>
        <form onSubmit={submit} noValidate className="auth-form">
          <h1>{registering ? "Create your account" : "Welcome back"}</h1>
          <p className="muted mt-2 mb-8">
            {registering
              ? "Sign up to submit and track support requests."
              : "Sign in to your support workspace."}
          </p>
          {registering && (
            <label>
              Full name
              <input
                {...register("name")}
                autoComplete="name"
                placeholder="Your name"
                aria-invalid={!!errors.name}
              />
              {errors.name && <small role="alert">{errors.name.message}</small>}
            </label>
          )}
          <label>
            Email address
            <span className="field-icon">
              <input
                type="email"
                {...register("email")}
                autoComplete="email"
                placeholder="you@example.com"
                aria-invalid={!!errors.email}
              />
              <Mail size={18} />
            </span>
            {errors.email && <small role="alert">{errors.email.message}</small>}
          </label>
          <label>
            Password
            <span className="field-icon">
              <input
                type={show ? "text" : "password"}
                {...register("password")}
                autoComplete={registering ? "new-password" : "current-password"}
                placeholder={
                  registering ? "At least 12 characters" : "Enter your password"
                }
                aria-invalid={!!errors.password}
              />
              <button
                type="button"
                aria-label={show ? "Hide password" : "Show password"}
                className="icon-button"
                onClick={() => setShow(!show)}
              >
                {show ? <EyeOff /> : <Eye />}
              </button>
            </span>
            {errors.password && (
              <small role="alert">{errors.password.message}</small>
            )}
          </label>
          {errors.root && (
            <p className="failure" role="alert">
              {errors.root.message}
            </p>
          )}
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting
              ? "Please wait…"
              : registering
                ? "Create account"
                : "Sign in"}
            <ArrowRight size={18} />
          </Button>
          <p className="muted text-center">
            {registering
              ? "Already have an account?"
              : "New to Support Intelligence?"}{" "}
            <NavLink
              className="text-link"
              to={registering ? "/login" : "/register"}
            >
              {registering ? "Sign in" : "Create an account"}
            </NavLink>
          </p>
        </form>
      </section>
    </main>
  );
}

function Workspace({ theme }: { theme: ReactNode }) {
  const profile = useResource<User>("/auth/me");
  const [compact, setCompact] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const signOut = async () => {
    setLeaving(true);
    try {
      await logout();
    } catch {
      toast.error(
        "Signed out locally. The server could not confirm revocation.",
      );
    }
  };
  if (profile.isError)
    return (
      <main className="panel m-6">
        <Failure error={profile.error} retry={profile.refetch} />
        <Button onClick={signOut}>Sign out</Button>
      </main>
    );
  if (!profile.data) return <Loading />;
  const user = profile.data;
  const staff = user.role !== "customer",
    admin = user.role === "admin";
  const links = [
    ...(staff
      ? [{ to: "/dashboard", label: "Overview", icon: LayoutDashboard }]
      : []),
    {
      to: "/tickets",
      label: staff ? "Ticket queue" : "My tickets",
      icon: Ticket,
    },
    ...(staff
      ? [{ to: "/playground", label: "Playground", icon: FlaskConical }]
      : []),
    ...(admin
      ? [
          { to: "/knowledge", label: "Knowledge base", icon: BookOpen },
          {
            to: "/models",
            label: "Model evaluation",
            icon: ChartNoAxesCombined,
          },
          { to: "/admin", label: "Team & routing", icon: UsersRound },
        ]
      : []),
  ];
  return (
    <div className={"workspace " + (compact ? "compact" : "")}>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">
        <Logo />
        <button
          className="rail-switch icon-button"
          aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
          onClick={() => setCompact(!compact)}
        >
          {compact ? <PanelLeftOpen /> : <PanelLeftClose />}
        </button>
        <div className="nav-label">Workspace</div>
        <nav aria-label="Workspace">
          {links.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} title={label} aria-label={label}>
              <Icon size={19} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="identity">
          <div className="avatar">{user.name[0].toUpperCase()}</div>
          <div className="min-w-0">
            <strong className="block truncate">{user.name}</strong>
            <span className="muted">{human(user.role)}</span>
          </div>
        </div>
      </aside>
      <div className="shell">
        <header className="topbar">
          <Logo />
          <span className="role">{human(user.role)} workspace</span>
          <div className="flex gap-2 items-center">
            {theme}
            <Button
              variant="ghost"
              aria-label="Sign out"
              onClick={signOut}
              disabled={leaving}
            >
              <LogOut size={17} />
              <span>Sign out</span>
            </Button>
          </div>
        </header>
        <main id="main" tabIndex={-1} className="content">
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/tickets" element={<Queue user={user} />} />
              <Route path="/tickets/:id" element={<Detail user={user} />} />
              {staff && <Route path="/dashboard" element={<Dashboard />} />}
              {staff && <Route path="/playground" element={<Playground />} />}
              {admin && <Route path="/knowledge" element={<Library />} />}
              {admin && <Route path="/models" element={<Models />} />}
              {admin && <Route path="/admin" element={<Admin />} />}
              <Route path="*" element={<Navigate replace to={links[0].to} />} />
            </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  );
}
function App() {
  const signedIn = useSyncExternalStore(subscribe, session);
  const [dark, setDark] = useState(
    () => localStorage.getItem("theme") === "dark",
  );
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const theme = (
    <button
      className="icon-button"
      aria-label={dark ? "Use light mode" : "Use dark mode"}
      onClick={() => {
        localStorage.setItem("theme", dark ? "light" : "dark");
        setDark(!dark);
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
  return (
    <>
      <Toaster
        closeButton
        position="top-right"
        duration={2800}
        theme={dark ? "dark" : "light"}
      />
      {signedIn ? (
        <Workspace theme={theme} />
      ) : (
        <Routes>
          <Route
            path="/login"
            element={<Access key="login" registering={false} theme={theme} />}
          />
          <Route
            path="/register"
            element={<Access key="register" registering theme={theme} />}
          />
          <Route path="*" element={<Navigate replace to="/login" />} />
        </Routes>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
);

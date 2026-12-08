import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import "./index.css";
import { AuthProvider, useAuth } from "./lib/hooks";
import { ConfirmProvider, ReauthProvider, ToastProvider } from "./components/feedback";
import { AppLayout } from "./components/Layout";
import { TelegramSimulator } from "./components/TelegramSimulator";
import { Logo, Spinner } from "./components/ui";
import Landing from "./pages/Landing";
import { ForgotPasswordPage, LoginPage, RegisterPage, useRedirectIfAuthed } from "./pages/AuthPages";
import VerifyPage from "./pages/Verify";
import {
  ActivityPage, NotificationsPage, OverviewPage, PasswordPage, RecoveryPage, SessionsPage, SetupTelegramPage, TelegramPage,
} from "./pages/app/UserPages";
import { AdminAuditPage, AdminOverviewPage, AdminSettingsPage, AdminUserDetailPage, AdminUsersPage } from "./pages/admin/AdminPages";

function Splash() {
  return <div className="min-h-screen grid place-items-center"><div className="flex flex-col items-center gap-4"><Logo /><Spinner /></div></div>;
}

/** Route guards mirror server-side enforcement (the server is the authority). */
function RequireAuth({ children, level }: { children: ReactNode; level: "enrollment" | "full" | "admin" }) {
  const { me, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <Splash />;
  if (!me) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  const enrolling = me.session.mfa_level === "enrollment";
  if (level === "enrollment") return enrolling ? <>{children}</> : <Navigate to="/app" replace />;
  if (enrolling) return <Navigate to="/setup/telegram" replace />;
  if (level === "admin" && me.user.role !== "admin") return <Navigate to="/app" replace />;
  return <>{children}</>;
}

function PublicOnly({ children }: { children: ReactNode }) {
  useRedirectIfAuthed();
  const { loading } = useAuth();
  return loading ? <Splash /> : <>{children}</>;
}

function NotFound() {
  return (
    <div className="min-h-screen grid place-items-center text-center px-6">
      <div><div className="eyebrow mb-2">Error 404</div><h1 className="text-2xl font-semibold">Page not found</h1><a href="/" className="text-accent text-sm mt-3 inline-block">Go home</a></div>
    </div>
  );
}

function DevTools() {
  const { config } = useAuth();
  return config?.dev_tools ? <TelegramSimulator /> : null;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <ConfirmProvider>
          <AuthProvider>
            <ReauthProvider>
              <Routes>
                <Route path="/" element={<Landing />} />
                <Route path="/login" element={<PublicOnly><LoginPage /></PublicOnly>} />
                <Route path="/register" element={<PublicOnly><RegisterPage /></PublicOnly>} />
                <Route path="/verify" element={<VerifyPage />} />
                <Route path="/forgot-password" element={<PublicOnly><ForgotPasswordPage /></PublicOnly>} />
                <Route path="/setup/telegram" element={<RequireAuth level="enrollment"><SetupTelegramPage /></RequireAuth>} />
                <Route path="/app" element={<RequireAuth level="full"><AppLayout /></RequireAuth>}>
                  <Route index element={<OverviewPage />} />
                  <Route path="telegram" element={<TelegramPage />} />
                  <Route path="sessions" element={<SessionsPage />} />
                  <Route path="activity" element={<ActivityPage />} />
                  <Route path="recovery" element={<RecoveryPage />} />
                  <Route path="notifications" element={<NotificationsPage />} />
                  <Route path="password" element={<PasswordPage />} />
                </Route>
                <Route path="/admin" element={<RequireAuth level="admin"><AppLayout /></RequireAuth>}>
                  <Route index element={<AdminOverviewPage />} />
                  <Route path="users" element={<AdminUsersPage />} />
                  <Route path="users/:id" element={<AdminUserDetailPage />} />
                  <Route path="audit" element={<AdminAuditPage />} />
                  <Route path="settings" element={<AdminSettingsPage />} />
                </Route>
                <Route path="*" element={<NotFound />} />
              </Routes>
              <DevTools />
            </ReauthProvider>
          </AuthProvider>
        </ConfirmProvider>
      </ToastProvider>
    </BrowserRouter>
  </StrictMode>,
);

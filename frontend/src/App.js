import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Toaster } from "sonner";
import "./App.css";
import { AuthProvider, useAuth } from "./lib/auth";
import Login from "./pages/Login";
import Landing from "./pages/Landing";
import Signup from "./pages/Signup";
import Dashboard from "./pages/Dashboard";
import Students from "./pages/Students";
import StudentDetail from "./pages/StudentDetail";
import SuperAdmin from "./pages/SuperAdmin";
import SuperAdminBilling from "./pages/SuperAdminBilling";
import Kanban from "./pages/Kanban";
import Recovery from "./pages/Recovery";
import Team from "./pages/Team";
import Countries from "./pages/Countries";
import CountryDetail from "./pages/CountryDetail";
import Universities from "./pages/Universities";
import SOPs from "./pages/SOPs";
import Routing from "./pages/Routing";
import RerouteAdmin from "./pages/RerouteAdmin";
import Settings from "./pages/Settings";
import AuditLogs from "./pages/AuditLogs";
import Billing from "./pages/Billing";
import Commission from "./pages/Commission";
import { PrivacyDraft, TermsDraft } from "./pages/LegalDraft";
import { ForgotPassword, ResetPassword, AcceptInvite } from "./pages/AuthFlows";

function Protected({ children, roles }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to={user.role === "super_admin" ? "/admin" : "/dashboard"} replace />;
  return children;
}

function RootRedirect() {
  const { user } = useAuth();
  if (!user) return <Landing />;
  return <Navigate to={user.role === "super_admin" ? "/admin" : "/dashboard"} replace />;
}

export default function App() {
  return (
    <div className="App">
      <AuthProvider>
        <BrowserRouter>
          <Toaster position="top-right" toastOptions={{ style: { borderRadius: 2, border: "1px solid #E5E2DC" } }} />
          <Routes>
            <Route path="/" element={<RootRedirect />} />
            <Route path="/login" element={<Login />} />
            <Route path="/signup" element={<Signup />} />
            <Route path="/forgot-password" element={<ForgotPassword />} />
            <Route path="/reset-password" element={<ResetPassword />} />
            <Route path="/accept-invite" element={<AcceptInvite />} />
            <Route path="/privacy" element={<PrivacyDraft />} />
            <Route path="/terms" element={<TermsDraft />} />
            <Route path="/dashboard" element={<Protected roles={["agency_owner", "counsellor", "manager", "staff"]}><Dashboard /></Protected>} />
            <Route path="/students" element={<Protected roles={["agency_owner", "counsellor", "manager", "staff"]}><Students /></Protected>} />
            <Route path="/board" element={<Protected roles={["agency_owner", "counsellor", "manager", "staff"]}><Kanban /></Protected>} />
            <Route path="/recovery" element={<Protected roles={["agency_owner", "counsellor", "manager", "staff"]}><Recovery /></Protected>} />
            <Route path="/team" element={<Protected roles={["agency_owner", "manager", "counsellor", "staff"]}><Team /></Protected>} />
            <Route path="/countries" element={<Protected roles={["agency_owner", "manager", "counsellor", "staff"]}><Countries /></Protected>} />
            <Route path="/countries/:code" element={<Protected roles={["agency_owner", "manager", "counsellor", "staff"]}><CountryDetail /></Protected>} />
            <Route path="/universities" element={<Protected roles={["agency_owner", "manager", "counsellor", "staff"]}><Universities /></Protected>} />
            <Route path="/sops" element={<Protected roles={["agency_owner", "manager", "counsellor", "staff"]}><SOPs /></Protected>} />
            <Route path="/routing" element={<Protected roles={["agency_owner", "manager"]}><Routing /></Protected>} />
            <Route path="/settings/integrations" element={<Protected roles={["agency_owner", "manager"]}><Settings /></Protected>} />
            <Route path="/settings/audit-logs" element={<Protected roles={["agency_owner"]}><AuditLogs /></Protected>} />
            <Route path="/settings/billing" element={<Protected roles={["agency_owner", "manager"]}><Billing /></Protected>} />
            <Route path="/commission" element={<Protected roles={["agency_owner", "manager"]}><Commission /></Protected>} />
            <Route path="/admin/reroute" element={<Protected roles={["super_admin"]}><RerouteAdmin /></Protected>} />
            <Route path="/admin/billing" element={<Protected roles={["super_admin"]}><SuperAdminBilling /></Protected>} />
            <Route path="/students/:id" element={<Protected roles={["agency_owner", "counsellor", "manager", "staff"]}><StudentDetail /></Protected>} />
            <Route path="/admin" element={<Protected roles={["super_admin"]}><SuperAdmin /></Protected>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </div>
  );
}

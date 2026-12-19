import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import {
  LayoutDashboard, Users, Shield, LogOut, GraduationCap, Columns, Flame,
  UsersRound, Globe, Building2, BookOpen, Zap, ArrowRightLeft, Menu, X, Smartphone,
  Plug, ShieldCheck, CreditCard, Wallet,
} from "lucide-react";
import LinkPhoneModal from "./LinkPhoneModal";

const NAV = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard, roles: ["agency_owner", "counsellor", "manager", "staff"] },
  { to: "/students", label: "Students", icon: Users, roles: ["agency_owner", "counsellor", "manager", "staff"] },
  { to: "/board", label: "Kanban", icon: Columns, roles: ["agency_owner", "counsellor", "manager", "staff"] },
  { to: "/recovery", label: "Recovery", icon: Flame, roles: ["agency_owner", "counsellor", "manager", "staff"] },
  { to: "/countries", label: "Countries", icon: Globe, roles: ["agency_owner", "counsellor", "manager", "staff"] },
  { to: "/universities", label: "Universities", icon: Building2, roles: ["agency_owner", "counsellor", "manager", "staff"] },
  { to: "/sops", label: "SOPs", icon: BookOpen, roles: ["agency_owner", "counsellor", "manager", "staff"] },
  { to: "/team", label: "Team", icon: UsersRound, roles: ["agency_owner", "manager", "counsellor", "staff"] },
  { to: "/routing", label: "Routing", icon: Zap, roles: ["agency_owner", "manager"] },
  { to: "/settings/integrations", label: "Integrations", icon: Plug, roles: ["agency_owner", "manager"] },
  { to: "/settings/billing", label: "Billing", icon: CreditCard, roles: ["agency_owner", "manager"] },
  { to: "/commission", label: "Commission", icon: Wallet, roles: ["agency_owner", "manager"] },
  { to: "/settings/audit-logs", label: "Audit Logs", icon: ShieldCheck, roles: ["agency_owner"] },
  { to: "/admin", label: "Platform Admin", icon: Shield, roles: ["super_admin"] },
  { to: "/admin/billing", label: "Revenue & MRR", icon: CreditCard, roles: ["super_admin"] },
  { to: "/admin/reroute", label: "Re-Routing Engine", icon: ArrowRightLeft, roles: ["super_admin"] },
];

export default function Layout({ children }) {
  const { user, tenant, logout } = useAuth();
  const loc = useLocation();
  const nav = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [showLinkPhone, setShowLinkPhone] = useState(false);

  useEffect(() => { setMobileOpen(false); }, [loc.pathname]);

  // Prompt existing users (one-time per session) to link a phone if they don't have one.
  useEffect(() => {
    if (!user) return;
    const dismissed = sessionStorage.getItem("erp_link_phone_dismissed");
    if (!user.phone && !dismissed) {
      const t = setTimeout(() => setShowLinkPhone(true), 800);
      return () => clearTimeout(t);
    }
  }, [user]);

  if (!user) { nav("/login"); return null; }

  const items = NAV.filter((n) => n.roles.includes(user.role));

  const sidebarInner = (isMobile) => (
    <>
      <div className="px-6 py-7 border-b border-white/10 flex items-center justify-between">
        <Link to="/dashboard" className="flex items-center gap-2.5">
          <GraduationCap className="w-6 h-6 text-brand-ai" strokeWidth={1.5} />
          <div>
            <div className="font-serif text-lg leading-none font-bold tracking-tight text-white">Enrol<span className="text-brand-ai">Pulse</span></div>
            <div className="text-[10px] tracking-[0.18em] uppercase text-[#94A3B8] mt-1">Recovery Platform</div>
          </div>
        </Link>
        {isMobile && (
          <button
            onClick={() => setMobileOpen(false)}
            className="text-[#C4D2E4] hover:text-white"
            data-testid="sidebar-close-btn"
            aria-label="Close menu"
          >
            <X className="w-5 h-5" />
          </button>
        )}
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-auto">
        {items.map((n) => {
          const Icon = n.icon;
          const active = loc.pathname.startsWith(n.to);
          return (
            <Link
              key={n.to}
              to={n.to}
              data-testid={`nav-${n.label.toLowerCase().replace(/\s+/g, "-")}`}
              className={`flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors ${active ? "bg-brand text-white" : "text-[#C4D2E4] hover:bg-white/10 hover:text-white"}`}
            >
              <Icon className="w-4 h-4" strokeWidth={1.5} />
              {n.label}
            </Link>
          );
        })}
      </nav>

      <div className="p-4 border-t border-white/10">
        <div className="text-xs text-[#94A3B8] mb-1 uppercase tracking-[0.15em]">{user.role.replace("_", " ")}</div>
        <div className="text-sm font-medium text-white truncate" data-testid="user-name">{user.full_name}</div>
        {tenant && <div className="text-xs text-[#94A3B8] truncate mt-0.5" data-testid="tenant-name">{tenant.name}</div>}
        {user.phone ? (
          <div className="text-xs text-[#94A3B8] mt-0.5 flex items-center gap-1" data-testid="user-phone">
            <Smartphone className="w-3 h-3" /> {user.phone}
          </div>
        ) : (
          <button
            onClick={() => setShowLinkPhone(true)}
            data-testid="link-phone-trigger"
            className="text-xs text-brand-ai mt-1.5 flex items-center gap-1 hover:underline"
          >
            <Smartphone className="w-3 h-3" /> Link phone for mobile login
          </button>
        )}
        <button
          onClick={logout}
          data-testid="logout-btn"
          className="mt-3 w-full flex items-center justify-center gap-2 text-sm text-[#C4D2E4] hover:text-white py-2 border border-white/20 hover:border-white/40 rounded-md transition-colors"
        >
          <LogOut className="w-3.5 h-3.5" strokeWidth={1.5} /> Sign out
        </button>
      </div>
    </>
  );

  return (
    <div className="min-h-screen flex bg-canvas">
      {/* Mobile top bar */}
      <div className="lg:hidden fixed top-0 left-0 right-0 z-30 bg-white border-b border-line h-14 px-4 flex items-center justify-between" data-testid="mobile-topbar">
        <button
          onClick={() => setMobileOpen(true)}
          data-testid="sidebar-open-btn"
          className="p-2 -ml-2 text-ink-700 hover:text-ink-900"
          aria-label="Open menu"
        >
          <Menu className="w-5 h-5" />
        </button>
        <div className="flex items-center gap-2">
          <GraduationCap className="w-5 h-5 text-brand" strokeWidth={1.5} />
          <span className="font-serif font-bold tracking-tight text-ink-900">Enrol<span className="text-brand">Pulse</span></span>
        </div>
        <div className="w-9" />
      </div>

      {/* Sidebar — desktop static, mobile slide-over */}
      <aside
        className="hidden lg:flex w-64 bg-navy flex-col"
        data-testid="app-sidebar"
      >
        {sidebarInner(false)}
      </aside>

      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-40 flex" data-testid="mobile-sidebar-overlay">
          <div className="absolute inset-0 bg-ink-900/40" onClick={() => setMobileOpen(false)} />
          <aside className="relative bg-navy w-72 max-w-[85vw] flex flex-col">
            {sidebarInner(true)}
          </aside>
        </div>
      )}

      <main className="flex-1 overflow-auto pt-14 lg:pt-0">{children}</main>

      {showLinkPhone && (
        <LinkPhoneModal
          onClose={() => {
            setShowLinkPhone(false);
            sessionStorage.setItem("erp_link_phone_dismissed", "1");
          }}
          onLinked={() => {}}
        />
      )}
    </div>
  );
}

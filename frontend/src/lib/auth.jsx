import { createContext, useContext, useEffect, useState } from "react";
import api from "./api";

const AuthCtx = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    try { return JSON.parse(localStorage.getItem("erp_user")); } catch { return null; }
  });
  const [tenant, setTenant] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const t = localStorage.getItem("erp_token");
    if (t && !tenant) {
      api.get("/auth/me").then((r) => {
        setUser(r.data.user);
        setTenant(r.data.tenant);
        localStorage.setItem("erp_user", JSON.stringify(r.data.user));
      }).catch(() => {});
    }
  // eslint-disable-next-line
  }, []);

  const login = async (email, password) => {
    setLoading(true);
    try {
      const { data } = await api.post("/auth/login", { email, password });
      localStorage.setItem("erp_token", data.token);
      localStorage.setItem("erp_user", JSON.stringify(data.user));
      setUser(data.user);
      const me = await api.get("/auth/me");
      setTenant(me.data.tenant);
      return data.user;
    } finally { setLoading(false); }
  };

  const signup = async (payload) => {
    setLoading(true);
    try {
      const { data } = await api.post("/auth/signup", payload);
      localStorage.setItem("erp_token", data.token);
      localStorage.setItem("erp_user", JSON.stringify(data.user));
      setUser(data.user);
      const me = await api.get("/auth/me");
      setTenant(me.data.tenant);
      return data.user;
    } finally { setLoading(false); }
  };

  const logout = () => {
    localStorage.removeItem("erp_token");
    localStorage.removeItem("erp_user");
    setUser(null);
    setTenant(null);
    window.location.href = "/login";
  };

  const refreshFromToken = async () => {
    try {
      const me = await api.get("/auth/me");
      setUser(me.data.user);
      setTenant(me.data.tenant);
      localStorage.setItem("erp_user", JSON.stringify(me.data.user));
      return me.data.user;
    } catch { return null; }
  };

  return (
    <AuthCtx.Provider value={{ user, tenant, loading, login, signup, logout, refreshFromToken }}>
      {children}
    </AuthCtx.Provider>
  );
}

export const useAuth = () => useContext(AuthCtx);

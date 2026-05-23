import {
  createContext,
  useContext,
  useState,
  useCallback,
  ReactNode,
} from "react";
import { login as apiLogin } from "@/api/auth";

interface AuthState {
  token: string | null;
  isAuthenticated: boolean;
}

interface AuthContextValue extends AuthState {
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(
    () => localStorage.getItem("access_token")
  );

  const login = useCallback(async (email: string, password: string) => {
    console.log("Login request sent for:", email);
    const data = await apiLogin(email, password);
    console.log("Login response body:", data);
    localStorage.setItem("access_token", data.access_token);
    setToken(data.access_token);
    console.log("Token saved successfully.");
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem("access_token");
    setToken(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{ token, isAuthenticated: !!token, login, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

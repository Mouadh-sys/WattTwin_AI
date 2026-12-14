import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { AuthUser, getStoredUser, login as apiLogin, logout as apiLogout, onUnauthorized } from '../services/apiClient';

interface AuthCtx {
  user: AuthUser | null;
  signIn: (u: string, p: string) => Promise<void>;
  signOut: () => void;
  can: (...roles: AuthUser['role'][]) => boolean;
}

const Ctx = createContext<AuthCtx | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(getStoredUser());

  const signOut = useCallback(() => {
    apiLogout();
    setUser(null);
  }, []);

  useEffect(() => onUnauthorized(signOut), [signOut]);

  const signIn = async (u: string, p: string) => setUser(await apiLogin(u, p));
  const can = (...roles: AuthUser['role'][]) => !!user && (user.role === 'admin' || roles.includes(user.role));

  return <Ctx.Provider value={{ user, signIn, signOut, can }}>{children}</Ctx.Provider>;
};

export const useAuth = (): AuthCtx => {
  const c = useContext(Ctx);
  if (!c) throw new Error('useAuth must be used within AuthProvider');
  return c;
};

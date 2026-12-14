import React, { useState } from 'react';
import { Lock } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export const LoginPage: React.FC = () => {
  const { signIn } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(username, password);
    } catch {
      setError('Invalid credentials or backend unreachable.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#0a0e17] text-slate-100 p-6">
      <form onSubmit={submit} className="w-full max-w-sm p-6 rounded-xl border border-slate-800 bg-[#0d131f] space-y-4">
        <div className="flex items-center gap-2">
          <Lock className="w-5 h-5 text-cyan-400" />
          <h1 className="text-lg font-bold">wattwin_v_oip</h1>
        </div>
        <p className="text-xs text-slate-400">
          Simulation-first digital twin. Roles: engineer (run/optimise), approver (approve), auditor (audit), admin.
        </p>
        <input
          className="w-full bg-[#131b2e] border border-slate-700 rounded-lg px-3 py-2 text-sm"
          placeholder="Username"
          autoComplete="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <input
          className="w-full bg-[#131b2e] border border-slate-700 rounded-lg px-3 py-2 text-sm"
          placeholder="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {error && <p className="text-xs text-rose-400">{error}</p>}
        <button
          disabled={busy || !username || !password}
          className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-40 text-sm font-semibold cursor-pointer"
        >
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </div>
  );
};

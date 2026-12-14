import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { queryClient, syncOfflineWork } from '../lib/queryClient';
import { clearAllEstimateDrafts } from '../lib/estimateDraft';
import { onSessionEnded } from '../api/client';
import { clearTokens, resetActivity, storeTokens } from '../lib/session';
import type { User } from '../types';

interface AuthState {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;

  // Computed-like getters
  isManager: () => boolean;
  isAdmin: () => boolean;
  isEstimator: () => boolean;
  hasRole: (role: string) => boolean;
  // Read from the saved user, so it answers offline and never calls the server.
  hasFeature: (code: string) => boolean;

  // Actions
  login: (token: string, user: User, refreshToken?: string) => void;
  logout: () => void;
  endSession: () => void;
  updateUser: (user: User) => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      token: null,
      isAuthenticated: false,

      isManager: () => {
        const { user } = get();
        if (!user) return false;
        return user.roles.includes('manager') || user.roles.includes('admin');
      },

      isAdmin: () => {
        const { user } = get();
        if (!user) return false;
        return user.roles.includes('admin');
      },

      isEstimator: () => {
        const { user, isManager } = get();
        if (!user) return false;
        return user.roles.includes('estimator') || isManager();
      },

      hasRole: (role: string) => {
        const { user } = get();
        if (!user) return false;
        return user.roles.includes(role);
      },

      hasFeature: (code: string) => {
        const { user } = get();
        return user?.features?.includes(code) ?? false;
      },

      login: (token, user, refreshToken) => {
        storeTokens(token, refreshToken);
        resetActivity();
        set({ token, user, isAuthenticated: true });
        syncOfflineWork();
      },

      // The person chose to sign out, so their unsent estimate drafts go too.
      logout: () => {
        clearAllEstimateDrafts();
        get().endSession();
      },

      // Signed out by the idle timer or an expired session: everything saved on the
      // device is kept for when they sign back in (estimate drafts are per user, and the
      // offline timesheet and inspection queues are never touched). Only the cached
      // screens go, so the next person on a shared phone sees nothing.
      endSession: () => {
        clearTokens();
        localStorage.removeItem('obatek-query-cache');
        queryClient.clear();
        set({ token: null, user: null, isAuthenticated: false });
      },

      updateUser: (user) => {
        set({ user });
      },
    }),
    {
      name: 'obatek-auth',
      partialize: (state) => ({
        user: state.user,
        token: state.token,
        isAuthenticated: state.isAuthenticated,
      }),
    }
  )
);

onSessionEnded(() => {
  useAuthStore.getState().endSession();
  if (window.location.pathname !== '/login') {
    window.location.href = '/login?reason=expired';
  }
});

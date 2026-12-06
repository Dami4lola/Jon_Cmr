import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { authApi } from '../api/auth';
import { useAuthStore } from '../store/authStore';
import { clearTokens, storeTokens } from '../lib/session';
import type { LoginCredentials, RegisterData } from '../types';

export function useAuth() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { login, logout, isAuthenticated, user, token } = useAuthStore();

  // Fetch current user
  const { data: currentUser, isLoading: isLoadingUser } = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: authApi.me,
    enabled: isAuthenticated && !!token,
    staleTime: 1000 * 60 * 5,
  });

  // Login mutation - needs to fetch user after getting token
  const loginMutation = useMutation({
    mutationFn: async (credentials: LoginCredentials) => {
      const tokenData = await authApi.login(credentials);
      // Store the tokens first so the /me request is authenticated
      storeTokens(tokenData.access_token, tokenData.refresh_token);
      const userData = await authApi.me();
      return { token: tokenData.access_token, refreshToken: tokenData.refresh_token, user: userData };
    },
    onSuccess: (data) => {
      login(data.token, data.user, data.refreshToken);
      queryClient.invalidateQueries({ queryKey: ['auth'] });
      navigate('/dashboard');
    },
    onError: () => {
      clearTokens();
    },
  });

  // Register mutation - user is included in response
  const registerMutation = useMutation({
    mutationFn: authApi.register,
    onSuccess: (data) => {
      login(data.access_token, data.user, data.refresh_token);
      queryClient.invalidateQueries({ queryKey: ['auth'] });
      navigate('/dashboard');
    },
  });

  // Logout handler
  const handleLogout = () => {
    logout();
    queryClient.clear();
    navigate('/login');
  };

  return {
    user: currentUser || user,
    isAuthenticated,
    isLoading: isLoadingUser,
    login: (credentials: LoginCredentials) => loginMutation.mutateAsync(credentials),
    register: (data: RegisterData) => registerMutation.mutateAsync(data),
    logout: handleLogout,
    loginError: loginMutation.error,
    registerError: registerMutation.error,
    isLoggingIn: loginMutation.isPending,
    isRegistering: registerMutation.isPending,
  };
}

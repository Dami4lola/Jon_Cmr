import { useEffect } from 'react';
import { useAuthStore } from '../store/authStore';
import { authApi } from '../api/auth';

interface AuthInitializerProps {
  children: React.ReactNode;
}

/**
 * Opens the app straight away from the user saved on the device, with their roles and
 * their company's features, and refreshes them from the server in the background.
 *
 * Nothing waits on the server: on a site with no signal, or a weak one, every screen the
 * person has shows at once. A refresh that fails keeps what was saved; only a successful
 * answer replaces it. Opening the app with no signal never signs anyone out: an expired
 * session is renewed (or ended) by the API client once online.
 */
export function AuthInitializer({ children }: AuthInitializerProps) {
  useEffect(() => {
    const { isAuthenticated, token } = useAuthStore.getState();
    if (!isAuthenticated || !token || !navigator.onLine) return;

    authApi.me()
      .then((user) => {
        if (useAuthStore.getState().isAuthenticated) {
          useAuthStore.getState().updateUser(user);
        }
      })
      .catch((error) => {
        if (import.meta.env.DEV) {
          console.log('Could not refresh the signed-in user', error);
        }
      });
  }, []);

  return <>{children}</>;
}

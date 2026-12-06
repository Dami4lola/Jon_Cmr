import { useEffect, useState } from 'react';
import { useAuthStore } from '../store/authStore';
import { authApi } from '../api/auth';

interface AuthInitializerProps {
  children: React.ReactNode;
}

export function AuthInitializer({ children }: AuthInitializerProps) {
  const { isAuthenticated, token, updateUser } = useAuthStore();
  const [isChecking, setIsChecking] = useState(true);

  useEffect(() => {
    // Opening the app with no signal must not sign anyone out: the saved session is
    // kept, and an expired one is renewed (or ended) by the API client once online.
    const refreshUser = async () => {
      if (isAuthenticated && token && navigator.onLine) {
        try {
          updateUser(await authApi.me());
        } catch (error) {
          if (import.meta.env.DEV) {
            console.log('Could not refresh the signed-in user', error);
          }
        }
      }
      setIsChecking(false);
    };

    refreshUser();
  }, []); // Only run once on mount

  // Show loading screen while checking auth
  if (isChecking) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-obatek to-obatek-dark flex items-center justify-center">
        <div className="text-white text-xl">Loading...</div>
      </div>
    );
  }

  return <>{children}</>;
}

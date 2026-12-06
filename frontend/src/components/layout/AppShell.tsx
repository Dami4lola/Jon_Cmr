import { Outlet } from 'react-router-dom';
import { Navbar } from './Navbar';
import { OfflineBanner } from '../shared/OfflineBanner';
import { IdleSessionGuard } from '../IdleSessionGuard';

export function AppShell() {
  return (
    <div className="min-h-screen bg-background">
      <OfflineBanner />
      <IdleSessionGuard />
      <Navbar />
      <main className="max-w-7xl mx-auto px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}

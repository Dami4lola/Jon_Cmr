import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/authStore';
import {
  DEFAULT_IDLE_SETTINGS,
  formatCountdown,
  idleState,
  lastActivityAt,
  recordActivity,
  resetActivity,
  type IdleSettings,
  type IdleState,
} from '../lib/session';

const ACTIVITY_EVENTS = ['pointerdown', 'keydown', 'touchstart', 'scroll'] as const;
const CHECK_INTERVAL_MS = 1000;
const DIALOG_ATTRIBUTE = 'data-idle-dialog';

// A tap on the warning's own buttons must reach the button: counted as activity, it
// would close the dialog before "Sign out now" could fire.
function isInsideIdleDialog(event: Event): boolean {
  return event.target instanceof Element && event.target.closest(`[${DIALOG_ATTRIBUTE}]`) !== null;
}

function useIdleSettings(): IdleSettings {
  const user = useAuthStore((state) => state.user);
  return {
    timeoutMinutes: user?.idle_timeout_minutes ?? DEFAULT_IDLE_SETTINGS.timeoutMinutes,
    warningMinutes: user?.idle_warning_minutes ?? DEFAULT_IDLE_SETTINGS.warningMinutes,
  };
}

function useIdleState(settings: IdleSettings, onExpired: () => void): IdleState {
  const [state, setState] = useState<IdleState>({ kind: 'active' });
  const { timeoutMinutes, warningMinutes } = settings;

  useEffect(() => {
    const check = () => {
      const next = idleState(Date.now(), lastActivityAt(), { timeoutMinutes, warningMinutes }, navigator.onLine);
      if (next.kind === 'expired') onExpired();
      else setState(next);
    };
    const onActivity = (event: Event) => {
      if (isInsideIdleDialog(event)) return;
      recordActivity();
      check();
    };

    ACTIVITY_EVENTS.forEach((name) => window.addEventListener(name, onActivity, { passive: true, capture: true }));
    window.addEventListener('online', check);
    document.addEventListener('visibilitychange', check);
    const timer = window.setInterval(check, CHECK_INTERVAL_MS);
    check();

    return () => {
      ACTIVITY_EVENTS.forEach((name) => window.removeEventListener(name, onActivity, { capture: true }));
      window.removeEventListener('online', check);
      document.removeEventListener('visibilitychange', check);
      window.clearInterval(timer);
    };
  }, [timeoutMinutes, warningMinutes, onExpired]);

  return state;
}

export function IdleSessionGuard() {
  const navigate = useNavigate();
  const endSession = useAuthStore((state) => state.endSession);
  const logout = useAuthStore((state) => state.logout);
  const settings = useIdleSettings();
  const [signOutForIdle] = useState(() => () => {
    endSession();
    navigate('/login?reason=idle', { replace: true });
  });
  const state = useIdleState(settings, signOutForIdle);

  if (state.kind !== 'warning') return null;

  const signOutNow = () => {
    logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4" role="alertdialog" aria-labelledby="idle-title" {...{ [DIALOG_ATTRIBUTE]: '' }}>
      <div className="bg-white rounded-lg shadow-xl p-6 w-full max-w-sm mx-4 text-center">
        <h2 id="idle-title" className="text-lg font-semibold mb-2">Still there?</h2>
        <p className="text-gray-600 mb-1">You'll be signed out in</p>
        <p className="text-4xl font-bold text-obatek mb-4 tabular-nums" aria-live="polite">
          {formatCountdown(state.msUntilSignOut)}
        </p>
        <p className="text-sm text-gray-500 mb-6">
          Anything saved on this device stays saved, and goes out once you sign back in.
        </p>
        <div className="flex gap-3 justify-center">
          <button
            type="button"
            onClick={signOutNow}
            className="px-4 py-2 rounded-lg font-medium border border-gray-300 text-gray-700 hover:bg-gray-50"
          >
            Sign out now
          </button>
          <button
            type="button"
            onClick={() => resetActivity()}
            className="bg-obatek text-white px-4 py-2 rounded-lg font-medium hover:bg-obatek-dark transition-colors"
          >
            Stay signed in
          </button>
        </div>
      </div>
    </div>
  );
}

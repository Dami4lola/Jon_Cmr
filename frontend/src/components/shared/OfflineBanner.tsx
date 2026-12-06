import { useEffect, useState } from 'react';
import { usePendingInspections } from '../PendingInspections';
import { useQueuedTimesheets } from '../PendingTimesheets';

function useIsOnline() {
  const [isOnline, setIsOnline] = useState(navigator.onLine);
  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);
  return isOnline;
}

function itemCount(count: number) {
  return `${count} item${count === 1 ? '' : 's'}`;
}

function bannerMessage(isOnline: boolean, waitingCount: number, refusedCount: number) {
  const refusedNote =
    refusedCount > 0
      ? ` The server refused ${itemCount(refusedCount)}: see "Saved on this device" on the Dashboard and Inspections pages.`
      : '';
  if (!isOnline) {
    const waitingNote =
      waitingCount > 0
        ? `${itemCount(waitingCount)} saved on this device will send when there's signal.`
        : "Anything you save stays on this device until there's signal.";
    return `You are offline. ${waitingNote}${refusedNote}`;
  }
  const waitingNote = waitingCount > 0 ? `${itemCount(waitingCount)} saved on this device waiting to send.` : '';
  return `${waitingNote}${refusedNote}`.trim();
}

// Sending is left to syncOfflineWork's online listener and retry timer; the banner only
// reports, because a banner that also sent work retried in a tight loop on a weak signal.
export function OfflineBanner() {
  const isOnline = useIsOnline();
  const queuedTimesheets = useQueuedTimesheets();
  const { data: pendingInspections = [] } = usePendingInspections();

  const savedWork = [...queuedTimesheets, ...pendingInspections];
  const refusedCount = savedWork.filter((item) => item.rejectionReason).length;
  const waitingCount = savedWork.length - refusedCount;

  if (isOnline && savedWork.length === 0) {
    return null;
  }

  return (
    <div className="fixed top-0 left-0 right-0 z-50 bg-amber-500 text-white px-4 py-2 text-center text-sm font-medium shadow-md">
      {bannerMessage(isOnline, waitingCount, refusedCount)}
    </div>
  );
}

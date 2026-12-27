const emergencyBanner = document.querySelector('#emergencyBanner');
if (emergencyBanner) {
  const countLabel = document.querySelector('#emergencyCount');
  const refreshEmergencyAlerts = async () => {
    try {
      const response = await fetch(emergencyBanner.dataset.url, {credentials: 'same-origin'});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) return;
      const data = await response.json();
      emergencyBanner.hidden = data.count === 0 && data.selected_count === 0;
      countLabel.textContent = ` · ${data.count} new emergency request(s) · ${data.selected_count} selection(s) awaiting your response`;
    } catch {
      // Keep the last displayed state if the server is temporarily unavailable.
    }
  };
  refreshEmergencyAlerts();
  window.setInterval(refreshEmergencyAlerts, 20000);
}

const trackingBanner = document.querySelector('#trackingBanner');
if (trackingBanner) {
  let initialRevision;
  const refreshTracking = async () => {
    try {
      const response = await fetch(trackingBanner.dataset.url, {credentials: 'same-origin'});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) return;
      const data = await response.json();
      if (initialRevision === undefined) initialRevision = data.revision;
      trackingBanner.hidden = data.revision === initialRevision;
    } catch {
      // The next poll can recover from a temporary connection failure.
    }
  };
  refreshTracking();
  window.setInterval(refreshTracking, 20000);
}

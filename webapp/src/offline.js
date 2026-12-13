export async function offerOffline() {
  if (!("serviceWorker" in navigator) || !isSecureContext) return;
  const button = document.getElementById("offline");
  const status = document.getElementById("offline-status");
  const scope = new URL("./", document.baseURI);
  let message = "";
  const refreshStatus = () => { status.textContent = message ? t(message) : ""; };
  const setStatus = (value) => {
    message = value;
    refreshStatus();
  };
  document.getElementById("language").addEventListener("change", refreshStatus);
  const updateButton = (registration) => {
    button.hidden = !!registration?.active;
    if (registration?.active) setStatus("Available offline on this device.");
  };
  updateButton(await navigator.serviceWorker.getRegistration(scope).catch(() => null));
  button.addEventListener("click", async () => {
    button.disabled = true;
    setStatus("Saving the application for offline use…");
    try {
      const registration = await navigator.serviceWorker.register(new URL("sw.js", scope), { scope: scope.href });
      const worker = registration.installing || registration.waiting || registration.active;
      if (!worker) throw new Error("Service worker registration did not start.");
      if (!registration.active) {
        await new Promise((resolve, reject) => {
          const stateChanged = () => {
            if (worker.state === "activated" || worker.state === "redundant") {
              worker.removeEventListener("statechange", stateChanged);
              if (worker.state === "activated") resolve();
              else reject(new Error("Offline installation failed."));
            }
          };
          worker.addEventListener("statechange", stateChanged);
          stateChanged();
        });
      }
      updateButton(registration);
    } catch {
      setStatus("Offline setup failed. Check your connection and available storage, then try again.");
    } finally {
      button.disabled = false;
    }
  });
}

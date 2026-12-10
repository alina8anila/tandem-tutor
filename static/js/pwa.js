if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" })
    .then((registration) => {
      function activateWaitingWorker() {
        registration.waiting?.postMessage("activate");
      }

      function watchInstallation() {
        registration.installing?.addEventListener("statechange", activateWaitingWorker);
      }

      registration.addEventListener("updatefound", watchInstallation);
      watchInstallation();
      activateWaitingWorker();

      if (registration.active && !registration.installing && !registration.waiting) {
        return registration.update();
      }
    })
    .catch((error) => console.warn("Tandem Tutor service worker:", error));
}

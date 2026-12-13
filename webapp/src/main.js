import "./app.js";

if (import.meta.env.PROD) {
  import("./offline.js").then(({ offerOffline }) => offerOffline()).catch(() => {});
}

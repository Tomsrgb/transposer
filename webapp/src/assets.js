export async function readAsset(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("An application asset could not be loaded.");
  return new Uint8Array(await response.arrayBuffer());
}

export const importAsset = (url) => import(/* @vite-ignore */ url);

export const maximumStreamLeaseMs = 30000;

export function streamLeaseMs(claims, now = Date.now()) {
  if (!Number.isFinite(claims?.exp)) return 0;
  return Math.max(0, Math.min(maximumStreamLeaseMs, Math.floor(claims.exp * 1000 - now)));
}

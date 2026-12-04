let cached;

function decode(value) {
  if (!/^[A-Za-z0-9_-]+$/.test(value)) throw new Error('Invalid token encoding');
  return Uint8Array.from(atob(value.replace(/-/g, '+').replace(/_/g, '/')), character => character.charCodeAt(0));
}

export async function inspectAccessToken(token, configuration) {
  const rejected = reason => ({ claims: null, reason });
  if (typeof token !== 'string' || !token) return rejected('assertion_missing');
  if (token.length > 16384) return rejected('assertion_too_large');
  let stage = 'configuration';
  try {
    const issuer = new URL(configuration.ACCESS_TEAM_DOMAIN);
    if (issuer.protocol !== 'https:' || !/^[a-z0-9-]+\.cloudflareaccess\.com$/.test(issuer.hostname)
      || issuer.username || issuer.password || issuer.port || issuer.pathname !== '/' || issuer.search || issuer.hash
      || !configuration.ACCESS_AUDIENCE) return rejected('configuration_invalid');
    stage = 'token_encoding';
    const parts = token.split('.');
    if (parts.length !== 3) return rejected('token_format_invalid');
    const header = JSON.parse(new TextDecoder().decode(decode(parts[0])));
    const claims = JSON.parse(new TextDecoder().decode(decode(parts[1])));
    const now = Math.floor(Date.now() / 1000);
    const audience = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
    if (header.alg !== 'RS256' || typeof header.kid !== 'string') return rejected('signing_algorithm_invalid');
    if (claims.iss !== issuer.origin) return rejected('issuer_mismatch');
    if (!audience.includes(configuration.ACCESS_AUDIENCE)) return rejected('audience_mismatch');
    if (!Number.isFinite(claims.exp) || claims.exp <= now) return rejected('token_expired');
    if (claims.nbf !== undefined && (!Number.isFinite(claims.nbf) || claims.nbf > now)) return rejected('token_not_yet_valid');
    if (claims.iat !== undefined && (!Number.isFinite(claims.iat) || claims.iat > now + 30)) return rejected('token_issue_time_invalid');
    if (typeof claims.sub !== 'string' || !/^[A-Za-z0-9._:-]{1,200}$/.test(claims.sub)
      || typeof claims.email !== 'string' || !claims.email.includes('@')) return rejected('user_identity_missing');
    stage = 'signing_keys';
    if (!cached || cached.issuer !== issuer.origin || cached.expires < Date.now()) {
      const response = await fetch(new URL('/cdn-cgi/access/certs', issuer), { signal: AbortSignal.timeout(10000), redirect: 'manual' });
      if (!response.ok) return rejected('signing_keys_unavailable');
      const keys = (await response.json()).keys;
      if (!Array.isArray(keys)) return rejected('signing_keys_invalid');
      cached = { issuer: issuer.origin, keys, expires: Date.now() + 300000 };
    }
    const key = cached.keys.find(item => item.kid === header.kid && item.kty === 'RSA'
      && (!item.alg || item.alg === 'RS256') && (!item.use || item.use === 'sig'));
    if (!key) { cached = undefined; return rejected('signing_key_missing'); }
    stage = 'signature';
    const imported = await crypto.subtle.importKey('jwk', key, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']);
    const valid = await crypto.subtle.verify('RSASSA-PKCS1-v1_5', imported, decode(parts[2]), new TextEncoder().encode(`${parts[0]}.${parts[1]}`));
    return valid ? { claims, reason: null } : rejected('signature_invalid');
  } catch { return rejected(stage + '_failed'); }
}

export async function verifyAccessToken(token, configuration) {
  return (await inspectAccessToken(token, configuration)).claims;
}

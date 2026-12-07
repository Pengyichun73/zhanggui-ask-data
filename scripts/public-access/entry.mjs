export const entryPath = '/__access/verify';
const cookieName = '__Host-zg_entry';
const encode = bytes => btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
const decode = text => Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), character => character.charCodeAt(0));
const digest = async assertion => encode(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(assertion))));
const signingKey = env => crypto.subtle.importKey('raw', new TextEncoder().encode(env.TURNSTILE_SECRET), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
const message = value => new TextEncoder().encode('zhanggui-entry-v1:' + value);

export async function hasEntryClearance(request, env, assertion, claims) {
  if (!env.TURNSTILE_SECRET) return false;
  const cookies = (request.headers.get('cookie') ?? '').split(';').map(item => item.trim()).filter(item => item.startsWith(cookieName + '='));
  if (cookies.length !== 1) return false;
  const value = cookies[0].slice(cookieName.length + 1);
  if (!/^\d{1,12}\.[A-Za-z0-9_-]{43}\.[A-Za-z0-9_-]{43}$/.test(value)) return false;
  const [expiration, fingerprint, signature] = value.split('.');
  const now = Math.floor(Date.now() / 1000);
  if (Number(expiration) <= now || Number(expiration) > claims.exp || Number(expiration) > now + 86400
    || fingerprint !== await digest(assertion)) return false;
  try { return await crypto.subtle.verify('HMAC', await signingKey(env), decode(signature), message(expiration + '.' + fingerprint)); }
  catch { return false; }
}

export async function entryCookie(env, assertion, claims) {
  const now = Math.floor(Date.now() / 1000);
  const expiration = Math.min(Math.floor(claims.exp), now + 86400);
  if (expiration <= now) throw Error('Expired entry identity');
  const value = expiration + '.' + await digest(assertion);
  const signature = encode(new Uint8Array(await crypto.subtle.sign('HMAC', await signingKey(env), message(value))));
  return `${cookieName}=${value}.${signature}; Path=/; Max-Age=${expiration - now}; Secure; HttpOnly; SameSite=Lax`;
}

export function entryPage(env, head = false) {
  const nonce = encode(crypto.getRandomValues(new Uint8Array(18)));
  const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>掌柜智元 · 登录安全验证</title>
<style nonce="${nonce}">body{margin:0;background:#f8fafc;color:#0f172a;font:14px/1.6 system-ui,sans-serif;display:grid;min-height:100vh;place-items:center}main{box-sizing:border-box;width:min(420px,100%);padding:28px;background:white;border:1px solid #e2e8f0;border-radius:12px}h1{font-size:22px}p{color:#475569}button{padding:10px 16px;border:1px solid #cbd5e1;border-radius:6px;background:white;color:#0f172a;cursor:pointer}button:focus-visible{outline:2px solid #2563eb;outline-offset:3px}</style>
<main><h1>登录安全验证</h1><p>验证通过后进入掌柜智元。本次登录有效期内，聊天、问数和客服不再重复弹出人机验证。</p><div class="cf-turnstile" data-sitekey="${env.TURNSTILE_SITE_KEY}" data-action="login" data-callback="complete" data-error-callback="failed" data-expired-callback="failed" data-size="flexible"></div><p id="status" role="status" aria-live="polite">请完成下方安全验证。</p><button id="retry" type="button">重新加载验证</button></main>
<script nonce="${nonce}">let verifying=false;const status=document.getElementById('status');document.getElementById('retry').onclick=()=>location.reload();window.failed=()=>{status.textContent='登录验证未完成，请重新加载后重试。';};window.complete=async token=>{if(verifying)return;verifying=true;status.textContent='正在核对登录验证…';try{const response=await fetch('${entryPath}',{method:'POST',headers:{'X-Turnstile-Token':token},credentials:'same-origin',cache:'no-store',redirect:'error'});if(!response.ok)throw Error();location.replace(location.href);}catch{status.textContent='登录验证未通过或连接失败，请重新加载后重试。';}finally{verifying=false;}};</script><script nonce="${nonce}" src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script></html>`;
  return new Response(head ? null : html, { headers: {
    'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'same-origin',
    'Content-Security-Policy': `default-src 'none'; script-src 'nonce-${nonce}' https://challenges.cloudflare.com; style-src 'nonce-${nonce}'; frame-src https://challenges.cloudflare.com; connect-src 'self' https://challenges.cloudflare.com; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`,
  } });
}

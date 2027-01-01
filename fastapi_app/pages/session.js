// Added to the dashboard by nginx: who is signed in, the operations page, and sign out.
(async () => {
  const answer = await fetch('/api/auth/me').catch(() => null);
  if (!answer) return;
  if (answer.status === 401) { location.replace('/login'); return; }
  if (!answer.ok) return;
  const user = await answer.json();
  const bar = document.createElement('div');
  bar.style.cssText = 'position:fixed;right:12px;bottom:8px;z-index:40;display:flex;gap:10px;align-items:center;padding:5px 12px;' +
    'background:rgba(255,255,255,0.94);backdrop-filter:blur(6px);border:1px solid #e7e2d8;border-radius:999px;box-shadow:0 2px 8px rgba(0,0,0,0.06);font:600 12px system-ui,"Segoe UI",sans-serif;color:#1c1917';
  const name = document.createElement('span');
  name.textContent = `${user.username} (${user.role})`;
  const ops = document.createElement('a');
  ops.href = '/ops'; ops.textContent = 'Operations'; ops.style.color = '#0f766e';
  const out = document.createElement('button');
  out.textContent = 'Sign out';
  out.style.cssText = 'all:unset;cursor:pointer;color:#0f766e;text-decoration:underline';
  out.onclick = async () => { await fetch('/api/auth/logout', {method: 'POST'}); location.replace('/login'); };
  bar.append(name, ops, out);
  document.body.style.paddingBottom = '48px';
  document.body.append(bar);
})();

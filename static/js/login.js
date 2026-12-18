document.addEventListener('DOMContentLoaded', function () {
  const toggle = document.querySelector('.password-toggle');
  const password = document.getElementById('login-password');
  if (!toggle || !password) return;

  toggle.addEventListener('click', function () {
    const reveal = password.type === 'password';
    password.type = reveal ? 'text' : 'password';
    toggle.setAttribute('aria-pressed', String(reveal));
    toggle.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
  });
});

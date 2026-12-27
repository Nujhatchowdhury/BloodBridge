const menuButton = document.querySelector('.menu-toggle');
const header = document.querySelector('.site-header');
const intro = document.querySelector('#introScreen');
const siteContent = document.querySelector('#siteContent');
const introNext = document.querySelector('#introNext');
const introSeenKey = 'bloodbridge-intro-seen';

if (intro && siteContent && introNext) {
  if (sessionStorage.getItem(introSeenKey) === '1') {
    intro.remove();
    siteContent.inert = false;
    siteContent.classList.add('entered');
  } else {
    introNext.addEventListener('click', () => {
      sessionStorage.setItem(introSeenKey, '1');
      intro.classList.add('leaving');
      siteContent.inert = false;
      siteContent.classList.add('entered');
      window.setTimeout(() => intro.remove(), 800);
    });
  }
}

if (menuButton && header) {
  menuButton.addEventListener('click', () => {
    const open = header.classList.toggle('menu-open');
    menuButton.setAttribute('aria-expanded', String(open));
  });
  document.querySelectorAll('.site-header nav a').forEach(link => link.addEventListener('click', () => {
    header.classList.remove('menu-open');
    menuButton.setAttribute('aria-expanded', 'false');
  }));
}

const requestForm = document.querySelector('.request-form');
if (requestForm) {
  requestForm.addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector('button');
    const message = form.querySelector('.form-message');
    message.textContent = 'Sending request…';
    button.disabled = true;
    try {
      const response = await fetch(form.action, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-Requested-With': 'XMLHttpRequest' },
        body: new URLSearchParams(new FormData(form))
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Could not submit your request.');
      message.textContent = `Request #${result.id} saved. ${result.notified_donors} matching donor(s) notified on their dashboard.`;
      if (form.dataset.successUrl) {
        window.location.assign(form.dataset.successUrl);
        return;
      }
      form.reset();
    } catch (error) {
      message.textContent = error instanceof TypeError
        ? 'Start the Django server to save requests. This form needs a running backend.'
        : error.message;
    } finally {
      button.disabled = false;
    }
  });
}

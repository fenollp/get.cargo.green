/* Material's theme toggle writes the choice where the landing page reads it, so both agree. */
new MutationObserver(() => {
  const scheme = document.body.getAttribute('data-md-color-scheme');
  try { localStorage.setItem('theme', scheme === 'default' ? 'light' : 'dark'); } catch (e) {}
}).observe(document.body, { attributes: true, attributeFilter: ['data-md-color-scheme'] });

/* The header turns to glass once the page scrolls, as on the landing page (assets/app.js). */
{
  const header = document.querySelector('.md-header');
  const onScroll = () => header.classList.toggle('gh--scrolled', window.scrollY > 12);
  addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

/* With instant loading, Material swaps the page's content but keeps the header, so the header's
   section links (partials/header.html) learn which one is current from the new page's side nav:
   its top-level items are the same sections, in the same order. */
document$.subscribe(() => {
  const items = [...document.querySelectorAll('.md-nav--primary > .md-nav__list > .md-nav__item')];
  const current = items.findIndex(li => li.classList.contains('md-nav__item--active'));
  document.querySelectorAll('.md-header .gh-link').forEach((a, i) => {
    a.classList.toggle('gh-link--active', i === current);
    if (i === current) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
  });
});
